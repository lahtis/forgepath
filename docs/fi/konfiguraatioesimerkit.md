# Kokonaiset `config.toml`-esimerkit

Valitse yksi esimerkki ja tallenna sen koko TOML-lohko omaan tiedostoon. Jokainen
esimerkki sisältää omat mallipalvelut sekä Plannerin ja Coderin asetukset.
`--config` valitsee yhden tiedoston kokonaisuudessaan. Korvaa esimerkkien mallinimet
palvelussasi käytettävissä olevilla tunnuksilla. Pilvipalveluiden avaimet annetaan
`api_key_env`-kentässä nimetyissä ympäristömuuttujissa. [Asetusten valinta](./konfiguraatio.md#resoluutio) · [Mallipalvelut](./providerit/README.md)

| Esimerkki | Käyttötapa |
| --- | --- |
| [Paikallinen perusajo](#1-paikallinen-perusajo) | Kokeile Git-työnkulkua yhdellä Ollama-mallilla. |
| [Python-tiimin orkestrointi](#2-python-tiimin-orkestrointi) | Jaa työ rooleille, lisää omat taidot ja vaadi lintin, muotoilun, testien ja Banditin läpäisy. |
| [Pilvimallit ja paikallinen varaketju](#3-pilvimallit-ja-paikallinen-varaketju) | Valitse kullekin roolille oma malliketju ja hyödynnä kiintiö- ja laatuhavaintoja. |
| [Paikallinen muisti ja ulkoiset lähteet](#4-paikallinen-muisti-ja-ulkoiset-lähteet) | Hae projektimuistista tai tuo nimetyt MCP-lähteet suunnittelun pohjaksi. |

## 1. Paikallinen perusajo

Tallenna nimellä `config.local.toml`. Käynnistä Ollama ja varmista, että
esimerkkimalli on asennettu. Sama malli suunnittelee ja ehdottaa muutoksen.
Kuudentoista mallikutsun yläraja koskee yhtä ajoa.

```toml
[providers.ollama]
base_url = "http://127.0.0.1:11434/v1"
model = "qwen2.5-coder:14b"
tier = "local"

[roles.planner]
chain = ["ollama"]

[roles.coder]
chain = ["ollama"]

[agent]
max_llm_calls_per_run = 16
```

```bash
forgepath config validate --repo . --config config.local.toml
forgepath providers check --repo . --config config.local.toml --no-mark
forgepath "Selvennä README:n aloitusta" --repo . --config config.local.toml --dry-run
```

Ensimmäinen komento tarkistaa asetukset, toinen mallilistan ja kolmas tekee
varsinaisen malliajon. `--dry-run` näyttää ehdotuksen ennen sen soveltamista.

## 2. Python-tiimin orkestrointi

Tallenna nimellä `config.python.toml`. Asenna `forgepath[skills,security]` sekä
Ruff ja pytest siihen Python-ympäristöön, jota Tester käyttää. Esimerkissä
Planner suunnittelee, Coder muokkaa, Tester ajaa pakolliset tarkistukset,
Security raportoi Banditin löydökset ja Reviewer katselmoi ehdotuksen.

```toml
[providers.ollama]
base_url = "http://127.0.0.1:11434/v1"
model = "qwen2.5-coder:14b"
tier = "local"

[roles.planner]
chain = ["ollama"]

[roles.coder]
chain = ["ollama"]

[roles.tester]
enabled = true
required_checks = ["ruff", "ruff-format", "pytest", "bandit"]
bandit_min_severity = "medium"

[roles.security]
enabled = true
triage = false

[roles.reviewer]
enabled = true
chain = ["ollama"]
retry_on_changes = true

[skills]
directory = "~/.config/forgepath/skills"

[skills.roles]
coder = ["python-style", "python-testing"]
reviewer = ["code-review"]

[skills.triggers]
python-style = ["python", "ruff"]
python-testing = ["pytest", "testit"]

[agent]
max_llm_calls_per_run = 28
max_planner_retries = 1
max_diff_attempts_per_provider = 3
```

`forgepath skills list` luo tarvittaessa skill-hakemiston. Tee sen alle
`python-style/SKILL.md`, `python-testing/SKILL.md` ja `code-review/SKILL.md`.
Kunkin tiedoston `name` vastaa omaa kansionimeään. Esimerkiksi
`python-style/SKILL.md` voi sisältää seuraavan ohjeen.

```markdown
---
name: python-style
description: Apply the project's Python style conventions.
---
Follow the project's existing naming patterns and Ruff configuration.
```

Anna `python-testing`-paketissa testausohjeet ja `code-review`-paketissa
katselmointikriteerit. Esimerkkitehtävä aktivoi molemmat Coderin taidot
hakusanoilla `Python` ja `pytest`. Reviewer saa katselmointitaidon omassa
vaiheessaan. [Taitojen viitteet ja rajat](./konfiguraatio.md#roolikohtaiset-taidot)

```bash
forgepath skills list --repo . --config config.python.toml
forgepath "Korjaa Python-moduulin virhe ja lisää pytest-testi" --repo . --config config.python.toml --orchestrate --dry-run
```

Tester suorittaa tarkistukset muutosehdotuksesta myös dry-runissa. Bandit estää
uudet löydökset `medium`-tasolta alkaen. Security käyttää samaa skannausta
raportointiin. [Testerin tarkistukset](./konfiguraatio.md#testerin-pakolliset-tarkistukset) · [Security-rooli](./konfiguraatio.md#security-rooli)

## 3. Pilvimallit ja paikallinen varaketju

Tallenna nimellä `config.hybrid.toml`. Aseta `GEMINI_API_KEY`, `GROQ_API_KEY`
ja `OPENROUTER_API_KEY` ympäristöön ja käynnistä Ollama paikallista varamallia
varten. Ketjut antavat rooleille eri ensisijaiset vaihtoehdot. Aktiivinen
kiintiöreititys voi muuttaa valintaa havaittujen kiintiöiden perusteella.

```toml
[providers.gemini]
base_url = "https://generativelanguage.googleapis.com/v1beta/openai"
model = "gemini-3.8-flash"
api_key_env = "GEMINI_API_KEY"

[providers.groq]
base_url = "https://api.groq.com/openai/v1"
model = "openai/gpt-oss-120b"
api_key_env = "GROQ_API_KEY"

[providers.openrouter]
base_url = "https://openrouter.ai/api/v1"
model = "nvidia/nemotron-3-ultra-550b-a55b:free"
api_key_env = "OPENROUTER_API_KEY"
models_response_max_bytes = 4194304

[providers.ollama]
base_url = "http://127.0.0.1:11434/v1"
model = "qwen2.5-coder:14b"
tier = "local"

[roles.planner]
chain = ["gemini", "ollama"]

[roles.coder]
chain = ["groq", "openrouter", "ollama"]

[roles.reviewer]
enabled = true
chain = ["gemini", "ollama"]

[agent]
state_db = "auto"
max_llm_calls_per_run = 24
auto_sync_models = "suggest"

[agent.rate_limits]
enabled = true
reserve_fraction = 0.10
max_wait_seconds = 20
max_retries = 2

[agent.model_quality]
mode = "shadow"
```

```bash
forgepath providers check --repo . --config config.hybrid.toml --no-mark
forgepath "Korjaa asetusten jäsennysvirhe" --repo . --config config.hybrid.toml --orchestrate --dry-run
```

`state_db` tallentaa muun muassa palvelujen tilan ja kiintiöhavaintoja.
`shadow` laskee havaitusta laatudatasta mallipisteitä ja kirjaa ne jäljitykseen.
`suggest` voi ehdottaa mallinvaihtoa. OpenRouterin suurempi mallilistan lukuraja
koskee `providers check` -komentoa. Pilveen reititetyn kutsun konteksti voi
sisältää valittua lähdekoodia myös dry-runissa. [Reititys ja kiintiöt](./virhekoodit-ja-reititys.md#ennakoiva-reititys) · [Mallille lähetettävä aineisto](./turvallisuus.md)

## 4. Paikallinen muisti ja ulkoiset lähteet

Tallenna nimellä `config.research.toml`. Paikallinen Coder voi hakea aiemmin
tallennettuja projektimerkintöjä SQLite-muistista työkalusilmukassa. Ollama-mallin
pitää tukea työkalukutsuja, jotta se voi käyttää `memory_search`-työkalua.
Samalla asetustiedostolla voi tehdä erillisen orkestrointiajon, joka hakee
nimetyn tiketin tai dokumentin MCP:stä ennen suunnittelua.

```toml
[providers.ollama]
base_url = "http://127.0.0.1:11434/v1"
model = "qwen3:8b"
tier = "local"
supports_tools = true

[roles.planner]
chain = ["ollama"]

[roles.coder]
chain = ["ollama"]

[agent]
max_llm_calls_per_run = 20

[memory]
enabled = true
provider = "sqlite"
max_results = 5
project_isolation = true
allow_cloud_context = false
allow_write = false
fail_open = true

[memory.providers.sqlite]
path = "~/.local/share/forgepath/memory.db"

[tools.exec]
enabled = false

[mcp]
enabled = true
loading_strategy = "manual"

[mcp.servers.local]
transport = "streamable-http"
url = "http://127.0.0.1:8080/mcp"
allowed_tools = []
```

```bash
forgepath "Etsi projektin muistista parserin rajapintapäätös" --repo . --config config.research.toml --tool-loop --dry-run
```

Haku voi palauttaa tuloksia, kun tietokannassa on projektin merkintöjä. Uusi SQLite-muisti
alkaa tyhjänä. Tämä esimerkki sallii muistista lukemisen. Merkintöjen kirjoitus
edellyttää erikseen kirjoitusoikeuden ja kutsuluvan. [Muistin asetukset](./konfiguraatio.md#muisti)

MCP-ajoa varten käynnistä palvelin ja listaa sen työkalut. Lisää valitsemasi
lukutyökalujen tarkat nimet `allowed_tools`-listaan ja määritä kutsut
`mcp-context.json`-tiedostossa palvelimen syöteskeeman mukaan.

```bash
forgepath mcp tools local --repo . --config config.research.toml
forgepath "Tee dokumentissa kuvattu muutos" --repo . --config config.research.toml --orchestrate --dry-run --mcp-context mcp-context.json
```

Sama Streamable HTTP -kuljetus toimii myös HTTPS-palvelimella, kuten Macrolla.
Sen asetuksissa voi käyttää OAuth-kirjautumista. [Macron asetukset ja MCP-kontekstin JSON-esimerkki](./konfiguraatio.md#etä-mcp-ja-macro)

### Muita laajennuksia

- **Paikallinen verkkohaku.** Aseta `FORGEPATH_SEARXNG_URL` työkalusilmukan `web_search`-hakutaustaksi. Jos MCP ja SearXNG ovat erillisiä paikallisia palveluja, anna niille omat portit. [SearXNG ja web-haku](./tiedonhaku-ja-tyokalut.md#webdocsregistry--työkalut)
- **Useita inferenssipalvelimia.** `[nodes.*]` ja `[pool]` jakavat kutsuja solmujen kesken. Roolin `prefer_tags` voi suosia esimerkiksi tietylle laitteelle määriteltyä solmua. [Node-pooli](./konfiguraatio.md#node-pooli)
- **Rajattu komentojen ajo.** `[tools.exec]` voi sallia tarkkaan nimetyt komennot työkalusilmukassa. OCI-ajurilla ne voi suorittaa erillisessä kontissa. [Exec ja run_shell](./konfiguraatio.md#exec-ja-run_shell)
- **Ajolokit.** `[agent].audit_log` kirjaa työkalukutsut ja Git-toiminnot. `FORGEPATH_TRACE_FILE` ohjaa mallikutsujen ja reitityksen jäljityksen tiedostoon. [Havainnointi ja auditointi](./havainnointi-ja-audit.md)
