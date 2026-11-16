# coding-agent

Paikallinen kokeellinen Git-koodausagentti, joka hyödyntää OpenAI-yhteensopivia
rajapintoja (esim. Ollama paikallisesti ja ilmaiset pilvi-API:t).

## Mitä se tekee

1. **Planner**: analysoi projektikartan ja tehtävän, ehdottaa luettavat tiedostot ja suunnitelman.
2. **Context**: rakentaa tiiviin Python-repokartan (AST) ja lukee pyydetyt tiedostot.
3. **Coder**: tuottaa unified diff -muutokset.
4. **Git apply**: soveltaa diffin `git apply` -komennolla ja yrittää korjata virheitä uudelleen.

## Vaatimukset

- Python 3.11+
- Git
- Vähintään yksi OpenAI-yhteensopiva malliendpoint:
  - paikallinen [Ollama](https://ollama.com) (`/v1/chat/completions`), ja/tai
  - pilvi-API, jonka avain on asetettu ympäristömuuttujaan (esim. `OPENROUTER_API_KEY`)

## Asennus

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .
```

## Konfiguraatio

Asetukset luetaan `config.toml`-tiedostosta. Oletusresoluutio (replace-prioriteetti, ei yhdistelyä): `--config` → `./config.toml` → `<repo>/config.toml` → globaali XDG `~/.config/coding-agent/config.toml` (jos olemassa). Ensimmäinen löytyvä/valittu konfigi määrittää käytetyn asetuksen.

### Esimerkki (Ollama + OpenRouter)

```toml
[providers.ollama-local]
base_url = "http://localhost:11434/v1"
model = "qwen2.5-coder:32b"
api_key_env = ""        # tyhjä = ei vaadita (Ollama)
timeout = 120

[providers.openrouter-free]
base_url = "https://openrouter.ai/api/v1"
model = "qwen/qwen-2.5-coder-32b-instruct:free"
api_key_env = "OPENROUTER_API_KEY"
timeout = 120

[roles.planner]
chain = ["openrouter-free", "ollama-local"]

[roles.coder]
chain = ["ollama-local", "openrouter-free"]

[roles.reviewer]
chain = ["openrouter-free", "ollama-local"]
# Roolikohtaisia asetuksia (taaksepäinyhteensopiva, valinnainen):
# enabled = true
# retry_on_changes = true
# model = ""          # metatieto / tuleva roolikohtainen mallivalinta
# provider = ""       # metatieto / tuleva roolikohtainen provider-valinta
# prefer_tags = []    # tulevaa pooli/node-valintaa varten
# temperature = 0.0   # valinnainen roolikohtainen oletus (tuleva käyttö)

[agent]
cooldown_seconds = 900
```

- `chain` määrittää fallback-järjestyksen roolille.
- Jos `api_key_env` puuttuu/ei ole asetettu, kyseinen endpoint ohitetaan.
- `roles.reviewer` on valinnainen: jos se on määritelty, agentti tekee erillisen katselmointiaskeleen ennen applya/dry-run-tuloksen hyväksyntää. Roolikohtaisia asetuksia (`enabled`, `retry_on_changes`, valinnaiset `model`/`provider`/`prefer_tags`/`temperature`-kentät) tuetaan taaksepäinyhteensopivasti. `model`/`provider`/`temperature` vaikuttavat nyt ajonaikaisesti (roolikohtainen yritys ensin, fallback chainiin virheessä/jäähyllä); `prefer_tags` on edelleen metatietoa tulevaa pooli/node-valintaa varten.
- `roles.tester` on valinnainen: kun se on käytössä orkestroidussa ajossa (`--orchestrate`), agentti voi ajaa automaattisen validointihavainnon (nyt `run_tests`/pytest) ja välittää tiivistetyn tuloksen reviewerin käyttöön. Ilman revieweriä epäonnistuneet testit raportoidaan virheenä (ei automaattista retryä). Tester voidaan poistaa käytöstä `enabled = false`.

### Muita provider-esimerkkejä (OpenAI-yhteensopivat)

**Ollama (vain paikallinen):**
```toml
[providers.ollama]
base_url = "http://localhost:11434/v1"
model = "qwen2.5-coder:14b"
api_key_env = ""
timeout = 120

[roles.planner]
chain = ["ollama"]
[roles.coder]
chain = ["ollama"]
```

**Yleinen OpenAI-yhteensopiva API (esim. DeepSeek / muu yhteensopiva palvelu):**
```toml
[providers.deepseek]
base_url = "https://api.deepseek.com/v1"
model = "deepseek-chat"
api_key_env = "DEEPSEEK_API_KEY"
timeout = 120

[roles.planner]
chain = ["deepseek"]
[roles.coder]
chain = ["deepseek"]
# [roles.reviewer] valinnainen
```

> Huom: tarkista aina palveluntarjoajan oikea `base_url`, mallin nimi ja vaadittu API-avainympäristömuuttuja.

## Käyttö

Aja Git-repositoriossa (tai anna polku `--repo`):

```bash
coding-agent "Lisää funktio X tiedostoon Y" --repo /polku/repoon
```

Vaihtoehdot:

```bash
coding-agent "Tehtäväkuvaus" --repo . --config ./config.toml
coding-agent "Tehtäväkuvaus" --dry-run              # luo suunnitelman ja ehdotetun diffin ilman muutoksia
coding-agent "Tehtäväkuvaus" --no-branch            # sovella muutokset nykyiseen haaraan (ei automaattista agenttihaaraa)
coding-agent "Tehtäväkuvaus" --verbose              # yksityiskohtaisempi lokitus (stderr)
coding-agent "Tehtäväkuvaus" --save-diff out.patch  # tallenna viimeisin diff tiedostoon
coding-agent "Tehtäväkuvaus" --json                 # tulosta eventit JSON Lines -muodossa (koneystävällinen)
coding-agent "Tehtäväkuvaus" --tool-loop            # kokeellinen tool-calling -silmukka (opt-in)
coding-agent "Tehtäväkuvaus" --orchestrate          # roolipohjainen orkestrointi diff-flow’ssa (opt-in, J5-runko)
echo "Tehtäväkuvaus" | coding-agent --repo .        # prompt stdinistä (putkitus)
```

### Konfiguraation hallinta (CLI)

```bash
coding-agent config path [--repo PATH] [--config FILE]
coding-agent config show [--repo PATH] [--config FILE] [--json]
coding-agent config validate [--repo PATH] [--config FILE]
coding-agent config init [--global | --repo PATH | --path FILE] [--force]
```

Oletuksena agentti luo erillisen `agent/<timestamp>-...`-haaran ennen muutosten soveltamista (paitsi `--dry-run`-tilassa). Jos `roles.reviewer` on määritelty, diff katselmoidaan ennen soveltamista.

**Poistumiskoodit (CLI):** `0` onnistui, `2` konfiguraatiovirhe, `3` repo/Git-virhe, `4` agentin/ajon virhe, `130` keskeytys.

> Agentti-/automaatiokäyttöön: katso `AGENTS.md` (suositeltu aloitus `--dry-run`, event-virta `--json`).

## Rajoitukset (nykytila)

- Projektikartta sisältää nyt myös muiden kuin Python-tiedostojen kevyen yhteenvedon, mutta syvällinen analyysi (AST) tehdään yhä vain Pythonille.
- Tiedostovalinta ja konteksti rajataan automaattisesti (määrä/koko), joten hyvin suurissa tehtävissä relevantti tiedosto voi joskus jäädä pois.
- Suunnitelma, katselmointi ja diff riippuvat mallin laadusta; virheelliset diffit voivat silti epäonnistua.
- Ei automaattista commitointia.
- Kokeellinen työkalu – tarkista aina tuotetut muutokset (`git diff`).

## Tiedonhaku ja työkalupolitiikka (osittain toteutettu)

- Lähdeprioriteetti: repo-tiedostot/konteksti ja paikallinen haku (`read_file`, `grep`, `semantic_search`, symbolit) → git-historia (`git_log`/`git_blame`, repo-evidence) → versiotarkka dokumentaatio (`fetch_docs`) → pakettirekisterit (`package_info`, PyPI/npm/crates.io) → `web_search` vain viimeisenä keinona (opt-in, rajoitettu).
- **Semanttinen haku/indeksi (1.1):** `semantic_search` tukee vektori-indeksiä (SQLite + paikalliset hashing-embeddingit, offline) sekä leksikaalista/AST-fallbackia. Indeksin rakennus: `semantic_index_build` (tool-loopissa); indeksipolku oletuksena `.coding_agent_index.sqlite3` (ohitus: `CODING_AGENT_INDEX_PATH`).
- **Tree-sitter/LSP ja staattinen analyysi (valinnainen/best-effort):** tree-sitter-chunkkaus indeksoinnissa kun saatavilla; LSP-työkalut `lsp_workspace_symbols/definition/references/hover/diagnostics/code_actions/rename` ja repo-rajattu `lsp_apply_workspace_edit` (mutaatiotyökalu, estetty dry-runissa) kun `CODING_AGENT_LSP_COMMAND` asetettu; validointi-/analyysihavainnot työkaluina (`python_validate`, `run_tests`, `run_linter`, `run_typecheck`, `run_tsc`, `run_eslint`).
- **Reititys ja kontekstibudjetointi:** työkaluspeceissä on prioriteetti-/käyttöohje (`priority_group`, `source_type`, `use_when`); tool-loop tiivistää/trunkaa tulokset token-arvion ja vaiheen perusteella säilyttäen metatiedon (freshness/source/status, `reliability/confidence/stale_risk`, varoitukset), tunnistaa havaintojen välisiä ristiriitoja/vanhentumisriskejä ja ylläpitää relevance-priorisoitua scratchpad-muistia pitkissä sessioissa.
- `--tool-loop` on kokeellinen opt-in -polku työkalukäyttöön; `--orchestrate` tarjoaa roolipohjaisen diff-orkestroinnin (planner/coder/reviewer, J5-runko). Oletuspolku käyttää yhä nykyistä diff-työnkulkua.

## Havainnointi (J4, perus)

- Agentti voi kirjoittaa kevyeitä JSONL-trace-tapahtumia (request/provider, latenssi, virheluokka/outcome, failover/cooldown/budjetti-tapahtumat; token-käyttö kun provider palauttaa sen).
- Trace-tapahtumiin sovelletaan perus-redaktio salaisuusmaisille kentille (esim. avaimet/authorization), eikä `--json`-event-virta stdoutissa muutu.
- Oletus: trace menee `stderr`-virtaan. Voit ohjata trace-tiedostoon asettamalla `CODING_AGENT_TRACE_FILE=/polku/trace.jsonl`.

## Konfiguraatio (agentti, J4-lisäykset)

`[agent]`-osiossa tuettuna mm.:
- `cooldown_seconds` (perus-cooldown)
- `max_cooldown_seconds` (cooldownin yläraja)
- `max_llm_calls_per_run` (LLM-kutsujen yläraja per ajo/request)
- `tool_loop` (oletus tool-loop -tilalle)

## Arkkitehtuuri

Katso `docs/architecture.md`.

## Kehitys

Katso `BACKLOG.md` vaiheistetusta suunnitelmasta.
