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

## Lisenssi 
- AGPL-3.0-or-later
- © 2026 - Tuomas Lähteenmäki

## Asennus

```bash
python3 -m venv .venv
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
# audit_log = "./agent-audit.jsonl"   # opt-in JSONL audit (tool calls, branch/apply)
# Valinnainen node-pooli (opt-in, J4 perus): [nodes.<nimi>] + [pool]
# [nodes.local]
# endpoint = "http://localhost:11434/v1"
# provider_type = "openai_compat"
# models = ["qwen2.5-coder:14b"]
# priority = 1
# tags = ["local", "fast"]
# [pool]
# max_attempts_per_request = 3
# failure_threshold = 2
```

- `chain` määrittää fallback-järjestyksen roolille.
- Jos `api_key_env` puuttuu/ei ole asetettu, kyseinen endpoint ohitetaan.
- API-avaimet voi asettaa ympäristömuuttujiin tai globaaliin `~/.config/coding-agent/.env`-tiedostoon (sama kansio kuin globaali config). CLI lataa sen automaattisesti käynnistyessä; olemassa olevat ympäristömuuttujat eivät ylikirjoitu.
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
coding-agent "Tehtäväkuvaus" --confirm              # kysy hyväksyntä ennen diffin applya (interaktiivinen)
coding-agent "Tehtäväkuvaus" --audit-log audit.jsonl # opt-in audit-loki (JSONL)
coding-agent "Tehtäväkuvaus" --tool-loop            # kokeellinen tool-calling -silmukka (opt-in)
coding-agent "Tehtäväkuvaus" --orchestrate          # roolipohjainen orkestrointi diff-flow’ssa (opt-in, J5-runko)
coding-agent "Tehtäväkuvaus" --orchestrate --edit-mode # edit-moodi: JSON-muokkaukset olemassa oleviin tiedostoihin (opt-in)
echo "Tehtäväkuvaus" | coding-agent --repo .        # prompt stdinistä (putkitus)
```

### Konfiguraation hallinta (CLI)

```bash
coding-agent config path [--repo PATH] [--config FILE]
coding-agent config show [--repo PATH] [--config FILE] [--json]
coding-agent config validate [--repo PATH] [--config FILE]
coding-agent config init [--global | --repo PATH | --path FILE] [--force]
```

### Laitteistotarkistus (CLI)

```bash
coding-agent hardware        # CPU/RAM/OS, GPUt jos gpu-detector asennettu
coding-agent hardware --json # koneystävällinen tuloste
# Valinnainen GPU-tunnistus: pip install -e .[hardware]
```

### Provider-tarkistus ja synkronointi (CLI)

```bash
coding-agent providers check [--repo PATH] [--config FILE] [--no-mark]
coding-agent providers sync  [--repo PATH] [--config FILE] [--apply]
```

`providers check` kysyy providerin `/v1/models`-endpointista, normalisoi mallitunnukset ja raportoi puuttuvat konfiguroidut mallit; voi merkitä ne state_db:hen (`NOT_FOUND`) seuraavia ajoja varten. `providers sync` on oletuksena dry-run; `--apply` kirjoittaa `config.toml`-päivityksen ja luo `.bak`-varmuuskopion.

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

## Havainnointi ja auditointi

- **Trace (J4, perus+):** kevyeitä JSONL-trace-tapahtumia (request/provider/node, latenssi, virheluokka/outcome, failover/cooldown/budjetti- ja valintapolkutapahtumat; token-käyttö kun provider palauttaa sen; TTFT best-effort/proxy non-streaming-poluissa). Oletus: `stderr`. Ohjaus tiedostoon: `CODING_AGENT_TRACE_FILE=/polku/trace.jsonl`. Trace-tapahtumiin sovelletaan perus-redaktiota salaisuusmaisille kentille.
- **Trace-raportti:** `coding-agent trace report <trace.jsonl>` (`--json` saatavilla) kokoaa kutsut/pyynnöt, latenssi- ja TTFT-tilastot, tokenit, virheet/failoverit/cooldown-skipit sekä `selection_path`-, provider- ja node-jakaumat (hyödyllinen pooli vs fallback -analyysiin).
- **Audit-loki (opt-in):** JSONL-tapahtumat työkalukutsuista (`tool_call`) sekä git-haara/apply-toiminnoista (`branch`, `apply`), sisältäen mm. `request_id`, `duration_ms`, `error_type` ja redaktoidun argumenttiyhteenvedon (ei salaisuuksia, ei tiedostojen koko sisältöä, ei HTTP-bodyja, ei täyttä shell-tulostetta). Käyttöönotto: `--audit-log <path>`, `agent.audit_log` tai `CODING_AGENT_AUDIT_LOG`. `--confirm`-hylkäys kirjautuu `apply`-tapahtumana (`outcome="skipped"`).

## Turvallisuus ja suoritusrajat (nykytila)

- Työkalujen suoritus käyttää keskitettyä argumenttivalidointia (`ToolRegistry.execute`/validointi) ja repo-polkujen perusrajoitusta; mutaatiotyökalut estetään dry-run/tool-loop -rajoitusten mukaisesti.
- `run_shell` on **oletuksena pois käytöstä** (opt-in). Ota käyttöön vain tarvittaessa configissa: `[tools.exec] enabled = true`. Oletusmoodi on `allowlist`: työkalu hyväksyy vain `argv`-komennon, joka täsmää täsmälleen konfiguroituun allowlistiin, ja ajaa sen `shell=False`. `restricted-shell` sallii `command`-merkkijonon, mutta on edelleen best-effort guardrail (ei sandboxia).
- Exec-runner: oletus `runner = "local"` (ei sandboxia). Opt-in `runner = "oci"` ajaa komennon OCI-kontissa (`oci_executable = "docker"` oletus, `podman` tuettu). OCI-runner mounttaa repon `/work`:iin, käyttää env-allowlistia, timeoutia, output-rajausta ja oletuksena `--network none` + read-only rootfs; tämä on kovennus, mutta ei täydellinen turvallisuusraja.
- Exec-guardrailit: repo-cwd-rajaus, timeout-cap, `stdin=DEVNULL`, output-rajaus, env-allowlist-sanitointi, allowlist/blocklist-tarkistus ja auditointi. Nämä ovat **best-effort guardraileja, eivät turvallisuusrajaa**.
- `run_tests`/`run_linter`/`run_typecheck`/`run_tsc`/`run_eslint` ajavat rajattuja paikallisia validointikomentoja (`shell=False`, best-effort havaintoja), ei sandboxia.
- Promptit/työkalutulokset käsitellään datana (ei ohjeina) kontekstissa; syvempää skeema-/politiikkahardeningia ja laajempaa eristystä jatkokehitetään.

## Konfiguraatio (agentti, lisäykset)

`[agent]`-osiossa tuettuna mm.:
- `cooldown_seconds`, `max_cooldown_seconds` (provider/node-cooldownien perusta ja yläraja)
- `max_llm_calls_per_run` (LLM-kutsujen yläraja per ajo/request)
- `tool_loop` (oletus tool-loop -tilalle)
- `hot_reload` (opt-in: lataa `config.toml` uudelleen seuraavalla LLM-kutsulla jos tiedosto muuttuu; säilyttää health/cooldown/budjettilaskurit)
- `state_db` (opt-in SQLite-tilatietokanta: provider/node-health, cooldownit ja kumulatiiviset käyttö-/tokenilaskurit; ei salaisuuksia/raakasisältöä). Arvo: polku, `true`/`auto` = oletus `~/.config/coding-agent/data/state.sqlite3`
- `audit_log` (opt-in audit-lokin polku)

`[tools.exec]` (opt-in, oletus pois):
- `enabled = false` (oletus) — `run_shell` ei ole käytössä
- `mode = "allowlist" | "restricted-shell"` (oletus `allowlist`)
- `runner = "local" | "oci"` (oletus `local`)
- `timeout_max = 300`
- `env_allowlist = ["PATH", ...]` — prosessille/kontille välitettävät env-muuttujat
- `commands = [["git","status"], ["python3","-m","pytest","-q"]]` — allowlist-argv (täsmäosuma)
- OCI: `oci_executable` (`docker`|`podman`), `oci_image`, `oci_network` (`none`), `oci_read_only_root`, `oci_memory`, `oci_cpus`, `oci_pids_limit`, `oci_extra_args`

```toml
[tools.exec]
enabled = true
mode = "allowlist"
runner = "oci"
oci_executable = "docker"
oci_image = "python:3.12-slim"
oci_network = "none"
oci_read_only_root = true
timeout_max = 120
env_allowlist = ["PATH", "HOME", "LANG", "LC_ALL", "TERM", "VIRTUAL_ENV"]
commands = [["git", "status"], ["python3", "-m", "pytest", "-q"]]
```

**Hot reload:**
- **`.env`-avaimet:** `~/.config/coding-agent/.env` tarkistetaan kevyesti (mtime) ja ladataan uudelleen muuttuessaan; tiedostossa olevat avaimet päivitetään (`override`), joten avaimen kierto toimii kesken ajon.
- **Config:** aseta `[agent].hot_reload = true`, jos haluat configin uudelleenlatauksen kesken pitkän ajon. Virheellinen uusi config jätetään huomioimatta ja vanha config pysyy käytössä.

Valinnainen J4-pooli: `[nodes.<nimi>]` ja `[pool]` mahdollistavat node-pohjaisen valinnan (prioriteetti/least-loaded/tagit, health/cooldown) opt-inina; ilman niitä käytetään nykyistä provider/chain-logiikkaa. Roolien `prefer_tags` vaikuttaa poolivalintaan kun pooli on käytössä.

## Arkkitehtuuri

Katso `docs/architecture.md`.

## Suunta

Katso `docs/direction.md` visio- ja suuntadokumentista (“OpenCode-tyylinen, mutta hallittavampi ja läpinäkyvämpi”).

## Kehitys

Katso `BACKLOG.md` vaiheistetusta suunnitelmasta ja nykytilasta. Vertailuajot (diff vs edit): `docs/compare-runs/README.md`.
