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

## Pilvimallien katalogilähteiden varmennus

Aja testi repon juuresta. Tarvitset GTK4:n kehityspaketit, Xvfb:n, verkkoyhteyden julkisiin katalogeihin ja toimivan Gemini-avaimen. Avaimen voi määrittää ympäristömuuttujassa `GEMINI_API_KEY` tai `GOOGLE_API_KEY` tai Forgepathin omassa `.env`-tiedostossa. Testi käyttää väliaikaista SQLite-tietokantaa.

```bash
GDK_BACKEND=x11 GTK_A11Y=none xvfb-run -a cargo test --locked --offline \
  --manifest-path src/forgepath/ui/gtk4/Cargo.toml --features gui \
  cloud_metadata_refreshes_live_catalog_tags -- --ignored
```

Varmennettu 2026-12-23 oikeilla katalogeilla. GTK4:n **Päivitä pilvimallit** haki tagit, ja testi tarkisti seuraavat mallikohtaiset osumat sekä lähteen ja tarkistusajan SQLitestä.

| Lähde | Varmennetut esimerkit |
| --- | --- |
| [Models.dev](https://models.dev/api.json?type=all) | Fireworksin `accounts/fireworks/models/glm-5p3` → `structured_output`, Cloudflare Workers AI:n `@cf/openai/gpt-oss-120b` → `tool_calling`, Groqin `whisper-large-v3` → `speech_recognition` |
| [OpenRouter](https://openrouter.ai/api/v1/models?output_modalities=all) | `qwen/qwen3-coder` → `tool_calling`, `openai/text-embedding-3-small` → `embeddings` |
| [Gemini API](https://ai.google.dev/api/models#method:-models.list) | `gemini-2.5-flash` → `reasoning`, `gemini-embedding-001` → `embeddings`. Testisyötteessä molemmilla on `models/`-etuliite. |
| [Hugging Face Hub](https://huggingface.co/docs/inference-providers/hub-integration#model-search) | OpenRouterin `black-forest-labs/flux.2-klein-4b` → `image_input` Hugging Face -repositoriota vastaavan `image-to-image`-luokan perusteella. |

Testi tarkisti lisäksi, että Qwenin **Työkalukutsut** on tagieditorissa valittu ja lukittu. Testi riippuu lueteltujen mallien saatavuudesta ja katalogitietojen sisällöstä.

## Gemini suunnitteluchatin varmennus

Alla oleva testi lähettää lyhyen viestin GTK4:n suunnitteluchatista ja tarkistaa mallin vastauksen. Testi tarvitsee verkkoyhteyden Googleen ja voimassa olevan `GEMINI_API_KEY`-avaimen Forgepathin `.env`-tiedostossa. Se käyttää väliaikaisia asetuksia ja projektia.

```bash
GDK_BACKEND=x11 GTK_A11Y=none xvfb-run -a cargo test --locked --offline \
  --manifest-path src/forgepath/ui/gtk4/Cargo.toml --features gui \
  planning_chat_uses_live_gemini_key_from_dotenv -- --ignored
```

## Gemini-toteutusajon ja Ajohistorian varmennus

Alla oleva testi lähettää GTK4:n suunnitteluchatissa komennon `/run plan-1.md` väliaikaiseen Git-repoon. Forgepathin `.env`-tiedostossa pitää olla voimassa oleva `GEMINI_API_KEY`. Testi tarkistaa, että GTK4:n ajokohtainen TOML käyttää projektissa valittua Gemini-mallia Plannerille ja Coderille. Se tarkistaa myös sovelletun tiedostomuutoksen, valmiin suunnitelmamerkinnän sekä Ajohistorian onnistuneet malliyritykset ja avatun diffin.

```bash
GDK_BACKEND=x11 GTK_A11Y=none xvfb-run -a cargo test --locked --offline \
  --manifest-path src/forgepath/ui/gtk4/Cargo.toml --features gui \
  gtk_run_applies_live_gemini_change_and_shows_history -- --ignored
```
