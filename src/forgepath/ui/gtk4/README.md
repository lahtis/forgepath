# Forgepath GTK4 UI (opt-in, Linux)

Suunniteltu GTK4/Libadwaita-käyttöliittymä Forgepathille. Tämä on erillinen UI-kerros: ydin/CLI pysyy vakiona.

## Tila

Rakenne/luuranko. Ei oletusriippuvuus eikä ydinmuutoksia.

## Layout (MVP)

- **Vasen paneeli:** Asetukset, Uusi projekti, Avaa projekti, Viimeaikaiset projektit.
- **Oikea paneeli:** chat/ajon tapahtumat + alhaalla tekstikenttä tehtävän lähettämiseen.

## Rakenne

```text
src/forgepath/ui/gtk4/
  README.md
  __init__.py
  app.py            # Adw.Application / window bootstrap
  main.py           # CLI entry (opt-in)
  state.py          # UI state (active project, settings, recents)
  widgets/
    sidebar.py      # projects/settings/recent list
    chat_view.py    # message/event stream
    composer.py     # bottom text input + send
  services/
    projects.py     # recent projects, open/create project
    runner.py       # forgepath CLI --json subprocess/stream adapter
  assets/
```

## Periaatteet

- Opt-in; ei pakollista GTK-riippuvuutta perusasennukseen.
- Käyttää Forgepathin vakaita sopimuksia: CLI, `--json` JSONL, trace/audit, config.
- Ei duplikoi agenttilogiikkaa; UI on asiakas.
