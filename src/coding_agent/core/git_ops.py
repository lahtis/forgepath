import subprocess
import tempfile
from pathlib import Path
from dataclasses import dataclass

@dataclass
class GitResult:
    success: bool
    output: str
    error: str = ""

class GitRepo:
    def __init__(self, repo_path: Path):
        self.repo_path = repo_path.resolve()

    def _run(self, *args: str) -> GitResult:
        res = subprocess.run(
            ["git", *args],
            cwd=self.repo_path,
            capture_output=True,
            text=True
        )
        return GitResult(
            success=(res.returncode == 0),
            output=res.stdout.strip(),
            error=res.stderr.strip()
        )

    def is_clean(self) -> bool:
        """Tarkistaa, onko työhakemisto puhdas ennen agentin ajoa."""
        res = self._run("status", "--porcelain")
        return res.success and res.output == ""

    def current_branch(self) -> str:
        res = self._run("rev-parse", "--abbrev-ref", "HEAD")
        return res.output if res.success else "HEAD"

    def create_agent_branch(self, branch_name: str) -> GitResult:
        """Luo ja vaihtaa uuteen haaraan agentin muutoksia varten."""
        return self._run("checkout", "-b", branch_name)

    def apply_patch(self, diff_text: str) -> GitResult:
        """
        Ajaa unified diff -muotoisen muutoksen työhakemistoon.
        Palauttaa selkeän virheen jos kontekstirivit eivät täsmää (jolloin agentti voi korjata).
        """
        if not diff_text.endswith("\n"):
            diff_text += "\n"

        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".patch", delete=False) as tmp:
            tmp.write(diff_text)
            tmp_path = Path(tmp.name)

        try:
            # --recount korjaa mallien usein väärin laskemat rivinumerot @@ -10,5 +10,6 @@
            res = self._run("apply", "--recount", "--whitespace=nowarn", str(tmp_path))
            return res
        finally:
            tmp_path.unlink(missing_ok=True)

    def get_diff(self) -> str:
        """Palauttaa nykyiset muutokset näyttöä tai katselmointia varten."""
        res = self._run("diff")
        return res.output

    def rollback_uncommitted(self) -> GitResult:
        """Peruu kaikki tallentamattomat muutokset jos testi tai kääntäjä hylkää ne."""
        return self._run("checkout", "--", ".")

    def grep_symbol(self, symbol: str) -> str:
        """Etsii kaikki viittaukset funktioon tai muuttujaan koko projektista."""
        res = self._run("grep", "-n", symbol)
        return res.output if res.success else ""
