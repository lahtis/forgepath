import argparse
import sys
from pathlib import Path

# Oletetaan että projektin rakenne on:
# my_agent/
#   core/ (context.py, git_ops.py, router.py, engine.py)
#   cli/ (main.py)
from core.router import ModelRouter, ProviderEndpoint
from core.engine import CodingAgentEngine

def main():
    parser = argparse.ArgumentParser(description="Paikallinen Git-koodausagentti (Ollama + ilmais-API:t)")
    parser.add_argument("prompt", type=str, help="Tehtävä tai ohje agentille (esim. 'Lisää funktio X tiedostoon Y')")
    parser.add_argument("--repo", type=str, default=".", help="Polku Git-repositorioon (oletus: nykyinen kansio)")
    parser.add_argument("--model", type=str, default="qwen2.5-coder:32b", help="Ollaman paikallinen malli")
    args = parser.parse_args()

    repo_path = Path(args.repo).resolve()
    if not (repo_path / ".git").exists():
        print(f"Virhe: {repo_path} ei ole Git-repositorio.", file=sys.stderr)
        sys.exit(1)

    # 1. Määritellään reitittimen päätteet
    local_endpoint = ProviderEndpoint(
        name="ollama-local",
        base_url="http://localhost:11434/v1",
        model=args.model,
    )

    # Esimerkki pilven ilmais-API:sta (esim. OpenRouter tai vastaava, jos avain löytyy ympäristöstä)
    openrouter_free = ProviderEndpoint(
        name="openrouter-free",
        base_url="https://openrouter.ai/api/v1",
        model="qwen/qwen-2.5-coder-32b-instruct:free",
        api_key_env="OPENROUTER_API_KEY",
    )

    # 2. Rooliketjut: ensisijaisesti paikallinen rauta, varalla ilmais-API
    router = ModelRouter(role_chains={
        "planner": [openrouter_free, local_endpoint],
        "coder": [local_endpoint, openrouter_free],
        "reviewer": [openrouter_free, local_endpoint],
    })

    engine = CodingAgentEngine(repo_path, router)

    print(f"=== Koodausagentti käynnissä ===")
    print(f"Repositorio: {repo_path}")
    print(f"Tehtävä:     {args.prompt}\n")

    try:
        for event in engine.run_task(args.prompt):
            if event.type == "status":
                print(f"⚙️ {event.message}")
            elif event.type == "plan":
                print(f"\n📋 **Suunnitelma:**\n{event.message}\n")
            elif event.type == "patch":
                print(f"\n📝 **Git Diff:**\n{event.data}\n")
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
