"""Conservative, repository-local Python dependencies for context selection."""

from __future__ import annotations

import ast
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import PurePosixPath


@dataclass(frozen=True)
class Dependency:
    source: str
    target: str
    kind: str
    line: int
    symbol: str | None = None
    confidence: str = "resolved_static"


@dataclass(frozen=True)
class Import:
    module: str
    line: int
    level: int = 0
    member: str | None = None


@dataclass
class ModuleFacts:
    definitions: set[str]
    imports: list[Import]
    calls: list[tuple[tuple[str, ...], int]]
    bindings: dict[str, tuple[Import, tuple[str, ...]]]
    wildcard: bool


class _Scan(ast.NodeVisitor):
    def __init__(self, tree: ast.Module) -> None:
        self.scope: Counter[str] = Counter()
        self.module = self.scope
        self.scopes = [self.module]
        self.imports: list[Import] = []
        self.bindings: dict[str, tuple[Import, tuple[str, ...]]] = {}
        self.calls: list[tuple[tuple[str, ...], int, tuple[Counter[str], ...]]] = []
        self.direct = set(tree.body)
        self.definitions: set[str] = set()
        self.wildcard = False

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            spec = Import(alias.name, node.lineno)
            prefix = (alias.asname,) if alias.asname else tuple(alias.name.split("."))
            self._import(node, spec, prefix)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        for alias in node.names:
            spec = Import(node.module or "", node.lineno, node.level, alias.name)
            if alias.name == "*":
                self.wildcard |= self.scope is self.module
                self.imports.append(spec)
            else:
                self._import(node, spec, (alias.asname or alias.name,))

    def _import(self, node: ast.stmt, spec: Import, prefix: tuple[str, ...]) -> None:
        self.imports.append(spec)
        self.scope[prefix[0]] += 1
        if node in self.direct:
            self.bindings[prefix[0]] = (spec, prefix)

    def visit_Name(self, node: ast.Name) -> None:
        if isinstance(node.ctx, (ast.Store, ast.Del)):
            self.scope[node.id] += 1

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if isinstance(node.ctx, (ast.Store, ast.Del)):
            root = node.value
            while isinstance(root, ast.Attribute):
                root = root.value
            if isinstance(root, ast.Name):
                self.module[root.id] += 1
        self.generic_visit(node)

    def visit_Global(self, node: ast.Global) -> None:
        self.module.update(node.names)
        self.scope.update(node.names)

    def visit_Nonlocal(self, node: ast.Nonlocal) -> None:
        self.scope.update(node.names)

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        if node.name:
            self.scope[node.name] += 1
        self.generic_visit(node)

    def visit_MatchAs(self, node: ast.MatchAs) -> None:
        if node.name:
            self.scope[node.name] += 1
        self.generic_visit(node)

    def visit_MatchStar(self, node: ast.MatchStar) -> None:
        if node.name:
            self.scope[node.name] += 1

    def visit_MatchMapping(self, node: ast.MatchMapping) -> None:
        if node.rest:
            self.scope[node.rest] += 1
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        value = node.func
        attributes = []
        while isinstance(value, ast.Attribute):
            attributes.append(value.attr)
            value = value.value
        if isinstance(value, ast.Name):
            parts = (value.id, *reversed(attributes))
            self.calls.append((parts, node.lineno, tuple(self.scopes[1:])))
        self.generic_visit(node)

    def _visit_body(self, node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef) -> None:
        self.scope[node.name] += 1
        if node in self.direct:
            self.definitions.add(node.name)
        local: Counter[str] = Counter()
        if not isinstance(node, ast.ClassDef):
            args = node.args
            local.update(arg.arg for arg in (*args.posonlyargs, *args.args, *args.kwonlyargs))
            local.update(arg.arg for arg in (args.vararg, args.kwarg) if arg is not None)
        self.scopes.append(local)
        self.scope = local
        for stmt in node.body:
            self.visit(stmt)
        self.scopes.pop()
        self.scope = self.scopes[-1]

    visit_FunctionDef = _visit_body
    visit_AsyncFunctionDef = _visit_body
    visit_ClassDef = _visit_body

    # Bindings and evaluation order in these expression scopes are deliberately unresolved.
    def visit_Lambda(self, node: ast.Lambda) -> None:
        pass

    def visit_ListComp(self, node: ast.ListComp) -> None:
        # Assignment expressions bind in the enclosing scope.
        for item in ast.walk(node):
            if isinstance(item, ast.NamedExpr):
                self.visit(item.target)

    visit_SetComp = visit_ListComp
    visit_DictComp = visit_ListComp
    visit_GeneratorExp = visit_ListComp


def collect_facts(tree: ast.Module) -> ModuleFacts:
    scan = _Scan(tree)
    scan.visit(tree)
    unique = {name for name, count in scan.module.items() if count == 1}
    return ModuleFacts(
        scan.definitions & unique,
        scan.imports,
        [(parts, line) for parts, line, scopes in scan.calls
         if parts[0] in unique and not any(parts[0] in scope for scope in scopes)],
        {name: binding for name, binding in scan.bindings.items() if name in unique},
        scan.wildcard,
    )


def _module_name(path: str) -> tuple[str, bool]:
    parts = PurePosixPath(path).with_suffix("").parts
    if len(parts) > 1 and parts[0] == "src":
        parts = parts[1:]
    package = parts[-1] == "__init__"
    module = parts[:-1] if package else parts
    return (".".join(module) if all(part.isidentifier() for part in module) else ""), package


def _import_module(spec: Import, source_module: str, package: bool) -> str | None:
    if not spec.level:
        return spec.module
    if not source_module:
        return None
    parts = source_module.split(".") if package else source_module.split(".")[:-1]
    if spec.level > len(parts):
        return None
    return ".".join([*parts[:len(parts) - spec.level + 1], *filter(None, [spec.module])])


@dataclass
class PythonGraph:
    edges: tuple[Dependency, ...]
    files: frozenset[str]
    definitions: dict[str, tuple[str, ...]]

    def seed(self, keywords: list[str]) -> str | None:
        for word in keywords:
            word = word.casefold()
            matches = [path for path in self.files if word in
                       (path.casefold(), PurePosixPath(path).name.casefold(), PurePosixPath(path).stem.casefold())]
            if len(matches) == 1:
                return matches[0]
            matches = self.definitions.get(word, ())
            if len(matches) == 1:
                return matches[0]
        return None

    def neighbors(self, seeds: list[str], limit: int, keywords: list[str]) -> list[tuple[str, Dependency]]:
        order = {path: index for index, path in enumerate(seeds)}
        terms = {word.casefold() for word in keywords}
        components = set(re.findall(r"[^\W_]+", " ".join(terms)))
        # Match action nouns such as "selection" to identifier parts such as "select".
        components |= {word[:-3] for word in components if len(word) >= 7 and word.endswith("ion")}
        file_terms = {path: set(PurePosixPath(path).stem.casefold().split("_")) for path in seeds}
        ranked: dict[str, tuple[tuple[int, int, int, int, int, int, int], Dependency]] = {}
        for edge in self.edges:
            if edge.target in order and edge.source not in order:
                path, seed, direction = edge.source, edge.target, 0
            elif edge.source in order and edge.target not in order:
                path, seed, direction = edge.target, edge.source, 1
            else:
                continue
            symbol = (edge.symbol or "").casefold()
            matches = components.intersection(symbol.split("_"))
            specific_matches = matches - file_terms[seed]
            rank = (symbol not in terms, -len(specific_matches), -len(matches),
                    direction, edge.kind != "call", order[seed], edge.line)
            if path not in ranked or rank < ranked[path][0]:
                ranked[path] = (rank, edge)
        paths = sorted(ranked, key=lambda path: (ranked[path][0], path))
        chosen = paths[:limit]
        # Leave room for a directly related test when the budget permits.
        if len(chosen) >= 3 and not any(_is_test(path) for path in seeds + chosen):
            test = next((path for path in paths if _is_test(path)), None)
            if test is not None:
                chosen[-1] = test
        return [(path, ranked[path][1]) for path in chosen]


def _is_test(path: str) -> bool:
    filename = PurePosixPath(path).name
    return filename.startswith("test_") or filename.endswith("_test.py")


def build_python_graph(facts: dict[str, ModuleFacts]) -> PythonGraph:
    candidates: dict[str, list[str]] = defaultdict(list)
    definitions: dict[str, list[str]] = defaultdict(list)
    for path in facts:
        name, _ = _module_name(path)
        if name:
            candidates[name].append(path)
        for symbol in facts[path].definitions:
            definitions[symbol.casefold()].append(path)
    modules = {name: paths[0] for name, paths in candidates.items() if len(paths) == 1}
    edges: list[Dependency] = []
    for source, summary in facts.items():
        name, package = _module_name(source)
        imported = {}
        for spec in summary.imports:
            base = _import_module(spec, name, package)
            if base is None:
                continue
            submodule = f"{base}.{spec.member}" if spec.member else base
            target = modules.get(submodule)
            parent = modules.get(base)
            member_exists = parent is not None and spec.member in facts[parent].definitions
            if submodule in candidates and target is None:
                continue
            if spec.member and target and member_exists:
                continue
            if target:
                imported[spec] = (target, None)
            elif parent:
                imported[spec] = (parent, spec.member)
            if spec in imported:
                path, member = imported[spec]
                edges.append(Dependency(source, path, "import", spec.line, member))
        if summary.wildcard:
            continue
        for parts, line in summary.calls:
            binding = summary.bindings.get(parts[0])
            if binding is None:
                if len(parts) == 1 and parts[0] in summary.definitions:
                    edges.append(Dependency(source, source, "call", line, parts[0]))
                continue
            spec, prefix = binding
            if spec not in imported or parts[:len(prefix)] != prefix:
                continue
            target, member = imported[spec]
            attrs = parts[len(prefix):]
            symbol = member if member and not attrs else attrs[0] if not member and len(attrs) == 1 else None
            if symbol in facts[target].definitions and not facts[target].wildcard:
                edges.append(Dependency(source, target, "call", line, symbol))
    return PythonGraph(
        tuple(edges), frozenset(facts),
        {name: tuple(paths) for name, paths in definitions.items()},
    )
