# Router-inventaario (draft)

Lähde: `routers/*.toml`. Ei runtime-kytkentää; tämä on katselmointi.

- Tiedostoja: 95
- TOML parse OK: 95 / 95
- `schema_version = 1`: 95
- `[research]`-lohko: 95
- vanha `[providers.*]` muoto: 0

## Poikkeamat / korjattavaa

- Ei parse-/skeemapoikkeamia tässä peruskatselmoinnissa.

## Huomiot

- `groq.toml` on rikkain runtime-referenssi (tiers/routing/errors) ja nyt parse-ok + metadata lisätty.
- `gemini/openrouter/ollama/sambanova/groq` normalisoitu minimimetadatalla (`schema_version`, `[research]`).
- Tyhjät arvot (`""`, `[]`) käytetty vain tuntemattomille metatiedoille; numeroita/rajoja ei keksitty.
- Research-draft vs runtime-profile -ero on edelleen avoin (ei runtime-kytkentää).
