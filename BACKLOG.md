# forgepath – Toteutusbacklog

Tavoite: tehdä projektista asennettava, konfiguroitava ja luotettavasti ajettava paikallinen Git-koodausagentti.

Suuntalinja ja visio: [docs/direction.md](docs/direction.md).

## Kehityssuunnitelmat

- [Tarjoajakohtaiset pyyntöparametrit ja virheluokittelu](docs/suunnitelmat/provider-extra-body-ja-fallback.md)
- [Inferenssipalvelimien yhteensopivuus ja arviointi](docs/suunnitelmat/provider-interoperability-and-evaluation.md)
- [Mistral AI:n provider-integraatio](docs/suunnitelmat/mistral-provider.md)
- [Valinnainen MCP-integraatio ja projektimuisti](docs/suunnitelmat/mcp-integraatio.md)
- [Pythonin riippuvuusgraafi ja JSON-vienti](#pythonin-riippuvuusgraafi-ja-json-vienti)
- [Ajojen jäljitettävyys, benchmark ja jatkaminen](#ajojen-jäljitettävyys-benchmark-ja-jatkaminen)

[Suunnitelmahakemiston sisällysluettelo](docs/suunnitelmat/README.md).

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
- [ ] Mistral AI:n live-varmennus Studio-avaimella ja toistettava reititysvertailu oman työtilan kiintiöhavainnoilla. [Live-testiohje](docs/fi/providerit/mistral.md#kiintiöt-ja-kulutusrajat)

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
- [ ] **bwrap sandbox runner (myöhempi opt-in):** kevyt Linux-sandbox vaihtoehto OCI:lle; oma profiili/mount/policy, sama `ExecRunner`-rajapinta.
- [ ] **Oletus sandbox valittuihin rooleihin/CI + local-restricted-shellin karsiminen (myöhempi):** kun sandbox-runner on vakaa, tee siitä oletus CI:lle ja valituille rooleille/työkaluille; pidä `local`/`restricted-shell` vain eksplisiittisenä opt-inina luotetuille ympäristöille. **Ei vielä nyt:** vaatii vakaat runnerit, migraatiopolun ja käyttäjäkonfigien yhteensopivuuden.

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

## Tiedonhaku ja työkalupolitiikka (harness-laajennus)

Tavoite: parantaa agentin päätöksentekoa ja luotettavuutta määrittelemällä selkeä tiedonlähteiden prioriteetti, työkalujen valintapolitiikka ja turvalliset suoritusrajat (agent harness -ajattelu: reititys, työkalut, konteksti/haku, orkestrointi, guardrailit).

### 1. Tiedonlähteiden prioriteetti

- [x] **1.1 Oma koodikanta (ensisijainen)** *(perustoteutus, laajennettavissa)*
  - [x] Hyödynnetään repo map + tiedostovalintaa, tekstihaku (`grep`), symbolit (AST/`python_symbols`) ja rajattu tiedostojen luku/kirjoitus. Lisätty valinnainen tree-sitter-pohjainen chunkkaus/symbolierottelu (`core/tree_sitter_intel.py`, käytössä indeksoinnissa kun saatavilla) ja valinnainen LSP-työkaluintegraatio (`lsp_workspace_symbols`, `FORGEPATH_LSP_COMMAND` / `FORGEPATH_LSP_LANGUAGE`, stdio JSON-RPC).
  - [x] Lisätty varsinainen paikallinen vektoripohjainen semanttinen haku/indeksi (`core/semantic_index.py`): SQLite-indeksi + deterministiset paikalliset hashing-embeddingit, `semantic_index_build` ja `semantic_search` (mode `auto|vector|lexical`, fallback leksikaaliseen/AST-hakuun). Tuloksissa polku/rivialue/metadata.
  - [x] Git-historia kontekstina ja työkaluina: `git_log`, `git_blame`, `git log -S`/polkuhistoria ja commit-viestit käytettävissä (`repo_evidence` + builtin-työkalut), rajatusti.
- [~] **1.2 Dokumentaatio (kohdennettu, versiotarkka)**
  - [x] Lisätty `fetch_docs` (rekisteripohjainen, versiotieto/freshness/source-priority-metatieto) ja prompt/työkaluohjaus versiotietoiseen käyttöön ennen web-hakua.
  - [ ] Erillinen MCP/Context7-tyylinen docs-palveluintegraatio ja paikallinen docs-cache/scrape (esim. viralliset docsit + `pip show`/`npm view`) laajempana ratkaisuna.
  - [x] Docs/pakettituloksiin merkitty versio, tuoreus ja lähde/varoitukset vanhentumisesta.
- [~] **1.3 Pakettirekisterit**
  - [x] `package_info` hakee versiot/riippuvuudet/metatiedot suoraan rekisteri-API:sta (PyPI, npm, crates.io) ennen yleistä web-hakua.
  - [ ] Laajennus muihin ekosysteemeihin (esim. Maven jne.) ja syvempi julkaisu-/yhteensopivuusanalyysi.
  - [x] Vähennetään virheellisiä oletuksia paketeista rekisterivarmistuksella ja versio/freshness-metatiedolla.
- [~] **1.4 Ulkoinen verkkohaku (viimeinen keino)**
  - [x] `web_search` rajattu opt-in/konfiguroituun käyttöön ja ohjattu virheilmoitus/issue/esimerkki-tapauksiin (last-resort), freshness/source-priority-metatiedolla.
  - [ ] Erillinen hallittu GitHub-koodihaku (token/rate limit/rajaukset).
  - [x] Tiukennettu rajoituksia: ei repo-spesifisille poluille/koodikyselyille tai salaisuusmaiselle sisällölle; policy-viestit palautetaan.

### 2. Käytännön arkkitehtuuri- ja ohjausperiaatteet

- [x] **Eksplisiittinen reititys ja työkalukuvaukset**
  - Promptit ja tool-loop ohjaavat eksplisiittiseen prioriteettiin: oma koodi → git-historia → versiodocs → paketit → web (last-resort).
  - Työkaluspesifikaatioihin lisätty reititysmetatieto (`priority_group`, `source_type`, `use_when`) ja kuvauksia tarkennettu valinnan ohjaamiseksi (ei pelkkä lista).
- [x] **Freshness/luotettavuusmetatieto**
  - [x] Työkalutuloksiin lisätty/standardisoitu metatietoja (esim. `source_priority`, `freshness`, `version`, `status`, `backend`, lähdehuomiot, varoitukset) ja engine lisää tool-loopissa tulosmetarivin sekä yhtenäisen tiivistyksen/trunkkauksen.
  - [x] Lisätty lähdekohtainen (heuristinen) luottamuspisteytys ja epävarmuusmeta (`reliability`, `confidence`, `stale_risk`, `reliability_warnings`) sekä automaattinen vanhentuneisuuden/kontekstiristiriitojen käsittely (esim. yankattu/versioimaton tieto, versioristiriidat havaintojen välillä, web+repo-ristiriitahuomiot) tool-loopin havaintoseurantaan/scratchpadiin.
- [~] **LSP ja staattiset analyysit työkaluna**
  - [x] LSP-integraatiota syvennetty (valinnainen stdio-palvelin, `FORGEPATH_LSP_COMMAND`): `lsp_workspace_symbols`, `lsp_definition`, `lsp_references`, `lsp_hover`, `lsp_diagnostics`, `lsp_code_actions`, `lsp_rename` sekä turvallinen repo-rajattu `lsp_apply_workspace_edit` (WorkspaceEdit-haku/sovelluspolku mutaatiotyökalusäännöillä, estetty dry-runissa). `SimpleLspClient` kerää `publishDiagnostics`-notifikaatioita ja tukee codeAction/rename-pyyntöjä.
  - [x] Laajennettu paikallisia staattisia analyysi-/validointihavaintoja (best-effort): `python_validate`, `run_tests`, `run_linter`, `run_typecheck`, `run_tsc`, `run_eslint` (ympäristöriippuvainen saatavuus).
  - [ ] Syvempi diagnostinen LSP-tuki ja agenttikoordinaatio (esim. server-pyyntöjen täysi käsittely, monimutkaisemmat `documentChanges`/resurssioperaatiot, laajempi tsserver-/kielipalvelinkohtainen integraatio).
- [x] **Tulosten rajaus ja kontekstibudjetti**
  - [x] Tool-tulokset tiivistetään/rajataan (`core/tools/result.py`, engine) head/tail-trunkkauksella ja metatiedon säilytyksellä; tool-loop käyttää vaiheittain ja token-arvioon perustuvaa tulos-/kontekstibudjetointia.
  - [x] Scratchpad-muisti on relevance-priorisoitu ja pysyvämpi pitkissä sessioissa (deduplikaatio, tärkeiden havaintojen/faktojen/ristiriitojen säilytys, kompaktin muistin syöttö ja viestihistorian tiivistys budjetin puitteissa).

### 3. Turvallisuus ja suoritusrajat (kriittinen)

- [~] **Kirjoitusoikeudet ja komentoajon hallinta**
  - [x] Peruskomentojen blocklist ja suoritusrajat toteutettu (`core/tools/exec.py`: mm. `rm -rf /`, `curl|wget|sh`, `git push --force/-f`, `sudo`, fork bomb -kuvioita; timeout, `stdin=DEVNULL`, tulosteiden rajaus/tiivistys). Työkalut ajetaan repo-kontekstissa ja mutaatiotyökalut estetty dry-run/tool-loop -rajoituksin.
  - [ ] Oletuksena eristetty suoritusympäristö/hiekkalaatikko (esim. erillinen työhakemisto, mahdollisesti Docker/bwrap) työkaluille ja testeille.
  - [ ] Laajemmat/konfiguroitavat allow/deny-listat ja työkalukohtainen verkko- ja tiedostojärjestelmäpääsyn rajaus.
- [~] **Muutosten hyväksyntä ennen persistointia**
  - [x] `--dry-run` tuottaa suunnitelman/ehdotetun diffin ilman haaraa tai applya; `--save-diff` mahdollistaa diffin tarkastelun/tallennuksen; oletuksena muutokset kohdistuvat agenttihaaraan (ei suora commitointi).
  - [x] Opt-in audit-loki (JSONL) lisätty (`core/audit.py`): tallentaa työkalukutsut (keskitetysti `ToolRegistry.execute`) sekä git-haara/apply-tapahtumat (engine/orchestrator) redaktoiduilla argumenttiyhteenvedoilla ja request-id:llä. Käyttöönotto `--audit-log` tai `agent.audit_log` / `FORGEPATH_AUDIT_LOG`. Orkestroinnin `git apply --check` -epäonnistumiset kirjataan per yritys `apply_check`-tapahtumina (`patch_check_failed`, virhe/yritys/diff-polut) ja edit-moodin validointi/sovellus `edit_check`/`edit_apply`-tapahtumina.
  - [x] Opt-in interaktiivinen hyväksyntä ennen applya (`--confirm`, interaktiivinen terminaali, ei yhdistelmässä `--json`in kanssa; `--dry-run` ohittaa promptin): hyväksytty → apply + audit `outcome=success`, hylätty → ei applya + audit `outcome=skipped` (diff/engine/orchestrator-polut).
  - [ ] Kattavampi auditointi kaikista relevanteista toiminnoista/lähteistä (mukaan lukien laajempi konteksti ja yhtenäinen tapahtumamalli).
- [~] **Syötteiden ja työkalukutsujen validointi**
  - [x] Keskitetty työkaluargumenttien perusvalidointi lisätty (`core/tools/validation.py`, `ToolRegistry.execute`/`Tool.validate`): argumenttityyppi- ja kokorajoja sekä repo-juureen sidottu polkuturva (esim. `path`/`cwd`/`paths`) ennen suoritusta; tool-loop käyttää keskitettyä suoritusta. Työkalukohtaiset tarkistukset (esim. builtin/LSP-polkuvalidointi, safe HTTP -rajat) säilyvät.
  - [x] Prompt-injektioriskiä pienennetty erottamalla data ja ohjeet: promptit ja tool-loopin konteksti merkitsevät haetun/repo-/tiedosto-/työkaludatan eksplisiittisesti dataksi (`retrieved_data`/DATA, ei ohjeita).
  - [ ] Syvempi skeemavalidointi (työkalukohtaiset argumenttiskeemat/tarkemmat tyypit), laajempi untrusted-input -käsittely ja kattavampi prompt-injektio-/data-exfiltration -hardening eri lähteille.

### 4. Ehdotettu etenemisjärjestys
1. Prompt-/politiikkakerros: lähdeprioriteetti, freshness-meta ja rajoitussäännöt (kevyt, nopea vaikutus).
2. Koodikannan syvennys: git-historia-apurit ja symboli-/LSP-haku mahdollisuuksien mukaan.
3. Validointityökalut: test/lint/typecheck-ajot agentin havaintoina.
4. Docs/pakettirekisteri-integraatiot (versiotarkat, rajatut).
5. Semanttinen koodihaku ja valinnainen kohdennettu web-haku.
6. Hiekkalaatikko ja tiukemmat allow/deny-/auditointikäytännöt.

### 5. Ehdotettu työkalupakki (luonnos, harness-laajennusta varten)

Suunnitteluperiaate: työkalukuvaukset ohjaavat reititystä (malli valitsee työkalun kuvauksen perusteella). Prioriteetti ja käyttötarkoitus pitää näkyä kuvauksissa/skeemassa.

- [ ] **5.1 Työkalurajapinta (ehdotus)**
  - **Tiedostot:** `read_file(path, start_line?, end_line?)` (rivinumerot), `write_file(path, content)` (uusi/korvaa kokonaan), `edit_file(path, old_string, new_string)` (yksilöllinen korvaus, ensisijainen muokkauksiin), `list_dir(path=".")`.
  - **Haku:** `grep(pattern, path=".", glob=None)` (ripgrep/tekstihaku), `glob_files(pattern)` (nimihaku), `semantic_search(query, top_k=10)` (koodikannan semanttinen haku: “mihin liittyy”).
  - **Git:** `git_status()`, `git_diff(path=None)` (ennen/jälkeen muutoksia), `git_log(path=None, n=10)`, `git_show(rev)` (muutoksen syy/historia).
  - **Suoritus (hiekkalaatikossa):** `run_shell(command, cwd=".", timeout=30)` (testit/lint/build, ei tiedostolukuun), `run_tests(path=None)` (tiivistetty tulos), `run_linter(path)` (esim. ruff+mypy, tiivis).
  - **Riippuvuudet:** `package_info(name, ecosystem="pypi")` (versio/riippuvuudet/julkaisu, ennen importteja/API-käyttöä).
  - **Dokumentaatio:** `fetch_docs(library, version=None)` (versiotarkka docs/MCP-lähde).
  - **Web (viimeinen keino):** `web_search(query, max_results=5)` (vain virheet/issues/tuntemattomat kirjastot; ei repo-spesifistä hakua).
- [ ] **5.2 Työkalujen rekisteröinti ja skeemagenerointi**
  - Yhtenäinen `Tool`-rakenne (nimi, kuvaus, funktio, parametriskeema), esim. `Tool.from_func(...)` + introspektio/docstring → automaattinen skeema (OpenAI/Anthropic/Gemini) ilman duplikaatiota.
  - Keskitetty rekisteri helpottaa reititystä, provider-vaihtoa ja käyttöoikeuspolitiikkoja.
- [ ] **5.3 Suoritusympäristö ja komentoturva**
  - `run_*`-työkalut eristetysti (kevyt: rajoitettu aliprosessi/cwd, vahvempi: Docker/bwrap/firejail).
  - Minimifiltteri (blocklist) selville vahingoille (esim. `rm -rf /`, `curl | sh`, `git push --force`, `sudo`, fork bomb) — **ei korvaa sandboxia**.
  - Selkeät allow/deny-säännöt, aikakatkaisut ja tulosteiden rajaus.
- [ ] **5.4 Kontekstin hallinta**
  - Tiivistä `run_shell`/`run_tests`-tulosteet (esim. häntä + virhetiivistelmä) kontekstibudjetin säästämiseksi.
  - Suosi `edit_file`/diff-pohjaista muokkausta kokonaisten tiedostojen uudelleenkirjoituksen sijaan.
  - Harkitse “scratchpad”-muistiota havaintojen kirjaamiseen pitkissä sessioissa.
- [ ] **5.5 Navigaatio ja koodianalyysi (Python `ast` / täydennykset)**
  - **`ast` (kevyt perusta, stdlib):** symbolilistaus (funktiot/luokat/metodit, docstringit, dekorattorit, rivinumerot), syntaksin esivalidointi (`ast.parse`), importti- ja kutsuhierarkia-analyysi samassa tiedostossa, rakenteellinen muokkaus (`ast.unparse`, Python 3.9+), turvalliset staattiset tarkistukset ilman koodin ajoa.
    - Esimerkkityökalu: `list_symbols(path)` → `{name, type, lineno, docstring, decorators}`.
  - **`ast`:n rajat:** ei semanttinen nimeresoluutio/tyypit cross-file, ei luotettava “go to definition” tai vaikutusanalyysi refaktoroinneissa, dynaaminen koodi vaikea.
  - **Täydennykset tarpeen mukaan:**
    - `symtable` (stdlib): kevyt nimeresoluutio samassa tiedostossa.
    - `jedi` (puhdas Python, kevyt): `goto_definition`, `find_references` ilman erillistä LSP-palvelinta; hyvä seuraava askel `ast`:n rinnalle.
    - `basedpyright` / `pyright` (raskain, valinnainen): tarkat tyypit ja laajempi analyysi. Suositus: aloita CLI-integraatiolla (`basedpyright <file>` / `--outputjson`, tulosten tiivistys) ennen LSP-palvelinta; aja valinnaisena/taustalla (työtilan indeksointi). `basedpyright` PyPI:stä (sis. Node-binäärit), esim. dev-riippuvuudeksi.
    - `libcst`: rakenteellinen muokkaus kommentit/muotoilu säilyttäen (kun merkkijonokorvaus ei riitä).
  - **Semanttinen haku ja chunkkaus:** chunkkaa `ast`-solmuista (funktio/luokka) riveittäin pilkkomisen sijaan; sisällytä teksti + metadata (polku, nimi, rivi, docstring) vektorihakuun.
  - **MCP:** työkalujen/dokshaun jakaminen (esim. Context7/GitHub MCP, stdio paikallisesti) oman toteutuksen vähentämiseksi.
- [ ] **5.6 Toteutusprioriteetti (minimistä kohti täyttä pakettia)**
  1. `read_file`, `write_file`, `edit_file`, `list_dir`
  2. `run_shell` (sandboxissa) ja `grep`
  3. `git_diff`, `git_status` (+ tarvittaessa `git_log`/`git_show`)
  4. `semantic_search`
  5. `run_tests`, `run_linter`
  6. `package_info`, `fetch_docs`, `web_search` (hallittu/viimeinen keino)
- [ ] **5.7 CLI- ja suoritusmoottorin käytännöt (työkalupakille)**
  - **Laiska lataus ja valinnaiset työkalut:** pidä kevyet (`ast`) aina saatavilla; lataa raskaammat (esim. `jedi`, `basedpyright`/Node-prosessi) vasta käytössä (`get_tool`/cache). Rekisteröi valinnaiset työkalut vain jos riippuvuus on asennettu ja/tai käytössä (config-lippu, esim. `--enable-typecheck` tai asetus `config.toml`/`pyproject.toml`), jotta ydin toimii ilman niitä.
  - **Aliprosessit:** `subprocess.run` timeoutilla, `stdin=DEVNULL` (ei interaktiivisia jumeja), selkeä cwd/hiekkalaatikko; sovellu erityisesti `run_shell`/testi/lint-työkaluihin.
  - **Suoritus ja palaute:** streamaa pitkien ajojen (testit/buildit) ulostulo rivittäin, mahdollista keskeytys; tiivistä tulosteet kontekstiin.
  - **Poistumiskoodit:** säilytä/selkeytä eksplisiittiset koodit skriptattavuutta varten (`0` ok, konfiguraatio-/repo-/ajo-/keskeytysvirheet eroteltuna; nykytila `0/2/3/4/130`).
  - **Konfiguraatio:** valinnaisten työkalujen ja malliasetusten hallinta `config.toml`/XDG-polkujen kautta (yhdenmukaisesti nykyisen resolverin kanssa).
  - **Stdin-moodi:** harkitse `echo "kysymys" | forgepath` -käyttöä (putkitys/testaus) erillisen ytimen ja CLI-kuoren ansiosta.
- [ ] **5.8 Analyysiagentti/työkalut ja jaettu ydin (eriytys)**
  - **Roolierotus:** agentti tarvitsee nopeita, kohdennettuja kyselyitä (matala latenssi); analysaattori tarvitsee kattavia repo-tason analyysejä (voi olla hitaampi, tausta-ajo/välimuisti).
  - **Analyysityökalut (ensisijaisesti analysaattorille, valikoiden agentille):** `networkx` (riippuvuusgraafi/syklit/vaikutusanalyysi), `radon` (kompleksisuus/ylläpidettävyys), `vulture` (kuollut koodi), `bandit` (turva-antipatternit), `semgrep` (pattern-analyysi), `pyflakes` (kevyt nopeatarkistus) — agentille vain kevyet/kohdennetut tarkistukset tarvittaessa (esim. ennen commitia).
  - **Jaettu ydin, eri rajapinnat:** harkitse `analysis_core`-pakettia (esim. `symbols`, `references`, `graph`, `quality`) jota sekä agentin työkalut että analysaattorin CLI käyttävät; ei duplikaatiota, mutta eri suoritus-/konfigurointimalli.
  - **Välimuisti ja suoritusmalli:** analysaattori voi tuottaa kattavia tuloksia ja tallentaa ne (esim. `.analysis-cache/`); agentille sekuntitason vastaukset ilman pakotettua samaa raskasta ajoa.
  - **Valinnainen integraatio:** koodityökalu voi kutsua ulkoista analysaattoria prosessina (esim. `analyzer --json ...`, `subprocess.run` timeoutilla) ja käsitellä puuttumisen/virheen hallitusti (`None`/fallback), ei pakollinen riippuvuus.

---

## Monipalvelu-/mallireititys ja failover (harness-laajennus)

Tavoite: tukea useita AI-palveluja/malleja (paikalliset + ilmaiset pilviendpointit, OpenAI-yhteensopivat) samanaikaisesti/ rinnakkain käytettävässä poolissa, vaihtaa palvelua luotettavasti virheissä ja hallita kustannus/latenssi/kontekstirajoja.

**Nykytila.** Monimalli- ja monipalvelureititys tukee paikallisten ja pilvimallien roolikohtaisia ketjuja, automaattista failoveria, jäähyjä, katkaisijaa ja valinnaista solmupoolia. Kiintiöitä ennakoiva reititys on käytettävissä valinnaisena perustoteutuksena. OpenAI-yhteensopiva sovitin tekee oletuksena yhden POST-yrityksen reitittimen tarjoajayritystä kohti. Sovittimen suora kutsuja voi määrittää uudelleenyritykset erikseen. [Reitityksen arkkitehtuuri](docs/fi/arkkitehtuuri.md#monimalli--ja-monipalvelureititys) · [Virhekoodit ja reititys](docs/fi/virhekoodit-ja-reititys.md)

### 1. Failover, retry ja circuit breaker

- [ ] **Failover-malli**
  - Oletus: **failover** ennen ensimmäistä tokenia / pyynnön onnistumista (provider A epäonnistuu tai ei vastaa → B). Hedged request vain erikseen harkittuna tekstigenerointiin (ei tool-kutsuihin), kustannus/latenssi huomioiden.
  - Vaihto **vain ennen ensimmäistä tokenia**. Jos virta on jo alkanut, älä jatka eri providerilla keskeltä; raportoi virhe ja tarjoa hallittu uudelleenyritys.
- [ ] **Retry vs failover (jatkokehitys streamingille ja työkalukutsuille)**
  - Streamingissä määritä, milloin tilapäisen virheen jälkeen voi kokeilla samaa tarjoajaa uudelleen ja milloin siirrytään varamalliin.
  - Jos sivuvaikutuksellinen työkalukutsu on jo suoritettu/lähetetty, ei automaattista failover-uudelleensuoritusta; palauta virhe hallitusti (työkalukohtainen idempotenssi-meta).
- [ ] **Circuit breaker / provider health**
  - Seuraa per-provider (tai per-node) tilaa: peräkkäiset virheet, aukiolo (`open_until`), saatavuus ennen valintaa, reset onnistumisesta.
  - Eksponentiaalinen cooldown: `min(base * multiplier^(failures-threshold), max_cooldown)` + **jitter** (thundering herd -esto). Aseta eksplisiittinen `max_cooldown`.
  - **Half-open + probe:** cooldownin jälkeen kevyt kokeilu ennen täyttä liikennettä; epäonnistuessa takaisin open ja cooldown kasvaa.
  - [x] **Virhetyyppikohtainen käsittely:** reititin ja solmupooli käyttävät jaettua luokittelua. `402` ja JSON-alakoodit erottavat kiintiön, päivärajan ja kutsurajat. `Retry-After` välittyy paikalliselta ja julkiselta HTTP-polulta jäähyn laskentaan. Pysyvät mallivirheet saavat mallikohtaisen karanteenin, pyyntö- ja käyttöoikeusvirheet ohjaavat varamalliin ilman jäähyä.
  - Mahdollinen tilan pysyvyys (valinnainen, esim. cache-tiedosto) CLI-istuntojen yli; oletuksena yksinkertainen istuntokohtainen tila on hyväksyttävä.

### 2. Aikakatkaisut, streaming ja virran hallinta

- [ ] **Eksplisiittiset timeoutit:** connect/read(/write/pool) per provider/node (suositus: async `httpx`-pohjainen asiakas, kun siirrytään rinnakkaisuuteen).
- [ ] **Streaming:** ensimmäisen tokenin odotus vs koko virran kesto erikseen; aikakatkaisujen ja failover-rajauksen (ennen 1. tokenia) yhteensopivuus.
- [ ] **Fault isolation:** jokainen provider-kutsu omassa tehtävässään/rajassaan omalla timeoutilla; yksi hidas/rikki palvelu ei saa estää muita.

### 3. Työkalukutsut ja yhteensopivuus (moniprovider)

[Inferenssipalvelimien yhteensopivuus- ja arviointisuunnitelma](docs/suunnitelmat/provider-interoperability-and-evaluation.md) kuvaa ominaisuustiedon hyödyntämistä reitityksessä ja yhteensopivuuden todentamista vertailuajoilla.

- [ ] **Normalisointi:** sisäinen yhteinen `ToolCall`/tool-result -malli ja provider-adapterit (OpenAI `tool_calls`, Anthropic tool-use, Gemini function calls jne.) tai yhteiskirjaston (esim. LiteLLM/OpenRouter) hyödyntäminen harkiten.
- [ ] **Testaa failover/rajapinnat provider-parien välillä:** tool calling -formaatit ja virhekäyttäytyminen vaihtelevat.
- [ ] **Kontekstin eheys:** provider-vaihto ei saa rikkoa keskeneräistä tool/viestiketjua; varmista, että vain turvallisissa kohdissa vaihdetaan.

### 4. Pooli, skedulointi ja rinnakkaisuus (4+ palvelua)

- [ ] **Provider/Node-pooli:** eksplisiittinen abstraktio (prioriteetti, saatavuus/health, per-provider concurrency, poissulkeminen saman pyynnön retry-kierrossa).
- [ ] **Resurssirajat:** `asyncio.Semaphore` per provider/node rinnakkaisuudelle; tarvittaessa token bucket RPM/TPM-rajoille (semaphore ei yksin riitä).
- [ ] **Skedulointi:** aluksi **prioriteetti + least-loaded** terveiden joukosta; laajennettavissa (round-robin/weighted/tehtäväpohjainen).
- [ ] **Jaettu tila turvallisesti:** circuit breaker/health/metriikat suojattu (`asyncio.Lock` tai immuuttit päivitykset) rinnakkaisissa kutsuissa.
- [ ] **Async-siirtymä (tarvittaessa):** `asyncio` + `httpx.AsyncClient` I/O-rinnakkaisuuteen ja skaalautuvaan pooliin (synkroninen polku säilytettävissä siirtymävaiheessa).

### 5. Node vs Provider, paikalliset ja ilmaiset palvelut

- [ ] **Käsitemalli:** erottele *node* (konkreettinen resurssi/endpoint) ja *provider* (API/organisaatio); health/cooldown/latenssi usein node-tasolla, mallit ja limiitit konfiguroitavissa.
- [ ] **Paikalliset OpenAI-yhteensopivat endpointit:** esim. Ollama/llama.cpp/vLLM/LM Studio (`/v1/...`) saman adapterin kautta; huomioi nodejen katoaminen/verkkomuutokset.
- [ ] **Ilmaiset pilvipalvelut:** tiukat rate limitit, mallien vaihtuvuus, pidempi/erilainen cooldown ja pakollinen circuit breaker.
- [ ] **Health probe ja latenssi:** kevyet probe-kutsut, ensitoken-/vasteaikojen seuranta (liukuva keskiarvo) valinnan tukena.
- [ ] **Verkkoturvallisuus:** LAN-käyttö harkiten, internetin yli pakollinen suojaus (VPN/WireGuard/Tailscale tai vahva auth); ei suojattomia avoimia endpointteja.

### 6. Konfiguraatio, budjetit ja havainnointi

- [ ] **Kerroksittainen konfiguraatio:** globaali (käyttäjä/XDG) + projektikohtainen + CLI-ohitukset; node/provider/malli/limiitit/prioriteetit (yhteensopiva nykyisen `config.toml`/resolverin periaatteen kanssa).
- [ ] **Kustannus- ja kontekstibudjetti:** per-provider token-laskuri (in/out), session-rajat (estä loputon failover/retry-silmukka), kontekstin sovitus mallin ikkunaan ennen valintaa/failoveria.
- [ ] **Salaisuudet virhepolussa:** varmistettava, ettei API-avaimia/header-echoja/tokenja vuoda lokeihin tai mallin kontekstiin (error parser/sanitointi).
- [ ] **Havainnointi (rakenteinen):** `request_id`, provider/node, yritys, connect/first-token/total -latenssi, tulos, virheluokka, cooldown-tapahtumat; JSON-muotoinen lokitus aggregointia varten.
  - **Per-request trace (kevyt, riippuvuudeton):** `contextvars`-pohjainen trace-konteksti (toimii sync/async), `TraceContext` + `LLMCallRecord` (esim. `request_id`, `provider/model`, `attempt`, `latency_ms`, `ttft_ms`, `input/output_tokens`, `error_type`, `outcome`).
  - **Instrumentointi:** `trace_span`-context manager router/provider-kutsujen ympärille (automaattinen latenssi/virhe, manuaalinen TTFT ja token-käyttö; failover-yritykset samalle request-id:lle).
  - **Tulostus:** JSON-rivit (JSONL) erilliseen virtaan/tiedostoon (esim. stderr) stdoutin/agentin tuloksen säilyttämiseksi; myöhemmin laajennettavissa (aggregointi jq/pandas, OpenTelemetry-export).
  - **Testaus:** yksikkötestit sync/async-tracelle ja failover-skenaarioiden jäljitettävyydelle.
- [ ] **Deterministiset failover-testit:** mock-transportilla skenaariot (500→ok, timeout→ok, kaikki rikki, virhetyypit, ei failoveria keskivirran/sivuvaikutuksellisen tool-suorituksen jälkeen).

#### Kiintiöhallinta ja kehitysanalytiikka

- [x] Poimi kiintiöotsakkeet onnistuneista ja epäonnistuneista vastauksista ja kirjaa saatavilla olevat tiedot traceen.
- [x] Tallenna kaikkien tarjoajien normalisoidut kiintiöhavainnot ja tuodut kiintiörajat valinnaiseen SQLite-tilatietokantaan. Tunnista Groqin RPD- ja TPM-otsakkeiden aikajaksot.
- [ ] Täydennä kutsulokin token- ja reititystiedot. Laajenna tarjoajakohtaisten aikajaksojen ja soveltamisalojen tunnistusta.
- [x] Raportoi `provider_cooldown_skip` ja `provider_rate_limit_skip` erillisinä laskureina tarjoaja- ja solmukohtaisesti.
- [x] Reititä valinnaisesti havaittujen kiintiöiden perusteella. Siirrä loppuun käytetty malli sivuun ja rajaa uusintojen määrä sekä kokonaisodotusaika. [Ennakoiva reititys](docs/fi/virhekoodit-ja-reititys.md#ennakoiva-reititys)
- [ ] Tallenna toistettava vertailutaso ennen seuraavia reititysmuutoksia.
- [ ] Vertaa dynaamista jäähyä, pyynnön tokenarviota ja rinnakkaisvarausta vertailutasoon.
- [ ] Kokoa ja vertaa useiden ajojen mittarit nykyisistä trace- ja vertailuraporteista. Näytä havaintomäärät ja puuttuvan datan osuus.
- [ ] Lisää valinnainen tekoälyavusteinen lokianalyysi. Malli tulkitsee suodatettua mittarikoostetta ja liittää havaintoihin lähdetapahtumat, epävarmuuden ja ehdotetun jatkotestin. [Lokianalyysin suunnitelma](docs/suunnitelmat/provider-interoperability-and-evaluation.md#tekoälyavusteinen-lokianalyysi)

[Kiintiöhallinnan kehityssuunnitelma](docs/suunnitelmat/provider-interoperability-and-evaluation.md#kiintiöhallinta-ja-kehitysanalytiikka)

#### Ajojen jäljitettävyys, benchmark ja jatkaminen

Hyödynnä Coding Agentin nykyistä orkestrointia, JSONL-jäljitystä ja SQLite-tilaa. Toteuta vaiheet järjestyksessä, jotta mittareille on toistettava vertailutaso ennen jatkamisen lisäämistä.

1. [ ] **Jäljitä ajot ja yritykset Trigger.dev:n mallin pohjalta.** Lisää trace- ja audit-tapahtumille yhteinen `run_id` sekä vaihe- ja yritystunnisteet nykyisen `request_id`:n rinnalle. Kirjaa vaiheen aloitus, tulos ja uusinnan syy. Mittaa mallikutsun kesto, kiintiöodotus ja uusintaviive erikseen silloin, kun ne voidaan havaita. Laajenna nykyistä `trace report` -komentoa ja säilytä vanhojen lokien tuki. Raportin havainnot voi yhdistää alkuperäisiin tapahtumiin. **Hyväksyntä:** simuloitu ajo, jossa kiintiöodotus johtaa uusintaan ja sitten onnistumiseen, näkyy yhtenä ajona, jonka yritykset, viiveet ja tulokset voi erottaa. [Nykyinen jäljitys](src/forgepath/core/observability.py) · [Audit-loki](src/forgepath/core/audit.py) · [Trigger.dev](https://github.com/triggerdotdev/trigger.dev)
2. [ ] **Vakioi benchmark-tehtävät AutoGPT Classicin mallin pohjalta.** Määrittele tehtävälle versioitu tunniste, lähtöcommit, testiaineisto, aikaraja ja pakolliset tarkistukset. Hyödynnä `real-test-tool`-vertailussa jo käytettyä muuttumatonta hyväksyntätestiä. Vertailutyökalu käyttää samaa `rename_acceptance.py`-testiä molemmissa vertailuajoissa agentin muokattavan työpuun ulkopuolelta. Aja samat tehtävät ja toistot erillisissä työpuissa, kirjaa mallin ja asetusten tunnisteet ja yhdistä tulokset vaiheen 1 tapahtumiin. Raportoi patchin soveltuvuus, hyväksyntä- ja regressiotestit, uusinnat, latenssi ja saatavilla oleva tokenkäyttö. **Hyväksyntä.** Muuttumaton nimeämistesti hylkää alkuperäisen toteutuksen ja hyväksyy tunnetun oikean muutoksen. Puuttuva tai ajamaton pakollinen testi on arviointivirhe. Testiaineiston tai ajoasetusten muutos tuottaa uuden vertailutunnisteen, jotta vanhaa tulosta ei käytetä uudelleen. [Nykyinen nimeämisvertailu](docs/compare-runs/atlas-real-test.md) · [AutoGPT Classicin benchmark](https://github.com/Significant-Gravitas/AutoGPT/tree/master/classic/direct_benchmark)
3. [ ] **Lisää valinnaiset SQLite-tarkistuspisteet Temporalin mallin pohjalta.** Tallenna aluksi orkestroidun diff-ajon plannerin tulos, coderin ehdotus ja hyväksytty `git apply --check` -tulos. Kirjaa vaiheen tila ja tuloksen viite samassa SQLite-transaktiossa. Jatka käyttäjän pyynnöstä viimeisestä kelvollisesta vaiheesta. Vertaa lähtöcommittia, olennaisten tiedostojen sisältöä ja ajoasetuksia tallennettuun tilaan. Tarkista patchin soveltuvuus uudelleen ennen muutoksia. **Hyväksyntä:** keskeytys ennen patchin soveltamista sallii jatkamisen ilman jo tallennetun mallikutsun toistoa. Muuttunut lähtötila mitätöi siihen sidotun tuloksen. Jos keskeytys tapahtui soveltamisen aikana, varmista ensin Gitin tila ja pyydä käyttäjän päätös, jos lopputulos jää epäselväksi. [Nykyinen SQLite-tila](src/forgepath/core/state_db.py) · [Orkestrointi](src/forgepath/core/orchestrator.py) · [Temporal](https://github.com/temporalio/temporal)

Tee ensimmäinen vertailu paikallisilla testitapauksilla ja vakioiduilla mallivastauksilla. Mittaa raportoinnin kattavuus, vältetyt mallikutsut ja jatkamisen aika. Arvioi automaattinen jatkaminen kirjoittavissa vaiheissa ja ulkoisten orkestrointipalvelujen tarve vasta tulosten perusteella.

- [ ] **Jäädytä benchmark-julkaisut.** Toimita kiinteä Core Benchmark ja laajeneva Extended Benchmark projektin mukana. Benchmarkin ajaminen on valinnaista. Lukitse tehtävänanto, lähtöaineisto, testit ja hyväksyntäkriteerit julkaistuun versioon tunnisteella ja SHA-256-tarkistussummilla. Säilytä vanha versio, kun testistä julkaistaan korjaus. [Benchmark-versiointi](docs/suunnitelmat/provider-interoperability-and-evaluation.md#95-jäädytetyt-benchmark-versiot)
- [ ] **Kerää kevyet mittarit myös normaaliajossa.** Tarjoa poiskytkentä ja käytä normaali- ja benchmark-ajoissa samoja trace-kenttiä. Liitä ajon tunnisteeseen vaihe, yritys, kesto, lopputulos ja uusinnan syy. [Jatkuva mittauskerros](docs/suunnitelmat/provider-interoperability-and-evaluation.md#jatkuva-mittauskerros)
- [ ] **Laajenna reititys adaptiiviseen mallivalintaan.** Kerää ja analysoi normaaliajojen ja valinnaisten benchmarkien mittarit ennen valintaperusteiden muuttamista. Arvioi tehtävän vaikeuden ja mallin aiemman onnistumisasteen vaikutus yhdessä benchmark-tulosten, latenssin, API-kiintiöiden, kustannusten ja paikallisten resurssien kanssa. Varmenna muutokset toistettavissa vertailuajoissa. [Adaptiivinen monimallireititys](docs/fi/arkkitehtuuri.md#adaptiivinen-monimallireititys)
- [ ] **Tunnista pysähtynyt eteneminen.** Mittaa samojen työkalukutsujen ja validointivirheiden toistoa. Varmenna tunnistus ennen kuin kokeilet kontekstin uudelleenmuodostusta, tehtävän jakamista tai mallin ja roolin mukaan mukautuvaa suoritusbudjettia. [Etenemisen tunnistus](docs/suunnitelmat/provider-interoperability-and-evaluation.md#etenemisen-tunnistus-ja-suoritusbudjetit)

### 7. Monimalli-yhteistyö (jatko)

- [ ] **Roolijako (ensisijainen malli):** planner/executor/reviewer(/tester) vaiheittain, jaettu mutta roolikohtaisesti rajattu konteksti; yksi “pää” tekee/tool-kutsut ensin yksinkertaisuuden ja debugattavuuden vuoksi.
- [ ] **Konsensus/ensemble:** vain kriittisiin päätöspisteisiin (kustannus/latenssi), ei oletuksena joka vaiheeseen.
- [ ] **Hajautettu työ:** vain selkeästi jaettaviin tehtäviin (ristiriitojen yhdistäminen haastavaa).
- [ ] **Hallinta:** per-malli token/kustannusseuranta, session-katot ja mahdollisuus pudottaa rooleja/malleja tehtävän mukaan.

---

## Jatkosuunnitelma (J1–J5, harnessin kehitys)

**Nykytila:** vaiheet 1–6, kovennukset (safe HTTP/virhenormalisointi), agenttiapu (`AGENTS.md`, `--json`), Siftcode-siirrot (A1/A2 config + CLI-modulointi + promptit), J1–J3 ja J4/J5-osatoteutukset (resiliency/trace, J4 node-pooli perus, rooliorganisaatio/tester-automaatio, turvallisuus: keskitetty validointi, prompt/data-shielding, opt-in audit + `--confirm`) toteutettu inkrementaalisesti. Jatkokehitys keskittyy J4:n syventämiseen, J5:n laajennukseen ja avoimiin turvallisuus-/haku-/analyysikokonaisuuksiin.

### J1 — Ohjaus, konteksti ja kevyt analyysi (nopea vaikutus)
- [x] **Politiikka ja konteksti:** lisätty lähdeprioriteetti/freshness-ohjaus prompteihin (repo/konteksti ensisijainen, git-historia tukena; haettu sisältö datana) ja `repo_evidence`-konteksti coder/reviewer-vaiheisiin rajatulla budjetilla.
- [x] **Koodikannan ymmärrys (kevyt, Python-first):** lisätty git-historia-apurit (`git_ops`: `blame`, `log_for_path`, `log_search`/`git log -S`, `show_commit`) ja `core/code_intel.py` (`list_symbols`, syntaksivalidointi, AST-chunkkaus, symboliyhteenvedot); lisätty valinnainen `jedi`-navigaatio (`core/navigation.py`: `goto_definition`, `find_references`, työkalukuvaukset, lazy/optional-riippuvuus).
- [x] **Dokumentaatio ja testit:** lisätty deterministiset testit (`tests/test_code_intel.py`, git-historiatestit `tests/test_git_ops.py`), päivitetty arkkitehtuurikuvaus. (63 testiä vihreänä.)

### J2 — Työkaluarkkitehtuuri ja turvallinen suoritus
- [x] **Yhtenäinen työkalu-API:** lisätty `core/tools/` (`Tool`/`ToolRegistry`, parametriskeemojen muodostus) ja minimityökalut repo-rajattuna: `read_file`, `write_file`, `edit_file`, `list_dir`, `grep`, `git_status`, `git_diff` (+ `python_symbols`, `python_validate`).
- [x] **Turvallinen suoritus (perustaso):** lisätty `exec.py` (timeout, `stdin=DEVNULL`, peruskomentojen blocklist, tulosteiden rajaus/tiivistys) ja työkalut `run_shell`, `run_tests`, `run_linter` (cwd repo-juureen/validointi, risk/idempotenssi-metadata). Täysi sandbox-eristys (esim. bwrap/Docker) ja laajempi allow/deny-politiikka jäävät jatkovaiheeseen.
- [x] **Engine-integraatio:** lisätty ensimmäinen yhteensopiva opt-in tool-calling -ajopolku (`--tool-loop`, `engine.run_tool_loop`, tekstipohjainen JSON-työkaluprotokolla, `complete_messages`-tuki router/provider-kerroksessa) nykyisen diff-flow’n rinnalle säilyttäen `--dry-run`, `--json`, exit-koodit ja oletuskäyttäytymisen.
- [x] **CLI-käytännöt (perus):** lisätty `--tool-loop`, stdin-promptin tuki (putkitus), sekä konfiguroitava oletus `agent.tool_loop` (valinnainen). Raskaiden työkalujen laiska lataus/erilliset feature-liput laajenevat jatkossa tarpeen mukaan.

### J3 — Validointi ja ulkoiset lähteet hallitusti
- [x] **Validointityökalut:** saatavilla havaintotyökaluina (`run_tests`, `run_linter`, `python_validate`) ja ohjattu tool-loop -käyttöön; valinnainen `basedpyright --outputjson`/syvempi MCP-integraatio jatkossa.
- [x] **Paketit ja dokumentaatio:** lisätty `package_info` ja `fetch_docs` (rekisteripohjainen, versiotieto/freshness-huomiot; PyPI/npm), käytettävissä ennen arvailua/web-hakua.
- [x] **Web-haku rajattuna:** lisätty `web_search` opt-in/konfiguroituna (`FORGEPATH_SEARCH_API_URL` + valinnainen avain), policy-rajaukset (ei repo-polut/salaisuudet), last-resort/freshness-viestit. (Ei oletuksena käytössä ilman konfiguraatiota.)

### J4 — Moniprovider-resiliency, pooli ja havainnointi
- [x] **Failover/circuit breaker (perus):** parannettu provider-health/circuit breaker -käyttäytyminen (`core/router.py`): virhetyyppikohtainen käsittely (ei pitkä cooldown 4xx-konfiguraatio/pyyntövirheille), eksponentiaalinen cooldown + `max_cooldown` + jitter, cooldownin jälkeinen half-open -kokeilu, failover ennen 1. tokenia säilyy, sekä trace-tapahtumat cooldown/virhetiloista. (Laajempi probe-politiikka, streaming-rajat ja täydellinen fault isolation/poolitaso jatkossa.)
- [x] **Havainnointi (perus):** lisätty `core/observability.py` (`contextvars`/request trace, `trace_span`, JSONL-tapahtumat request/provider/latenssi/virheluokka/outcome, token-käyttö kun saatavilla) ja kytketty routeriin + engine-ajon elinkaareen; valinnainen tallennus `FORGEPATH_TRACE_FILE`-ympäristömuuttujalla (oletus stderr). Lisätty perus-salaisuuksien redaktio trace-tapahtumiin ja pooli-node/selection-havainnointi (`node`, `selection_path` kuten `node`/`node_fallback`). Lisätty universaali LLM output guard (`core/output_guard.py`) router-chokepointiin: `llm_output_guard`-event jokaisesta vastauksesta (ok/error_type/role/provider/model/expected/finish_reason), guard-virheet osallistuvat samaan retry/failover-polkuun. (TTFT-täydennys, syvempi token-budjetointi ja laajempi redaktio jatkossa.)
- [~] **Budjetit ja konfigurointi (osittain):** lisätty agenttikonfigiin `max_cooldown_seconds` ja `max_llm_calls_per_run` (per request/run -raja routerissa). Lisätty opt-in `[nodes.*]`/`[pool]`-konfiguraatio (`core/config.py`, `core/pool.py`) node-pohjaista valintaa ja health/cooldown-asetuksia varten (taaksepäinyhteensopiva; ilman nodeja nykykäyttäytyminen säilyy). (Kattavammat token/session-budjetit, kerroksittainen config ja kululaskenta jatkossa.)
- [~] **Pooli ja rinnakkaisuus (perusarkkitehtuuri toteutettu):** lisätty `core/pool.py` (`Node`, `NodePool`, synkroninen valinta prioriteetti + least-loaded + tag-preferenssi, capacity/active_count, node-tason health/cooldown/circuit-breaker ja half-open-probe acquire-yhteydessä). `ModelRouter` voi käyttää poolia kun `[nodes]` on konfiguroitu (node-valinta ensin, fallback nykyiseen role-specific/chain-logiikkaan; provider-tason circuit breaker säilyy). `RoleHint.prefer_tags` välitetään engine/orkestroinnista routerille ja pooliin (opt-in; varsinainen poolikäyttö edellyttää node-konfiguraatiota). (Jatkossa: RPM/token bucket, tarkempi probe/latenssi/virheluokitus ja healthin pysyvyys tarvittaessa, laajempi node/valintapolitiikka, sekä `asyncio`/`httpx.AsyncClient`-pohjainen rinnakkaisuus ja streaming-tuki.)
- [x] **Ollaman jäähyt:** reititin asettaa Ollamalle jäähyn vain, kun paikallista HTTP-yhteyttä ei saada muodostettua. Jäähy on tarjoajakohtainen myös solmupoolissa. Palvelimen ilmoittamia käyttörajoja noudatetaan, kun kiintiöreititys on käytössä.
- [x] **Deterministiset testit (jatkettu):** `tests/test_router_j4.py` kattaa mm. ei-cooldown 4xx, eksponentiaalisen cooldownin, half-open-kokeilun, trace-tiedoston, per-run LLM-call budjetin ja usage/redaktio-tapaukset. Lisätty `tests/test_pool.py` (poolin valinta prioriteetti/least-loaded/tagit, cooldown-ohitus, circuit breaker + half-open, router-poolifallback chainiin ja node-trace). (Laajemmat mock-transport-skenaariot, “ei vaihto kesken virran/sivuvaikutuksen”, streaming/tool-sivuvaikutukset jatkossa.)

### J5 — Edistynyt analyysi ja monimalli-yhteistyö
- [~] **Roolipohjainen orkestrointi (J5, käynnissä):** lisätty `core/roles.py` (`Role`, `SharedContext`, `RoleContext`, `RunResult`, `TestResults`, roolikohtainen kontekstin näkyvyys) ja `core/orchestrator.py` (lineaarinen diff-orkestrointi: planner → coder → valinnainen tester → valinnainen reviewer/retry), CLI `--orchestrate` (opt-in). Lisätty taaksepäinyhteensopiva roolikohtainen konfiguraatio (`roles.<name>`: `chain` + `enabled`, `retry_on_changes`, `model`/`provider`-metatieto, `prefer_tags`, `temperature`) ja ajonaikainen käyttö: router/orchestrator/engine yrittävät roolikohtaista `provider`/`model`/`temperature`-valintaa ensin ja palaavat chainiin virheessä/jäähyllä (circuit breaker huomioiden); trace tukee `selection_path`/fallback-tapahtumia. `prefer_tags` on yhä passiivista metatietoa (poolia varten). **Testerin automaatio (aluksi):** kun `roles.tester.enabled` on käytössä orkestroinnissa, suoritetaan automaattinen validointihavainto (nyt `run_tests`/pytest builtin-työkalun kautta) kompaktisti `SharedContext.test_results`-kenttään; reviewer näkee tiivistetyn testiyhteenvedon/virheet ja voi pyytää muutoksia, ilman revieweriä testien epäonnistuminen raportoidaan virheenä (ei automaattista retryä). Timeout/esto/ei testejä/testiajurin puute käsitellään hallitusti havainnoina. **Apply-kestävyys (orkestrointi):** `git_ops.apply_patch` tukee `--check`-tilaa (`check_only`) ja orkestroija varmistaa diffin soveltuvuuden ennen `--confirm`/applya, yrittäen tarvittaessa rajatusti coder-korjausta `RETRY_APPLY_FAILED`-kontekstilla (ei yhtä yritystä). **Edit-moodi (opt-in, `--edit-mode`):** vaihtoehtoinen JSON-pohjainen muokkauspolku olemassa oleville tiedostoille (simuloitu dry-run/esikatselu, `--confirm` ennen mutaatiota, apply vain puhtaassa työpuussa, transaktio+rollback, `edit_check`/`edit_apply`-audit). Jatkossa: laajempi tester-komentokonfiguraatio/lint-integraatio, tool-loop-orkestrointi ja pooli-integraatio.
- [ ] **Semanttinen haku ja analyysiydin:** AST-chunkkaus + vektori-indeksi, `analysis_core` ja eriytetty analysaattori/cache (esim. `networkx`, `radon`, `vulture`, `bandit`, `semgrep`, `pyflakes`) valikoiden.
- [ ] **Tool calling -normalisointi ja orkestrointi:** yhteinen sisäinen tool-malli/adapterit, roolijako yhdellä “tool-päällä”; konsensus/hajautus vain rajattuihin päätöksiin.
- [ ] **Kustannus- ja mallihallinta:** per-malli seuranta, budjettikatot, roolien/mallien valinta tehtävän mukaan.

**Poikkileikkaavat periaatteet:** turva ensin (sandbox/allow-deny, ei salaisuuksia vuotoon, diff-hyväksyntä), taaksepäinyhteensopivuus (liput/`--json`/exit-koodit/config-linja), inkrementaalinen toteutus valinnaisilla riippuvuuksilla, ja havainnointi/testit ennen optimointia.

**Suositeltu seuraava askel:** J5:n viimeistely (tool-loopin rooliorganisaatio ja orkestroinnin laajennus) tai J4:n jatkokehitys (RPM/token bucket, healthin pysyvyys, valintapolitiikan/async-tuen syventäminen) sen mukaan, kumpi on ajankohtaisempi. Havainnoinnin syventäminen (TTFT, token-budjetointi/kuluseuranta, trace-raportointi) on halpa välivaihe, joka tuottaa dataa priorisoinnin tueksi.

### Seuraava kokeilu- ja priorisointisuunnitelma (diff vs edit, dataohjattu)

Tavoite: kerätä vertailukelpoista audit/trace-dataa oikeista ajoista ja käyttää sitä päätöksentekoon (moodivalinta, promptti/konteksti, parseri, J4/J5-priorisointi).

- [~] **1. Kerää vertailudataa (jatkuva)**
  - [x] Tallennettu vertailuajot 1.10–1.13 `docs/compare-runs/1.10-1.13/` (results, metadata, logs, diff/edit audit+trace). Yhteenveto: `docs/compare-runs/README.md`.
  - [x] Tallennettu vertailuajo 1.19 `docs/compare-runs/1.19/` (diff 6/6 pytest_ok, edit 5/5 pytest_ok; task 03 diff recovered 3 apply_check-virheen jälkeen, ei fallbackia). Yhteenveto päivitetty `docs/compare-runs/README.md`.
  - [x] Tallennettu vertailuajo 1.20 `docs/compare-runs/1.20/` (diff 6/6 pytest_ok, edit 4/5 pytest_ok; task 03 diff puhdas 0 apply_check; edit 06 reviewer_rejected+check_fail). Yhteenveto päivitetty `docs/compare-runs/README.md`.
  - [x] Tallennettu vertailuajo 1.21 `docs/compare-runs/1.21/` (diff 5/6 pytest_ok, edit 5/5 pytest_ok; task 03 diff recovered 3 apply_check; diff 06 check_fail, 6 apply_check, 2 provider_escalation, ei fallbackia, provider-exhaustion/cooldown-lopetus). Yhteenveto päivitetty `docs/compare-runs/README.md`.
  - [x] Tallennettu vertailuajo 1.22 `docs/compare-runs/1.22/` (diff 5/6 pytest_ok, edit 5/5 pytest_ok; fallback 2.4 onnistui 03/04/06; diff 06 simulated_ok mutta pytest_fail rc=1 koska fallback-patch muutti `test_app.py`:tä ja viittasi `format_message` ilman importia). Yhteenveto päivitetty `docs/compare-runs/README.md`.
  - [x] Tallennettu vertailuajo 1.23 `docs/compare-runs/1.23/` (diff 4/6 pytest_ok, edit 4/5 pytest_ok; diff 04/06 `providers_unavailable`, fallback estyi `non_localized_paths`; edit 04 simulated_ok mutta pytest_fail rc=1). Yhteenveto päivitetty `docs/compare-runs/README.md`.
  - [x] Diff 06:n poistumispolulle lisätty `providers_unavailable` ja rajattu edit-fallback sisältöeskalaation jälkeen. Testit erottavat palautumisen ja eston. 1.21 säilyy alkuperäisenä vertailuajona.

  **Jatkotoimet ajon 1.23 perusteella.** Diff on oletuspolku. Auditissa oli 17 `apply_context_mismatch`- ja 11 `empty_patch`-tapausta. Editissä oli seitsemän `missing_edits`- ja neljä `coverage_missing`-tapausta. [Vertailuraportti](docs/compare-runs/1.23/results.md)

  1. [x] **Tunnista diff 04:n ja 06:n kohteet luotettavasti.** Laajennettu `_extract_diff_paths` tunnistamaan `diff --git`/`+++`/`---`-headerit myös ilman `a/`/`b/`-etuliitettä ja lainausmerkeillä; lisätty `diff_path_headers` audit/trace-diagnostiikka. Eligibility erottaa `unparsed_diff_paths`/`no_diff_paths` `non_localized_paths`-syystä. Regressiotestit lisätty; seuraavat compare-ajot varmistavat vaikutuksen.
  2. [x] **Korjaa diff-fallback geneerisen coder-poikkeuksen polussa (1.24 diff 03).** Kun `last_patch_failure` on olemassa ja fallback on eligible, geneerinen coder-call `Exception` arvioi saman rajatun diff→edit-fallbackin (`trigger=coder_exception`) eikä keskeytä ajoa suoraan. Ei fallbackia ilman `last_patch_failure`a; ohjelmavirheet ilman patch-kontekstia näkyvät edelleen virheenä.
  3. [ ] **Paranna diffien ankkurointia.** Syötä korjauspyyntöön viimeisimmän epäonnistuneen hunkin ympäriltä tiedoston tarkat rivit ja Gitin virhe. Erota diagnostiikassa tyhjä mallivastaus syötteestä, josta Git ei löydä kelvollista patchia. Testaa `app.py`:n tapauksella, että oikeat rivit päätyvät korjauspyyntöön ja korjattu diff läpäisee `git apply --check`.
  4. [ ] **Erota editin rakenne- ja kattavuuskorjaukset.** Anna `missing_edits`-korjauspyynnössä vaadittu `edits`-rakenne. Pyydä kattavuusvirheessä täydentämään puuttuva muutos, esimerkiksi `format_message`:n määrittely ja molempien kutsujien päivitys. Hyväksyntätesti erottaa raakamuodon hylkäyksen ja kelvollisen mutta vajaan ehdotuksen. Tehtävässä 06 tarkistetaan lopputulos pytestillä.
  5. [ ] **Mittaa vaikutus samalla benchmarkilla.** Toista 04 ja 06 samalla lähtöversiolla, malliketjuilla ja budjeteilla. Vertaa soveltuvuusvirheitä, fallbackin päätöksiä, pytest-tulosta, Reviewer-kierroksia, mallikutsuja ja toteutunutta seinäkelloaikaa. Kirjaa mallikutsujen yhteenlaskettu latenssi ja mahdolliset aikakatkaisut erikseen. Vertailutaso edit 06:lle on 23 kutsua, 185 s mallikutsuaikaa ja `pytest_ok`.

  - [ ] Aja tehtäviä sekä diff- että `--edit-mode`-polulla (missä soveltuu) ja tallenna erillisiin tiedostoihin: `FORGEPATH_TRACE_FILE=./trace-<ajo>.jsonl` ja `--audit-log ./audit-<ajo>.jsonl`.
  - [ ] Seuraa erityisesti: `apply_check` (diff) vs `edit_check`/`edit_apply` (edit) — ensiyrityksen onnistuminen, retryjen määrä, yleisimmät virhe-/syykoodit ja kohdepolut.
  - [ ] Seuraa lokipohjaisesti edit-moodin 1. yrityksen JSON-muotovirheitä (parse/retry ennen validointia), koska ne eivät näy `edit_check`-auditissa.
  - [ ] Vertaa `forgepath trace report ...` -tuloksia (valintapolut, failoverit, latenssi, tokenit kun saatavilla) ja tee lyhyt yhteenveto havaituista pullonkauloista.

- [~] **2. Päivitys datan perusteella (post-fix vertailut 2026-11-18–21, compare 1.10–1.13)**
  - [x] Promptin format-kaatuminen (`KeyError` escapettamattomista `{}`) korjattu ja validoitu uudella ajolla.
  - [x] JSON-eristys/parseridiagnoosi: `diagnose_edits_json`/`parse_edits_json` integroituna; `edit_json_parse`-audit sisältää `failure_class/detail/raw_preview`.
  - [x] Edit-anchor-diagnostiikka: `edit_check` sisältää `failed_old_string` + `near_match_found`; near-match normalisoi whitespace+lainausmerkit ja näyttää `RECOMMENDED_OLD_STRING`-näytteen.
  - [x] Coverage-suunnittelu: stopword-suodatus + extra_context (task/plan) sallii uudet symbolit; coverage-lista auditoidaan orchestrate-eventtiin.
  - [x] Tyhjä `old_string` -prepend: skeema sallii, validointi/simulaatio käsittelee prepend-at-file-start -ankkurina (kohdistuu 02-tyyppiseen top-of-file insertiin).
  - [x] Deterministinen anchor auto-repair: `old_string_not_found` + 100% normalisoitu near-match + uniikki exact slice → automaattinen korjaus, auditoitu `edit_anchor_repair`.
  - [x] Vaikutusmittaus 1.7 (`/tmp/compare-out-1.7`): edit 5/5 simulated_ok ja 5/5 pytest_ok (01,02,03,04,06; 05 no_run). 02 prepend toipui; 04/06 saivat `edit_anchor_repair` (score 1.0, uniikki slice) ja läpäisivät semantiikan. Diff 4/6 simulated_ok (02-05), semanttisesti 2/6 pytest_ok (03,05); 01/06 diff edelleen check_fail.

- [~] **3. Seuraavat kehitysaskeleet (priorisoitu)**
  - [x] **JSON-eristys parseriin (korkein prioriteetti):** toteutettu `core/json_utils.py` + integraatio orchestrator/engine; testit `tests/test_json_utils.py`.
  - [x] **Edit-ankkuroinnin diagnostiikka ja auto-repair:** `failed_old_string`/`near_match_found`/`raw_preview` auditissa; 100% normalisoitu uniikki near-match korjataan deterministisesti ja auditoidaan.
  - [x] **Tyhjän `old_string` prepend-tuki:** sallittu skeemassa ja käsitelty turvallisesti simulaatiossa/validoinnissa.
  - [x] **Mittaa vaikutus (1.7):** 02 prepend ok, 06 auto-repair ok, 04 ok, 01/03/05 vakaat; edit 5/5 pytest_ok. Varianssi yhä mahdollista — toista satunnaisesti ennen isompia päätöksiä.
  - [x] **Compare 1.10–1.13 tallennettu:** edit 5/5 pytest_ok kaikissa (01-04,06). Diff 1.12: 6/6, 1.13: 5/6 (03 reviewer_rejected/check_fail, ei fallback-kelpoinen). 2.4 fallback laukaissut 01/06 ja onnistunut. `analyze.sh` semantic_check korjattu (`--recount --whitespace=nowarn`, difflib header-normalisointi). Raportit: `docs/compare-runs/README.md`.
  - [x] **Diff→edit fallback (2.4, mitattu 1.10–1.13, päivitetty 1.15-jälkikorjauksilla):** diff-orkestroija fallbackkaa kerran edit-moodiin localized existing-file `apply_context_mismatch`/`patch_check_failed`/`empty_patch` -tapauksissa (ei `/dev/null`, ei >4 non-localized pathia). Viimeinen outer attempt sallitaan guardraileilla ja saa yhden ylimääräisen edit-passiin (`effective_max_attempts+1`, `max_fallback_attempts=1`). Estetty fallback kirjataan `orchestrate_fallback` outcome `prevented` + `fallback_prevented_reason`. **1.10–1.13:** fallback onnistui 01/06. **1.15 (ei commitoitu):** diff 5/6 pytest_ok, edit 5/5; 03 fallback ei laukaissut, koska exhaustion tuli viimeisellä outer attemptilla — tämän policy/observability-korjaus tehty.
  - [x] **Orkestroijan terminaalitila ja retry-konteksti (1.15-jälkikorjaus):** `_finish` ei enää maskeeraa myöhempää apply/ajo-virhettä `reviewer_rejected`-tilaksi aiemman reviewer-hylkäyksen jälkeen; `reviewer_rejected` vain kun outcome on `rejected`. Reviewer-retry ja apply-fix -promptit sisältävät alkuperäisen tehtävän rajauksen ja autoritatiivisen nykyisen tiedostokontekstin (diff ja edit-retry-polut). Testit lisätty.
  - [~] **03 diff-varianssi (reviewer_rejected/check_fail):** 1.15: diff check_fail (4 `apply_context_mismatch`, app.py), edit pytest_ok. Juurisyy: viimeisen outer attemptin exhaustion esti fallbackin; lisäksi aiempi reviewer-hylkäys maskasi terminal_statuksen. Molemmat korjattu guardraileilla + observabilitylla. Seuraava askel: toista compare ja mittaa, paraneeko 03 diff-fallbackin avulla; harkitse erillistä rename-heuristiikkaa vain mittauksen perusteella, ei automaattista moodivalintaa ilman dataa.
  - [ ] **Refaktorointi ja monipaikkaiset muutokset:** älä pakota edit-moodiin. Uusi tiedosto/refaktorointi/rename/monimuutos → **diff** oletuksena; edit vain pieniin paikallisiin muutoksiin olemassa olevassa tiedostossa.
  - [ ] **Automaattinen/ehdottava moodivalinta:** vasta mittauksen jälkeen, ehdottavana heuristiikkana (ei pakollinen oletus).
  - [ ] **J4/J5 jatko datan mukaan:** provider/node-poolin syventäminen, edit-validoinnin konteksti/retry-ohjaus tai muut havainnot vain kun mittaus osoittaa tarpeen.
  - [ ] **Pieni UX-parannus (opt-in):** confirm-hylkäyksen vapaaehtoinen syy (`user_reason`) interaktiivisessa `n`-tilanteessa, säilyttäen `reason="user_rejected"` ja nykyinen `y/N`/`--json`/ei-TTY-käyttäytyminen.

---

## Tulevaisuuden suunnitelmat (SHL-analyysin ja jatkoarvioinnin pohjalta)

Tavoite: kirjata eteenpäin vietävät parannusideat, jotka täydentävät nykyistä harnessia. Toteutus inkrementaalisesti, taaksepäinyhteensopivuus ja turvallisuus säilyttäen.

### F1 — AST-pohjainen kutsupaikkaskannaus ja koodifaktojen poiminta (Python, stdlib)

- [ ] **Geneerinen call-site -skanneri (inspiroidtu SHL `extract/scanner.py` -mallista):** lisää `ast`-pohjainen, turvallinen (ei koodin ajoa/importia) utili/työkalu, joka etsii konfiguroitujen funktio-/API-nimien kutsut (mukaan lukien attribuuttiketjun loppuosuma, esim. `obj.func`) ja poimii literaaliargumentit määritetyistä positio-/avainsanaparametreista.
- [ ] **Dynaamisten tapausten raportointi:** kirjaa ei-staattisesti ratkeavat tapaukset syykoodilla (esim. f-string, muuttuja, konkatenointi, attribuutti, funktiokutsu, puuttuva argumentti) virheiden nostamisen sijaan, jotta tulokset ovat auditoitavia ja epävarmuus näkyy.
- [ ] **Tulokset ja rajaus:** tiedostokohtaiset osumat + virheet (luku/dekoodaus/syntaksi), hakemisto-ohitukset (esim. `.git`, `.venv`, `__pycache__`, `node_modules`), deterministinen järjestys; valinnainen yhdistäminen/konfliktien tunnistus.
- [ ] **Integraatio ja käyttötapaukset:** täydennä `core/code_intel.py`/analyysityökaluja (ei korvaa tree-sitter/LSP:ää): turvallisuus- ja käytäntöauditoinnit (`subprocess`, `eval`, verkko/HTTP-kutsut), API-/työkalukäytön inventointi, kovakoodattujen arvojen/polkujen etsintä, tarkempi konteksti planner/coderille kuin pelkkä tekstihaku.
- [ ] **Hyväksyntäkriteerit:** stdlib-riippuvuudet, yksikkötestit (literaalit, avainsanat, attribuuttikutsut, dynaamiset syyt, syntaksivirheet), selkeä JSON/rakenne tuloksille; monikielisyys myöhemmin tree-sitter-polun kautta.

#### Pythonin riippuvuusgraafi ja JSON-vienti

Forgepathin oma Python-graafi palvelee agentin kontekstivalintaa ja tiedostoon tehtävää JSON-vientiä. `--atlas` valitsee vaihtoehtoisen kontekstipolun vertailuajoihin. [Vertailun käyttöohje](docs/fi/kaytto.md#vertaa-python-graafia-ja-atlasia)

1. [x] **Jaa yksi jäsennys.** Projektikartan Python-puista kerätään moduulitason määrittelyt, tuonnit ja kutsupaikat. Graafi säilyttää ratkaistut suhteet AST-välimuistin häädön jälkeen.
2. [x] **Ratkaise paikalliset riippuvuudet.** Tuki absoluuttisille ja suhteellisille tuonneille, `src/`-asettelulle ja moduulitason tuontialiaksille. Suora kutsusuhde sisältää lähteen, kohteen, tyypin, varmuustason, symbolin ja lähderivin. [Python-graafi](src/forgepath/core/python_graph.py)
3. [x] **Kytke graafi kontekstivalintaan.** Diff- ja edit-ajot lisäävät enintään kolme suoraa naapuria ennen avainsanahakua. Ajoloki kertoo valinnan perusteet. [Käyttöohje](docs/fi/kaytto.md#python-kontekstin-valinta)
   - [x] Laveassa tehtävässä tehtävän sanat vaikuttavat symbolien järjestykseen ennen kutsuriviä. Regressiotesti kattaa kontekstivalinnan kutsujat.
4. [x] **Vie valmis graafi Forgepathin omaan JSON-muotoon.** Vienti toimii ilman Atlas-asennusta. Version 1 kentät ja lajittelujärjestys ovat dokumentoituja. Testi varmistaa tavutasolla, että syöttöjärjestys ei vaikuta tulokseen. [JSON-vientimuoto](docs/graph-export.md)

5. [x] **Avaa graafi kokeellisessa 3D-katselimessa.** Komento `forgepath graph export` kirjoittaa version 1 tiedoston. Käynnistin `sh docs/view-graph.sh` vie graafin ja avaa sen selaimeen yhdellä komennolla. Benchmarkin `--view-graph` seuraa tehtävän ja ajotilan vaihtumista sekä näyttää soveltuvien ehdotusten koodidiffit, muokatut tiedostot ja graafimuutokset. [Vienti ja katselu](docs/graph-export.md#vienti-ja-katselu)
6. [x] **Vertaa kontekstipolkuja samalla ATL-tehtävällä.** ATL-v1 sisältää kolme toistoa polkua kohti samalla mallilla, hyväksyntäkriteerit, trace-lokit ja kiinteän lähtötiedoston kontekstikokeen. [ATL-v1-tulokset](docs/compare-runs/atl-v1/README.md)

**Varmennus ja jatkotyö.** Offline-testit kattavat aliaksen kautta ratkaistun kutsun, epäselvien kutsujen ohituksen ja projektikartan puiden uudelleenkäytön. Koko nimeämistehtävän laatua voi vertailla, kun molemmilta poluilta saadaan riittävästi hyväksyntätestattavia diffejä. [Aiempi nimeämisvertailu](docs/compare-runs/atlas-real-test.md)

### F2 — Salaisuuksien ja API-avainten käsittelyn kovennus

- [ ] **Keskitetty maskaus/redaktio:** yhtenäinen apuri salaisuuksien peittämiseen (API-avaimet, tokenit, salasanat, authorization/cookie-arvot) ja sen käyttö kaikissa ulostulokanavissa: lokit, trace, audit, provider-/HTTP-virheet ja -vastaukset, `response_body`/`details`, poikkeusviestit sekä konfiguraatio- ja diagnostiikkatulosteet.
- [ ] **Nykytilan yhtenäistäminen:** varmista ja laajenna olemassa olevaa redaktiota (`core/audit.py`, `core/observability.py`, `config show` -maskaus, työkalupolitiikat) niin, ettei salaisuuksia vuoda mallikontekstiin tai tallennettuihin tapahtumiin.
- [ ] **Testit ja käytännöt:** deterministiset testit maskaukselle/allow-deny-kentille; dokumentoi “ei salaisuuksia konfigiin/lokeihin/traceen”.

### F3 — Salaisuudet erilliseen sijaintiin (valinnainen `.env`-tuki)

- [ ] **Erillinen salaisuustiedosto:** valinnainen `.env`-lataus erillisestä, käyttäjäkohtaisesta sijainnista (esim. XDG `~/.config/forgepath/.env` tai vastaava), erillään projektin/jaettavan `config.toml`:sta.
- [ ] **Malli ja prioriteetti:** säilytä `api_key_env`-käytäntö (konfigissa vain muuttujan nimi). Määrittele ja dokumentoi selkeä lataus-/etusijajärjestys (ympäristömuuttujat vs. salaisuustiedosto), älä ylikirjoita yllättäen; älä koskaan kirjoita tai lokita avainarvoja.
- [ ] **Turva:** tiukat oikeudet/polut huomioiden, parseri ilman ulkoisia riippuvuuksia, virhetilanteissa selkeä ohjeistus ilman salaisuuksien paljastamista.

### F4 — Konfiguraation hot-reload (opt-in, pitkäkestoisia käyttötapoja varten)

- [ ] **Turvallinen uudelleenlataus:** mtime-pohjainen (tai vastaava) konfigin seuranta ja lataus säilyttäen viimeisin kelvollinen konfiguraatio; korruptoituneen/virheellisen tiedoston hallittu käsittely (recovery/varoitus, ei ajon kaatumista).
- [ ] **Elinkaari ja rajaus:** eksplisiittinen käynnistys/pysäytys (ei import-aikaisia sivuvaikutuksia), säikeisturvallisuus ja muutosten soveltaminen vain turvallisissa rajapinnoissa (esim. ajon/pyynnön välillä) determinismin, auditoinnin ja jäljitettävyyden säilyttämiseksi.
- [ ] **Käyttötapaukset:** opt-in ominaisuus daemon-/interaktiiviseen/watch-käyttöön; oletus CLI-ajossa säilyy nykyisenä (konfigi luetaan ajon alussa).

### F5 — Provider-/malli- ja node-policyn hot-reload (opt-in)

- [ ] **Valintapolicyn päivitys lennossa:** tuki päivittää provider-/malli-/node-/pooliasetuksia ja valintasääntöjä (ketjut, prefer_tags, prioriteetit, timeout/retry-asetukset) ilman prosessin uudelleenkäynnistystä, kun pitkäkestoinen tila sitä vaatii.
- [ ] **Turvallisuusrajoitteet:** ei muutoksia kesken orkestroinnin/tool-ketjun/virran; päivitys astuu voimaan seuraavassa ajossa/pyynnössä. Tarjoa `on_reload`-tyylinen callback/hook-komponenttien (router/pooli/valinta) päivittämiseen hallitusti.
- [ ] **Yhteensopivuus J4:n kanssa:** huomioi olemassa oleva health/cooldown/circuit-breaker -tila, node-valinta ja selection_path/trace-jäljitettävyys niin, että dynaaminen päivitys ei riko havainnointia tai failover-logiikkaa.

### Provider extra_body ja virheluokittelun fallback (suunnitelma)

**Tila:** virheluokittelu ja fallback toteutettu. `extra_body` on suunnitteilla. [Kehityssuunnitelma](docs/suunnitelmat/provider-extra-body-ja-fallback.md)

**Tausta/havainnot (tarkistetut tiedostot):**
- `core/errors/codes.py`: vakaat virhekoodit (RATE_LIMIT_EXCEEDED, NOT_FOUND, INVALID_REQUEST, ...).
- `core/errors/models.py`: `NormalizedError` säilyttää normalisoidun virhekoodin, tarjoajan oman koodin, HTTP-statuksen ja mahdollisen `Retry-After`-viiveen. Todellinen vastausstatus säilyy erikseen, kun virhestatus luetaan JSON-rungosta.
- `core/errors/parser.py`: deklaratiivinen HTTP/payload/exception-normalisointi; `temporary/retryable`-luokittelu.
- `core/errors/providers.py`: `OPENAI_COMPATIBLE`/aliakset + koodimäppäykset (`model_not_found`, `rate_limit_exceeded`, `context_length_exceeded`).
- `core/providers/openai_compat.py`: payload rakentuu vain `model/messages/temperature/stream` - kentistä; ei `extra_body`.
- `core/config.py`: `ProviderConfig` ei sisällä vendor-parametreja.

**Suunniteltu toteutus (pieni, vaiheittainen):**
- [ ] **A. Provider request options:** lisää `extra_body` (dict) `ProviderConfig`/`ProviderEndpoint`/config-parse/to_dictiin; `openai_compat` yhdistää sen payloadiin, mutta ei saa ylikirjoittaa `model/messages/stream`. Audit/trace lokittaa vain avainnimet, ei arvoja. Huom: simple TOML dumpin nested-dict-tuki tarkistettava/testattava.
- [x] **B. Virheluokittelu ja fallback:** `ErrorParser` ja `NormalizedError` ohjaavat palveluvirheiden käsittelyä. Sisältö- ja muotovirheissä orkestroija yrittää rajatusti samalla mallilla ja siirtyy tarvittaessa roolin ketjun seuraavaan tarjoajaan.
  - [x] Ensimmäinen siivu (diff-orkestrointi): `max_diff_attempts_per_provider` config, `router.complete/complete_messages(..., exclude_providers=...)`, diff-moodin content-failure-laskuri per provider, eskalaatio seuraavaan coder-provideriin puhtaalla peruskontekstilla, `provider_escalation` audit-event. Ei quarantinea content-failuresta.
  - [x] Edit-moodin validointivirhe-eskalaatio: sama per-provider-laskuri/eskalaatio edit JSON parse/validation/coverage-failureille; `exclude_providers` välitetään edit-mode coder-kutsuihin, clean context reset eskalaatiossa, `provider_escalation` audit. Router liittää `provider_used` validation_exhausted-virheeseen eskalaatiota varten.
  - [x] Jaettu virheluokittelu: reititin ja solmupooli käyttävät `classify_provider_error`-funktiota. Jäljitysloki säilyttää tarjoajan oman koodin, `Retry-After`-viiveen ja tarvittaessa erillisen vastausstatuksen. Testit tarkistavat varamallin valinnan, jäähyn ja levylle kirjoitetut virhetiedot.
- [ ] **C. Observability:** trace/audit `fallback_reason`, `failure_class`, `attempt`, `escalated_to`, `outcome`; `trace report`-aggregointi. Lisää mallikohtainen virhe-/onnistumistilasto (opt-in, paikallinen) valinnan tueksi.
  - [x] Ensimmäinen siivu: `provider_escalation` ja `orchestrate_fallback` trace-eventit + `trace report` aggregoi eskalaatiot/fallbackit (total, by_reason, by_provider).
  - [x] Mallikohtaiset tilastot (opt-in): `state_db.model_stats` aggregaatit (calls/success/error/latency/failure_class_counts) per provider+model; router kirjaa onnistumiset/virheet; `forgepath providers stats` näyttää tilastot. Ei promptteja/sisältöä.
  - [x] Kenttien yhdenmukaistus: `provider_escalation`/`orchestrate_fallback` audit+trace sisältävät `failure_class`, `fallback_reason`, `attempt`, `escalated_to`, `outcome` (yhteensopiva `reason` säilytetty).
  - [x] Mallien auto-sync ja reititysehdotukset (suunnitelma): `agent.auto_sync_models=off|suggest|apply`, oletus `off`. **Phase A–E toteutettu:** dataan perustuva suggest (`/models` + `model_stats` + task_class + provider_health/quarantine), turvallinen 1:1 apply (opt-in, guardrailit, `.bak`, kommenttisäilyttävä patch, audit `config_model_sync`, ei `--json`/CI ilman `--force-apply`), ja routerin signaalitaso (`model_sync_suggestion` trace-event pysyvissä mallivirheissä, ei ketjun uudelleenjärjestystä). [Suunnitelma](docs/suunnitelmat/model-auto-sync-ja-reititysehdotus.md)
- [ ] **D. Testit:** config roundtrip + kielletyt override-avaimet; openai_compat payload merge mockilla; router cooldown vs. quarantine vs. content-escalation; orchestrator 3 invalid diffiä -> seuraava provider puhtaalla kontekstilla.
  - [x] Ensimmäinen siivu: router `exclude_providers` skip/all-excluded + validation_exhausted `provider_used`; orchestrator diff/edit escalation, all-providers-exhausted fallback, unknown-provider-not-in-chain regressiotesti.

**Huom:** Venice-esimerkki vaatii vendor-parametrin system promptin ohitukseen; tarkista ajantasainen Venicen API-parametrin nimi ennen kovakoodausta/dokumentointia.

### F6 — Security-rooli (raportoiva, opt-in)

**Tila:** ensimmäinen raportoiva versio toteutettu. Käyttöönotto vaatii `--orchestrate`-ajon ja asetuksen `[roles.security].enabled = true`. [Käyttöönotto](docs/fi/konfiguraatio.md#security-rooli)

**Arkkitehtuuriperiaate:** mikään malli ei "tunne" Python-turvallisuutta luotettavasti itsessään. Pienet paikallismallit eivät sovellu ensisijaiseen haavoittuvuusanalyysiin; ne voivat tuottaa paljon vääriä hälytyksiä ja jättää löydöksiä huomaamatta. Security-rooli ei saa olla LLM-only-skanneri.

- [x] Valinnainen vaihe ketjussa `planner → coder → tester → security → reviewer`. Security tarkastaa soveltamiskelpoisen diffin.
- [x] Englanninkielinen prompti ja jäsennellyn JSON-raportin validointi. Löydös sisältää vakavuuden, tiedoston, rivin, luokan, kuvauksen ja korjausehdotuksen.
- [x] Raportoi löydökset käyttäjälle ja välitä ne reviewerille tarkistettaviksi. Valinnainen audit-loki tallentaa tilan ja löydösten metatiedot. Virheellinen raportti tai tarjoajan virhe kirjataan havaintona ja ajo jatkuu.
- [ ] **SAST + LLM triage -putki:** aja deterministiset työkalut ensin (`bandit`, `ruff check --select S`, `semgrep`, tarvittaessa riippuvuusaudit). LLM triageaa löydökset: selittää kontekstin, priorisoi, ehdottaa korjausta ja merkitsee “needs human review” jos tukea ei ole. Ilman työkalun/lähteen tukea LLM ei saa esittää varmaa haavoittuvuutta.
- [ ] **Mallipolitiikka:** Security/triage vaatii riittävän mallikapasiteetin tai deterministic-only-tilan. Pieni paikallinen malli (<32B-luokka käytännön nyrkkisääntönä, konfiguroitava) ei saa olla oletus security-analyysiroolissa; sallittu vain selittämään jo tuotettuja SAST-löydöksiä tai disabled by policy.
- [ ] **Untrusted-by-default:** LLM:n tuottama koodi, patch, komento, selitys ja SAST-triage ovat epäluotettavaa dataa kunnes validointi/testi/review hyväksyy. Mallitiedostot/syötteet/workspace ovat osa hyökkäpintaa.
- [ ] **Muutokset eristetysti ja deterministinen tarkistus ennen mergeä:** agentti ajaa branchissa/worktreessä, diff käy determinististen tarkistimien läpi (`ruff`, `bandit`, `semgrep`, testit) ennen mergeä; malli ei mergeä itse.
- [ ] **Ollama/paikallismalli-agentin kontekstiguardrail:** dokumentoi ja tarvittaessa tarkista `OLLAMA_CONTEXT_LENGTH`/kontekstiasetus (vähintään 64K agenttikäyttöön); pieni konteksti voi katketa hiljaa ja aiheuttaa looppeja/unohtuneita tiedostoja.
- [ ] Mittaa vertailuajoissa löydökset, väärät positiiviset ja vaikutus LLM-kutsujen määrään.
- [ ] Harkitse estävää tilaa tai rajattua korjaussilmukkaa vertailutulosten perusteella.

## Valinnainen tulevaisuuden MCP-integraatio

[Kehityssuunnitelma](docs/suunnitelmat/mcp-integraatio.md) kuvaa SHL:stä sovellettavat ratkaisut, erillisen asennuslisän ja toteutusjärjestyksen.
Suunnitelman [arkkitehtuuriehdotus](docs/suunnitelmat/mcp-integraatio.md#ehdotus-arkkitehtuuriksi) kuvaa Memory Managerin ja tarjoajien yhteisen rajapinnan. [Muistipalvelutaulukko](docs/suunnitelmat/mcp-integraatio.md#mahdolliset-muistipalvelut) kokoaa paikalliset ja ulkoiset vaihtoehdot.

Model Context Protocol (MCP) voidaan lisätä erillisenä laajennuksena ulkoisille työkaluille ja muistipalveluille. Integraatio on oletuksena pois käytöstä, ja agentin perustoiminnot toimivat ilman sitä.

- [~] **Konfiguroitavat adapterit.** Määritä yhteinen adapterirajapinta MCP-palvelinten työkalujen löytämiseen ja kutsumiseen. Palvelimet, yhteystapa ja käyttöoikeudet määritellään palvelinkohtaisesti. Muistipalvelut, kuten GBrain, ovat erikseen käyttöön otettavia tarjoajia. Haulle ja tallennukselle annetaan omat oikeudet.
  - [x] Vaihe 1 (pohja): `[mcp]`-config-skeema parsitaan ja validoidaan (`AgentConfig.mcp`, oletus pois, ei runtime-käyttäytymistä).
- [~] **Yhteystavat.** Tue paikallisia MCP-palvelimia `stdio`-yhteydellä. Tarjoa Streamable HTTP valinnaisena yhteystapana erikseen määritettyihin osoitteisiin.
  - [x] Vaihe 2 (pohja): `core/mcp/`-rajapinnat ja minimaalinen stdio JSON-RPC -asiakas (`initialize`, `tools/list`, read-only-gated `tools/call`).
  - [x] Vaihe 2 (kytkentä): sallitut read-only MCP stdio -työkalut rekisteröidään `ToolRegistry`yn opt-inina, eksplisiittisellä server+tool allowlistilla, `readOnlyHint=true`-vaatimuksella, auditin kautta ja MCP-virheet eristettynä.
- [~] **Työkalujen tarvelataus.** Valitse paikallisesta luettelosta tehtävään sopivat työkalut, avaa tarvittavat yhteydet pyynnöstä ja lisää mallin kontekstiin vain aktivoidut määrittelyt. Rajaa välimuisti, yhteydet ja skeemojen tokenmäärä. Tue lisätyökalujen aktivointia ajon aikana ja mittaa valintojen osuvuutta. [Tarvelatauksen suunnitelma](docs/suunnitelmat/mcp-integraatio.md#työkalujen-dynaaminen-löytäminen-ja-tarvelataus)
  - [x] Perus `loading_strategy`-semantiikka: `eager` discovery buildissa; `lazy/manual/hybrid` rekisteröi allowlist-stubit ilman build-yhteyttä ja varmistaa `readOnlyHint` kutsuhetkellä.
  - [x] Perus muistissa oleva discovery-cache (`discovery_cache_ttl`) ja `max_active_servers`/`max_active_tools`-rajat rekisteröinnissä.
  - [x] Projektikohtainen pysyvä discovery-cache (`.forgepath/mcp_discovery_cache.json`), perus `notifications/tools/list_changed` -invalidaatio aktiivisissa hallituissa yhteyksissä, `McpConnectionManager` + `idle_timeout`-sulkeminen, ja `max_tool_schema_tokens`-budjetti rekisteröinnissä.
  - [x] `hybrid` autoload: `autoload=true` palvelimet discovery/build eager-polulla, muut lazy-stubeina.
  - [ ] `manual` käyttäjävalinnan UI/flow (nyt manual käyttäytyy lazy-stubina ilman automaattista build-discoverya).
  - [ ] Mallin kesken ajon pyytämä lisätyökaluaktivointi/valintapolitiikka (tool specs kiinnitetään nykyisessä tool loopissa promptin alussa; vaatii spec-refresh/aktivointityökalun).
- [ ] **Työkalujen käyttöoikeudet ja projektieristys.** Vaadi nimenomainen lupa kullekin työkalulle projektikohtaisesti. Rajaa työkaluille välitettävät tiedostot ja muistihaku sekä -tallennus kyseiseen projektiin. Eristä projektien muistit ja välimuistit toisistaan myös silloin, kun ne käyttävät samaa palvelinta.
- [ ] **Pilveen lähetettävä tieto.** Estä projektidatan lähetys oletuksena. Määritä palvelinkohtaisesti, mitä tietoluokkia saa lähettää, esimerkiksi tiedostosisältöä, polkuja tai muistimerkintöjä. Suodata salaisuudet ennen lähetystä ja tee kohde sekä lähetettävät tietoluokat näkyviksi ennen luvan antamista.
- [ ] **Muistimerkintöjen elinkaari ja pilvisiirtymä.** Säilytä projektitunniste, lähde ja varmuus kullekin merkinnälle. Testaa poisto hausta ja indekseistä sekä varmuuskopion palautuksen jälkeen. Tarkista lupa jokaiselle mallikutsun kohteelle ja rakenna konteksti uudelleen paikallisen mallin vaihtuessa pilvimalliin. [Muistimerkinnän elinkaari ja pilvisiirtymä](docs/suunnitelmat/mcp-integraatio.md#muistimerkinnän-elinkaari-ja-pilvisiirtymä)
- [~] **Muistinhallinta.** Yhteinen `MemoryProvider`-rajapinta, `NullMemory` oletuksena, paikallinen projektikohtainen SQLite-provider, `[memory]`-config oletuksena pois, haku/luku ja tiukasti rajattu write erillisellä `allow_write`-luvalla, projektieristys, fail-open vain provider-virheissä, auditointi.
  - [x] Config-skeema (`[memory]`, oletus disabled/none, `allow_write`, gbrain/mcp provider-hookit).
  - [x] `MemoryProvider`/`MemoryManager` + `NullMemory` + `SqliteMemoryProvider`.
  - [x] Testit: config roundtrip, search/write gate, projektieristys, fail-open, audit.
  - [x] Kytkentä agentin kontekstiin/tool loopiin: `memory_search` read-only tool + konservatiivinen muistitodiste tool-loop promptiin (cloud-guard).
  - [x] Muistimerkinnän elinkaari: delete + audit, backup-restore-testit.
  - [x] Cloud-context-suodatus mallikohteen mukaan: `model_target_cloud` managerissa + konservatiivinen role-chain guard.
  - [~] GBrain/MCP-memory adapterit erillisluvilla: config-hookit ja turvallinen runtime-fallback/esto; varsinainen ulkoinen adapteri toteuttamatta.
- [ ] **Aikakatkaisut ja virheiden eristys.** Rajaa palvelimen käynnistyksen tai yhteyden muodostuksen, työkalujen löytämisen ja yksittäisten kutsujen kesto. Käsittele aikakatkaisut, yhteyskatkot ja virheelliset vastaukset palvelinkohtaisesti, jotta agentin muu työ voi jatkua.
- [ ] **Auditointi.** Kirjaa käyttöoikeuspäätökset ja kutsujen tulokset olemassa olevaan audit-lokiin sen ollessa käytössä. Tallenna projekti, palvelin, työkalu, tiedonsiirron kohde, kesto ja lopputulos ilman salaisuuksia tai raakoja hyötykuormia.
- [ ] **Testit.** Varmista oletuksena pois käytöstä oleva tila, eksplisiittiset käyttöoikeudet, projektien välinen eristys, pilvisiirtojen estot ja lokien suodatus. Testaa `stdio` ja Streamable HTTP paikallisilla testipalvelimilla sekä varmista ajon jatkuminen aikakatkaisun tai palvelinvirheen jälkeen.
