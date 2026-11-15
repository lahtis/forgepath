import argparse
import sys
from pathlib import Path

from coding_agent.core.config import AgentConfig
from coding_agent.core.engine import CodingAgentEngine
from coding_agent.core.router import ModelRouter


def _resolve_config_path(repo_path: Path, config_arg: str | None) -> Path:
    if config_arg:
        p = Path(config_arg)
        return p if p.is_absolute() else (Path.cwd() / p)
    cwd_config = Path.cwd() / "config.toml"
    if cwd_config.is_file():
        return cwd_config
    repo_config = repo_path / "config.toml"
    if repo_config.is_file():
        return repo_config
    return cwd_config


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Paikallinen Git-koodausagentti (OpenAI-yhteensopivat endpointit, config.toml)"
    )
    parser.add_argument("prompt", type=str, help="Tehtävä tai ohje agentille")
    parser.add_argument("--repo", type=str, default=".", help="Polku Git-repositorioon (oletus: .)")
    parser.add_argument(
        "--config",
        type=str,
        default=None,
        help="Polku config.toml-tiedostoon (oletus: ./config.toml tai <repo>/config.toml)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Luo suunnitelma ja ehdotettu diff, mutta älä luo haaraa tai sovella muutoksia",
    )
    parser.add_argument(
        "--no-branch",
        action="store_true",
        help="Älä luo/vaihda automaattisesti agenttihaaraa ennen muutosten soveltamista",
    )
    args = parser.parse_args()

    repo_path = Path(args.repo).resolve()
    if not (repo_path / ".git").exists():
        print(f"Virhe: {repo_path} ei ole Git-repositorio.", file=sys.stderr)
        sys.exit(1)

    config_path = _resolve_config_path(repo_path, args.config).resolve()
    try:
        config = AgentConfig.load(config_path)
    except Exception as e:
        print(f"Virhe konfiguraation latauksessa ({config_path}): {e}", file=sys.stderr)
        sys.exit(1)

    router = ModelRouter.from_config(config)
    engine = CodingAgentEngine(repo_path, router)

    print("=== Koodausagentti käynnissä ===")
    print(f"Repositorio: {repo_path}")
    print(f"Konfiguraatio: {config_path}")
    print(f"Tehtävä:     {args.prompt}")
    if args.dry_run:
        print("Tila:        dry-run (ei muutoksia työpuuhun)")
    elif args.no_branch:
        print("Tila:        sovellus ilman automaattista agenttihaaraa")
    print()

    try:
        for event in engine.run_task(args.prompt, dry_run=args.dry_run, no_branch=args.no_branch):
            if event.type == "status":
                print(f"⚙️ {event.message}")
            elif event.type == "plan":
                print(f"\n📋 **Suunnitelma:**\n{event.message}\n")
            elif event.type == "patch":
                print(f"\n📝 **Diff:**\n{event.data}\n")
            elif event.type == "success":
                print(f"\n✅ {event.message}")
            elif event.type == "error":
                print(f"\n❌ {event.message}", file=sys.stderr)
                sys.exit(1)
    except KeyboardInterrupt:
        print("\nKeskeytetty käyttäjän toimesta.", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
