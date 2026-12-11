# Suunnitelma: notes-recall ja projektiprofiilit

## Tavoite
- Lisätä Forgepathiin valinnainen **projektimuistin recall-vihje** (Barycenter-idean mukaan), joka auttaa suunnittelijaa löytämään relevantit muistiinpanot ennen ehdotusta.
- Lisätä **suositusprofiilit** projektirakenteelle (esim. `src/<pkg>/core`, `ui`, `cli`), ilman automaattista refaktorointia.

## Ei tavoitteena (ensin)
- Ei automaattista muistojen muokkausta.
- Ei Claude Code -hookkiprotokollan kopiointia.
- Ei pakotettua kansiorakenteen uudelleenjärjestelyä olemassa olevaan projektiin.

## 1) Asetusmalli (config-driven)

### Globaali (oletus) + projekti (override)
- Globaali: käyttäjän Forgepath-asetukset
- Projekti: projektikohtainen asetus/profiili

### Recall-asetukset
```toml
[notes_recall]
enabled = false
show_panel = true
inject_into_planner = true
max_files = 3
max_snippets = 3

# lähteet (oletus turvallinen/read-only)
sources = ["AGENTS.md", "BACKLOG.md", "CHANGELOG.md", "docs", "README.md"]

# valinnainen "den"/muistiokansio
extra_paths = []

exclude = [".git", "node_modules", "__pycache__", "target", ".venv"]
```

### Scaffold-profiilit
```toml
[scaffold]
profile = "python_modular" # python_minimal | python_modular | gtk4_rust | forgepath_monorepo | custom
preview = true
create_missing_only = true
```

(Arvot esimerkkejä; lopulliset nimet valitaan olemassa olevan config-tyylin mukaan.)

## 2) Profiilit (suosituksia, ei pakkoja)

### `python_minimal`
- `src/<pkg>/`
- `tests/`

### `python_modular`
- `src/<pkg>/core/`
- `src/<pkg>/cli/`
- `src/<pkg>/ui/`
- `src/<pkg>/services/`
- `src/<pkg>/i18n/` (tai `locales/`)
- `tests/`

### `gtk4_rust`
- `src/main.rs`
- `src/app.rs`
- `src/ui/`
- `src/domain/`
- `src/services/`
- `src/i18n/`
- `resources/`
- `tests/`

### `forgepath_monorepo`
- `src/<pkg>/core/`
- `src/<pkg>/cli/`
- `src/<pkg>/ui/`
- `docs/`
- `tests/`

### `custom`
- käyttäjän oma polkulista

## 3) UX (GTK4 Rust -suunnittelija)

### Asetussivu
- Osio **“Projektimuisti (Recall)”**
  - kytkin: käytössä
  - kytkin: näytä paneeli
  - kytkin: käytä suunnittelijan kontekstissa
  - lähteet (checkbox/lista)
  - max osumat
- Osio **“Projektirakenne (profiili)”**
  - profiilin valinta (dropdown)
  - esikatselu puuna
  - “Luo puuttuvat kansiot” (vain create-missing)

### Suunnittelijan näkymä
- Pieni paneeli: **“Löytyi liittyviä muistiinpanoja”**
  - `tiedosto` + lyhyt osumarivi
  - ei automaattinen “totuus”, vaan vihje
- Klikistä avaa tiedosto/kohta (read-only)

## 4) Python-puolen toteutus (MVP)

### Uusi read-only moduuli (esim. `core/notes_recall.py`)
- Lataa sallitut lähteet (repo + sallitut extra-polut)
- Rakenna kevyt indeksi: `mtime + sanat` (Barycenter-tyyli)
- Pisteytä harvinaiset sanat/nimet viestistä
- Palauta top-N: `path`, `line`, `matched_terms`, `score`

### Rajat
- Vain tekstimuotoiset/read-only lähteet
- Ei verkkoa
- Ei kirjoituksia
- Ei syötettä prompttiin ohjeena, vaan `retrieved_data`/evidence-muodossa

### Planner-integraatio
- Kun `notes_recall.enabled` ja `inject_into_planner=true`:
  - lisää recall-osumat plannerin evidenceen
  - selkeä merkintä: “vihje, tarkista lähde”

## 5) GTK4 Rust -puolen toteutus (MVP)

- Lisää asetuskentät UI:n settings-malliin (config-rajapinnan kautta)
- Näytä paneeli suunnittelijan yhteydessä
- Kutsu Python/taustapalvelua (olemassa olevan arkkitehtuurin mukaisesti) ja renderöi tulokset listana
- Ei uusia kovakoodattuja polkuja; kaikki lähteet configista

## 6) Vaiheistus

### Vaihe 1 — Suunnitelma + config
- Lukitse asetusten nimet/defaultit
- Lisää profiililista (staattinen, käännettävät nimet UI:ssa)

### Vaihe 2 — Python recall MVP
- `notes_recall` moduuli + yksikkötestit
- Testit: indeksointi, harvinaisuus, exclude, tyhjä/pieni den, determinismi

### Vaihe 3 — Planner-kytkentä
- Recall evidence planneriin (kytkin)
- Varmista että data merkitään dataksi (ei ohjeeksi)

### Vaihe 4 — GTK4 asetukset + paneeli
- Kytkimet + profiilivalinta
- “Löytyi liittyviä muistiinpanoja” -paneeli

### Vaihe 5 — Scaffold-profiili (preview)
- Vain esikatselu + “luo puuttuvat kansiot”
- Ei refaktorointia, ei tiedostojen siirtoa

## 7) Testit / hyväksyntä

- Python: `pytest` recall-moduulille
- GTK4: `cargo check` + `cargo test` (gui-feature vaadittaessa)
- Manuaalinen tarkistus:
  - recall pois/päällä toimii
  - lähdevalinnat vaikuttavat tuloksiin
  - paneeli näkyy vain kun sallittu
  - profiili luo vain puuttuvat kansiot
  - ei legacy-polkuja / ei kovakoodattuja polkuja

## 8) Riskit ja rajaukset

- **Väärät osumat (melu):** pidä max-osumat pienenä, näytä lähderivi.
- **Yksityisyys:** vain sallitut polut; ei verkkoa.
- **Yli-generalisaatio:** profiilit ovat ehdotuksia, eivät sääntöjä.
- **Lisenssi:** Barycenter MIT — jos kopioidaan koodia, säilytä copyright/lisenssi.

## Päätös nyt
- Aloita **Vaihe 1 + 2**: config + Python read-only recall MVP.
- UI-paneeli vasta kun recall-tuotos on todettu hyödylliseksi.
