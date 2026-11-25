# Pikaopas (suomeksi)

Tämä opas auttaa pääsemään alkuun `coding-agent`in kanssa nopeasti ja turvallisesti. `coding-agent` on vapaa, avoimen lähdekoodin työkalu: voit ajaa sen paikallisesti, ilmaisilla pilvi-API:illa tai molempien hybridinä.

## 1. Vaatimukset

- **Python 3.11+**
- **Git**
- Vähintään yksi OpenAI-yhteensopiva chat endpoint:
  - paikallinen [Ollama](https://ollama.com) (`http://localhost:11434/v1`) tai
  - pilvipalvelu, jonka API-avain on asetettu ympäristömuuttujaan (esim. `OPENROUTER_API_KEY`)


## 2. Laitteisto ja ajovaihtoehdot

Sinun ei tarvitse tietää laitteistosta paljoa aloittaaksesi. Valinta riippuu siitä, ajatko mallin paikallisesti vai pilvessä.

### Mitä on hyvä tietää

| Asia | Miksi vaikuttaa | Karkeasti |
|---|---|---|
| **RAM** (järjestelmämuisti) | Paikallinen malli ladataan muistiin | 8 Gt = pienet mallit tiukasti, 16 Gt = siedettävä, 32 Gt+ = mukavampi isoille malleille |
| **VRAM** (näytönohjaimen muisti) | GPU nopeuttaa paikallista ajoa paljon | 6–8 Gt = pienet/kvantisoidut, 12–16 Gt = keskitason koodimallit, 24 Gt+ = isot mallit mukavammin |
| **CPU** | Paikallinen ajo onnistuu ilman GPU:takin, mutta hitaammin | Uudempi moniytiminen CPU riittää kokeiluun/pieniin malleihin |
| **Levytila** | Mallit vievät tilaa | Tyypillisesti ~4–20+ Gt / malli (mallista ja kvantisoinnista riippuen) |
| **Netti + API-avain** | Pilvivaihtoehdossa laitteisto ei juurikaan ratkaise | Riittää tavallinen kone ja verkkoyhteys |

### Vaihtoehdot

1. **Ilmainen pilvi-API (usein paras aloitus)**
   - Tarvitset: netin, API-avaimen (monissa palveluissa ilmainen tier), tavallisen koneen.
   - Et tarvitse: tehokasta GPU:ta tai paljon RAMia.
   - Plussat: helppo aloittaa, isot mallit saatavilla, ei mallilatauksia, ei omaa rautarajaa.
   - Miinukset: rate limitit/kiintiöt, verkko-/viive riippuvuus, konteksti/koodi lähetetään palveluun.
   - **Listaus:** [mnfst/awesome-free-llm-apis](https://github.com/mnfst/awesome-free-llm-apis) – yhteisön ylläpitämä lista ilmaisista LLM-API:ista (rajat/ehdot muuttuvat).
   - **Avoin lähdekoodi:** avoimen lähdekoodin projektissa ilmaiset pilvitierit ovat usein järkevä valinta. Koodisi on jo julkista, joten lähetys ulkoiseen API:in ei yleensä ole sama riski kuin suljetussa/asiakasprojektissa. Tarkista silti palvelun käyttöehdot ja **älä lähetä salaisuuksia** (API-avaimia, tokeneita, salasanoja, henkilötietoja).

2. **Paikallinen malli (Ollama tms.)**
   - Tarvitset: Ollaman + riittävästi RAM/VRAM/levytilaa valitulle mallille.
   - Plussat: yksityisempi, ei API-kiintiötä, toimii offline mallin latauksen jälkeen.
   - Miinukset: vaatii laitteistoa; isot mallit voivat olla hitaita tai eivät mahdu muistiin. Esim. 30B-luokan malli voi mahtua muistiin, mutta olla käytännössä liian hidas.

3. **Hybridi (joustavin)**
   - Paikallinen oletus + ilmainen/pilvi fallback `config.toml`-ketjuissa.
   - Esim. pieni paikallinen malli nopeisiin askeliin, pilvimalli vaikeisiin/isoihin tehtäviin tai kun paikallinen on hidas/rate-limittyy.
   - Sopii, kun haluat tasapainon nopeuden, laadun, yksityisyyden ja saatavuuden välillä.

### Käytännön nyrkkisäännöt

- **Ei GPU:ta / normaali läppäri:** aloita pilvi-API:lla tai hyvin pienellä paikallisella mallilla; älä odota ison koodimallin olevan nopea CPU:lla.
- **16 Gt RAM, ei isoa erillistä GPU:ta:** pienet/kvantisoidut paikalliset mallit kokeiluun, pilvi vaikeisiin tehtäviin.
- **NVIDIA GPU 8–12 Gt VRAM:** 7B–14B-luokan koodimallit ovat usein järkevä aloitus (kvantisoinnista riippuen).
- **24 Gt+ VRAM / 32 Gt+ RAM:** isompia malleja ja mukavampi paikallinen käyttö.

### Tarkista laitteisto (valinnainen)

```bash
coding-agent hardware
coding-agent hardware --json
```

Komento näyttää CPU-ytimet (loogiset/saatavilla), RAMin, OS:n, mahdolliset GPU:t ja karkean suosituksen (pilvi/pieni paikallinen/hybridi). GPU-tunnistus käyttää valinnaista `gpu-detector`-pakettia:

```bash
pip install -e .[hardware]
```

Jos `gpu-detector` ei ole asennettu, peruslaitteistotiedot näytetään silti.

> Käytännön aloitus: tee yksi pieni tehtävä `--dry-run`illa, mittaa aika/laatu, ja valitse sen perusteella paikallinen, pilvi tai hybridi.


## 3. Käyttötapaukset

Valitse tapa laitteen, tehtävän ja yksityisyystarpeen mukaan.

### 1) Paikallinen kehitys (Ollama)
**Milloin:** sinulla on riittävä RAM/VRAM ja haluat yksityisen/nopean paikallisen kierroksen.
**Miten:** käytä `providers.ollama-local`-ketjua planner/coder-rooleissa.
**Huom:** isot mallit (esim. 30B) voivat mahtua muistiin mutta olla hitaita.

### 2) Kevyt kone / ei GPU: ilmaiset pilvi-API:t
**Milloin:** läppäri tai kone ilman riittävää GPU:ta, tai haluat nopean aloituksen.
**Miten:** aseta `api_key_env` ja käytä OpenAI-yhteensopivaa ilmaistier-provideria (`.env` tai ympäristömuuttuja).
**Huom:** avoimen lähdekoodin projektissa ilmaiset pilvet ovat usein järkevä valinta; älä lähetä salaisuuksia.

### 3) Hybridi (suositus)
**Milloin:** haluat luotettavuutta ja kustannus-/laatutasapainon.
**Miten:** paikallinen provider ensin, pilvi fallback-ketjussa; tai node-pooli tageilla/prioriteeteilla.
**Huom:** `agent.state_db = "auto"` säilyttää cooldown/health-tilan ajojen yli.

### 4) Pieni, tarkka muutos olemassa olevaan tiedostoon
**Milloin:** bugikorjaus, yksi funktio, pieni lisäys.
**Miten:** `coding-agent --orchestrate --edit-mode --dry-run "..."` (tai `--confirm` kun haluat soveltaa).
**Huom:** edit-moodi validoi soveltuvuuden; tarkista diff ja aja testit.

### 5) Laajempi muutos / refaktorointi / uudet tiedostot
**Milloin:** uusi moduuli, rename, monipaikkainen muutos, refaktorointi.
**Miten:** `coding-agent --orchestrate --dry-run "..."` (diff-polku oletuksena).
**Huom:** pidä tehtävä rajattuna; dry-run ensin.

### 6) Automaatiokäyttö / CI / agentti
**Milloin:** haluat koneystävän tulosteen tai skriptattavan ajon.
**Miten:** `--json` event-virtaan, `--dry-run` turvalliseen arvioon, `coding-agent trace report`/audit lokiin.
**Huom:** älä käytä `--confirm` ei-interaktiivisessa ajossa; tarkista poistumiskoodit.

## 4. Asennus

```bash
git clone <repo-url>
cd coding-agent
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

Tarkista asennus:

```bash
coding-agent --help
```

## 5. Konfiguraatio

Agentti lukee asetukset `config.toml`-tiedostosta. Konfiguraatio ratkaistaan **replace-prioriteetilla** (ei yhdistelyä):

1. `--config <polku>`
2. `./config.toml` (nykyinen hakemisto)
3. `<repo>/config.toml`
4. globaali `~/.config/coding-agent/config.toml` (XDG)

### Luo konfiguraatio

```bash
# paikallinen (repo/cwd)
coding-agent config init --path ./config.toml

# tai globaali (XDG, Linux: ~/.config/coding-agent/config.toml)
coding-agent config init --global
```

Globaali config on kätevä oletus, kun haluat samat asetukset useisiin repoihin. Se luetaan vain, jos `--config`-polkua ei anneta eikä `./config.toml` / `<repo>/config.toml` löydy (replace-prioriteetti, ei yhdistelyä).

### Pienin toimiva esimerkki (Ollama)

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

# [roles.reviewer] on valinnainen
# [roles.reviewer]
# chain = ["ollama"]

[agent]
cooldown_seconds = 900
```

### Valinnainen tietoturvakatselmus

Lisää seuraava osio käytössä olevaan `config.toml`-tiedostoon. Esimerkki käyttää yllä määriteltyä `ollama`-tarjoajaa. Jos tarjoajasi nimi on toinen, vaihda se ketjuun.

```toml
[roles.security]
enabled = true
chain = ["ollama"]
```

Kokeile tarkistusta muutosesityksellä:

```bash
coding-agent "Lisää syötteen validointi" --repo . --orchestrate --dry-run
```

Security tarkastaa ehdotetun diffin mahdollisten haavoittuvuuksien varalta. Se näyttää löydöksen vakavuuden, tiedoston, rivin ja korjausehdotuksen. Löydökset ovat neuvoa-antavia, ja ajo jatkuu myös silloin, kun tarkistus epäonnistuu. Rooli on oletuksena pois käytöstä. Sen tarjoajalle lähetetään tehtävä ja diffi.

[Tarkemmat asetukset ja auditointi](./fi/konfiguraatio.md#security-rooli)

### Esimerkkikonfiguraatiot

#### A) Ilmainen pilvi ensin, Ollama fallback (yksinkertainen)

```toml
[providers.ollama]
base_url = "http://127.0.0.1:11434/v1"
model = "qwen2.5-coder:latest"
api_key_env = ""
timeout = 120

[providers.gemini-flash]
base_url = "https://generativelanguage.googleapis.com/v1beta/openai"
model = "gemini-2.5-flash"  # tarkista ajantasainen malli-ID
api_key_env = "GEMINI_API_KEY"
timeout = 120

[roles.planner]
chain = ["gemini-flash", "ollama"]

[roles.coder]
chain = ["gemini-flash", "ollama"]

[agent]
cooldown_seconds = 900
max_llm_calls_per_run = 40
max_diff_attempts_per_provider = 3
```

Lisää avain `~/.config/coding-agent/.env`:iin: `GEMINI_API_KEY=...`

#### B) Paikallinen ensin, Gemini fallback + node-pooli

```toml
[providers.ollama]
base_url = "http://127.0.0.1:11434/v1"
model = "qwen2.5-coder:latest"
api_key_env = ""
timeout = 120

[providers.gemini-flash]
base_url = "https://generativelanguage.googleapis.com/v1beta/openai"
model = "gemini-2.5-flash"
api_key_env = "GEMINI_API_KEY"
timeout = 120

[nodes.local-ollama]
endpoint = "http://127.0.0.1:11434/v1"
provider_type = "openai_compat"
models = ["qwen2.5-coder:latest"]
priority = 1
tags = ["local"]
max_concurrent = 4
timeout = 120

[pool]
max_attempts_per_request = 3
failure_threshold = 2

[roles.planner]
chain = ["ollama", "gemini-flash"]  # fallback kun pooli ei tuota tulosta
prefer_tags = ["local"]

[roles.coder]
chain = ["ollama", "gemini-flash"]
prefer_tags = ["local"]

[agent]
cooldown_seconds = 900
max_llm_calls_per_run = 40
max_diff_attempts_per_provider = 3
# state_db = "auto"
```

> **Huom:** kun `[nodes.*]` + `[pool]` on käytössä, node-poolia kokeillaan ensin. Siksi chain-järjestys ei yksin määritä ensisijaista nodea; käytä `prefer_tags`/prioriteetteja ja pidä chain fallbackina.

### Tarkista konfiguraatio

```bash
coding-agent config path --repo .
coding-agent config show --repo .
coding-agent config validate --repo .
```

> Älä tallenna API-avaimia suoraan `config.toml`iin. Käytä `api_key_env`-kenttää ja ympäristömuuttujia.

### API-avaimet `.env`-tiedostosta (globaali)

Voit tallentaa avaimet globaaliin tiedostoon `~/.config/coding-agent/.env` (sama kansio kuin globaali config). CLI lataa sen automaattisesti käynnistyessä; olemassa olevat ympäristömuuttujat eivät ylikirjoitu.

```bash
# ~/.config/coding-agent/.env
OPENROUTER_API_KEY=sk-or-...
GROQ_API_KEY=gsk_...
```

Vastaava `config.toml`-viittaus:

```toml
[providers.openrouter]
base_url = "https://openrouter.ai/api/v1"
model = "qwen/qwen-2.5-coder-32b-instruct:free"
api_key_env = "OPENROUTER_API_KEY"
```

**Hot reload:** `.env`-avaimet ladataan uudelleen automaattisesti, kun tiedoston mtime muuttuu (avaimen kierto kesken ajon toimii). Config-tiedoston hot reload on opt-in: lisää `[agent] hot_reload = true`, jolloin muuttunut `config.toml` ladataan seuraavalla LLM-kutsulla; virheellinen uusi config ohitetaan ja vanha jää voimaan.

### Tilatietokanta (opt-in, SQLite)

Budjetit, provider/node-health ja cooldownit ovat oletuksena vain muistissa. Jos haluat säilyttää ne ajojen yli, ota SQLite käyttöön:

```toml
[agent]
state_db = "auto"  # tai polku, esim. "~/.config/coding-agent/data/state.sqlite3"
```

`auto`/`true` käyttää oletuspolkua `~/.config/coding-agent/data/state.sqlite3`. Tietokantaan tallennetaan vain rajattu tila (health/cooldown, kumulatiiviset kutsu-/tokenilaskurit) — ei salaisuuksia, promptteja tai raakasisältöjä.

### Helppo ohje: useampi API-avain käyttöön

Tämä esimerkki näyttää, miten laitat Gemini-, Groq- ja OpenRouter-avaimet käyttöön. (DeepL-avain ei käy tähän, koska DeepL on käännös-API, ei chat/LLM-provider.)

#### 1) Luo avaintiedosto

```bash
mkdir -p ~/.config/coding-agent
nano ~/.config/coding-agent/.env
```

Kirjoita tiedostoon (yksi avain per rivi):

```env
GEMINI_API_KEY=liita_gemini_avain_tahan
GROQ_API_KEY=liita_groq_avain_tahan
OPENROUTER_API_KEY=liita_openrouter_avain_tahan
```

Tallenna tiedosto ja suojaa se:

```bash
chmod 600 ~/.config/coding-agent/.env
```

#### 2) Tee config.toml

Luo tai muokkaa `~/.config/coding-agent/config.toml`:

```toml
[providers.gemini]
base_url = "https://generativelanguage.googleapis.com/v1beta/openai"
model = "gemini-2.5-flash"          # tarkista ajantasainen malli-ID
api_key_env = "GEMINI_API_KEY"
timeout = 120

[providers.groq]
base_url = "https://api.groq.com/openai/v1"
model = "llama-3.3-70b-versatile"   # tarkista ajantasainen malli-ID
api_key_env = "GROQ_API_KEY"
timeout = 120

[providers.openrouter]
base_url = "https://openrouter.ai/api/v1"
model = "qwen/qwen-3-coder:free"    # tarkista saatavilla oleva :free-malli
api_key_env = "OPENROUTER_API_KEY"
timeout = 120

[providers.ollama]
base_url = "http://127.0.0.1:11434/v1"
model = "qwen2.5-coder:latest"
api_key_env = ""
timeout = 120

[roles.planner]
chain = ["gemini", "groq", "openrouter", "ollama"]

[roles.coder]
chain = ["groq", "gemini", "openrouter", "ollama"]

[agent]
cooldown_seconds = 900
max_llm_calls_per_run = 40
max_diff_attempts_per_provider = 3
```

#### 3) Tarkista että config on kunnossa

```bash
coding-agent config validate
coding-agent config show
```

`config show` näyttää avainten nimet, mutta **ei** paljasta avainten arvoja.

#### 4) Testaa pienellä dry-runilla

```bash
coding-agent --repo /polku/repoon --dry-run "Lisää README.md-tiedostoon otsikko Testi"
```

Jos jokin provider epäonnistuu (rate limit/virheellinen avain/malli), agentti kokeilee seuraavaa provideria chain-järjestyksessä.

## 6. Ensimmäinen ajo (suositus: dry-run)

Aja aina ensin **dry-run**, jotta näet suunnitelman ja ehdotetun diffin ilman muutoksia työpuuhun:

```bash
coding-agent --repo /polku/repoon --dry-run "Kuvaa tehtävä selkeästi"
```

Esimerkki:

```bash
coding-agent --repo . --dry-run "Lisää app.py:hyn funktio shout(name) joka palauttaa nimen isoilla kirjaimilla ja päivitä testit"
```

## 7. Muutosten soveltaminen

Kun diffi näyttää hyvältä:

```bash
coding-agent --repo . "Sama tehtäväkuvaus"
```

Hyödyllisiä valitsimia:

- `--confirm` – kysyy hyväksynnän ennen `git apply`a (interaktiivinen terminaali)
- `--no-branch` – älä luo automaattista agenttihaaraa (oletuksena agentti luo `agent/<aikaleima>-...` haaran)
- `--save-diff out.patch` – tallenna viimeisin diff tiedostoon
- `--verbose` – yksityiskohtaisempi lokitus
- `--json` – koneystävällinen JSONL-eventtivirta stdoutiin

Tarkista lopputulos aina itse:

```bash
git diff
git status
# aja projektin testit
python3 -m pytest -q
```

> Agentti ei tee `git commit`ia automaattisesti. Tee commit vasta kun olet tarkistanut muutokset.

## 8. Roolipohjainen orkestrointi ja muut ajotilat (opt-in)

- `--orchestrate` – planner/coder/(tester)/(reviewer) -pohjainen ajo
  - oletuksena tuottaa unified diff -muutoksia
  - `--edit-mode` (opt-in) käyttää kohdennettuja JSON-muokkauksia olemassa oleviin tiedostoihin (simuloitu dry-run-esikatselu, `--confirm` ennen mutaatiota, apply vaatii puhtaan työpuun)
- `--tool-loop` – kokeellinen tool-calling -silmukka

**Milloin kumpi moodi (`--orchestrate`):**
- **Edit-moodi (`--edit-mode`)**: pienet, kohdennetut muutokset olemassa oleviin tiedostoihin. Esim. “korjaa tämä bugi”, “lisää import”, “muuta yksi funktio/metodi”.
- **Diff-polku (oletus)**: uudet tai poistettavat tiedostot, laajat refaktoroinnit, tiedostojen siirrot/rename-tyyliset muutokset tai monipaikkaiset rakenteelliset muutokset. Esim. “lisää uusi moduuli”, “siirrä koodi toiseen tiedostoon”, “uudelleennimeä luokka laajasti”.

> Edit-moodi varmistaa rakenteen (muutos kohdistuu uniikisti ja on sovellettavissa), mutta ei takaa sisällön oikeellisuutta. Tarkista aina simuloitu diff (`--dry-run` / `--confirm`) ja aja testit ennen commitia.

Esimerkki:

```bash
coding-agent --repo . --orchestrate --confirm "Pieni, rajattu muutos"
coding-agent --repo . --orchestrate --edit-mode --dry-run "Pieni muutos olemassa olevaan tiedostoon"
```

## 9. Havainnointi ja auditointi (opt-in)

### Trace (suoritusjälki)

```bash
CODING_AGENT_TRACE_FILE=./trace.jsonl \
coding-agent --repo . --dry-run "Tehtävä"

coding-agent trace report ./trace.jsonl
```

Trace-raportti näyttää mm. latenssit, valintapolut (`node`/chain/fallback), virheet ja tokenit (jos provider raportoi).

### Audit-loki

```bash
coding-agent --repo . --confirm --audit-log ./audit.jsonl "Tehtävä"
```

Audit-loki kirjaa JSONL-muodossa mm. haara-/apply-tapahtumat ja työkalukutsut (redaktoiduilla yhteenvedoilla). `--confirm`-hylkäys kirjautuu ohitettuna apply-tapahtumana.

## 10. Vianetsintä

- **Konfiguraatiovirhe (exit 2):** `coding-agent config validate --repo .`
- **Repo/Git-virhe (exit 3):** varmista että `--repo` osoittaa Git-repoon
- **Patch ei sovellu:** tee muutokset pienemmissä paloissa, aja `--dry-run` uudelleen tuoreesta tilasta ja tarkista nykyinen tiedostosisältö; orkestroitu ajo yrittää nyt automaattisesti korjata soveltumattomia diff-ehdotuksia rajatusti
- **Ei sopivaa mallia/provideria:** tarkista `base_url`, `model`, `api_key_env` ja että palvelu on käynnissä

## 11. Hyviä käytäntöjä

- Pidä tehtävät pieninä ja selkeästi rajattuina.
- Suosi `--dry-run` ja `--confirm` -tiloja.
- Tarkista aina `git diff` ja aja testit ennen commitia.
- Käytä audit-/trace-lokeja, kun haluat selvittää miksi ajo valitsi tietyn providerin/noden tai miksi apply epäonnistui.
- Muista: tämä on kokeellinen työkalu, eikä se korvaa koodikatselmointia.