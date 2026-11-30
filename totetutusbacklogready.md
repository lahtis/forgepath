# forgepath – Toteutettu backlog

Siirretty `BACKLOG.md`:stä: valmiit toteutusosiot.

## Vaihe 1 — Perusta ja ajettavuus (MVP-runko)

### 1.1 Pakettirakenne ja asennus
- [x] **Lisää** `pyproject.toml`
  - Paketin nimi: `forgepath`
  - `requires-python >= 3.11`
  - Entry point: `forgepath = "forgepath.cli.main:main"`
  - Minimiriippuvuudet (alkuperäinen MVP): stdlib; myöhemmin lisätty `platformdirs`, `tomli-w` (konfiguraatio/XDG/kirjoitus)
  - Dev-extrat: `pytest`, `ruff`
- [x] **Lisää** Python-pakettitiedostot
  - `src/forgepath/__init__.py`
  - `src/forgepath/cli/__init__.py`
  - `src/forgepath/core/__init__.py`
  - `src/forgepath/core/providers/__init__.py`
- [x] **Yhtenäistä hakemistorakenne**
  - `src/forgepath/` → `src/forgepath/`
  - Importit päivitetty (`forgepath.core...` / suhteelliset importit)
- [x] **Hyväksyntäkriteerit**
  - Pakettirakenne ja `pyproject.toml` valmiina (`pip install -e .` / `forgepath --help` ympäristössä, jossa paketinhallinta on käytössä)
  - Lähdekoodi kääntyy: `PYTHONPATH=src python3 -m compileall -q src`

**Tiedostot:** `pyproject.toml`, `src/forgepath/**/__init__.py`, `src/forgepath/cli/main.py`, `src/forgepath/core/*.py`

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
- [x] **Lisää** `src/forgepath/core/config.py`
  - Lukee `config.toml` (`tomllib`)
  - Dataluokat: `ProviderConfig`, `AgentConfig` (providers, role_chains, cooldown_seconds)
  - Lataus `AgentConfig.load(...)` ja validointi
  - Selkeät virheilmoitukset puuttuville/virheellisille arvoille
- [x] **Päivitä** `config.toml` vastaamaan todellista skeemaa
  - `[providers.*]` + `[roles.*].chain` + `[agent].cooldown_seconds`

**Tiedostot:** `config.toml`, `src/forgepath/core/config.py`

### 2.2 CLI ja router käyttämään konfigia
- [x] **Päivitä** `cli/main.py`
  - `--config`-argumentti, oletus `./config.toml` tai `<repo>/config.toml`
  - Kovakoodatut endpointit poistettu, router rakennetaan konfigista
  - Selkeät virheilmoitukset repo-/config-virheissä
- [x] **Päivitä** `core/router.py`
  - `ModelRouter.from_config(config)` ja yhteensopivuus config-latauksen kanssa

**Tiedostot:** `src/forgepath/cli/main.py`, `src/forgepath/core/router.py`

### 2.3 Provider-abstraktio (kevyt)
- [x] **Lisää** `core/providers/openai_compat.py`
  - HTTP-kutsu/viestinmuodostus erotettu erilliseen funktioon
  - Router vastaa fallback/cooldown-logiikasta
- [x] **Hyväksyntäkriteerit**
  - Malli-/provider-valinnat tulevat `config.toml`:sta ilman koodimuutoksia

**Tiedostot:** `src/forgepath/core/providers/openai_compat.py`, `src/forgepath/core/router.py`

---

## Vaihe 3 — Luotettavuus ja turvallinen Git-työnkulku

### 3.1 Turvallisempi työskentelytapa
- [x] **Päivitä** `core/engine.py` + `core/git_ops.py`
  - Työhakemiston tila ja nykyinen haara ilmoitetaan ennen ajoa
  - Agenttihaara luodaan/vaihdetaaan automaattisesti ennen muutosten soveltamista (`agent/<timestamp>-...`), optio `--no-branch`
  - `git_ops`: apurit branch-nimen generointiin ja `ensure_agent_branch`
- [x] **Lisää** `--dry-run` / vahvistuspolku
  - `--dry-run` tuottaa suunnitelman ja ehdotetun diffin ilman haaraa tai applya

**Tiedostot:** `src/forgepath/core/engine.py`, `src/forgepath/core/git_ops.py`, `src/forgepath/cli/main.py`

### 3.2 Diffin ja suunnitelman virheenkestävyys
- [x] **Päivitä** `core/engine.py`
  - Planner-virhepolku turvallinen (`resp`-käsittely ja fallback)
  - Tiukempi diffin erotus ja perusvalidointi (unified diff -merkit) ennen applya/dry-run-tulosta
  - Parempi retry-viesti mallille (apply-virhe + ote luetusta kontekstista)
- [x] **Hyväksyntäkriteerit**
  - Virheellinen/muotoilematon mallivastaus käsitellään hallitusti (retry/virheilmoitus)

**Tiedostot:** `src/forgepath/core/engine.py`

### 3.3 Verkon ja rajapintojen kestävyys
- [x] **Päivitä** `core/router.py` / provider
  - Transientit verkko-/timeout-/yhteysvirheet ja viallinen JSON käsitellään provider-kutsussa
  - Järkevä backoff/retry samalle endpointille ennen fallbackia seuraavaan endpointiin

**Tiedostot:** `src/forgepath/core/router.py`, `src/forgepath/core/providers/openai_compat.py`

---

## Vaihe 4 — Konteksti ja laajempi projektituki

### 4.1 Monikielisempi projektikartta
- [x] **Päivitä/lisää** `_version.py` ja kytke se projektirakenteeseen
  - `src/forgepath/_version.py` lisätty, `__init__` ja `pyproject.toml` käyttävät sitä version lähteenä
- [x] **Päivitä** `core/context.py`
  - Pythonille säilytetty AST-kartta; muille tiedostoille lisätty kevyt listaus/yhteenveto (polku, koko, vihje)
  - Ignore-säännöt ja tiedostokokorajat (binääri-/suuret tiedostot ohitetaan tai merkitään)

**Tiedostot:** `src/forgepath/_version.py`, `src/forgepath/__init__.py`, `pyproject.toml`, `src/forgepath/core/context.py`

### 4.2 Parempi tiedostovalinta
- [x] **Päivitä** `core/engine.py` / `core/context.py`
  - Tehtävän avainsanat ja `git_ops.grep_symbol` -tulokset täydentävät plannerin valitsemia tiedostoja
  - Luettavien tiedostojen määrä ja kontekstin koko rajattu (max tiedostot/merkit)

**Tiedostot:** `src/forgepath/core/engine.py`, `src/forgepath/core/context.py`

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
- [x] **Arkkitehtuuridokumentti**: `docs/fi/arkkitehtuuri.md` (tapahtumat, roolit, laajennuspisteet; vanha `docs/architecture.md` stub)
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

**Tiedostot:** `src/forgepath/core/utils/*`, `src/forgepath/core/providers/openai_compat.py`, `src/forgepath/core/errors/*`, `src/forgepath/core/router.py`, `src/forgepath/cli/main.py`, `tests/test_errors.py`, `AGENTS.md`

---

## Siftcode-analyysin pohjalta: suunnitelma (konfiguraatio, CLI, promptit)

**Lähdeanalyysi:** `/home/lahtis/koodi/repo/siftcode/` (luettu paikallisesti).  
**Tavoite:** parantaa `forgepath`in ylläpidettävyyttä ja konfiguroitavuutta ottamalla mallia Siftcoden rakenteista, mutta **rajaamalla** ominaisuudet tämän projektin tarpeisiin (ei Siftcoden analyysi-/projektirekisteridomainia: ei `projects add/list/show/delete`, ei mallivaihe-/spec/guiden generointia).

### Lukitut päätökset
- [x] **Konfigitiedoston nimi ja polut:** oletuksena säilyy `config.toml` (taaksepäinyhteensopivuus nykyiseen koodiin/testeihin). Lisätään XDG-globaali konfiguraatio: `platformdirs.user_config_dir("forgepath") / config.toml`.
- [x] **Prioriteetti ja semantiikka:** **replace**-prioriteetti (ei automaattista mergeä/”haamuasetuksia”). Järjestys: eksplisiittinen `--config` → paikallinen/repo-konfigi (`config.toml`, nykyinen resoluutiologiikka säilyttäen) → globaali XDG `config.toml`. Ensimmäinen löytyvä/valittu lähde määrittää käytetyn konfiguraation.
- [x] **Scope nyt:** vaihe 1 = vakaa **luku, resoluutio ja validointi** (`config.toml` + XDG-fallback). Vaihe 2 = kirjoitustuki ja hallintakomennot (`tomli_w`, `config init/show/path/validate`) vasta kun luku/resoluutio on testattu.
- [x] **Profiilit/presetit:** ei nyt. Pidetään ydin kevyenä (nykyiset `providers`/`roles`/`agent` riittävät).

### Havainnot Siftcodesta (sovellettavat periaatteet)
- **Konfiguraatio (`core/config.py`)**: XDG-polut `platformdirs`illa (`user_config_dir`/`user_cache_dir`), selkeät vakiot (`APP_NAME`, `CONFIG_DIR`, `CACHE_DIR`), dataclass-mallit + `validate()` + `from_dict`/`to_dict`, TOML-luku (`tomllib`) ja -kirjoitus (`tomli_w`), eksplisiittinen virheenkäsittely.
- **CLI-rakenne (`cli/`)**: vastuunjako `_parser.py` (`build_parser`, `main`, dispatch `args.func`), `_helpers.py` (lokitus, resoluutio, validaattorit kuten `_positive_int`, yhteiset apurit), komento-/toimintomoduulit erillään, ohut `cli/__init__.py` re-exporteilla ja `__all__`.
- **Promptit (`core/prompts.py`)**: kaikki mallipromptit keskitettyinä, `str.format()`-pohjat, selkeät system/user-vakiot, `PROMPT_VERSION`.
- **Apurit (`core/utils/safe_*`)**: eriytetyt turvalliset HTTP-polut sisäisille/ulkoisille kutsuille (jo sovitettu osin `forgepath`iin).

### A. Konfiguraation modernisointi (ensisijainen)
- [x] **Vaihe A1 — Polut, resoluutio ja luku (`core/config.py`)**
  - Lisätty `platformdirs`-riippuvuus (ja fallback XDG-polun muodostukseen), globaali polku `~/.config/forgepath/config.toml`, yhtenäinen resolveri + lähteen raportointi.
  - Toteutettu lukittu **replace**-prioriteetti: `--config` → paikallinen `./config.toml` → `<repo>/config.toml` → globaali XDG `config.toml`.
  - Säilytetty taaksepäinyhteensopivuus: nykyinen skeema, `--config`-käyttö, oletuspolut ja virhekäyttäytyminen/exit-koodi 2 konfigivirheissä.
- [x] **Vaihe A1 — Malli ja validointi**
  - Laajennettu dataclassit `to_dict()`/`from_dict()`-metodeilla ja säilytetty tiukka validointi nykyiselle skeemalle (laajennuskelpoinen pohja).
- [x] **Vaihe A2 — Kirjoitustuki ja `config`-komennot (A1:n jälkeen)**
  - Lisätty `tomli-w` (ja fallback-kirjoitin yksinkertaiselle skeemalle) sekä `write_config_file`/oletuskonfigipohja.
  - Toteutettu `config init` (globaali/repo/polku, `--force`), `config show` (effective config, salaisuudet/API-avaimet peitettynä, env-viittaukset näkyvissä), `config path`, `config validate`.
  - Ei projektikohtaista “project registry” -tallennusta kuten Siftcodessa.
- [x] **Integraatio**
  - `cli` ja ajopolku käyttävät samaa `core.config`-loaderia/resolveria (`resolve_config_path` + `AgentConfig.load`), `router` saa konfiguroidun `AgentConfig`in; virheilmoitukset/exit-koodit säilyvät selkeinä.

### B. CLI:n modulointi (Siftcode-henkinen, kevyesti)
- [x] **Paketointi (vaiheittain, `config`-komentojen yhteydessä)**
  - `src/forgepath/cli/__init__.py`: re-export (`main`, `build_parser`), `__all__`.
  - `src/forgepath/cli/_parser.py`: `build_parser()` ja `main(argv=None)` (dispatch: `config`-alipuu tai legacy-ajo).
  - `src/forgepath/cli/_helpers.py`: yhteiset apurit (lokitus, event/exit-apurit).
  - `src/forgepath/cli/_run.py`: nykyinen ajo (`prompt`, `--repo`, `--config`, `--dry-run`, `--no-branch`, `--verbose`, `--save-diff`, `--json`) erillään parserista.
  - `src/forgepath/cli/_config.py`: `config init/show/path/validate`.
  - `src/forgepath/cli/main.py`: yhteensopivuus-shim (`build_parser`/`main`, `python -m forgepath.cli.main`).
- [x] **Yhteensopivuus**
  - Säilytetty entrypoint `forgepath = forgepath.cli.main:main` ja `python -m forgepath.cli.main`.
  - Säilytetty nykyiset ajoliput, `--json`-eventtimuoto (JSONL) ja poistumiskoodit (`0/2/3/4/130`).
- [x] **Rajaus:** ei Siftcoden `hardware/models/cache/projects/analyze`-komentoja.

### C. Prompttien keskittäminen
- [x] **Lisää `src/forgepath/core/prompts.py`**
  - Siirretty `core/engine.py`:n planner/coder/reviewer -system/user-promptit ja retry-ohjeet nimetyiksi vakioiksi/pohjiksi (`str.format()`), englanniksi.
  - Lisätty kevyt `PROMPT_VERSION` ja `__all__`.
- [x] **Refaktoroi `core/engine.py`** käyttämään `prompts.py`:tä ilman toiminnallista muutosta (roolit, eventit, dry-run/apply/reviewer-logiikka säilyvät).

### Ehdotettu toteutusjärjestys
1. **Config A1 (nyt):** `platformdirs` + XDG-polut, replace-resolveri, `to_dict/from_dict` + validointi, taaksepäinyhteensopivuus ja testit.
2. **Promptit:** `core/prompts.py` + `engine.py`-refaktorointi (pieni, erillinen muutos).
3. **CLI-modulointi + Config A2:** paketoi CLI Siftcode-henkisesti ja lisää `config init/show/path/validate` + `tomli_w`, kun A1 on vakaa.
4. **Dokumentaatio ja laatu:** päivitä `README.md`, `AGENTS.md`, `docs/fi/arkkitehtuuri.md`, `pyproject.toml` (riippuvuudet) ja testit (config-resoluutio/validointi/round-trip, CLI-parseri/alikomennot, yhteensopivuus).

### Hyväksyntäkriteerit (suunnitelman mukaiselle iteraatiolle)
- Konfigi ratkeaa lukitussa järjestyksessä (`--config` → paikallinen `config.toml` → globaali XDG `config.toml`), replace-semantiikalla; virhetilanteet ovat selkeitä ja exit-koodit säilyvät.
- `--config`, nykyiset ajoliput, `--json`-eventit ja oletuskäyttäytyminen toimivat taaksepäinyhteensopivasti.
- Promptit ovat keskitettyinä eikä agentin rooli-/retry-käyttäytyminen muutu tahattomasti.
- `PYTHONPATH=src python3 -m pytest -q` ja olemassa olevat testit pysyvät vihreinä (uudet testit lisätään muutosten mukaan).

---

## Tila

- [x] **Vaihe 1 toteutettu** (perusta ja ajettavuus) — branch `feat/phase1-2-foundation`, commit `06c82bf`
- [x] **Vaihe 2 toteutettu** (konfiguraation yhtenäistäminen) — commit `06c82bf`
- [x] **Vaihe 3 toteutettu** (luotettavuus ja turvallinen Git-työnkulku)
- [x] **Vaihe 4 toteutettu** (konteksti ja laajempi projektituki)
- [x] **Vaihe 5 toteutettu** (testit ja laatu)
- [x] **Vaihe 6 toteutettu** (käytettävyys ja laajennus)
- [x] **Jatkokehitys toteutettu** (turvalliset HTTP-apurit, virhenormalisointi ja lisätestit)
- [x] **HTTP-virheiden reititys viimeistelty** (`402`, tarjoajien JSON-alakoodit, `Retry-After`, solmupoolin katkaisija ja jäljitysloki). [Virhekoodit ja reititys](docs/fi/virhekoodit-ja-reititys.md)
- [x] **Agentti-/automaatioapuja lisätty** (`AGENTS.md`, `--json` event-tulostus CLI:hin)
- [x] **Ajolippujen käyttöohje täsmennetty.** Jokaiselle ajolipulle on kuvaus ja käyttötarkoitus. Esimerkit näyttävät muutoksen esikatselun, tallennuksen ja hyväksynnän. [CLI-liput](docs/fi/kaytto.md#cli-liput)
- [x] **Diff-ajon toimintakaavio lisätty käyttöohjeeseen.** Markdownissa muokattava Mermaid-kaavio näyttää esikatselun, hyväksynnän, soveltamisen ja virheestä toipumisen. [Diff-ajon kulku](docs/fi/kaytto.md#miten-diff-ajo-toimii)
- [x] `AGENTS.md` ohjeistaa päivittämään changelogin ja backlogin jokaisen toteutetun muutoksen yhteydessä sekä dokumentaation tarvittaessa.
- [x] `AGENTS.md` ohjeistaa tekemään tarkistetusta työstä paikallisen commitin, johon sisältyvät myös dokumentaatiomuutokset.
- [x] `AGENTS.md` sisältää versionointimuistutuksen: SemVer `0.x.y` patch-bump harkintaan, kun `Unreleased` on kertynyt riittävästi; julkaisupäivä CHANGELOG-otsikkoon `## [x.y.z] - YYYY-MM-DD`, ei versionumeroon.
- [x] Paikallisen Ollaman pyyntöaikaraja on 300 sekuntia repon asetuksissa ja `config init` -komennon luomassa asetuksessa. [Ollama](docs/fi/providerit/ollama.md)
- [x] Paikallisen inferenssin yhteensopivuustesti tunnistaa sallitut paikallis- ja LAN-osoitteet asetuksista ja testaa jokaisen tarjoajan omalla nimellään. [Testiohje](docs/fi/konfiguraatio.md#yhteensopivuuden-tarkistus)
- [x] Puuttuva tai virheellinen inferenssitestien asetustiedosto näkyy live-testin virheenä. Simuloidut testit ajetaan silti. [Testiohje](docs/fi/konfiguraatio.md#yhteensopivuuden-tarkistus)
- [x] Inferenssipalvelinten ohjeessa valitaan tai luodaan asetustiedosto ennen tarkistuksia, ja samaa polkua käytetään kaikissa komennoissa. [Asetustiedoston valinta](docs/fi/konfiguraatio.md#valitse-asetustiedosto)
- [x] Erillinen inferenssitestiasetus aloitetaan yhdellä Ollama-tarjoajalla. Ohje kertoo, miten muut palvelimet lisätään ja miten yhteysvirheet selvitetään. [Testiohje](docs/fi/konfiguraatio.md#yhteensopivuuden-tarkistus)
- [x] Mallilistavastauksen lukuraja on tarjoajakohtainen komennoissa `providers check` ja `providers sync`. [Tarjoajan asetukset](docs/fi/konfiguraatio.md#provider)
- [x] Repon juuressa oleva paikallinen `inference.toml` ohitetaan Gitissä. [Asetustiedoston valinta](docs/fi/konfiguraatio.md#valitse-asetustiedosto)
- [x] Reviewer tarkistaa tehtävän vaatimukset ehdotetusta lopputuloksesta, Coder arvioi palautteen ennen korjausta ja valinnainen Tester testaa ehdotetun version väliaikaisessa kopiossa. [Käyttöönotto ja `greet`-perustesti](docs/fi/kaytto.md#testaa-ja-katselmoi-ehdotettu-muutos)
- [x] Benchmarkin käynnistysskripti varaa seuraavan numeroidun tuloshakemiston ja ajaa vertailun sekä analyysin. Ohje kattaa asetustiedoston valinnan, tuloshakemiston sisällön ja raportin tulkinnan. [Benchmark-ohje](benchmarks/demo-compare/README.md)
- [x] Diff/edit-benchmark ajaa jokaisen tehtävän väliaikaisessa Git-kopiossa. Paketoidun demon lähtöversio tallennetaan raportointia varten. [Benchmark-ohje](benchmarks/demo-compare/README.md)
- [x] Coding-agentin lähdekoodipaketti sisältää diff/edit-benchmarkin `demo-compare`-lähtöaineiston ja `agent-compare-tools`-repon ajo- ja analyysiskriptit sekä kuuden tehtävän listan. [demo-compare-benchmark](benchmarks/demo-compare/README.md)
- [x] Planner saa validointivirheen palautteena ja korjausyritysten määrä on säädettävissä sekä engine- että orkestroidussa ajossa. Ajo päättyy ennen coder-vaihetta, jos suunnitelma jää kelvottomaksi. [Agent-asetukset](docs/fi/konfiguraatio.md#agent-asetukset)
- [x] Suomenkieliset käyttöönotto-ohjeet kaikille yhdeksälle repon asetuksissa ja esimerkeissä nimetylle mallipalvelulle. [Mallipalvelut](docs/fi/providerit/README.md)
- [x] Mistral AI:n Studio-avaimen, kiintiöiden, virheiden ja oman provider-määrityksen käyttöohje. [Mistral AI](docs/fi/providerit/mistral.md)
- [x] Mistral AI:n vastausten ja virheiden alakoodien käsittely, kiintiöikkunat sekä kapasiteetin ja kiintiövirheiden erottelu reitityksessä ja jäljityksessä. [Toteutussuunnitelma](docs/suunnitelmat/mistral-provider.md)
**Huom:** Vaiheet 1–6 toteutettu. Lisäksi HTTP-kutsut ja virheenkäsittely kovennettu (safe HTTP utils, `core/errors`/`ErrorParser`, router-integraatio), testikattavuutta laajennettu, lisätty agentti-/automaatioapuja sekä toteutettu Siftcode-pohjainen konfiguraatio/CLI/promptti-työ (A1/A2, integraatio, B, C). Runtime-riippuvuudet: `platformdirs`, `tomli-w` (kirjoitus/konfigihallinta).
### Katselmoinnissa toteutetut korjaukset (2026-11-27)

- [x] LSP:n aikakatkaisu ja prosessin sulkeminen. UTF-16-sijainnit, rivinvaihtojen säilytys ja monen tiedoston muokkausten palautus kirjoitusvirheessä.
- [x] LSP-protokollatestin palvelin toimii ilman aliprosessin `PYTHONPATH`-asetusta.
- [x] `git_blame`-riviväli, Git-palautuksen linkit ja käyttöoikeudet sekä edit-moodin diff ilman tiedoston viimeistä rivinvaihtoa.
- [x] Pythonin AST-välimuistin jakaminen, Tree-sitterin päällekkäisten lohkojen karsinta, tiedostokontekstin merkkiraja ja repon ulkopuolisten linkkien ohitus kartassa ja indeksissä.
- [x] Mallitilastojen rinnakkaiskirjoitus SQLiteen ja muiden TOML-asetusten säilytys `providers sync --apply` -komennolla.
- [x] JSON-vastausten jäsennysrajojen käsittely, jäljityksen tokenmäärät ja komentojen osittaisen tulosteen säilytys aikakatkaisussa.
- [x] Kaikkien valinnaisten riippuvuusryhmien asennusohje yhdellä komennolla. [Asennus](docs/fi/aloitus.md#asennus)

Testiajoissa läpäistiin **476 testiä** sekä järjestelmä-Pythonilla että virtuaaliympäristössä. Viisi testiä ohitettiin, neljä ilman live-inferenssin testiasetuksia ja yksi puuttuvan Jedin vuoksi.

**Viimeaikaiset turvallisuuskorjaukset (2026-11-23):**
- [x] **Context-polkurajaus:** `context.read_files_for_context`/`select_files_for_task` käyttävät `Path.is_relative_to`-tarkistusta (ei merkkijono-prefixiä); sibling/`..`/symlink-escape -regressiotestit lisätty context- ja builtin read/write/edit/list_dir -poluille. Grep-fallback ja semantic search -skannaus ohittavat repo-juuren ulkopuolelle resolveutuvat polut.
- [x] **Scoped rollback agentin muutoksiin:** `GitRepo.snapshot_paths/rollback_paths` palauttaa vain agentin koskemat polut ja poistaa agentin luomat uudet tiedostot; ei enää `git checkout -- .` -kokonaisrollbackia apply-virheessä. Edit-snapshot otetaan validointibasemäärästä. Testit: käyttäjän likaiset tracked-muutokset säilyvät, agentin untracked poistuu.
- [x] **Exec-policy/config gate (lyhyt aikaväli, osa 1):** `run_shell` oletuksena pois (`[tools.exec] enabled=false`), rekisteröinti vain opt-inina; docstringit/dokumentaatio päivitetty (“best-effort guardrail, ei turvallisuusraja, ei sandboxia”). Konfigi, to_dict/default/init ja testit päivitetty.
- [x] **Exec allowlist + env-siivous + audit (lyhyt aikaväli, osa 2):** `tools.exec` tukee `mode=allowlist|restricted-shell`, `timeout_max`, `env_allowlist`, `commands` (täsmä-argv). Allowlist-moodissa `run_shell` vaatii `argv`, ajaa `shell=False`, tarkistaa allowlistin, rajoittaa timeoutin ja siivoaa envin. Audit/trace-detailiin policy+argv. Testit lisätty.
- [x] **Runner-abstraktio + OCI sandbox opt-in (keskipitkä, osa 3):** `ExecSpec`/`ExecRunner`-rajapinta, `LocalRunner` ja `OciRunner` toteutettu. `[tools.exec].runner="local|oci"`, `oci_executable` (docker oletus, podman tuettu), image/network/read-only/memory/cpu/pids/extra args -config. Repo mount `/work`, cwd-escape esto, env-allowlist `-e`, `--network none` oletus, read-only rootfs + `/tmp` tmpfs. `run_shell` käyttää runneria; audit sisältää `runner`. Testit: config roundtrip/validointi, runner-valinta, OCI-komennon muodostus (mock), puuttuva executable, optional Docker/Podman smoke.
