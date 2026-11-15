# coding-agent – Toteutusbacklog

Tavoite: tehdä projektista asennettava, konfiguroitava ja luotettavasti ajettava paikallinen Git-koodausagentti.

## Vaihe 1 — Perusta ja ajettavuus (MVP-runko)

### 1.1 Pakettirakenne ja asennus
- [ ] **Lisää** `pyproject.toml`
  - Paketin nimi: `coding-agent` (tai sovittu nimi)
  - `requires-python >= 3.11`
  - Entry point: `coding-agent = "coding_agent.cli.main:main"` (tai valitun rakenteen mukaisesti)
  - Minimiriippuvuudet (aluksi vain stdlib → tyhjä tai vain dev-extrat)
  - Työkalut dev-extraan: `pytest`, `ruff` (myöhemmin)
- [ ] **Lisää** Python-pakettitiedostot
  - `src/coding_agent/__init__.py`
  - `src/coding_agent/cli/__init__.py`
  - `src/coding_agent/core/__init__.py`
  - `src/coding_agent/core/providers/__init__.py`
- [ ] **Yhtenäistä hakemistorakenne**
  - Suositus: siirrä/rename `src/coding-agent/` → `src/coding_agent/` (import-kelpoisuus)
  - Päivitä kaikki importit vastaamaan pakettia (`from coding_agent.core...` tai suhteelliset importit paketin sisällä)
- [ ] **Hyväksyntäkriteerit**
  - `python -m pip install -e .` onnistuu
  - `coding-agent --help` (tai `python -m coding_agent.cli.main --help`) toimii

**Tiedostot:** `pyproject.toml`, `src/coding_agent/**/__init__.py`, `src/coding_agent/cli/main.py`, `src/coding_agent/core/*.py`

### 1.2 Perusdokumentaatio
- [ ] **Lisää** `README.md`
  - Lyhyt kuvaus ja arkkitehtuuri (planner → context → coder → git apply)
  - Vaatimukset: Python, Git, Ollama ja/tai API-avaimet
  - Asennus (`pip install -e .`) ja peruskäyttöesimerkit
  - Tunnetut rajoitukset (vain Python-repomap, ei testejä vielä, kokeellinen)
- [ ] **Lisää** `.gitignore` (jos puuttuu): `__pycache__/`, `*.pyc`, `.venv/`, `dist/`, `*.egg-info/`

**Tiedostot:** `README.md`, `.gitignore`

---

## Vaihe 2 — Konfiguraation yhtenäistäminen

### 2.1 Konfiguraation lataus ja malli
- [ ] **Lisää** `src/coding_agent/core/config.py`
  - Lue `config.toml` (stdlib `tomllib` Python 3.11+)
  - Dataluokat/mallit: `ProviderConfig` (name, base_url, model, api_key_env, timeout), `RoleConfig`/ketjut, `AgentConfig`
  - Oletuspolku: `./config.toml` tai `--config`-lipulla annettu
  - Selkeät virheilmoitukset puuttuvalle/virheelliselle konfigille
- [ ] **Päivitä** `config.toml` vastaamaan todellista skeemaa
  - Määrittele providerit ja roolikohtaiset ketjut yhdessä muodossa (yksi totuuden lähde)
  - Esim. `[providers.ollama]`, `[providers.openrouter]`, `[roles.planner] chain=[...]`

**Tiedostot:** `config.toml`, `src/coding_agent/core/config.py`

### 2.2 CLI ja router käyttämään konfigia
- [ ] **Päivitä** `cli/main.py`
  - Lisää argumentit: `--config`, (valinnainen) `--role-model`/yliajot myöhemmin
  - Poista/korvaa kovakoodatut `ProviderEndpoint`-määrittelyt konfigipohjaisilla
  - Säilytä `--repo` ja hyvä virheilmoitus jos repo/config puuttuu
- [ ] **Päivitä** `core/router.py`
  - Varmista yhteensopivuus config-latauksen kanssa
  - Pieni refaktorointi: selkeä `build_router(config)`-apuri tarvittaessa

**Tiedostot:** `src/coding_agent/cli/main.py`, `src/coding_agent/core/router.py`

### 2.3 Provider-abstraktio (kevyt)
- [ ] **Lisää** `core/providers/openai_compat.py` (tai vastaava)
  - Erota HTTP-kutsu/viestinmuodostus routerista erilliseen, testattavaan funktioon/luokkaan
  - Router vastaa vain fallback/cooldown-logiikasta
- [ ] **Hyväksyntäkriteerit**
  - Ajo käyttää `config.toml`:ää ilman koodimuutoksia malleja vaihtaessa

**Tiedostot:** `src/coding_agent/core/providers/openai_compat.py`, `src/coding_agent/core/router.py`

---

## Vaihe 3 — Luotettavuus ja turvallinen Git-työnkulku

### 3.1 Turvallisempi työskentelytapa
- [ ] **Päivitä** `core/engine.py` + `core/git_ops.py`
  - Ennen muutoksia: tarkista/ilmoita likainen työpuu
  - Luo agenttihaara automaattisesti (esim. `agent/<timestamp>` tai tehtävästä johdettu nimi), optio `--no-branch`
  - `git_ops`: apu branch-nimen generointiin ja turvalliseen checkoutiin
- [ ] **Lisää** `--dry-run` / vahvistuspolku
  - Näytä suunnitelma ja diff ennen applya (tai `--apply` erikseen) – vähintään selkeä lokitus

**Tiedostot:** `src/coding_agent/core/engine.py`, `src/coding_agent/core/git_ops.py`, `src/coding_agent/cli/main.py`

### 3.2 Diffin ja suunnitelman virheenkestävyys
- [ ] **Päivitä** `core/engine.py`
  - Korjaa planner-virhepolku: `resp` aina määritelty; fallback käyttää turvallista oletusta (esim. tyhjä lista / pyydä konteksti varovasti)
  - Tiukempi diffin erotus (```diff``` / fallback), diffin perusvalidointi ennen applya
  - Parempi retry-viesti mallille (virhe + otos tiedostosta tarvittaessa)
- [ ] **Hyväksyntäkriteerit**
  - Virheellinen/muotoilematon mallivastaus ei kaada ajoa hallitsemattomasti

**Tiedostot:** `src/coding_agent/core/engine.py`

### 3.3 Verkon ja rajapintojen kestävyys
- [ ] **Päivitä** `core/router.py` / provider
  - Timeout- ja yhteysvirheiden yhtenäinen käsittely
  - Järkevä backoff/retry tietyille virheille (ei pelkkä välitön ketjun loppu)

**Tiedostot:** `src/coding_agent/core/router.py`, `src/coding_agent/core/providers/openai_compat.py`

---

## Vaihe 4 — Konteksti ja laajempi projektituki

### 4.1 Monikielisempi projektikartta
- [ ] **Päivitä** `core/context.py`
  - Pythonille säilytä AST-kartta; muille tiedostoille lisää kevyt listaus/rakenneyhteenveto (polku, koko, mahdollinen otsikko/avaimet)
  - Konfiguroitavat ignore-säännöt ja tiedostokokorajat (vältä binääriä/suuria tiedostoja)

**Tiedostot:** `src/coding_agent/core/context.py`

### 4.2 Parempi tiedostovalinta
- [ ] **Päivitä** `core/engine.py` / `core/context.py`
  - Hyödynnä avainsanoja tehtävästä ja/tai `git_ops.grep_symbol`-tuloksia kontekstin täydentämiseen
  - Rajoita luettavien tiedostojen määrä/token-budjetti

**Tiedostot:** `src/coding_agent/core/engine.py`, `src/coding_agent/core/context.py`, `src/coding_agent/core/git_ops.py`

---

## Vaihe 5 — Testit ja laatu

### 5.1 Yksikkötestit
- [ ] **Lisää** `tests/test_context.py` (repo map, ignore, tiedoston luku, polkuturva)
- [ ] **Lisää** `tests/test_git_ops.py` (temp git repo: clean/status, apply_patch, diff, rollback)
- [ ] **Lisää** `tests/test_router.py` (ketju/fallback, puuttuva env, cooldown 429/5xx – mockattu HTTP)
- [ ] **Lisää** `tests/test_config.py` (validi/virheellinen config, oletukset)
- [ ] **Lisää** `tests/test_engine.py` (tapahtumavirta, planner-json, retry onnistuu/epäonnistuu – mock router+git)

**Tiedostot:** `tests/test_*.py`, tarvittaessa `tests/conftest.py`

### 5.2 Integraatio ja työkalut
- [ ] **Lisää** kevyt integraatiotesti: temp-repo + mock-mallivastaukset → onnistunut diff/apply
- [ ] **Lisää** `ruff`-konfiguraatio ja perus CI-ohje (valinnainen GitHub Actions paikallisen ajon lisäksi)

**Tiedostot:** `pyproject.toml` (tool.ruff/pytest), `.github/workflows/*` (valinnainen)

---

## Vaihe 6 — Käytettävyys ja laajennus

- [ ] **Reviewer-vaihe**: erillinen katselmointiaskel ennen applya/commitia (käytä `roles.reviewer`)
- [ ] **CLI-parannukset**: `--verbose`, lokitasot, diffin tallennus tiedostoon, parempi virhekoodien käyttö
- [ ] **Mallit/providerit**: lisää dokumentoidut esimerkit (Ollama, OpenRouter, muu OpenAI-compatible)
- [ ] **Arkkitehtuuridokumentti**: `docs/architecture.md` (tapahtumat, roolit, laajennuspisteet)

---

## Määritelmä “valmis” (ensimmäinen toimiva iteraatio)
- Projekti asentuu (`pip install -e .`) ja CLI käynnistyy.
- Konfiguraatio luetaan `config.toml`:sta ja ohjaa planner/coder-mallivalinnat.
- Agentti osaa analysoida pienen Python-repon, ehdottaa ja soveltaa yksinkertaisen muutoksen omaan haaraan.
- Perusyksikkötestit keskeisille moduuleille menevät läpi.

## Huomiot / riskit
- Mallien palauttama diff ei aina ole sovellettavissa → retry- ja kontekstistrategia kriittinen.
- API-avaimet ja salaisuudet: käytä vain env-muuttujia, älä kirjoita konfigiin.
- Python-only repomap rajoittaa hyötyä monikielisissä repoissa (ratkaistaan vaiheessa 4).