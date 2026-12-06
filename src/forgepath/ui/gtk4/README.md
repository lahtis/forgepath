# Forgepath GTK4 UI (opt-in, Linux, Rust)

Erillinen GTK4/Libadwaita-käyttöliittymä Forgepathille. UI on asiakas: ydin/CLI pysyy vakiona.

## Tila

Rakenne/luuranko. Ei oletusriippuvuus Forgepathin Python-asennukseen.

## Layout (MVP)

- **Vasen paneeli:** Asetukset, Uusi projekti, Avaa projekti, Viimeaikaiset projektit.
- **Oikea paneeli:** chat/ajon tapahtumat + alhaalla tekstikenttä tehtävän lähettämiseen.

## Rakenne

```text
src/forgepath/ui/gtk4/
  Cargo.toml
  README.md
  src/
    main.rs
    app.rs
    ui/
      mod.rs
      sidebar.rs      # settings / new-open project / recent projects
      chat_view.rs    # event/chat stream
      composer.rs     # bottom text input + send
    services/
      mod.rs
      projects.rs     # recent projects / open/create
      runner.rs       # forgepath CLI --json subprocess adapter
```

## Periaatteet

- Opt-in Linux desktop UI.
- Ei duplikoi agenttilogiikkaa.
- Käyttää Forgepathin sopimuksia: CLI, `--json` JSONL, trace/audit, config.
