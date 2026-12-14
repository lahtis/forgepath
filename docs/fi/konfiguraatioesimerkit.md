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
| [Kahden palvelimen solmupooli](#5-kahden-palvelimen-solmupooli) | Suosi eri inferenssipalvelimia eri rooleissa ja jatka varamallilla, jos pooli ei pysty palvelemaan kutsua. |
| [Pilvi- ja paikallissolmut samassa poolissa](#6-pilvi--ja-paikallissolmut-samassa-poolissa) | Käytä pilvimallia yhtenä solmuna ja paikallista Ollamaa toisena. |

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
Kun palvelu ilmoittaa erillisen päiväikkunan `x-ratelimit-*-requests-day`-otsakkeilla,
kiintiöreititys huomioi sen jäljellä olevan pyyntömäärän ja nollausajan rinnakkain
lyhyemmän pyyntöikkunan kanssa.
Uusi reititin lukee tilatietokannasta saman palvelun, osoitteen, mallin ja
API-avaimen minuutti- ja päivärajat ennen kohteen ensimmäistä valintaa,
jos nollausaika on vielä tulevaisuudessa. Tietokanta käyttää avaimen
tiivistettä tunnisteen osana. Eri mallin havainnot tallentuvat omille riveilleen.
`shadow` laskee havaitusta laatudatasta mallipisteitä ja kirjaa ne jäljitykseen.
`suggest` voi ehdottaa mallinvaihtoa. OpenRouterin suurempi mallilistan lukuraja
koskee `providers check` -komentoa. Pilveen reititetyn kutsun konteksti voi
sisältää valittua lähdekoodia myös dry-runissa. [Reititys ja kiintiöt](./virhekoodit-ja-reititys.md#ennakoiva-reititys) · [Mallille lähetettävä aineisto](./turvallisuus.md)

### Virhepohjan pilotti yhdelle tarjoajalle

Luo asetuksista testikopio. Jos sama tarjoaja on useassa rooliketjussa, tee sille testikopiossa oma alias, esimerkiksi `groq-policy-test`, ja valitse se vain `coder`-ketjuun. Lisää kyseisen aliaksen `[providers.groq-policy-test]`-tauluun `error_policy = "groq-pilot"` ja lisää kopioon seuraava pohjavalinta.

```toml
[router_templates.groq-pilot]
provider = "groq"
endpoints = ["groq-policy-test"]
error_template = "builtin:openai-compatible"
```

Validoi testikopio komennolla `forgepath config validate --config POLKU` ja käytä testiajossa samaa `--config`-valintaa. Jäljityksessä `error_policy` ja `error_rule` kertovat käytetyn pohjan ja osuman. Poistamalla tarjoajan `error_policy`-valinnan voi palata aiempaan tulkintaan seuraavassa ajossa. [Virhepohjan säännöt ja rajaus](../../error-rules/openai-compatible/README.md)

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

## 5. Kahden palvelimen solmupooli

Tallenna nimellä `config.pool.toml`. Esimerkissä kaksi Ollama-palvelinta on
lähiverkossa ja varamalli ajetaan samalla koneella kuin Forgepath. Korvaa
esimerkkien IP-osoitteet omillasi sekä `endpoint`- että `lan_allowlist`-kentissä.
Asenna kullekin palvelimelle sille määritetty malli.

```toml
[providers.ollama-local]
base_url = "http://127.0.0.1:11434/v1"
model = "qwen2.5-coder:7b"
tier = "local"

[roles.planner]
chain = ["ollama-local"]
prefer_tags = ["fast"]

[roles.coder]
chain = ["ollama-local"]
prefer_tags = ["coding"]

[roles.reviewer]
enabled = true
chain = ["ollama-local"]
prefer_tags = ["fast"]

[nodes.lan-fast]
endpoint = "http://192.168.1.40:11434/v1"
provider_type = "ollama"
models = ["qwen2.5-coder:7b"]
tier = "local"
tags = ["fast"]
priority = 10
max_concurrent = 2
timeout = 90

[nodes.lan-coder]
endpoint = "http://192.168.1.41:11434/v1"
provider_type = "ollama"
models = ["qwen2.5-coder:14b"]
tier = "local"
tags = ["coding"]
priority = 20
max_concurrent = 1
timeout = 120

[pool]
max_attempts_per_request = 2
base_cooldown_seconds = 60
max_cooldown_seconds = 300
failure_threshold = 2

[agent]
lan_allowlist = ["192.168.1.40", "192.168.1.41"]
cooldown_seconds = 60
max_cooldown_seconds = 300
```

- **Ohjaa työ sopivalle laitteelle.** Planner ja Reviewer suosivat nopeampaan malliin merkittyä `fast`-solmua. Coder suosii `coding`-solmua. `prefer_tags` on roolin toive. Jos sopivaa merkittyä solmua ei ole käytettävissä, toinen sopiva solmu voi palvella kutsun. Perusjärjestyksessä pienempi `priority` voittaa saman ehdokasjoukon sisällä. Pakollisen mallitunnuksen voi antaa roolin `model`-kentässä, jolloin pooli kelpuuttaa vain sitä tarjoavat solmut. Pidä silloin myös varaketjussa kyseistä mallia käyttävä tarjoaja, jos saman mallin käyttö on työn edellytys.
- **Pidä ajo käynnissä palvelimen häiriössä.** Mallikutsu kokeilee ensin sopivia solmuja. Kun solmupooli ei tuota käyttökelpoista vastausta, reititin jatkaa roolin `[providers.*]`-varaketjuun. Tässä esimerkissä paikallinen `ollama-local` voi palvella kutsun, vaikka lähiverkon palvelimet olisivat poissa käytöstä. Ollama-solmujen yhteysjäähy määräytyy `[agent]`-asetuksista. Poolin `failure_threshold` ja omat jäähyrajat ohjaavat muiden solmujen virheiden käsittelyä.
- **Rajoita samanaikaista kuormaa.** `max_concurrent` on solmun yhtäaikaisten kutsujen raja yhden Forgepath-prosessin poolissa. Täyden solmun voi ohittaa seuraavan ehdokkaan hyväksi. Orkestroinnin työvaiheet etenevät edelleen järjestyksessä.

```bash
forgepath config validate --repo . --config config.pool.toml
FORGEPATH_TRACE_FILE=/tmp/forgepath-pool.jsonl forgepath "Ehdota selvennystä README:hen" --repo . --config config.pool.toml --orchestrate --dry-run
forgepath trace report /tmp/forgepath-pool.jsonl
```

Trace-rivillä `selection_path = "node"` ja `node` kertovat käytetyn solmun.
`selection_path = "chain"` kertoo tässä esimerkissä paikallisen varaketjun
käytöstä. `providers check` listaa vain `[providers.*]`-tarjoajat, joten
testaa poolisolmujen käyttö yllä olevalla dry-runilla. [Node-poolin asetukset](./konfiguraatio.md#node-pooli) · [Jäljityksen kentät](./havainnointi-ja-audit.md#trace)

## 6. Pilvi- ja paikallissolmut samassa poolissa

Tallenna nimellä `config.pool-cloud.toml`. Esimerkissä Coder suosii Groqia
ja Planner suosii Ollamaa. Paikallinen varaketju jää käyttöön tilanteisiin,
joissa pooli ei tuota vastausta. Käynnistä Ollama ja aseta `GROQ_API_KEY`
ympäristöön. `endpoint` on palvelun HTTPS-juuriosoite, johon Forgepath lisää
`/chat/completions`-polun. [Groqin asetukset](./providerit/groq.md)

```toml
[providers.ollama-local]
base_url = "http://127.0.0.1:11434/v1"
model = "qwen2.5-coder:7b"
tier = "local"

[roles.planner]
chain = ["ollama-local"]
prefer_tags = ["local"]

[roles.coder]
chain = ["ollama-local"]
prefer_tags = ["cloud"]

[nodes.ollama]
endpoint = "http://127.0.0.1:11434/v1"
provider_type = "ollama"
models = ["qwen2.5-coder:14b"]
tier = "local"
tags = ["local"]
priority = 10
max_concurrent = 1

[nodes.groq]
endpoint = "https://api.groq.com/openai/v1"
provider_type = "openai_compat"
api_key_env = "GROQ_API_KEY"
models = ["openai/gpt-oss-120b"]
tier = "paid"
tags = ["cloud"]
priority = 20
max_concurrent = 2

[pool]
max_attempts_per_request = 2

[agent.rate_limits]
enabled = true

[memory]
enabled = false
```

```bash
forgepath config validate --repo . --config config.pool-cloud.toml
FORGEPATH_TRACE_FILE=/tmp/forgepath-pool-cloud.jsonl forgepath "Ehdota selvennystä README:hen" --repo . --config config.pool-cloud.toml --orchestrate --dry-run
forgepath trace report /tmp/forgepath-pool-cloud.jsonl
```

- **Pooli on yhteinen.** `prefer_tags` vaikuttaa valintaan, ja myös Planner voi päätyä pilveen, jos sopivaa paikallista solmua ei ole käytettävissä. Kun vain tietty rooli saa käyttää pilveä, määritä pilvipalvelu sen roolin `chain`-listaan `[providers.*]`-tarjoajana ja pidä yhteisen poolin solmut paikallisina. Pooli kokeillaan edelleen ennen ketjua. [Pilvimallit rooliketjuissa](#3-pilvimallit-ja-paikallinen-varaketju)
- **Konteksti seuraa mallikutsua.** Pilvimallille valittu konteksti voi sisältää repon tiedostoja myös dry-runissa. Esimerkissä projektimuisti on pois käytöstä, koska muistin pilvisuoja arvioi Coderin tarjoajaketjua. Käytä kokonaan paikallista asetustiedostoa, jos projektin tai muistin sisältö pitää säilyttää paikallisena. [Paikallinen muisti](#4-paikallinen-muisti-ja-ulkoiset-lähteet)
- **Kuorma ja kiintiöt.** `max_concurrent` rajoittaa samanaikaiset kutsut Forgepath-prosessissa. Kiintiöreititys käyttää pilvipalvelun palauttamia kiintiöotsakkeita ja voi siirtyä toiseen solmuun. `tier` kuvaa solmua reitittimelle. Esimerkin `paid` ei muuta palvelutilin tilausta tai kiintiöitä. [Reititys ja kiintiöt](./virhekoodit-ja-reititys.md#ennakoiva-reititys)

Sama rakenne käy myös muille OpenAI-yhteensopiville pilvipalveluille. Vaihda
`endpoint`, `api_key_env` ja `models` palvelun mukaisiksi. [Mallipalvelujen asetukset](./providerit/README.md)

### Kymmenien solmujen pooli

Poolissa voi olla kymmeniä solmuja. Lisää jokaiselle palvelimelle tai
pilvikohteelle oma yksilöllisesti nimetty `[nodes.<nimi>]`-taulu. Kuvaa
käyttötarkoitus tageilla ja jaa prioriteetit sen mukaan, mitä kohteita haluat
suosia. Reititin käy ehdokkaat läpi ja valitsee sopivan mallin, vapaan kapasiteetin
ja reititysasetusten perusteella.

`max_attempts_per_request` rajaa solmuyrityksiä yhdellä reitityskierroksella.
Reitittimen enimmäisraja on 10 solmuyritystä kierrosta kohti. Esimerkin arvolla `2`
reititin voi siis siirtyä varaketjuun kahden solmuyrityksen jälkeen, vaikka
poolissa olisi kymmeniä ehdokkaita. Saman pilvipalvelun tilin kiintiö voi olla
yhteinen usealle solmulle. Käytä erillisiä solmunimiä kuvaamaan oikeita
palvelimia tai kokoonpanoja.

## Muita laajennuksia

- **Paikallinen verkkohaku.** Aseta `FORGEPATH_SEARXNG_URL` työkalusilmukan `web_search`-hakutaustaksi. Jos MCP ja SearXNG ovat erillisiä paikallisia palveluja, anna niille omat portit. [SearXNG ja web-haku](./tiedonhaku-ja-tyokalut.md#webdocsregistry--työkalut)
- **Rajattu komentojen ajo.** `[tools.exec]` voi sallia tarkkaan nimetyt komennot työkalusilmukassa. OCI-ajurilla ne voi suorittaa erillisessä kontissa. [Exec ja run_shell](./konfiguraatio.md#exec-ja-run_shell)
- **Ajolokit.** `[agent].audit_log` kirjaa työkalukutsut ja Git-toiminnot. `FORGEPATH_TRACE_FILE` ohjaa mallikutsujen ja reitityksen jäljityksen tiedostoon. [Havainnointi ja auditointi](./havainnointi-ja-audit.md)


## Diff-ajon repokartan rajat

Lisää arvot konfiguraation olemassa olevaan `[agent]`-tauluun. Nämä ovat oletusarvot merkkeinä. Arvo `0` jättää kyseisen roolin repokartan pois.

```toml
[agent]
planner_repo_map_chars = 12000
coder_repo_map_chars = 6000
```


### Mallikohtainen tokenibudjetti

Diff-ajon Planner ja Coder sovittavat lähetettävän promptin valitun mallin konteksti-ikkunaan. Budjetti lasketaan uudelleen myös saman tarjoajan sisäisessä mallinvaihdossa. Tarjoajan `max_ctx` on oletusikkuna kaikille sen malleille. Mallikohtaiset poikkeukset voi antaa taulussa `model_context_windows`.

```toml
[providers.example]
base_url = "https://example.invalid/v1"
model = "primary"
max_ctx = 32768
model_switching = true
models = ["backup"]

[providers.example.model_context_windows]
backup = 8192
```

Oletuksena Planner varaa vastaukseen enintään 1 024 tokenia ja Coder 4 096 tokenia, kuitenkin enintään neljäsosan ikkunasta. Tarjoajan `extra_body.max_tokens` tai `extra_body.max_completion_tokens` voi määrittää oman vastausrajan. Jos Ollaman `num_ctx` on pienempi kuin määritetty ikkuna, käytetään pienempää arvoa.

Tokenimäärä arvioidaan paikallisesti. Git- ja symbolievidenssi sekä repokartta väistyvät ennen lähdekoodia. Jos pakolliset ohjeet, tehtävä ja mahdollinen suunnitelma eivät mahdu, reititin ohittaa ehdokkaan ennen verkkokutsua. Repokartan merkkirajat vaikuttavat edelleen ennen tokenibudjetointia.

Roolikohtaisen vastausvarauksen voi asettaa `[agent]`-taulun avaimilla `planner_response_tokens` ja `coder_response_tokens`. Positiivinen arvo ohittaa tarjoajan vastausrajan kyseisessä diff-ajon roolissa. Reititin sovittaa arvon jokaisen ehdokasmallin ikkunaan.

Poolisolmun valinnainen `role`-kenttä rajaa sen käyttöä yhteen rooliin. Sallitut arvot ovat `planner`, `coder`, `reviewer`, `tester` ja `security`. Ilman kenttää solmu on poolin käytettävissä kaikille rooleille.

Poolisolmun `fallback = true` siirtää sen roolin normaalin palveluketjun jälkeen. Oletusarvo `false` pitää poolisolmun ensisijaisena.

Poolisolmun `rpm_limit` rajoittaa saman solmun mallien yhteenlaskettua pyyntömäärää liukuvassa 60 sekunnin ikkunassa. Kun ajon tilatietokanta on käytössä, ikkuna jaetaan sitä käyttävien ajojen kesken.
