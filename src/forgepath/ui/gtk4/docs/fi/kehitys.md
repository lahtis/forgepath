# Kehitys ja testaus

## Tila

- **Vaihe 1:** domain-logiikka (komennot, tilakone, eventit), runner-adapteri, recent-projects ja append-only chat-loki testattavissa ilman GTK-riippuvuuksia.
- **Vaihe 2 (koodi kytketty, GUI-käännös vaatii GTK4-dev):** sidebar avaa projektin/viimeaikaiset, composer lähettää chatin, `/run` käynnistää Forgepathin taustasäikeessä, JSONL-eventit streamataan chat-näkymään, viestit lokitetaan append-only JSONL:ään. GTK4-ikkuna on `gui`-feature:n takana.

## Rakenne

```text
src/forgepath/ui/gtk4/
  Cargo.toml
  README.md
  src/
    main.rs
    app.rs              # GUI bootstrap (feature = gui)
    domain/
      commands.rs       # /plan /run /merge + suomi-aliakset
      events.rs         # Forgepath --json event + chat message
      task.rs           # persisted task state machine
    ui/
      sidebar.rs        # settings / new-open project / recent projects
      chat_view.rs      # event/chat stream
      composer.rs       # bottom text input + send
    services/
      projects.rs       # recent projects (XDG state JSON)
      runner.rs         # forgepath CLI --json subprocess adapter
      state_store.rs    # append-only chat JSONL + basic redaction
```

## Kehitys

```bash
cd src/forgepath/ui/gtk4

# Domain/services -testit (ei vaadi GTK4-dev-paketteja)
cargo test

# GUI (vaatii gtk4/libadwaita dev -paketit)
cargo run --features gui
```

## Periaatteet

- Opt-in Linux desktop UI.
- Ei duplikoi agenttilogiikkaa.
- Käyttää Forgepathin sopimuksia: CLI, `--json` JSONL, trace/audit, config.
- Chat-loki on source of truth; vektori-indeksi johdetaan myöhemmin.

## Ajohistorian ikkunatesti

CI ajaa Ajohistorian offline-ikkunatestin Xvfb-virtuaalinäytöllä jokaisella pushilla ja pull requestissa. Testin voi ajaa myös paikallisesti repon juuresta. Testi käyttää tilapäistä projektia ja paikallista CLI-testiohjelmaa.

```bash
GDK_BACKEND=x11 GTK_A11Y=none xvfb-run -a cargo test --offline --manifest-path src/forgepath/ui/gtk4/Cargo.toml --features gui retry_history_runs_open_task_end_to_end -- --ignored
```

GTK4:n CI testaa Xvfb-virtuaalinäytöllä, että `/run plan-1.md` käynnistää ajon ja pelkkä `/run` jatkaa ensimmäisestä avoimesta tehtävästä. Testi käyttää paikallista testirunneria ilman pilvipyyntöjä.
