from __future__ import annotations

import os
import re
import stat
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from .redaction import scrub_secret_text
from .roles import Role

_MODEL_ROLES = {Role.PLANNER, Role.CODER, Role.REVIEWER, Role.SECURITY}
_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_REFERENCE = re.compile(r"(?<![\w/.:~-])(?:\./)?(references/[\w./-]+)")
_MAX_CONTEXT_BYTES = 32 * 1024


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


def _read_text(path: Path, limit: int, package: Path) -> str:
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
            payload = source.read(limit + 1)
        if len(payload) > limit:
            raise ValueError(f"Skill {package.name}: {relative} exceeds the skill context budget")
        return payload.decode("utf-8-sig")
    except (OSError, UnicodeError) as exc:
        raise ValueError(f"Skill {package.name}: unable to read {relative} as UTF-8") from exc


def _load_package(package: Path) -> str:
    try:
        import yaml
    except ImportError as exc:
        raise ValueError("Loading Agent Skills requires forgepath[skills]") from exc

    text = _read_text(package / "SKILL.md", _MAX_CONTEXT_BYTES, package)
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
    parts = [f"### Skill: {package.name}\n{description.strip()}\n\n{body}"]
    remaining = _MAX_CONTEXT_BYTES - len(parts[0].encode("utf-8"))
    paths = dict.fromkeys(match.rstrip(".") for match in _REFERENCE.findall(body))
    for path in paths:
        relative = PurePosixPath(path)
        if path.endswith("/") or len(relative.parts) < 2:
            continue
        heading = f"\n\nReference {relative.as_posix()}:\n"
        remaining -= len(heading.encode("utf-8"))
        if remaining <= 0:
            raise ValueError(f"Skill {package.name} exceeds the skill context budget")
        reference = _read_text(package / relative, remaining, package)
        parts.extend((heading, reference))
        remaining -= len(reference.encode("utf-8"))
    return "".join(parts)


class SkillLoader:
    """Resolve and cache the skills used by model roles in one orchestration run."""

    def __init__(
        self, config: SkillsConfig, base: Path, task: str, on_activation: Callable[[str], None],
    ) -> None:
        self.config = config
        self.base = base
        self.task = " ".join(task.casefold().split())
        self.on_activation = on_activation
        self._packages: dict[str, str] = {}
        self._role_context: dict[Role, str] = {}

    def _instructions(self, role: Role) -> str:
        if role in self._role_context:
            return self._role_context[role]
        parts: list[str] = []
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
            remaining -= len(package.encode("utf-8")) + (2 if parts else 0)
            if remaining < 0:
                raise ValueError(f"Skills for {role} exceed the 32 KiB skill context budget")
            parts.append(package)
            reason = f"matched task phrase {matched!r}" if matched else "assigned to role"
            activations.append(f"Activated skill {name} for {role} ({reason}).")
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
