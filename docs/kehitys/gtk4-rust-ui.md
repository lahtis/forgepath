# GTK4 Rust UI (Linux, opt-in)

Suunnitelma Forgepathin GTK4/Libadwaita-käyttöliittymästä Rustilla. UI on erillinen asiakas: se ei duplikoi agenttilogiikkaa eikä ohita Forgepathin turvallisuus-/Git-polkuja.

Tämä on alkuperäinen toteutussuunnitelma. Ajantasaiset komennot, asetukset ja käynnistysohje ovat [GTK4:n käyttöoppaassa](../../src/forgepath/ui/gtk4/README.md).

## Tuotesuunta

GTK4:n etusivu on projektikohtainen suunnitteluchat. Säädettävä ja piilotettava sivupalkki ryhmittelee keskustelut projektin alle. GTK4 vastaa myös projektiasetuksista ja myöhemmin projektin monitoroinnista. Python-Forgepath toteuttaa käyttäjän sille antamat koodaustehtävät.

Ensimmäinen suunnittelumallin versio käyttää aktiivista keskustelua ja käyttäjän siihen valitsemaa aineistoa. Valitun projektin tiedostojen lukeminen lisätään seuraavassa versiossa. Keskustelujen tallennus ja käyttäjän valitsemat tekstiliitteet ovat käytössä. Suunnittelumallin kytkentä ja muokattava suunnitelmaluonnos ovat seuraavat työvaiheet.

## Tavoite

- Kevyt natiivi Linux-desktop Forgepathille.
- Jatkuva chat-suunnittelu + tausta-ajot (moniajo).
- Selkeä tilakone: suunnitelma -> ajo -> tarkistukset -> oma Git-haara -> käyttäjän merge-päätös.
- Responsiivinen UI: useita ajoja/prosesseja voidaan seurata ilman UI-jumittelua.

## Ei-tavoitteet

- Ei ydinlogiikan uudelleenkirjoitusta Rustiin.
- Ei automaattista mergeä päähaaraan.
- Ei salaisuuksien tallennusta chatti-indeksiin.
- Ei “demo-tilakonetta”: jokaisella tilalla on guardit, persistenssi ja virhepolku.

## Periaate

- **Core/CLI on totuus ajolle.** UI käyttää `forgepath`-komentoja ja JSONL/trace/audit-sopimuksia.
- **Git on totuus koodista.** Haara/commit/diff/testitulokset ratkaisevat.
- **Chat-loki on totuus suunnitelmista/päätöksistä.** Vektori-indeksi on johdettu hakuindeksi.
- **UI on asiakas.** Se käynnistää, näyttää, hyväksyttää ja peruu; orkestrointi pysyy hallittuna.

## Käyttöliittymä (MVP)

```text
┌──────────────────────┬───────────────────────────────────────────────┐
│ + Uusi projekti      │ Projekti / branch / mode / run-status         │
│ Avaa projekti        ├───────────────────────────────────────────────┤
│ Asetukset            │ Chat + task-tapahtumat                        │
│                      │ - käyttäjän viestit                           │
│ Viimeaikaiset        │ - planner/coder/tester/reviewer status        │
│ - repo A             │ - diff-kortti / testitulokset                 │
│ - repo B             │ - branch/merge-toiminnot                      │
│                      ├───────────────────────────────────────────────┤
│                      │ Kirjoita tehtävä...                  [Lähetä] │
└──────────────────────┴───────────────────────────────────────────────┘
```

### Vasen paneeli

- Asetukset (config, provider-env presence, sandbox-profiili, oletus dry-run).
- Uusi projekti / Avaa projekti.
- Viimeaikaiset projektit (XDG state).

### Oikea paneeli

- Chat-suunnittelu jatkuvana.
- Task/event-stream samassa näkymässä, mutta erotettuna tyypeillä.
- Diff-esikatselu, testitulokset, branch-linkki.
- Alaosan composer: Enter lähettää, Shift+Enter rivinvaihto.

## Komennot

Vapaa teksti = suunnittelu, ei koodimuutosta.

| Suomi | Englanti | Toiminto |
|---|---|---|
| `/suunnittele` | `/plan` | Tiivistä chatista suunnitelmaluonnos |
| `/toteuta` | `/run` | Käynnistä task valitusta suunnitelmasta |
| `/toteuta <nimi>` | `/run <name>` | Anna taskille/haaralle nimi ja käynnistä |
| `/peru` | `/cancel` | Peru aktiivinen task |
| `/nayta-diff` / `/näytä-diff` | `/show-diff` / `/diff` | Näytä taskin diff |
| `/yhdista` / `/yhdistä` | `/merge` | Aloita merge-esikatselu (käyttäjän vahvistus vaaditaan) |

Komennot normalisoidaan (pienet kirjaimet, ääkkösvaihtoehdot) niin että suomi ja englanti toimivat samalla tavoin.

## Tilakone

Tilat ovat persisted-tiloja (state_db/JSONL), ei vain UI-muistia.

| Tila | Kuvaus | Seuraavat |
|---|---|---|
| `CHAT` | Vapaa suunnittelu | `PLAN_DRAFT`, `QUEUED` |
| `PLAN_DRAFT` | Suunnitelma koottu chatista | `CHAT`, `QUEUED` |
| `QUEUED` | Odottaa workeria/lukkoja | `PLANNING`, `CANCELLED` |
| `PLANNING` | Planner tuottaa suunnitelman + scope | `CODING`, `FAILED` |
| `CODING` | Coder tekee muutoksen worktreessä | `TESTING`, `CODING`, `FAILED` |
| `TESTING` | Pakolliset tarkistukset | `REVIEWING`, `READY_FOR_BRANCH`, `FIXING`, `FAILED` |
| `REVIEWING` | Reviewer/security (jos käytössä) | `READY_FOR_BRANCH`, `FIXING`, `FAILED` |
| `FIXING` | Rajattu korjausyritys | `TESTING`, `FAILED` |
| `READY_FOR_BRANCH` | Portit läpi, tallennus kesken | `BRANCH_SAVED`, `FAILED` |
| `BRANCH_SAVED` | Oma haara valmis tarkistukseen | `AWAITING_USER_MERGE`, `MERGE_CONFLICT` |
| `MERGE_CONFLICT` | Merge ei puhdas | `QUEUED`, `CANCELLED` |
| `AWAITING_USER_MERGE` | Käyttäjän päätös | `MERGED`, `CANCELLED`, `CHAT` |
| `MERGED` | Yhdistetty käyttäjän toimesta | `CHAT` |
| `FAILED` | Virhe/budjetti/portti | `CHAT`, `QUEUED` |
| `CANCELLED` | Käyttäjän peruuttama | `CHAT` |

### Guardit

- `PLANNING -> CODING`: planner tuotti validin suunnitelman ja tiedostorajauksen.
- `CODING -> TESTING`: diff/edit syntyi ja apply-check/simulaatio ok.
- `TESTING -> READY_FOR_BRANCH/REVIEWING`: required checks pass.
- `REVIEWING -> READY_FOR_BRANCH`: ei estäviä review-löydöksiä.
- `READY_FOR_BRANCH -> BRANCH_SAVED`: worktree puhdas tallennustilassa, branch luotu, muutokset talletettu, metadata kirjattu.
- `AWAITING_USER_MERGE -> MERGED`: vain käyttäjän eksplisiittinen vahvistus.

### Retry/budjetti

- Coder/fix retries rajattu (`max_llm_calls_per_run`, role retry -asetukset).
- Jokainen retry kirjataan traceen.
- Budgetin loppu -> `FAILED` (ei hiljaista looppausta).

## Tausta-ajo ja moniajo

```text
GTK4 UI (Rust)
  -> task submit/status/cancel
Forgepath orchestrator (Python)
  -> queue + worker pool
  -> per-provider semaforit
  -> worktree/lock/handoff
Worker process/task
  -> forgepath --json / orchestrator run
  -> own worktree + branch
  -> trace/audit/state updates
```

Säännöt:

- Yksi task = yksi worktree + yksi branch.
- Rinnakkaisuus vain lock-konfliktittomille taskeille.
- Provider/LAN concurrency rajattu.
- UI saa streamata useaa taskia; kukin taski on oma event-virta.

## Git-haarat ja riippuvuudet

- Onnistunut taski päättyy `BRANCH_SAVED`-tilaan.
- Oletus: `agent/<task>-<timestamp>`.
- Käyttäjä tarkistaa diff/testit ja yhdistää mainiin itse.

Cross-branch riippuvuus:

- Task B voi lukea Task A:n dataa: `git show <commit>:<path>`.
- Kirjaa riippuvuus: `depends_on(task_id, commit, path/scope, type=read_only|build_on)`.
- Jos A muuttuu, B merkitään `stale_dependency`-tilaan/varoitukseen.

## Chat-loki ja vektorimuisti

### Source of truth

Append-only loki (JSONL/SQLite), ei pelkkä vektori:

- viestit (user/assistant/system)
- suunnitelmat/päätökset
- task-tilamuutokset
- diff/test/yhteenvetot
- riippuvuusviitteet

### Derived index

Vektori-indeksi rakennetaan lokista haulle:

- chunkkaus + embedding
- metadata: project_id, task_id, run_id, branch, commit, role, kind, timestamp
- uudelleenrakennettava

### Ei tallenneta indeksiin

- API-avaimet, tokenit, .env-arvot
- salaiset URL-parametrit
- raakabinaarit/suuret turhat logit
- arkaluontoinen data ilman redaktiota

### Haku

- Oletus scope: nykyinen projekti + aktiivinen task.
- Cross-task haku eksplisiittinen.
- Tuloksessa aina lähdeviite (viesti/task/commit/aika).

## Rust-rakenne

Nykyinen luuranko: `src/forgepath/ui/gtk4/`.

Tavoiterakenne:

```text
src/forgepath/ui/gtk4/
  Cargo.toml
  src/
    main.rs
    app.rs
    ui/
      mod.rs
      sidebar.rs
      chat_view.rs
      composer.rs
      task_list.rs
      diff_view.rs
    services/
      mod.rs
      projects.rs
      runner.rs        # forgepath subprocess + JSONL
      state_store.rs   # local UI state/recent projects
    domain/
      mod.rs
      task.rs          # state machine types
      events.rs        # JSONL/event mapping
      commands.rs      # /suunnittele|/plan, /toteuta|/run, /yhdista|/yhdistä|/merge ...
```

## Integraatio Forgepathiin

Ensivaihe (ei daemonia vielä):

- UI käynnistää `forgepath --json --dry-run`.
- Parsii JSONL-eventit chat-näkymään.
- Tallentaa recent projects + chat-lokin paikallisesti.

Toinen vaihe:

- daemon/queue API
- moniajo worktree-pohjalla
- task state DB
- merge-preview

## Testit ja hyväksyntä

- State machine -yksikkötestit: sallitut/eston siirtymät.
- Runner-testit: JSONL-stream, cancel, virhekoodit.
- Git/worktree-integraatio: branch luodaan, ei mergeä ilman käyttäjää.
- UI-testit: sidebar/chat/composer layout, event renderöinti.
- Turva: redaktio ennen loki/embedding.

## Avaimet päätökset

- Python daemon nyt vs. myöhemmin: aloita CLI-subprocess MVP:llä.
- Vektori-store: SQLite+local embeddings ensin.
- Commit-politiikka: automaattinen commit `BRANCH_SAVED`-vaiheessa vai käyttäjän erillinen “tallenna haara”.
- Merge UX: vain ohjeistus vs. `gh`/git-avusteinen merge-nappi.
