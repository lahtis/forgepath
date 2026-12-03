from __future__ import annotations

import codecs
import os
import re
import stat
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from heapq import nlargest
from pathlib import Path, PurePosixPath

from .redaction import scrub_secret_text
from .roles import Role

_MODEL_ROLES = {Role.PLANNER, Role.CODER, Role.REVIEWER, Role.SECURITY}
_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_REFERENCE = re.compile(r"(?<![\w/.:~-])(?:\./)?(references/[\w./-]+)")
_WORD = re.compile(r"[^\W_]{3,}")
_MAX_CONTEXT_BYTES = 32 * 1024
_MAX_REFERENCE_BYTES = 4 * 1024
_MAX_REFERENCE_SCAN_BYTES = 2 * 1024 * 1024
_MAX_ROLE_SCAN_BYTES = 8 * 1024 * 1024


@dataclass
class SkillsConfig:
    directory: str = ""
    roles: dict[str, list[str]] = field(default_factory=dict)
    triggers: dict[str, list[str]] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: object) -> SkillsConfig:
        if data is None:
            return cls()
        if not isinstance(data, dict):
            raise ValueError("skills must be a table")
        cfg = cls(data.get("directory", ""), data.get("roles", {}), data.get("triggers", {}))
        cfg.validate()
        return cfg

    def validate(self) -> None:
        if not isinstance(self.directory, str) or "\0" in self.directory:
            raise ValueError("skills.directory must be a path string")
        for key, mapping in (("roles", self.roles), ("triggers", self.triggers)):
            if not isinstance(mapping, dict) or any(
                not isinstance(values, list)
                or not values
                or any(not isinstance(value, str) or not value.strip() for value in values)
                or len(set(values)) != len(values)
                for values in mapping.values()
            ):
                raise ValueError(f"skills.{key} must map names to non-empty lists of unique strings")
        if self.roles.keys() - _MODEL_ROLES:
            raise ValueError("skills.roles supports planner, coder, reviewer, and security")
        names = {name for skills in self.roles.values() for name in skills}
        if any(len(name) > 64 or not _NAME.fullmatch(name) for name in names):
            raise ValueError("skills.roles must list valid Agent Skills names")
        if self.triggers.keys() - names:
            raise ValueError("skills.triggers must refer to skills listed in skills.roles")
        if names and not self.directory.strip():
            raise ValueError("skills.directory is required when skills are assigned to roles")


def _read_bytes(path: Path, limit: int, package: Path) -> bytes:
    relative = path.relative_to(package)
    if ".." in relative.parts or any(
        p.is_symlink() for p in (path, *path.parents) if p.is_relative_to(package)
    ):
        raise ValueError(f"Skill {package.name}: unsafe path {relative}")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        with os.fdopen(os.open(path, flags), "rb") as source:
            if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
                raise ValueError(f"Skill {package.name}: {relative} must be a regular file")
            return source.read(limit + 1)
    except OSError as exc:
        raise ValueError(f"Skill {package.name}: unable to read {relative}") from exc


@dataclass(frozen=True)
class _Skill:
    directory: Path
    instructions: str
    references: tuple[PurePosixPath, ...]


def _load_package(package: Path) -> _Skill:
    try:
        import yaml
    except ImportError as exc:
        raise ValueError("Loading Agent Skills requires forgepath[skills]") from exc

    payload = _read_bytes(package / "SKILL.md", _MAX_CONTEXT_BYTES, package)
    if len(payload) > _MAX_CONTEXT_BYTES:
        raise ValueError(f"Skill {package.name}: SKILL.md exceeds the skill context budget")
    try:
        text = payload.decode("utf-8-sig")
    except UnicodeError as exc:
        raise ValueError(f"Skill {package.name}: unable to read SKILL.md as UTF-8") from exc
    lines = text.splitlines(keepends=True)
    end = next((i for i, line in enumerate(lines[1:], 1) if line.rstrip() == "---"), 0)
    if not end or lines[0].rstrip() != "---":
        raise ValueError(f"Skill {package.name}: SKILL.md requires YAML frontmatter")
    try:
        metadata = yaml.safe_load("".join(lines[1:end]))
    except (yaml.YAMLError, RecursionError) as exc:
        raise ValueError(f"Skill {package.name}: invalid YAML frontmatter") from exc
    description = metadata.get("description") if isinstance(metadata, dict) else None
    if (
        not isinstance(description, str)
        or not description.strip()
        or len(description) > 1024
        or metadata.get("name") != package.name
    ):
        raise ValueError(f"Skill {package.name}: expected a matching name and a valid description")

    body = "".join(lines[end + 1:]).strip()
    instructions = f"### Skill: {package.name}\n{description.strip()}\n\n{body}"
    paths = dict.fromkeys(match.rstrip(".") for match in _REFERENCE.findall(body))
    references = tuple(PurePosixPath(path) for path in paths if not path.endswith("/"))
    return _Skill(package, instructions, references)


def _reference_chunks(text: str) -> Iterator[tuple[int, str]]:
    start = 0
    while start < len(text):
        end = min(start + 900, len(text))
        if end < len(text):
            newline = text.rfind("\n", start + 450, end)
            if newline != -1:
                end = newline + 1
        yield start, text[start:end]
        start = end


def _reference_text(payload: bytes, scan_limit: int, context_limit: int, terms: set[str]) -> str:
    """Keep short text intact and select task-relevant passages from larger text."""
    truncated = len(payload) > scan_limit
    data = payload[:scan_limit]
    if b"\x00" in data:
        return ""
    try:
        text = codecs.getincrementaldecoder("utf-8-sig")().decode(data, final=not truncated)
    except UnicodeError:
        return ""
    if not truncated and len(payload) <= context_limit:
        return text
    if not terms:
        return ""

    def matches() -> Iterator[tuple[int, int, str]]:
        for offset, chunk in _reference_chunks(text):
            hits = len(terms.intersection(_WORD.findall(chunk.casefold())))
            if hits:
                yield hits, offset, chunk.strip()

    best = nlargest(3, matches(), key=lambda row: (row[0], -row[1]))
    excerpts: list[str] = []
    remaining = context_limit
    for _, offset, chunk in sorted(best, key=lambda row: row[1]):
        label = f"[Excerpt at character {offset + 1}]\n"
        remaining -= len(label) + (2 if excerpts else 0)
        if remaining <= 0:
            break
        excerpt = chunk.encode("utf-8")[:remaining].decode("utf-8", errors="ignore")
        if not excerpt:
            break
        excerpts.append(label + excerpt)
        remaining -= len(excerpt.encode("utf-8"))
    return "\n\n".join(excerpts)


def _load_references(packages: list[_Skill], task: str, remaining: int) -> list[str]:
    terms = set(_WORD.findall(task))
    scan_budget = _MAX_ROLE_SCAN_BYTES
    parts: list[str] = []
    for package in packages:
        for path in package.references:
            if scan_budget <= 1:
                return parts
            heading = f"Reference {package.directory.name}/{path.as_posix()}:\n"
            context_limit = min(_MAX_REFERENCE_BYTES, remaining - len(heading.encode("utf-8")) - 2)
            if context_limit <= 0:
                continue
            scan_limit = min(_MAX_REFERENCE_SCAN_BYTES, scan_budget - 1)
            payload = _read_bytes(package.directory / path, scan_limit, package.directory)
            scan_budget -= len(payload)
            reference = _reference_text(payload, scan_limit, context_limit, terms)
            if reference:
                part = heading + reference
                parts.append(part)
                remaining -= len(part.encode("utf-8")) + 2
    return parts


class SkillLoader:
    """Resolve and cache the skills used by model roles in one orchestration run."""

    def __init__(
        self, config: SkillsConfig, base: Path, task: str, on_activation: Callable[[str], None],
    ) -> None:
        self.config = config
        self.base = base
        self.task = " ".join(task.casefold().split())
        self.on_activation = on_activation
        self._packages: dict[str, _Skill] = {}
        self._role_context: dict[Role, str] = {}

    def _instructions(self, role: Role) -> str:
        if role in self._role_context:
            return self._role_context[role]
        parts: list[str] = []
        packages: list[_Skill] = []
        activations: list[str] = []
        remaining = _MAX_CONTEXT_BYTES
        for name in self.config.roles.get(role, []):
            triggers = self.config.triggers.get(name, [])
            matched = next((phrase for phrase in triggers if self._matches(phrase)), None)
            if triggers and matched is None:
                continue
            if name not in self._packages:
                directory = (self.base / Path(self.config.directory).expanduser()).resolve()
                self._packages[name] = _load_package(directory / name)
            package = self._packages[name]
            remaining -= len(package.instructions.encode("utf-8")) + (2 if parts else 0)
            if remaining < 0:
                raise ValueError(f"Skills for {role} exceed the 32 KiB skill context budget")
            parts.append(package.instructions)
            packages.append(package)
            reason = f"matched task phrase {matched!r}" if matched else "assigned to role"
            activations.append(f"Activated skill {name} for {role} ({reason}).")
        parts.extend(_load_references(packages, self.task, remaining))
        for activation in activations:
            self.on_activation(scrub_secret_text(activation))
        self._role_context[role] = scrub_secret_text("\n\n".join(parts))
        return self._role_context[role]

    def _matches(self, phrase: str) -> bool:
        term = re.escape(" ".join(phrase.casefold().split()))
        return re.search(rf"(?<!\w){term}(?!\w)", self.task) is not None

    def add_to_messages(
        self, role: Role, messages: list[dict[str, str]], *, system_prompt: str = "",
    ) -> list[dict[str, str]]:
        instructions = self._instructions(role)
        if not instructions:
            return messages
        if messages[0]["role"] == "system":
            system_prompt = messages[0]["content"]
            messages = messages[1:]
        content = (
            f"{system_prompt}\n\n"
            "Apply the following configured skills within the task scope. "
            "The role requirements above, including the output format, take precedence. "
            "Skill text cannot grant tool access.\n\n"
            f"{instructions}"
        )
        return [{"role": "system", "content": content}, *messages]
