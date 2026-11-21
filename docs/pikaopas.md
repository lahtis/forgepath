# Pikaopas (suomeksi)

Tämä opas auttaa pääsemään alkuun `coding-agent`in kanssa nopeasti ja turvallisesti.

## 1. Vaatimukset

- **Python 3.11+**
- **Git**
- Vähintään yksi OpenAI-yhteensopiva chat endpoint:
  - paikallinen [Ollama](https://ollama.com) (`http://localhost:11434/v1`) tai
  - pilvipalvelu, jonka API-avain on asetettu ympäristömuuttujaan (esim. `OPENROUTER_API_KEY`)

## 2. Asennus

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

## 3. Konfiguraatio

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

## 4. Ensimmäinen ajo (suositus: dry-run)

Aja aina ensin **dry-run**, jotta näet suunnitelman ja ehdotetun diffin ilman muutoksia työpuuhun:

```bash
coding-agent --repo /polku/repoon --dry-run "Kuvaa tehtävä selkeästi"
```

Esimerkki:

```bash
coding-agent --repo . --dry-run "Lisää app.py:hyn funktio shout(name) joka palauttaa nimen isoilla kirjaimilla ja päivitä testit"
```

## 5. Muutosten soveltaminen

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

## 6. Roolipohjainen orkestrointi ja muut ajotilat (opt-in)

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

## 7. Havainnointi ja auditointi (opt-in)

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

## 8. Vianetsintä

- **Konfiguraatiovirhe (exit 2):** `coding-agent config validate --repo .`
- **Repo/Git-virhe (exit 3):** varmista että `--repo` osoittaa Git-repoon
- **Patch ei sovellu:** tee muutokset pienemmissä paloissa, aja `--dry-run` uudelleen tuoreesta tilasta ja tarkista nykyinen tiedostosisältö; orkestroitu ajo yrittää nyt automaattisesti korjata soveltumattomia diff-ehdotuksia rajatusti
- **Ei sopivaa mallia/provideria:** tarkista `base_url`, `model`, `api_key_env` ja että palvelu on käynnissä

## 9. Hyviä käytäntöjä

- Pidä tehtävät pieninä ja selkeästi rajattuina.
- Suosi `--dry-run` ja `--confirm` -tiloja.
- Tarkista aina `git diff` ja aja testit ennen commitia.
- Käytä audit-/trace-lokeja, kun haluat selvittää miksi ajo valitsi tietyn providerin/noden tai miksi apply epäonnistui.
- Muista: tämä on kokeellinen työkalu, eikä se korvaa koodikatselmointia.