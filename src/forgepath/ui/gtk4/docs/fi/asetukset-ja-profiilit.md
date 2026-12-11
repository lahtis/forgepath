# Asetukset ja profiilit

## Asetustiedosto

GTK4 UI:n asetukset tallennetaan tiedostoon:

- `~/.config/forgepath/ui/gtk4/settings.toml`

## Ohjelma-asetukset (GUI)

Ohjelma-asetuksissa voi valita:

- kielen
- dry-run -oletuksen
- mallikatalogin hakemiston
- **Scaffold-profiilin** (projektirakenteen suositusprofiili)

Tallennus tapahtuu **Tallenna**-painikkeella.

## Scaffold-profiili

Saatavilla olevat profiilit:

- `python_minimal`
- `python_modular`
- `gtk4_rust`
- `forgepath_monorepo`
- `custom`

Profiili on suositus (ei automaattinen refaktorointi).

### Chat-komennot

- `/rakenne` — näyttää profiilin esikatselun (puuttuvat/olemassa olevat kansiot)
- `/rakenne luo` — luo vain puuttuvat kansiot

Myös englanninkielinen alias toimii: `/scaffold`, `/scaffold create`.

## Notes recall (MVP)

Muistiinpanojen recall-vihjeet asetetaan toistaiseksi `settings.toml`-tiedostossa:

```toml
[notes_recall]
enabled = true
show_panel = true
inject_into_planner = true
sources = ["AGENTS.md", "BACKLOG.md", "CHANGELOG.md", "docs", "README.md"]
max_files = 3
max_snippets = 3
```

Kun `enabled=true` ja `show_panel=true`, planning-chat näyttää “Liittyviä muistiinpanoja” -paneelin paikallisten osumien perusteella.
