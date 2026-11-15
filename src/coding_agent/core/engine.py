import json
import re
from pathlib import Path
from dataclasses import dataclass
from typing import Generator

from .context import build_repo_map, read_files_for_context, select_files_for_task
from .git_ops import GitRepo
from .router import ModelRouter


@dataclass
class AgentEvent:
    type: str  # "status", "plan", "patch", "success", "error"
    message: str
    data: str = ""


class CodingAgentEngine:
    def __init__(self, repo_path: Path, router: ModelRouter):
        self.repo_path = repo_path.resolve()
        self.git = GitRepo(self.repo_path)
        self.router = router

    @staticmethod
    def _extract_diff(content: str) -> str:
        text = content.strip()
        if "```diff" in text:
            parts = text.split("```diff", 1)[1].split("```", 1)
            return parts[0].strip() if parts else ""
        if "```" in text:
            parts = text.split("```", 1)[1].split("```", 1)
            return parts[0].strip() if parts else ""
        return text

    @staticmethod
    def _looks_like_unified_diff(diff_text: str) -> bool:
        if not diff_text.strip():
            return False
        patterns = [r"^diff --git ", r"^--- ", r"^\+\+\+ ", r"^@@ "]
        return any(re.search(p, diff_text, re.MULTILINE) for p in patterns)

    @staticmethod
    def _context_snippet(file_context: str, max_chars: int = 3000) -> str:
        if len(file_context) <= max_chars:
            return file_context
        return file_context[:max_chars] + "\n... (konteksti lyhennetty)"

    def _has_role(self, role: str) -> bool:
        chains = getattr(self.router, "role_chains", None) or {}
        return role in chains

    def _review_diff(self, prompt: str, plan_desc: str, diff_text: str):
        """Palauttaa (approved, feedback). Jos reviewer-roolia ei ole, hyväksytään."""
        if not self._has_role("reviewer"):
            return True, ""
        system = (
            "Olet koodikatselmoija. Arvioi ehdotettu unified diff tehtävän ja suunnitelman perusteella. "
            "Vastaa täsmälleen muodossa:\n"
            "APPROVED: <lyhyt perustelu>\n"
            "tai\n"
            "CHANGES: <konkreettiset korjauspyynnöt>"
        )
        user = (
            f"Tehtävä:\n{prompt}\n\n"
            f"Suunnitelma:\n{plan_desc}\n\n"
            f"Ehdotettu diff:\n```diff\n{diff_text}\n```"
        )
        resp = self.router.complete("reviewer", system, user)
        content = (resp.content or "").strip()
        upper = content.upper()
        if upper.startswith("APPROVED"):
            return True, content
        if upper.startswith("CHANGES"):
            return False, content
        # Epäselvä vastaus: hyväksytään mutta palautetaan huomio
        return True, content

    def run_task(
        self,
        prompt: str,
        *,
        dry_run: bool = False,
        no_branch: bool = False,
    ) -> Generator[AgentEvent, None, None]:
        # 1. Tarkistetaan työhakemiston tila
        if not self.git.is_clean():
            yield AgentEvent("status", "Varoitus: Git-työhakemisto ei ole täysin puhdas.")
        yield AgentEvent("status", f"Nykyinen haara: {self.git.current_branch()}")

        yield AgentEvent("status", "Luodaan projektikartta (Repo Map)...")
        repo_map = build_repo_map(self.repo_path)
        yield AgentEvent(
            "status",
            f"Projektikartta valmis: {repo_map.file_count} tiedostoa (Python: {repo_map.python_file_count}).",
        )

        # 2. Suunnittelija (Planner)
        planner_system = (
            "Olet koodausarkkitehti. Analysoi projektikartta ja käyttäjän tehtävä. "
            "Päätä mitkä tiedostot vaativat lukemista. "
            "Vastaa tarkasti JSON-muodossa: {\"files_to_read\": [\"path/to/file.py\"], \"plan\": \"lyhyt kuvaus\"}"
        )
        planner_user = f"Projektikartta:\n{repo_map.summary}\n\nTehtävä: {prompt}"

        yield AgentEvent("status", "Suunnittelija (Planner) analysoi tehtävää...")
        resp = None
        try:
            resp = self.router.complete("planner", planner_system, planner_user)
            cleaned = resp.content.strip()
            if cleaned.startswith("```json"):
                cleaned = cleaned[7:]
            if cleaned.endswith("```"):
                cleaned = cleaned[:-3]
            plan_data = json.loads(cleaned.strip())
            raw_files = plan_data.get("files_to_read", [])
            files_to_read = [str(x) for x in raw_files if isinstance(x, str)] if isinstance(raw_files, list) else []
            plan_desc = str(plan_data.get("plan", "Ei kuvausta"))
            yield AgentEvent("plan", plan_desc)
        except Exception as e:
            yield AgentEvent("status", f"Suunnitelman jäsennys/haun virhe ({e}), jatketaan ilman tiedostolistaa.")
            files_to_read = []
            plan_desc = resp.content if resp is not None else "Ei erillistä suunnitelmaa."
            if plan_desc and plan_desc != "Ei erillistä suunnitelmaa.":
                yield AgentEvent("plan", plan_desc)

        # 3. Valitaan ja luetaan tiedostot kontekstiksi
        selected_files = select_files_for_task(
            self.repo_path,
            prompt,
            files_to_read,
            self.git,
            max_files=12,
        )
        yield AgentEvent(
            "status",
            f"Luetaan tiedostot kontekstiin ({len(selected_files)}): {selected_files if selected_files else 'ei valittuja tiedostoja'}",
        )
        file_context = (
            read_files_for_context(
                self.repo_path,
                selected_files,
                max_files=12,
                max_chars_per_file=20_000,
                max_total_chars=80_000,
            )
            if selected_files
            else "Ei erillisiä tiedostoja luettu."
        )
        context_snippet = self._context_snippet(file_context)

        # 4. Koodari (Coder) kirjoittaa patchin
        coder_system = (
            "Olet koodariagentti. Kirjoita muutokset Unified Diff -muodossa (git diff). "
            "Palauta muutos ainoastaan koodilohkossa (```diff ... ```). "
            "Varmista että kontekstirivit vastaavat tarkasti annettua tiedostoa."
        )
        coder_user = (
            f"Projektikartta:\n{repo_map.summary}\n\n"
            f"Tiedostosisällöt:\n{file_context}\n\n"
            f"Suunnitelma: {plan_desc}\n\n"
            f"Tehtävä: {prompt}\n"
            "Palauta vain diff-lohko."
        )

        yield AgentEvent("status", "Koodari (Coder) kirjoittaa muutoksia...")

        max_retries = 3
        reviewed_once = False
        for attempt in range(max_retries):
            try:
                coder_resp = self.router.complete("coder", coder_system, coder_user)
                diff_text = self._extract_diff(coder_resp.content)

                if not self._looks_like_unified_diff(diff_text):
                    msg = "Mallin vastaus ei näyttänyt kelvolliselta unified diffiltä."
                    if attempt < max_retries - 1:
                        yield AgentEvent("status", f"{msg} Yritetään uudelleen {attempt + 2}/{max_retries}...")
                        coder_user += (
                            "\n\nEdellinen vastaus ei ollut kelvollinen unified diff. "
                            "Palauta vain ```diff```-lohko, jossa on ---/+++ ja @@-otsikot."
                        )
                        continue
                    yield AgentEvent("error", msg)
                    return

                # Reviewer-vaihe (jos rooli konfiguroitu)
                if self._has_role("reviewer"):
                    yield AgentEvent("status", "Katselmoija (Reviewer) arvioi diffiä...")
                    try:
                        approved, feedback = self._review_diff(prompt, plan_desc, diff_text)
                    except Exception as e:
                        approved, feedback = True, f"Reviewer-ohitus virheen vuoksi: {e}"
                    if feedback:
                        yield AgentEvent("status", f"Reviewer: {feedback[:500]}")
                    if not approved and attempt < max_retries - 1 and not reviewed_once:
                        reviewed_once = True
                        yield AgentEvent("status", "Reviewer pyysi muutoksia, pyydetään korjattu diff...")
                        coder_user += (
                            "\n\nKatselmoinnin palaute:\n"
                            f"{feedback}\n\n"
                            "Tee korjattu unified diff ottaen palaute huomioon."
                        )
                        continue

                if dry_run:
                    yield AgentEvent("patch", "Dry-run: ehdotettu diff (ei sovellettu).", diff_text)
                    yield AgentEvent("success", "Dry-run valmis. Muutoksia ei sovellettu.")
                    return

                if not no_branch and attempt == 0:
                    ok, branch, err = self.git.ensure_agent_branch(prompt)
                    if ok:
                        yield AgentEvent("status", f"Agenttihaara käytössä: {branch}")
                    else:
                        yield AgentEvent("error", f"Agenttihaaran luonti/vaihto epäonnistui: {err}")
                        return

                yield AgentEvent("status", "Ajetaan git apply...")
                res = self.git.apply_patch(diff_text)

                if res.success:
                    diff_output = self.git.get_diff()
                    yield AgentEvent("patch", "Muutokset ajettu onnistuneesti tiedostoihin!", diff_output)
                    yield AgentEvent("success", "Tehtävä valmis!")
                    return

                if attempt < max_retries - 1:
                    yield AgentEvent(
                        "status",
                        f"Patch epäonnistui ({res.error}), korjataan yritys {attempt + 2}/{max_retries}...",
                    )
                    coder_user += (
                        "\n\nEdellinen patch epäonnistui virheellä:\n"
                        f"{res.error}\n\n"
                        "Tässä ote luetusta kontekstista (voi auttaa rivien täsmäytyksessä):\n"
                        f"{context_snippet}\n\n"
                        "Korjaa diff niin että se vastaa tiedoston nykyistä sisältöä."
                    )
                else:
                    yield AgentEvent("error", f"Patch epäonnistui lopullisesti: {res.error}")
                    return
            except Exception as e:
                yield AgentEvent("error", f"Virhe koodausajossa: {e}")
                return
