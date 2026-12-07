# Forgepath GTK4 UI (opt-in, Linux, Rust)

Erillinen GTK4/Libadwaita-käyttöliittymä Forgepathille. UI on asiakas: ydin/CLI pysyy vakiona.

## Tila

- **Vaihe 1:** domain-logiikka (komennot, tilakone, eventit), runner-adapteri, recent-projects ja append-only chat-loki testattavissa ilman GTK-riippuvuuksia.
- **Vaihe 2 (koodi kytketty, GUI-käännös vaatii GTK4-dev):** sidebar avaa projektin/viimeaikaiset, composer lähettää chatin, `/run` käynnistää `forgepath --json --dry-run` runnerin taustasäikeessä, JSONL-eventit streamataan chat-näkymään, viestit lokitetaan append-only JSONL:ään. GTK4-ikkuna on `gui`-feature:n takana.

## Layout (MVP)

- **Vasen paneeli:** Asetukset, Uusi projekti, Avaa projekti, Viimeaikaiset projektit.
- **Oikea paneeli:** chat/ajon tapahtumat + alhaalla tekstikenttä tehtävän lähettämiseen.

## Asetukset

- UI-asetukset (GTK4): `~/.config/forgepath/ui/gtk4/settings.toml`
- Projektin UI-asetukset (GTK4): `~/.config/forgepath/ui/gtk4/projects/<slug>.toml`
- Router UI-draftit (GTK4): `~/.config/forgepath/ui/gtk4/routers/`
- Core-asetukset (read-only UI:lle): `~/.config/forgepath/config.toml`

`config.toml` on coren omistama; UI ei kirjoita siihen. Router-editori tallentaa vain UI-drafteihin.

### Virhesääntöjen simulointi

Blueprintin **Simuloi** käyttää PATHissa olevaa `forgepath errors simulate` -komentoa. Käytä Forgepath-versiota, jossa komento on mukana. Syötä HTTP-status, palvelutunnus, virhekoodi tai virheviesti simuloitavan vastauksen mukaan. Tulos näyttää osuneen säännön, virhekoodin ja jäähypolitiikan. Säännön ehtoja voi muokata tarkastimen `when (TOML)` -kentässä.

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
