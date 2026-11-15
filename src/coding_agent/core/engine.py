import json
from pathlib import Path
from dataclasses import dataclass
from typing import Generator

from .context import build_repo_map, read_files_for_context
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

    def run_task(self, prompt: str) -> Generator[AgentEvent, None, None]:
        # 1. Tarkistetaan onko työhakemisto puhdas
        if not self.git.is_clean():
            yield AgentEvent("status", "Varoitus: Git-työhakemisto ei ole täysin puhdas.")

        yield AgentEvent("status", "Luodaan projektikartta (Repo Map)...")
        repo_map = build_repo_map(self.repo_path)
        yield AgentEvent("status", f"Löytyi {repo_map.file_count} Python-tiedostoa.")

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
            files_to_read = plan_data.get("files_to_read", [])
            plan_desc = plan_data.get("plan", "Ei kuvausta")
            yield AgentEvent("plan", plan_desc)
        except Exception as e:
            yield AgentEvent("status", f"Suunnitelman jäsennys/haun virhe ({e}), jatketaan ilman tiedostolistaa.")
            files_to_read = []
            plan_desc = resp.content if resp is not None else "Ei erillistä suunnitelmaa."

        # 3. Luetaan tiedostot kontekstiksi
        yield AgentEvent("status", f"Luetaan tiedostot: {files_to_read if files_to_read else 'ei rajattuja tiedostoja'}")
        file_context = read_files_for_context(self.repo_path, files_to_read) if files_to_read else "Ei erillisiä tiedostoja luettu."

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
        for attempt in range(max_retries):
            try:
                coder_resp = self.router.complete("coder", coder_system, coder_user)
                content = coder_resp.content

                # Etsitään diff koodilohkosta
                if "```diff" in content:
                    diff_text = content.split("```diff")[1].split("```")[0].strip()
                elif "```" in content:
                    diff_text = content.split("```")[1].split("```")[0].strip()
                else:
                    diff_text = content.strip()

                yield AgentEvent("status", "Ajetaan git apply...")
                res = self.git.apply_patch(diff_text)

                if res.success:
                    diff_output = self.git.get_diff()
                    yield AgentEvent("patch", "Muutokset ajettu onnistuneesti tiedostoihin!", diff_output)
                    yield AgentEvent("success", "Tehtävä valmis!")
                    return
                else:
                    if attempt < max_retries - 1:
                        yield AgentEvent("status", f"Patch epäonnistui ({res.error}), korjataan yritys {attempt+2}/{max_retries}...")
                        coder_user += f"\n\nEdellinen patch epäonnistui virheellä:\n{res.error}\nKorjaa diff niin että se vastaa tiedoston sisältöä."
                    else:
                        yield AgentEvent("error", f"Patch epäonnistui lopullisesti: {res.error}")
                        return
            except Exception as e:
                yield AgentEvent("error", f"Virhe koodausajossa: {e}")
                return
