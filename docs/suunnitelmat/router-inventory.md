# Router-inventaario (draft)

Lähde: `routers/*.toml`. Ei runtime-kytkentää; tämä on katselmointi.

- Tiedostoja: 95
- TOML parse OK: 94 / 95
- `schema_version = 1`: 90
- research-draft (`[research]` + provider): 90
- vanha `[providers.*]` muoto: 2

## Poikkeamat / korjattavaa

- `fpt.toml`: sisältää `[errors]`-osion (richer draft)
- `gemini.toml`: puuttuu `schema_version = 1`; puuttuu `research.status`
- `groq.toml`: TOML PARSE ERROR: Invalid value (at line 45, column 7)
- `ollama.toml`: vanha `[providers.*]`-muoto (ei schema_version/profiilirakenne)
- `openrouter.toml`: puuttuu `schema_version = 1`; puuttuu `research.status`
- `sakura.toml`: sisältää `[errors]`-osion (richer draft); sisältää limits/tiers (richer draft)
- `sambanova.toml`: vanha `[providers.*]`-muoto (ei schema_version/profiilirakenne)
- `stackit.toml`: sisältää limits/tiers (richer draft)
- `verda.toml`: sisältää limits/tiers (richer draft)

## Huomiot

- `groq.toml` on ainoa todella runtime-lähteinen esimerkki (tiers/routing/errors), mutta siinä on TOML-syntaksivirhe (`rpd =` / `tpd =` tyhjät arvot rivin 45 seudulla).
- `gemini.toml` ja `openrouter.toml` ovat provider-muotoa mutta ilman schema_version/research-metatietoja.
- `ollama.toml` ja `sambanova.toml` ovat vanhaa Forgepath `[providers.*]`-muotoa.
- `fpt.toml` ja `sakura.toml` ovat schema_version=1 draftteja mutta sisältävät myös `[errors]`/limits-osia (osittain rikastettuja).
- Suurin osa (90) on yhtenäistä research-draftia: `schema_version=1`, `[provider]`, `[research]`, `checked_on`.

## Suositus

- Älä kytke runtimeen.
- Korjaa `groq.toml` parse-virhe tai merkitse se erikseen referenssiksi.
- Lisää `schema_version`/`research` metatiedot `gemini/openrouter`-tiedostoihin tai siirrä ne erilleen.
- Päätä erikseen: research-draft vs runtime-profile -skeema.
- Validoi automaattisesti (schema + pakolliset kentät + ei tyhjiä arvoja).
