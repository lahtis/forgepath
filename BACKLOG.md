# coding-agent – Toteutusbacklog

Tavoite: tehdä projektista asennettava, konfiguroitava ja luotettavasti ajettava paikallinen Git-koodausagentti.

## Tila

- [x] **Vaihe 1 toteutettu** (perusta ja ajettavuus) — branch `feat/phase1-2-foundation`, commit `06c82bf`
- [x] **Vaihe 2 toteutettu** (konfiguraation yhtenäistäminen) — commit `06c82bf`
- [x] **Vaihe 3 toteutettu** (luotettavuus ja turvallinen Git-työnkulku)
- [x] **Vaihe 4 toteutettu** (konteksti ja laajempi projektituki)
- [x] **Vaihe 5 toteutettu** (testit ja laatu)
- [x] **Vaihe 6 toteutettu** (käytettävyys ja laajennus)
- [x] **Jatkokehitys toteutettu** (turvalliset HTTP-apurit, virhenormalisointi ja lisätestit)
- [x] **Agentti-/automaatioapuja lisätty** (`AGENTS.md`, `--json` event-tulostus CLI:hin)

**Huom:** Vaiheet 1–6 toteutettu. Lisäksi HTTP-kutsut ja virheenkäsittely kovennettu (safe HTTP utils, `core/errors`/`ErrorParser`, router-integraatio), testikattavuutta laajennettu (yht. 39 testiä) ja lisätty agenttikäyttöä helpottavat ohjeet sekä koneystävälinen event-virta.

## Vaihe 1 — Perusta ja ajettavuus (MVP-runko)

### 1.1 Pakettirakenne ja asennus
- [x] **Lisää** `pyproject.toml`
  - Paketin nimi: `coding-agent`
  - `requires-python >= 3.11`
  - Entry point: `coding-agent = "coding_agent.cli.main:main"`
  - Minimiriippuvuudet: ei ulkoisia runtime-riippuvuuksia (stdlib)
  - Dev-extrat: `pytest`, `ruff`
- [x] **Lisää** Python-pakettitiedostot
  - `src/coding_agent/__init__.py`
  - `src/coding_agent/cli/__init__.py`
  - `src/coding_agent/core/__init__.py`
  - `src/coding_agent/core/providers/__init__.py`
- [x] **Yhtenäistä hakemistorakenne**
  - `src/coding-agent/` → `src/coding_agent/`
  - Importit päivitetty (`coding_agent.core...` / suhteelliset importit)
- [x] **Hyväksyntäkriteerit**
  - Pakettirakenne ja `pyproject.toml` valmiina (`pip install -e .` / `coding-agent --help` ympäristössä, jossa paketinhallinta on käytössä)
  - Lähdekoodi kääntyy: `PYTHONPATH=src python3 -m compileall -q src`

**Tiedostot:** `pyproject.toml`, `src/coding_agent/**/__init__.py`, `src/coding_agent/cli/main.py`, `src/coding_agent/core/*.py`

### 1.2 Perusdokumentaatio
- [x] **Lisää** `README.md`
  - Kuvaus ja arkkitehtuuri (planner → context → coder → git apply)
  - Vaatimukset: Python, Git, Ollama ja/tai API-avaimet
  - Asennus ja peruskäyttöesimerkit
  - Tunnetut rajoitukset
- [x] **Lisää** `.gitignore`

**Tiedostot:** `README.md`, `.gitignore`

---

## Vaihe 2 — Konfiguraation yhtenäistäminen

### 2.1 Konfiguraation lataus ja malli
- [x] **Lisää** `src/coding_agent/core/config.py`
  - Lukee `config.toml` (`tomllib`)
  - Dataluokat: `ProviderConfig`, `AgentConfig` (providers, role_chains, cooldown_seconds)
  - Lataus `AgentConfig.load(...)` ja validointi
  - Selkeät virheilmoitukset puuttuville/virheellisille arvoille
- [x] **Päivitä** `config.toml` vastaamaan todellista skeemaa
  - `[providers.*]` + `[roles.*].chain` + `[agent].cooldown_seconds`

**Tiedostot:** `config.toml`, `src/coding_agent/core/config.py`

### 2.2 CLI ja router käyttämään konfigia
- [x] **Päivitä** `cli/main.py`
  - `--config`-argumentti, oletus `./config.toml` tai `<repo>/config.toml`
  - Kovakoodatut endpointit poistettu, router rakennetaan konfigista
  - Selkeät virheilmoitukset repo-/config-virheissä
- [x] **Päivitä** `core/router.py`
  - `ModelRouter.from_config(config)` ja yhteensopivuus config-latauksen kanssa

**Tiedostot:** `src/coding_agent/cli/main.py`, `src/coding_agent/core/router.py`

### 2.3 Provider-abstraktio (kevyt)
- [x] **Lisää** `core/providers/openai_compat.py`
  - HTTP-kutsu/viestinmuodostus erotettu erilliseen funktioon
  - Router vastaa fallback/cooldown-logiikasta
- [x] **Hyväksyntäkriteerit**
  - Malli-/provider-valinnat tulevat `config.toml`:sta ilman koodimuutoksia

**Tiedostot:** `src/coding_agent/core/providers/openai_compat.py`, `src/coding_agent/core/router.py`

---

## Vaihe 3 — Luotettavuus ja turvallinen Git-työnkulku

### 3.1 Turvallisempi työskentelytapa
- [x] **Päivitä** `core/engine.py` + `core/git_ops.py`
  - Työhakemiston tila ja nykyinen haara ilmoitetaan ennen ajoa
  - Agenttihaara luodaan/vaihdetaaan automaattisesti ennen muutosten soveltamista (`agent/<timestamp>-...`), optio `--no-branch`
  - `git_ops`: apurit branch-nimen generointiin ja `ensure_agent_branch`
- [x] **Lisää** `--dry-run` / vahvistuspolku
  - `--dry-run` tuottaa suunnitelman ja ehdotetun diffin ilman haaraa tai applya

**Tiedostot:** `src/coding_agent/core/engine.py`, `src/coding_agent/core/git_ops.py`, `src/coding_agent/cli/main.py`

### 3.2 Diffin ja suunnitelman virheenkestävyys
- [x] **Päivitä** `core/engine.py`
  - Planner-virhepolku turvallinen (`resp`-käsittely ja fallback)
  - Tiukempi diffin erotus ja perusvalidointi (unified diff -merkit) ennen applya/dry-run-tulosta
  - Parempi retry-viesti mallille (apply-virhe + ote luetusta kontekstista)
- [x] **Hyväksyntäkriteerit**
  - Virheellinen/muotoilematon mallivastaus käsitellään hallitusti (retry/virheilmoitus)

**Tiedostot:** `src/coding_agent/core/engine.py`

### 3.3 Verkon ja rajapintojen kestävyys
- [x] **Päivitä** `core/router.py` / provider
  - Transientit verkko-/timeout-/yhteysvirheet ja viallinen JSON käsitellään provider-kutsussa
  - Järkevä backoff/retry samalle endpointille ennen fallbackia seuraavaan endpointiin

**Tiedostot:** `src/coding_agent/core/router.py`, `src/coding_agent/core/providers/openai_compat.py`

---

## Vaihe 4 — Konteksti ja laajempi projektituki

### 4.1 Monikielisempi projektikartta
- [x] **Päivitä/lisää** `_version.py` ja kytke se projektirakenteeseen
  - `src/coding_agent/_version.py` lisätty, `__init__` ja `pyproject.toml` käyttävät sitä version lähteenä
- [x] **Päivitä** `core/context.py`
  - Pythonille säilytetty AST-kartta; muille tiedostoille lisätty kevyt listaus/yhteenveto (polku, koko, vihje)
  - Ignore-säännöt ja tiedostokokorajat (binääri-/suuret tiedostot ohitetaan tai merkitään)

**Tiedostot:** `src/coding_agent/_version.py`, `src/coding_agent/__init__.py`, `pyproject.toml`, `src/coding_agent/core/context.py`

### 4.2 Parempi tiedostovalinta
- [x] **Päivitä** `core/engine.py` / `core/context.py`
  - Tehtävän avainsanat ja `git_ops.grep_symbol` -tulokset täydentävät plannerin valitsemia tiedostoja
  - Luettavien tiedostojen määrä ja kontekstin koko rajattu (max tiedostot/merkit)

**Tiedostot:** `src/coding_agent/core/engine.py`, `src/coding_agent/core/context.py`

---

## Vaihe 5 — Testit ja laatu

### 5.1 Yksikkötestit
- [x] **Lisää** `tests/test_context.py` (repo map, ignore, tiedoston luku, polkuturva, valinta)
- [x] **Lisää** `tests/test_git_ops.py` (temp git repo: clean/status, branch, apply_patch, diff, rollback, grep)
- [x] **Lisää** `tests/test_router.py` (ketju/fallback, puuttuva env, cooldown 429 – mockattu HTTP)
- [x] **Lisää** `tests/test_config.py` (validi/virheellinen config, oletukset/validointi)
- [x] **Lisää** `tests/test_engine.py` (tapahtumavirta, planner-json fallback, retry, dry-run/apply)

**Tiedostot:** `tests/test_*.py`, `tests/conftest.py`

### 5.2 Integraatio ja työkalut
- [x] **Lisää** kevyt integraatiotesti: temp-repo + mock-mallivastaukset → onnistunut diff/apply (`tests/test_integration.py`)
- [x] **Lisää** `ruff`-konfiguraatio ja perus CI-ohje (GitHub Actions) — `pyproject.toml`, `.github/workflows/ci.yml`
- [x] **Lisää** testit virhenormalisoinnille (`tests/test_errors.py`)

**Tiedostot:** `pyproject.toml`, `.github/workflows/ci.yml`, `tests/test_errors.py`

---

## Vaihe 6 — Käytettävyys ja laajennus

- [x] **Reviewer-vaihe**: valinnainen katselmointiaskel ennen applya/dry-run-hyväksyntää, jos `roles.reviewer` on konfiguroitu (`APPROVED` / `CHANGES` -palaute, yksi korjausyritys)
- [x] **CLI-parannukset**: `--verbose` (lokitasot), `--save-diff`, parannetut poistumiskoodit (`0/2/3/4/130`)
- [x] **Mallit/providerit**: dokumentoidut esimerkit README:ssä (Ollama, OpenRouter, yleinen OpenAI-yhteensopiva)
- [x] **Arkkitehtuuridokumentti**: `docs/architecture.md` (tapahtumat, roolit, laajennuspisteet)
- [x] **Agenttiapu (`AGENTS.md`)**: ohjeet agentti-/automaatiokäyttöön (ajotavat, liput, turvallisuus, poistumiskoodit)
- [x] **Koneystävälinen event-tulostus**: `--json` (JSON Lines, yksi event/rivi stdoutiin)

---

## Jatkokehitys (tehdyt lisäykset vaiheiden 1–6 jälkeen)

- [x] **Turvalliset HTTP-apurit ulkoisille ja sisäisille palvelukutsuille** (`core/utils/`)
  - `safe_http_common.py`: yhteinen `SafeHTTPError`, rajat, rajattu vastauksen luku ja IP/DNS-apurit
  - `safe_http.py`: julkiset HTTPS-kutsut (vain `https` + globaalit IP:t, redirect-tarkistus, kokorajat, timeoutit, JSON-validointi)
  - `safe_local_http.py`: paikalliset/sisäiset kutsut (host/port-allowlist, http/https, ei redirectejä, kokorajat/timeoutit)
  - `providers/openai_compat.py` käyttää safe-HTTP-polkua (sisäinen vs ulkoinen) säilyttäen retry/fallback-yhteensopivuuden
- [x] **Virheiden normalisointi ja provider-kohtainen parsinta** (`core/errors/`)
  - `models.py` (`NormalizedError`), `codes.py`, `parser.py` (`ErrorParser`), `providers.py` (deklaratiiviset määritykset)
  - Lisätty OpenAI-yhteensopivat provider-mäppäykset/aliakset (`OPENAI_COMPATIBLE`, `OLLAMA`, `OPENROUTER`, `GENERIC`, `PROVIDER_CONFIGS`)
  - `core/router.py` normalisoi poikkeukset `ErrorParser`illa ja käyttää normalisoitua tietoa virheilmoituksissa ja cooldown-päätöksissä
- [x] **Agentti-/automaatioapuja** (`AGENTS.md`, CLI `--json`)
  - `AGENTS.md`: ohjeet agenttikäyttöön (ajot, suositukset, `--dry-run`/`--json`, turvallisuus, poistumiskoodit)
  - `--json`: eventit JSON Lines -muodossa (yksi JSON-objekti per event) stdoutiin, yhteensopiva `--save-diff`-käytön kanssa
- [x] **Testit**
  - `tests/test_errors.py`: parserin/normalisoinnin ja provider-mäppäysten testit (SafeHTTPError/HTTPError/payload-tapaukset)
  - Kokonaisuus: **39 passed** (`pytest`)

**Tiedostot:** `src/coding_agent/core/utils/*`, `src/coding_agent/core/providers/openai_compat.py`, `src/coding_agent/core/errors/*`, `src/coding_agent/core/router.py`, `src/coding_agent/cli/main.py`, `tests/test_errors.py`, `AGENTS.md`

---

## Määritelmä “valmis” (ensimmäinen toimiva iteraatio)
- Projekti asentuu (`pip install -e .`) ja CLI käynnistyy.
- Konfiguraatio luetaan `config.toml`:sta ja ohjaa planner/coder-mallivalinnat.
- Agentti osaa analysoida pienen Python-repon, ehdottaa ja soveltaa yksinkertaisen muutoksen omaan haaraan.
- Perusyksikkötestit keskeisille moduuleille menevät läpi.

## Huomiot / riskit
- Mallien palauttama diff ei aina ole sovellettavissa → retry- ja kontekstistrategia kriittinen.
- API-avaimet ja salaisuudet: käytä vain env-muuttujia, älä kirjoita konfigiin.
- Python-only AST-analyysi; muille kielille kevyt yhteenveto (syvennettävää tarvittaessa).
- Safe HTTP -polkujen rajoitteet (HTTPS/julkinen IP ulkoisille, host/port-allowlist sisäisille, vastauskoko/formaatti) voivat vaatia konfigurointia erikoistapauksissa.
