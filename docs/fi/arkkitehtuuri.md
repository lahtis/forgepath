# Arkkitehtuuri

← [Sisällysluettelo](./README.md)

Tämä dokumentti kuvaa `forgepath`-projektin rakenteen, ajovirran, konfiguraation, roolit ja laajennuspisteet.

## Sisältö

- [Yleiskuva](#yleiskuva)
- [Pääkomponentit](#pääkomponentit)
- [Konfiguraatio](#konfiguraatio-resoluutio-ja-hallinta)
- [Rooliorganisaatio ja pooli](#rooliorganisaatio-j5-käynnissä-ja-j4-poolin-integraatio-perus)
- [Moniajon vaiheistettu polku](#moniajon-vaiheistettu-polku-suunnitelma)
- [Monimalli- ja monipalvelureititys](#monimalli--ja-monipalvelureititys)
- [Promptit ja kontekstipolitiikka](#promptit-ja-kontekstipolitiikka-j1)
- [Tapahtumavirta](#tapahtumavirta)
- [Roolit](#roolit)
- [Git-työnkulku](#git-työnkulku)
- [Konfiguraatio ja laajennuspisteet](#konfiguraatio-ja-laajennuspisteet)
- [Provider-hallinta ja resilienssi](#provider-hallinta-ja-resilienssi)
- [Tunnetut rajoitukset](#tunnetut-rajoitukset)
- [Termit](#termit)

## Yleiskuva

Agentti suorittaa koodausmuutoksia Git-repositoriossa käyttäen OpenAI-yhteensopivia malliendpointteja. Pääpolku (oletus):

1. **Repo map / konteksti** – rakennetaan tiivis projektikartta ja valitaan relevantit tiedostot.
2. **Planner** – tuottaa suunnitelman ja tiedostoehdotukset (JSON).
   Diff-ajossa Plannerin repokartan oletusraja on 12 000 merkkiä ja Coderin 6 000. Tehtävään osuvat polut ja Python-symbolit saavat etusijan. Coderin kartasta jätetään pois tiedostot, joiden koko sisältö on jo mukana tiedostokontekstissa. Reititin sovittaa Plannerin ja Coderin promptit kunkin malliyrityksen konteksti-ikkunaan ja varaa tilaa vastaukselle.
3. **Coder** – tuottaa unified diff -muutoksen.
4. **Reviewer** *(valinnainen)* – arvioi diffiä ennen soveltamista.
5. **Muutoksen soveltaminen.** Agentti vie diffin rivimuutokset tiedostoihin komennolla `git apply`. Jos diff ei sovi tiedostojen nykyiseen sisältöön, agentti voi pyytää mallilta korjatun ehdotuksen. `--dry-run` näyttää ehdotuksen esikatseluna ja jättää työpuun ennalleen. [CLI-liput](./kaytto.md#cli-liput)

Kokeellinen opt-in -polku (**`--tool-loop` / `agent.tool_loop`**, J2): tekstipohjainen JSON-työkalusilmukka (repo-kartta + `repo_evidence` + builtin-työkalut), jossa malli pyytää työkaluja vaiheittain ja lopettaa `final`-vastauksella. Mutaatiotyökalut on estetty `--dry-run`-tilassa.

## Pääkomponentit

- **CLI (modulaarinen paketti `cli/`)**
  - `cli/main.py` – yhteensopivuus-shim (`build_parser`, `main`, `python -m forgepath.cli.main` / entrypoint).
  - `cli/_parser.py` – `build_parser()` ja `main(argv)`, dispatch: `config`-alipuu tai legacy-ajo.
  - `cli/_run.py` – ajologiikka (prompt, `--repo`, `--config`, `--dry-run`, `--no-branch`, `--confirm`, `--audit-log`, `--verbose`, `--save-diff`, `--json`, `--tool-loop`, `--orchestrate`), tapahtumien tulostus ja poistumiskoodit.
  - `cli/_config.py` – konfiguraation hallintakomennot (`config init/show/path/validate`).
  - `cli/_helpers.py` – yhteiset apurit (lokitus, event- ja exit-apurit).
  - `cli/__init__.py` – re-exportit (`main`, `build_parser`, `__all__`).
- **Core**
  - `core/config.py` – konfiguraation polut ja resoluutio (XDG + replace-prioriteetti), `config.toml`-lataus ja validointi (`providers`, `roles`, `agent`, valinnainen `nodes`/`pool`), datamallit + `to_dict/from_dict`, oletuskonfigi ja kirjoitus (`tomli-w` / fallback). Agent-asetuksiin kuuluu mm. `cooldown_seconds`, `max_cooldown_seconds`, `max_llm_calls_per_run` ja `tool_loop`.
  - `core/prompts.py` – keskitetyt LLM-promptit (planner/coder/reviewer, retry-ohjeet), englanniksi, `str.format()`-pohjat, eksplisiittinen lähdeprioriteetti (repo → git-historia → versiodocs → paketit → web last-resort), freshness/epävarmuusohjaus ja `PROMPT_VERSION`.
  - `core/router.py` – roolikohtainen endpoint-ketju, fallback, API-avaimen tarkistus, virheiden normalisointi ja provider-health/circuit breaker (eksponentiaalinen cooldown + jitter/max, half-open-kokeilu cooldownin jälkeen, virhetyyppikohtainen käsittely). Tukee valinnaista node-poolia: jos `NodePool` on konfiguroitu, router yrittää poolivalintaa (model/role/tag-preferenssit) ennen role-specific/chain-polkuja ja palaa nykyiseen chain-logiikkaan jos sopivaa nodea ei ole/ei onnistu.
  - `core/pool.py` – J4:n node-pooli (perus): `Node`, `NodeState`, `NodeHealth`, `NodeSlot`, `PoolConfig`, `NodePool` (synkroninen valinta prioriteetti + least-loaded + tagit, capacity/active_count, node-tason health/cooldown/circuit-breaker ja half-open-probe). Integraatio on opt-in ja taaksepäinyhteensopiva.
  - `core/providers/openai_compat.py` – OpenAI-yhteensopiva `/chat/completions`-kutsu, transienttien virheiden retry/backoff ja turvalliset HTTP-polut.
  - `core/observability.py` – kevyt request-trace/havainnointi (`contextvars`, `trace_span`, JSONL-tapahtumat, perus-redaktio, valinnainen `FORGEPATH_TRACE_FILE`-sinkki). Tallentaa mm. `selection_path`, `node`, token-käytön ja best-effort TTFT:n (non-streaming proxy) sekä rikastetut request-yhteenvedot.
  - `core/trace_report.py` – trace-tiedostojen aggregointi/raportointi (latenssi/TTFT/tokenit, virheet/failoverit, selection/provider/node-jakaumat); CLI: `forgepath trace report <trace.jsonl>`.
  - `core/audit.py` – opt-in audit-loki (JSONL): `tool_call`/`branch`/`apply`-tapahtumat, `request_id`, `duration_ms`, `error_type`, redaktoidut argumenttiyhteenvedot ja best-effort kirjoitus (ei kaada ajoa). Konfigurointi CLI:llä, `agent.audit_log`illa tai `FORGEPATH_AUDIT_LOG`illa.
  - `core/context.py` – projektikartta (Python AST ja kevyt yhteenveto muille), tiedosto- ja kokorajat sekä graafilla ja avainsanoilla täydennetty kontekstivalinta.
  - `core/python_graph.py` – projektikartan Python-puiden tuontien ja kutsujen ratkaisu sekä suoraan liittyvien tiedostojen järjestäminen.
  - `core/code_intel.py` – kevyt Python-koodianalyysi (AST-symbolit, syntaksivalidointi, AST-chunkkaus, symboliyhteenvedot).
  - `core/navigation.py` – valinnainen `jedi`-pohjainen navigaatio (`goto_definition`, `find_references`) ja kevyt työkalukuvausrajapinta (lazy/optional).
  - `core/tools/` – yhtenäinen työkalu-API (J2-pohja): `Tool`/`ToolRegistry`, parametriskeemojen muodostus, suoritusapurit (`exec.py`: `ExecSpec`/`ExecRunner`, `LocalRunner`, `OciRunner` opt-in; timeout, `stdin=DEVNULL`, env-allowlist-sanitointi, perus-blocklist, tulosteiden rajaus; best-effort guardrails), tulosten tiivistys (`result.py`) ja työkalut.
    - Repo/git/validointi: `read/write/edit_file`, `list_dir`, `grep`, `semantic_search` (`auto|vector|lexical`, paikallinen vektori-indeksi + fallback), `semantic_index_build`, `git_status/diff/log/blame`, `python_symbols/validate`, `run_tests/run_linter/run_typecheck/run_tsc/run_eslint`, `run_shell` (opt-in, `[tools.exec] enabled=true`; `allowlist` täsmä-argv + `shell=False`; runner `local|oci|bwrap`, OCI: docker/podman, bwrap: Linux bubblewrap, repo `/work`, network none oletus, read-only rootfs/explicit binds).
    - LSP (valinnainen, `FORGEPATH_LSP_COMMAND`): `lsp_workspace_symbols/definition/references/hover/diagnostics/code_actions/rename` ja `lsp_apply_workspace_edit` (repo-rajattu mutaatio WorkspaceEditille, dry-runissa estetty).
    - Docs/rekisterit/web (rajatut): `package_info`, `fetch_docs` (PyPI/npm/crates.io, versio/freshness/source-priority) ja `web_search` (opt-in, paikallinen SearXNG tai yleinen JSON-haku, tiukat policy-rajaukset, last-resort).
    - Työkaluspeceissä mukana reititysmetatieto (`priority_group`, `source_type`, `use_when`); tulosmeta sisältää luotettavuus/epävarmuusarvion (`reliability`, `confidence`, `stale_risk`, varoitukset) ja tool-loop seuraa havaintoja ristiriitojen/vanhentumisriskien tunnistamiseksi.
  - `core/semantic_index.py` – paikallinen vektori-indeksi (SQLite, chunkkaus + hashing-embeddingit) ja haku; `core/tree_sitter_intel.py` valinnainen tree-sitter-chunkkaus; `core/lsp_client.py` valinnainen LSP-stdio-asiakas (navigaatio, diagnostiikka, code action/rename). Tool-loop käyttää token-arvioon perustuvaa konteksti-/tulosbudjetointia ja relevance-priorisoitua, pysyvämpää scratchpad-muistia pitkissä sessioissa.
  - `core/git_ops.py` – Git-operaatiot (tila, haara, agenttihaaran luonti, `git apply`, diff, rollback, grep) sekä historian haku kontekstiksi (`blame`, `log -S`, polun commit-historia).
  - `core/engine.py` – orkestrointi ja tapahtumavirta (`AgentEvent`), käyttää `core/prompts.py`:n promptteja ja kokoaa `repo_evidence`-kontekstia (git-historia + symbolit), sekä hallinnoi request-tracen elinkaaren.
  - `core/utils/*` ja `core/errors/*` – turvalliset HTTP-apurit ja virheiden normalisointi/parsiminen.

## Konfiguraatio (resoluutio ja hallinta)

- **Tiedosto/skeema:** `config.toml` (`providers`, `roles`, `agent`; valinnainen opt-in `[nodes.*]` ja `[pool]` node-poolia varten), taaksepäinyhteensopiva nykyisen skeeman kanssa.
- **Resoluutio (replace-prioriteetti, ei mergeä):**
  1. Eksplisiittinen `--config <path>`
  2. Paikallinen `./config.toml` (cwd)
  3. Repo-konfigi `<repo>/config.toml`
  4. Globaali XDG `~/.config/forgepath/config.toml` (`platformdirs.user_config_dir("forgepath")`)
  5. Jos ei löydy: oletuspolku `./config.toml` (default-missing) → selkeä latausvirhe ja exit-koodi 2
- **Yhtenäinen integraatio:** CLI/ajopolku ratkaisee ja lataa konfigin `core/config.py`:n kautta; `ModelRouter` rakennetaan ladatusta `AgentConfig`ista. Jos `[nodes]` on määritelty, routerille muodostetaan `NodePool` (muuten `node_pool=None` ja käyttäytyminen säilyy nykyisenä).
- **Hallintakomennot:** `forgepath config path|show|validate|init`
  - `show` tulostaa effective-konfiguraation lähteen/polun kanssa ja peittää salaisuudet (API-avaimia ei tallenneta konfigiin; env-viittaukset näytetään).
  - `init` luo oletuspohjan globaaliin, repo-hakemistoon tai annettuun polkuun (`--force` ylikirjoitukseen).

Yksityiskohdat kentistä ja esimerkeistä: [Konfiguraatio](./konfiguraatio.md).

## Rooliorganisaatio (J5, käynnissä) ja J4-poolin integraatio (perus)

- `core/roles.py` – roolimalli (`Role`), jaettu tila (`SharedContext`), roolikohtainen konteksti (`RoleContext`), tulos (`RunResult`) ja `TestResults`; kontekstin näkyvyys rajataan roolikohtaisesti (esim. reviewer ei näe coderin työkalutuloksia/tiedostosisältöä).
- `core/orchestrator.py` – lineaarinen orkestrointi diff-flow’ssa: planner → coder (diff) → valinnainen tester (automaattinen validointihavainto) → valinnainen security (tietoturvalöydökset) → valinnainen reviewer (+ korjausyritys asetuksen mukaan); hyödyntää nykyistä `router`/`git`/kontekstivalintaa ja säilyttää nykyisen engine-polun rinnalla.
- `core/skills.py` lukee taitojen YAML-metatiedot asetetusta hakemistosta. Orkestroija lataa ohjetekstin ja rajatut viitteet vasta roolin taitovalinnan jälkeen. `forgepath skills list` käyttää samaa metatietorekisteriä.
  - **Phase B content-failure-eskalaatio:** toistuvat content/format-virheet (`invalid_diff`, `apply_check_failed`, edit JSON/validation/coverage) lasketaan per coder-provider. `agent.max_diff_attempts_per_provider` (oletus 3) jälkeen provider suljetaan ajon jäljeltä osalta, coder-konteksti resetoidaan puhtaaseen peruspohjaan ja jatketaan seuraavaan coder-chain-provideriin. Ei quarantinea content-failuresta. Audit/trace: `provider_escalation`; diff→edit-fallback jää formaattistrategiaksi.
  - Kun `roles.tester.enabled` on käytössä, orkestrointi kopioi työhakemiston Gitin seuraamat ja ohittamattomat seuraamattomat tiedostot väliaikaiseen hakemistoon. Se soveltaa ehdotetun diffin kopioon ja ajaa siellä oletuksena `run_tests`-validoinnin samoilla aikarajoilla kuin työkalussa. Kopio poistetaan tarkistuksen jälkeen. Kun `roles.tester.required_checks` on määritetty, jokainen pakollinen tarkistus ajetaan omassa kopiossaan. Reviewer näkee tarkistusten tiivistetyt `TestResults`-tulokset. Koodari saa pakollisten tarkistusten virheyhteenvedon uutta yritystä varten myös ilman revieweria. Orkestrointi ajaa tarkistukset uudelleen jokaiselle ehdotukselle ja soveltaa muutoksen vasta niiden läpäisyn jälkeen. [Testerin käyttöesimerkki](./kaytto.md#testaa-ja-katselmoi-ehdotettu-muutos)
- CLI-lippu `--orchestrate` käyttää orkestrointirunkoa opt-inina.
- **Roolikohtainen konfiguraatio ja ajonaikainen valinta (taaksepäinyhteensopiva):** `roles.<name>` tukee `chain`-kentän lisäksi asetuksia kuten `enabled`, `retry_on_changes`, sekä `model`, `provider`, `prefer_tags`, `temperature`. `AgentConfig` tarjoaa `role_settings`/`is_role_enabled`/`reviewer_retry_enabled`.
  - Engine/orkestrointi rakentavat roolikohtaisen vihjeen (`RoleHint`) ja välittävät sen routerille (mukaan lukien `prefer_tags`).
  - `ModelRouter` yrittää ensin poolivalintaa (jos `[nodes]`/pooli on käytössä ja ehdokas kelpaa), sitten roolikohtaista provider/model-valintaa ja lopuksi normaalia chain-failoveria. Provider-tason circuit breaker/health ja run-budjetti säilyvät; node-tasolla pooli ylläpitää omaa health/cooldown-tilaa ja fallbackia.
  - Trace tukee valintapolun havainnointia (`selection_path` esim. `node`, `node_fallback`, `role_specific`, `chain`) sekä `role_selection_fallback`/cooldown-tapahtumia ja `node`-kenttää. `prefer_tags` vaikuttaa poolivalintaan vain kun node-pooli on konfiguroitu (opt-in).

## Moniajon vaiheistettu polku (suunnitelma)

Tavoite: skaalata kehitystyötä rinnakkaisilla agenteilla ilman, että ne sotkevat toistensa työtä. Lineaarinen `--orchestrate`-polku pysyy oletuksena, kunnes rinnakkaispolku on mitattu ja vakaa. Yksityiskohdat: [Moniajo pilvi- ja LAN-malleille (worktree-eristys)](../suunnitelmat/moniajo-worktree.md).

```mermaid
flowchart TD
    A["Nykytila: lineaarinen oletus<br/>planner → coder → tester/reviewer"] --> B["Vaihe 1: worktree-eristys<br/>oma worktree + haara / worker"]
    B --> C["Vaihe 2: lock + handoff + per-worker trace<br/>jaettu tila, tiedosto-omistus, audit/trace"]
    C --> D["Vaihe 3: rajoitettu worker-pooli<br/>asyncio/semaforit tai prosessipooli<br/>provider/LAN concurrency + quota-aware scheduling"]
    D --> E["Vaihe 4: automaattinen merge/review<br/>vain determinististen gatejen jälkeen"]

    B -.-> G1["Gate: ei ristikkäisiä työpuumuutoksia"]
    C -.-> G2["Gate: lukot/handoff näkyvät, stale lock recovery"]
    D -.-> G3["Gate: ei 429/portti/cwd-törmäyksiä, mitattu hyöty"]
    E -.-> G4["Gate: diff-scope, testit/lint/typecheck,<br/>konfliktinratkaisu, hyväksymispolitiikka"]
```

### 4 kulmakiveä

| Kulmakivi | Ratkaisu | Forgepath-huomio |
|---|---|---|
| **Tiedostojärjestelmän eristys** | `git worktree` per worker: oma haara `agent/parallel/<run-id>/<task-id>-<slug>`, oma cwd, ei jaettua kirjoitusta samaan työpuuhun. | Käytä olemassa olevaa worktree/Git-työkalupohjaa; kontekstia ei kirjoiteta worktreehen pysyvästi, cleanup ajon lopuksi. |
| **Mallien ja rajapintojen reititys** | Keskitetty dispatch: per-provider/node/API-key concurrency, RPM/TPM/kiintiöbudjetti, exponential backoff, quota-aware defer. | Reuse `router/pool/state_db`-signaalit; kevyet tehtävät voivat käyttää kevyempiä malleja vain mitatun evidenssin perusteella, ei arvauksella. |
| **Jaettu muisti ja tilanhallinta** | Keskitetty `run_id`-tila: lock/reservation, handoff, status, omistaja, aikakatkaisu stale lockille. | `state_db`/trace/audit ovat luonnollisia; lock on advisory + orkestroijan pakottama, ei pelkkä muisti. |
| **Komentojen suorituksen eristys** | Komennot workerin omassa worktreessä; dynaamiset portit/tmp; opt-in OCI per worker. | `run_shell` on opt-in ja allowlist-rajattu; OCI ei ole täydellinen sandbox. Kirjoittavat komennot vaativat worker-lukituksen. |

### Käytännön rajat

- **Ei automaattista hiljaista mergeä:** merge/review vaatii deterministiset gate:t (scope, testit, lint/typecheck, konfliktit, hyväksyntä).
- **Idempotenssi:** worker voi kaatua; tilan pitää kertoa mitä on tehty/commitoitu/testattu.
- **Havainnointi:** per-worker `run_id/task_id/worker_id/request_id`, trace, kustannus/latenssi/retry/cooldown.
- **Taaksepäinyhteensopivuus:** lineaarinen polku ja nykyinen CLI/API pysyvät oletuksena.

## Monimalli- ja monipalvelureititys

Forgepath tukee monimallireititystä (Multi-Model Routing) ja monipalvelureititystä (Multi-Provider Routing). Saman roolin ketju voi sisältää useita malleja samalta tai eri tarjoajilta. Paikallinen Ollama ja OpenAI-yhteensopivat pilvipalvelut voivat kuulua samaan ketjuun. [Konfiguraatioesimerkki](../../config.toml) · [Tarjoajakohtaiset ohjeet](./providerit/README.md)

### Roolit ja mallitagit

Roolit määrittävät, mihin vaiheeseen mallia käytetään (esimerkiksi planner, coder, reviewer, tester, security). Mallien roolitagit kuvaavat rooleja, joissa malli voi toimia (sallittujen roolien lista), ei kieltoa. Samaa palvelua voi käyttää eri rooleissa, kun rooli sallitaan eikä sama palvelu tule peräkkäin samaan reititysjonoon. GTK4-projektiasetuksissa varapalvelut tallentuvat roolikohtaisesti (`role_backup_services`).

### Ominaisuudet ja tila

| Ominaisuus | Tila |
|---|---|
| Monimallireititys | Toteutettu |
| Useiden palveluntarjoajien tuki | Toteutettu |
| Paikalliset Ollama-mallit | Toteutettu |
| Pilvipalveluiden mallit | Toteutettu OpenAI-yhteensopiville rajapinnoille |
| Roolipohjainen mallivalinta | Toteutettu roolikohtaisilla asetuksilla ja ketjuilla |
| Automaattinen failover | Toteutettu siirtymällä seuraavaan käyttökelpoiseen malliin |
| Jäähy (cooldown) | Toteutettu tarjoaja–mallipareille ja solmuille |
| Katkaisija (circuit breaker) | Toteutettu. Jäähyn jälkeen sallitaan kokeilukutsu (half-open). |
| Mallipooli (Model Pool) | Toteutettu valinnaisena solmupoolina |
| Virhekoodipohjainen reititys | Toteutettu HTTP-statusten ja tarjoajien virhekoodien perusteella |
| Kiintiöitä ennakoiva reititys | Perustoteutus käytettävissä asetuksella `[agent.rate_limits]` ja `enabled = true`. Kiintiöikkunoiden tunnistus ja pyynnön tokenarvio ovat jatkotyötä. |
| Benchmark-pohjainen mallivalinta | Suunnitteilla |

`ModelRouter` kokeilee solmupoolia, kun se on käytössä kyseiselle kutsulle, sitten erikseen määritettyä roolikohtaista tarjoajaa tai mallia ja lopuksi roolin `chain`-ketjua. Pooli huomioi esimerkiksi solmun prioriteetin, kuormituksen ja roolin suosimat tunnisteet. Kun kiintiöreititys on käytössä, jäljellä oleva kiintiö, palautumisaika, määritetty prioriteetti ja hinta sekä mitattu latenssi voivat vaikuttaa poolin ja ketjun järjestykseen. [Solmupoolin asetukset](./konfiguraatio.md#node-pooli) · [Ennakoiva reititys](./virhekoodit-ja-reititys.md#ennakoiva-reititys)

| Toteutustiedosto | Vastuu |
|---|---|
| [core/router.py](../../src/forgepath/core/router.py) | Roolivalinta, varaketju, kiintiöreititys ja tarjoaja–malliparin katkaisija |
| [core/pool.py](../../src/forgepath/core/pool.py) | Solmuvalinta, kuormitus ja solmukohtainen katkaisija |
| [core/errors/](../../src/forgepath/core/errors/) | HTTP- ja tarjoajavirheiden normalisointi ja luokittelu |
| [core/observability.py](../../src/forgepath/core/observability.py) | Reititysvalintojen, virheiden ja mallikutsujen mittareiden jäljitys |
| [core/providers/openai_compat.py](../../src/forgepath/core/providers/openai_compat.py) | Yhteinen OpenAI-yhteensopiva sovitin paikallisille ja pilvipalveluille |
| [config.toml](../../config.toml) | Tarjoajien, mallien, roolien ja kiintiöreitityksen asetukset |

### Havainto vertailuajosta 1.17

Diff-ajon tehtävässä 06 Groqin coder-kutsu palautti HTTP 429:n. Trace kirjasi `RATE_LIMIT_EXCEEDED`-virheen, jäähyn käynnistävän `circuit_open`-tapahtuman ja `failover`-tuloksen. Reititin ohitti jäähyllä olleen Geminin, ja seuraava yritys OpenRouterilla onnistui. Myöhemmässä reviewer-kutsussa Groq ohitettiin jäähyn vuoksi. [Tehtävän 06 trace](../compare-runs/1.17/diff/trace-06-refactor-app-py-add-a-helper-function-format-messa.jsonl) · [Vertailuraportti](../compare-runs/1.17/results.md#9-provider-vaihdot-429rate_limit-ja-cooldown-trace)

### Adaptiivinen monimallireititys

Suunniteltu adaptiivinen monimallireititys (Adaptive Multi-Model Routing) laajentaa nykyistä reititintä tehtäväkohtaisella mallivalinnalla. Valinnassa on tarkoitus hyödyntää tehtävän vaikeutta, mallin aiempaa onnistumisastetta vastaavissa tehtävissä, toistettavien benchmarkien tuloksia, vastausnopeutta, jäljellä olevia API-kiintiöitä, käyttökustannuksia ja paikallisen laitteiston resursseja.

**Toteutettu signaalitaso (A–E):** `providers suggest/check --suggest` tuottaa dataan perustuvan korvausehdotuksen (`/models` + `model_stats` + `model_stats_task_class` + provider_health/quarantine), eikä kirjoita configia oletuksena. `agent.auto_sync_models=apply` sallii turvallisen 1:1-applyn guardraileilla (`.bak`, kommenttisäilyttävä TOML-patch, audit `config_model_sync`, ei `--json`/CI ilman `--force-apply`). Kun `auto_sync_models` on `suggest/apply`, router emittoi pysyvästä mallivirheestä `model_sync_suggestion`-trace-eventin ja hakee tarvittaessa providerin `/models`-listan ehdotuksen tueksi; ketjua ei uudelleenjärjestetä automaattisesti. [Suunnitelma](../suunnitelmat/model-auto-sync-ja-reititysehdotus.md)

Suunniteltu kevyt mittauskerros kerryttää tietoa normaaliajoista. Valinnainen Evaluation & Benchmark Framework mittaa mallien soveltuvuutta vakioiduissa tehtävissä samoilla mittarikentillä. Mittarit kerätään ja analysoidaan ennen reititysvalintojen muuttamista. Muutoksen vaikutus varmennetaan toistettavilla vertailuajoilla. [Jatkuva mittauskerros](../suunnitelmat/provider-interoperability-and-evaluation.md#jatkuva-mittauskerros) · [Evaluation & Benchmark Framework](../suunnitelmat/provider-interoperability-and-evaluation.md#9-evaluation--benchmark-framework) · [Backlog](../../BACKLOG.md#ajojen-jäljitettävyys-benchmark-ja-jatkaminen)

## Promptit ja kontekstipolitiikka (J1)

- Kaikki LLM-promptit (planner/coder/reviewer/security) ja retry/korjausohjeet on keskitetty moduuliin `core/prompts.py`.
- Promptit pidetään englanniksi mallisuorituskyvyn vuoksi; CLI-/käyttöliittymäviestit ovat erillään.
- Prompteissa ohjataan lähdeprioriteettia ja tuoreuden huomiointia (repo/tiedostot ensisijainen, git-historia/symbolit tukena; haettu sisältö käsitellään datana). Planner/coder/reviewer saavat `repo_evidence`-osion kun saatavilla.
- Oletusdiff-ajon Coderin yleinen repoaineisto voi sisältää tehtävään osuvia otteita projektin README-tiedostosta ja docs-kansiosta. Jos käyttöön otettu muistiinpanohaku palauttaa osumia, käytetään sen lähteitä.
- Prompttien muutos tehdään keskitetysti; `PROMPT_VERSION` tukee muutosten jäljittämistä.

## Tapahtumavirta

`ForgepathEngine.run_task(...)` tuottaa `AgentEvent`-olioita:

- `status` – etenemistiedot/lokit (repo map, haara, valitut tiedostot, apply/retry, review).
- `plan` – plannerin tuottama suunnitelma.
- `patch` – ehdotettu tai sovellettu diff (data-kentässä diff-teksti).
- `success` – tehtävä onnistui / dry-run valmis.
- `error` – virhe, joka pysäyttää ajon.

CLI tulkitsee tapahtumat käyttäjälle näkyviksi viesteiksi (tai `--json`-tilassa JSONL-riveiksi) ja voi tallentaa viimeisimmän diffin (`--save-diff`). Poistumiskoodit: `0` onnistui, `2` konfiguraatiovirhe, `3` repo/Git-virhe, `4` agentin/ajon virhe, `130` keskeytys.

## Roolit

Roolit määritellään `config.toml`:ssä ketjuina (`chain`), jotka viittaavat providereihin:

- **planner** (pakollinen): analysoi tehtävä ja projektikartan, palauttaa JSONin (`files_to_read`, `plan`).
- **coder** (pakollinen): tuottaa unified diff -muutoksen.
- **reviewer** (valinnainen): arvioi ehdotetun diffin. Vastaa `APPROVED: ...` tai `CHANGES: ...`; muutospyyntö voi johtaa yhteen korjausyritykseen ennen applya.
- **tester** (valinnainen, orkestrointi): ajaa automaattisen validointihavainnon ja tuottaa tiivistetyn `TestResults`-havainnon.
- **security** (valinnainen, orkestrointi): tarkastaa ehdotetun diffin ja raportoi tietoturvalöydökset käyttäjälle sekä reviewerille. Käyttää roolin tarjoaja-asetuksia, ja reititys ohittaa yhteisen solmupoolin.

Router kokeilee roolin ketjun endpointteja järjestyksessä ja siirtyy seuraavaan virheen/cooldownin/puuttuvan avaimen/normalisoidun virhetilan perusteella.

## Git-työnkulku

- Ajon alussa raportoidaan työhakemiston tila ja nykyinen haara.
- Oletuksena muutoksia varten luodaan/vaihdetaaan agenttihaara (`agent/<timestamp>-<slug>`).
- `--dry-run`: ei luo haaraa eikä sovella muutoksia, mutta tuottaa diff-ehdotuksen.
- `--confirm` (interaktiivinen, ei `--json`): kysyy hyväksynnän ennen `git apply`a; hylkäys estää applyn ja kirjautuu audit-lokiin `apply outcome="skipped"` (kun auditointi käytössä). `--dry-run` ohittaa promptin.
- `--no-branch`: soveltaa muutokset nykyiseen haaraan.
- `git apply --recount --whitespace=nowarn` -patchille; epäonnistuessa coderille annetaan virhe + kontekstiote ja yritetään uudelleen (rajattu määrä). Branch/apply-tapahtumat voidaan kirjata audit-lokiin.

## Konfiguraatio ja laajennuspisteet

- **Uudet providerit (OpenAI-yhteensopivat):** lisää `[providers.<nimi>]` (`base_url`, `model`, `api_key_env`, `timeout`) ja viittaa siihen rooliketjuissa. Sama HTTP-asiakas toimii yhteensopiville rajapinnoille.
- **Ei-yhteensopivat/erikoisproviderit:** toteuta oma kutsulogiikka `core/providers/`-alle ja sovita `ModelRouter`/provider-rajapinta tarvittaessa.
- **Kontekstistrategia:** laajenna `core/context.py` (parempi kielen tuki, heuristiikat, token-budjetointi, indeksit).
- **Työkalut/validointi:** lisää vaiheita engineen (testien ajo, lint, commit) tai uusia event-tyyppejä CLI:lle.
- **Roolit ja promptit:** uusia rooleja voidaan lisätä konfigiin ja käyttää enginen laajennuksissa; roolikohtaiset ohjeet ylläpidetään `core/prompts.py`:ssä.

## Provider-hallinta ja resilienssi

- **Mallien live-tarkistus (`providers check`):** `forgepath providers check --config ...` hakee jokaisen konfiguroidun providerin `/v1/models`-listan ja vertaa konfiguroitua `model`-ID:tä. Malli-ID normalisoidaan (`models/<id>` == `<id>`), jotta OpenAI-yhteensopivat/Gemini-tyyppiset muodot eivät aiheuta väärää “puuttuu”-tulosta. Puuttuva konfiguroitu malli voidaan merkitä state_db:hen NOT_FOUND/quarantine-tilaan (`--no-mark` estää). `/models`-pyynnöissä käytetään kuvaavaa `User-Agent`-headeria (Cloudflare Browser Integrity Check / 1010).
- **Mallien synkronointi (`providers sync`):** `providers sync` on oletuksena dry-run. `--apply` päivittää puuttuvan `providers.<name>.model`-arvon ensimmäiseen live-listasta löytyvään ehdokkaaseen, luo `.bak`-varmuuskopion ja päivittää vain mallimääritysten arvot. Päivitys säilyttää kommentit ja muotoilun.
- **Virhetyyppikohtainen jäähy.** Puuttuva tai maksullista tilausta edellyttävä malli saa 24 tunnin mallikohtaisen karanteenin. Virheellinen pyyntö tai yleinen käyttöoikeusvirhe ohjaa seuraavaan malliin ilman jäähyä. Kutsurajat ja tilapäiset virheet voivat pidentää jäähyä eksponentiaalisesti. [Virhekoodit ja mallien reititys](./virhekoodit-ja-reititys.md)
- **Mallikohtaiset laatutilastot (opt-in):** kun `agent.state_db` on käytössä, router kirjaa per `(provider, model)` -aggregaatiot (`model_stats`: calls/successes/errors/latency/failure_class_counts) ilman promptteja tai sisältöä. `forgepath providers stats` näyttää tilastot.
- **Näkyvyys:** kun provider menee cooldowniin tai failover tapahtuu, reititin kirjaa `circuit_open`/provider-health-tapahtumia ja orkestrointi emittoi selkeän status-varoituksen (`PROVIDER DOWN/RATE-LIMITED`, `Provider in cooldown, skipping`, `Trying fallback...`). Virhe-eventtiin liitetään deduplikoitu provider-issue-yhteenveto, jotta syy näkyy myös epäonnistuneessa ajossa. `trace report` näyttää per-provider `429/rate_limit` ja `cooldown_events` sekä provider-escalations/fallbackit.

## Tunnetut rajoitukset

- Syvä koodianalyysi vain Pythonille (AST); muut kielet kevyellä tasolla.
- Kontekstin ja diffien laatu riippuu valituista malleista ja rajauksista.
- Ei automaattista commitointia; käyttäjä tarkistaa ja committoi muutokset itse.
- Safe HTTP -rajoitteet (ulkoiset/sisäiset kutsut, host/rajat) voivat vaatia huomiota erikoisympäristöissä.

Yksityiskohtaisempi lista: [Rajoitukset ja tunnetut ongelmat](./rajoitukset-ja-tunnetut-ongelmat.md).

## Termit

| Termi | Merkitys |
|---|---|
| **Planner / Coder / Reviewer / Tester** | Agentin roolit tehtävän analyysiin, muutoksen tuottoon, katselmointiin ja validointiin |
| **Chain** | Roolin fallback-järjestys providerien välillä |
| **Node / Pool** | Valinnainen suorituspääte ja sen valinta/health-hallinta |
| **Tool loop** | Kokeellinen opt-in -silmukka, jossa malli pyytää työkaluja vaiheittain |
| **Orchestrate** | Opt-in roolipohjainen diff-orkestrointi |
| **Trace** | Havainnointitapahtumat ajosta (latenssi, valinta, virheet) |
| **Audit** | Opt-in JSONL-loki työkalu- ja git-toiminnoista |
| **Runner** | Komennon suorittaja: `local` tai `oci` |
| **Guardrail** | Best-effort rajoitus; ei täydellinen turvallisuusraja |
