import ast
from pathlib import Path
from dataclasses import dataclass

@dataclass
class RepoMap:
    summary: str
    file_count: int

def build_repo_map(repo_path: Path, ignore_dirs: set[str] | None = None) -> RepoMap:
    """
    Rakentaa tiiviin kartan Python-projektin rakenteesta (tiedostot, luokat, funktiot).
    Säästää valtavasti tokeneita verrattuna kokonaisten tiedostojen syöttämiseen.
    """
    if ignore_dirs is None:
        ignore_dirs = {".git", "__pycache__", "venv", ".venv", "env", "build", "dist"}

    lines: list[str] = []
    file_count = 0

    for py_file in sorted(repo_path.rglob("*.py")):
        # Ohitetaan piilohakemistot ja virtuaaliympäristöt
        if any(part in ignore_dirs or part.startswith(".") for part in py_file.relative_to(repo_path).parts):
            continue

        rel_path = py_file.relative_to(repo_path)
        file_count += 1
        lines.append(f"FILE: {rel_path}")

        try:
            source = py_file.read_text(encoding="utf-8")
            tree = ast.parse(source)
        except Exception as e:
            lines.append(f"  [Parse error: {e}]")
            continue

        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                bases = [ast.unparse(b) for b in node.bases]
                base_str = f"({', '.join(bases)})" if bases else ""
                lines.append(f"  class {node.name}{base_str}:")
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        sig = _format_func_sig(item)
                        lines.append(f"    {sig}")

            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                sig = _format_func_sig(node)
                lines.append(f"  {sig}")

    return RepoMap(summary="\n".join(lines), file_count=file_count)

def _format_func_sig(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    """Muotoilee funktion nimen, argumentit, paluutyypin ja lyhyen docstringin."""
    prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
    args = ast.unparse(node.args)
    returns = f" -> {ast.unparse(node.returns)}" if node.returns else ""
    doc = ast.get_docstring(node)
    doc_line = f"  # {doc.splitlines()[0]}" if doc else ""
    return f"{prefix} {node.name}({args}){returns}{doc_line}"

def read_files_for_context(repo_path: Path, rel_paths: list[str]) -> str:
    """Lukee vain agentin pyytämät tiedostot rivinumeroineen tarkkaa muokkausta varten."""
    chunks: list[str] = []
    for rel in rel_paths:
        target = (repo_path / rel).resolve()
        # Varmistetaan ettei lueta repositorion ulkopuolelta
        if not str(target).startswith(str(repo_path.resolve())) or not target.is_file():
            continue
        content = target.read_text(encoding="utf-8")
        numbered = "\n".join(f"{i+1:4d} | {line}" for i, line in enumerate(content.splitlines()))
        chunks.append(f"=== {rel} ===\n{numbered}")
    return "\n\n".join(chunks)
