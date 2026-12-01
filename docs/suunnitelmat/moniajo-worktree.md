# Moniajo pilvi- ja LAN-malleille (worktree-eristys)

Suunnitelma rinnakkaisten koodaustehtävien ajamiseen Forgepathissa. Tavoite on skaalata kehitystyötä usealla mallilla/providerilla ilman, että agentit sotkevat toistensa tiedostoja, testejä tai tilaa.

## Tavoite

- Ajaa itsenäisiä osatehtäviä rinnakkain pilvi- ja LAN-malleilla.
- Eristää jokaisen workerin tiedostot, Git-haara ja komentoajot.
- Säilyttää nykyinen lineaarinen `--orchestrate`-polku oletuksena ja taaksepäinyhteensopivuutena.
- Kerätä vertailukelpoinen trace/audit-data rinnakkaisajoista ennen oletuskäyttäytymisen muutosta.

## Ei tavoitteita (ensimmäisessä vaiheessa)

- Ei automaattista “agentti ratkaisee kaiken” -moniajoa ilman käyttäjän/orkestroijan rajauksia.
- Ei jaettua kirjoitusoikeutta samaan työpuuhun.
- Ei mallin tuottaman koodin automaattista mergeä ilman deterministisiä tarkistuksia.
- Ei täyttä turvallista sandboxia; OCI/allowlist ovat kovennuksia, eivät täydellisiä eristysrajoja.

## Nykytila (lähtökohta)

- Orkestrointi on lineaarinen ja synkroninen: `core/orchestrator.py`.
- Reititys/failover/quota/cooldown ovat olemassa: `core/router.py`, `core/pool.py`, `core/state_db.py`.
- Git-operaatiot ovat yhden työpuun mallissa: `core/git_ops.py`.
- Havainnointi on olemassa: trace JSONL, audit JSONL, `trace report`.
- `run_shell` on opt-in ja allowlist-rajattu; OCI-runner on opt-in.

## 4 kulmakiveä

### 1. Tiedostojärjestelmän eristys (git worktree)

**Ongelma:** kaksi agenttia samassa hakemistossa ylikirjoittaa tai rikkoo toistensa muutokset.

**Suunnitelma:**
- Planner/orchestrator pilkkoo tehtävän itsenäisiin osiin ja määrittää tiedostorajauksen (scope).
- Jokaiselle workerille luodaan oma `git worktree` ja oma haara `agent/parallel/<run-id>/<task-id>-<slug>`.
- Worker näkee vain oman worktreensa ja saa rajatun tiedostokontekstin.
- Onnistunut tulos tuottaa diffin/artifaktin; merger/reviewer-vaihe tekee `git apply --check`, ajaa tarkistukset ja yhdistää erillisessä merge-vaiheessa.
- Kontekstia ei kirjoiteta worktreehen sisään; worktree poistetaan ajon lopuksi tai käyttäjän pyynnöstä.

**Hyväksyntä:** kaksi workeria muokkaa eri tiedostoja rinnakkain; molempien diffit syntyvät erillisissä worktreeissä ilman ristikkäisiä työpuumuutoksia.

### 2. Mallien ja rajapintojen reititys (rate limit / concurrency)

**Ongelma:** pilvimallit törmäävät 429/kiintiöihin; LAN-mallit törmäävät VRAM/latenssi/konkurrenssirajoihin.

**Suunnitelma:**
- Lisää asynkroninen dispatch-kerros nykyisen router/pool-logiikan päälle (ei korvaa synkronista polkua heti).
- Per-provider rajoitukset: `max_concurrency`, RPM/TPM/token-bucket, cooldown/backoff, quota-aware defer.
- Per-malli roolitus: kevyet tehtävät (haku, luokittelu, testituloksen tiivistys) pienille/nopeille malleille; vaikeat muutokset vahvemmalle mallille.
- API-avainten kierrätys vain eksplisiittisesti konfiguroiduille avainpoolille; ei salaisuuksia lokeihin.
- Cloud/LAN-erottelu: LAN ei käytä samaa quota-politiikkaa kuin pilvi; paikallinen palvelu huomioidaan saatavuus-/kapasiteettisignaalina.

**Hyväksyntä:** simuloidussa 429-burstissa workerit jonottuvat/reitittyvät ilman, että koko ajo kaatuu tai sama avain saa rinnakkaista ylikuormaa.

### 3. Jaettu muisti ja tilanhallinta (handoff / lock)

**Ongelma:** rinnakkaiset agentit eivät näe toistensa tilaa ja voivat muokata samoja rajapintoja.

**Suunnitelma:**
- Keskitetty ajo-tila (`run_id`) trace/auditin päälle: tehtävä, worker, worktree, haara, tila, omistaja.
- Kevyt lukitus: tiedosto-/moduulitasoinen “reservation/lock” ennen workerin käynnistystä. Lukitus on advisory + orkestroijan pakottama.
- Handoff-tietue: mitä rajapintoja/funktioita worker muutti, mitä testejä ajoi, mikä diff/artifakti syntyi.
- Lukot vapautetaan onnistuneessa/epäonnistuneessa lopetuksessa; stale lock tunnistetaan aikakatkaisulla.

**Hyväksyntä:** kahden workerin samaan tiedostoon kohdistuva pyyntö estetään tai serialisoidaan deterministisesti; audit näyttää lukituksen syyn.

### 4. Komentojen suorituksen eristys (sandbox / test isolation)

**Ongelma:** rinnakkaiset pytest/dev-server/portit kaatavat toisensa.

**Suunnitelma:**
- Testit ja komennot ajetaan workerin omassa worktreessä.
- Portit ja väliaikaishakemistot varataan dynaamisesti per worker.
- Oletus: allowlist + paikallinen prosessi omassa cwd:ssä. Opt-in: OCI-kontti per worker (repo/worktree mount, verkko default none, erillinen tmp).
- Ei rinnakkaista kirjoittavaa komentoa samaan resurssiin; kirjoittavat komennot vaativat worker-lukituksen.

**Hyväksyntä:** kahden workerin pytest-ajot samassa repossa eivät jaa samaa cwd:tä eivätkä törmää porttiin/temp-polkuun.

## Ehdotettu arkkitehtuuri

1. **Planner:** pilkkoo pyynnön osatehtäviksi, antaa kullekin `scope`, `acceptance`, `depends_on`, `preferred_role/model_class`.
2. **Orchestrator:** luo `run_id`, rakentaa tehtävägraafin, varaa lukot, luo worktreet, käynnistää workerit rajoitetulla concurrencylla.
3. **Workers:** ajavat omassa worktreessään (coder/tester/reviewer tai yksinkertainen coder+checks), tuottavat diffin, testituloksen ja handoffin.
4. **Merger/Reviewer:** tarkistaa konfliktit, ajaa pakolliset tarkistukset merge-kandidaatille, yhdistää hyväksytyt muutokset tai raportoi konfliktin.

## Vaiheistus

### Vaihe 0 — Speksi ja mittarit (ei rinnakkaisuutta tuotantoon)
- Määrittele task/lock/handoff JSON-skeemat.
- Lisää `run_id`/`task_id`/`worker_id` trace/audit-kenttiin.
- Lisää benchmark: sama tehtäväjoukko lineaarisena vs. simuloituna rinnakkaisena.

### Vaihe 1 — Worktree-elinkaari
- `git_ops`: worktree create/list/remove/prune, branch naming, safe cleanup.
- Orkestroija luo worktreen per tehtävä ja ajaa nykyisen lineaarisen worker-polun siellä.
- Ei vielä useaa workeria yhtä aikaa; varmistaa eristyksen.

### Vaihe 2 — Lukitus ja handoff
- Tiedosto/moduulilukot ja stale-lock recovery.
- Handoff-artifakti: muutetut tiedostot, testit, riskit, avoimet kysymykset.
- Konfliktin tunnistus ennen mergeä.

### Vaihe 3 — Rajoitettu rinnakkaisuus
- Async worker pool, per-provider concurrency/RPM/token-budjetti.
- Pilvi/LAN-profiilit; quota-aware scheduling.
- Rinnakkaisuus vain itsenäisille tehtäville (`depends_on` tyhjä, ei lock-konfliktia).

### Vaihe 4 — Merge/review ja havainnointi
- Merge-kandidaatin deterministiset tarkistukset.
- Konfliktien ratkaisu erillisessä vaiheessa (ei automaattista hiljaista mergeä).
- Trace report: rinnakkaisuusaste, odotusajat, lock-konfliktit, retry/cooldown, kustannus/latenssi.

## Turva ja luotettavuus

- Ei salaisuuksia worktreeihin, lokeihin, handoffiin tai traceen.
- Worker saa vain tehtävän tarvitsemat tiedostot/kontekstin.
- Mallin uloste on epäluotettavaa; merge vaatii testit/tarkistukset.
- Cloud-kontekstissa ei lähetetä paikallisia salaisuuksia tai tarpeetonta koodia.
- Katkoksen jälkeen: tunnista orphan worktree/lock/branch ja tarjoa turvallinen cleanup.

## Testit ja hyväksyntä

- Yksikkötestit: lock, task graph, worktree lifecycle, quota/concurrency scheduler.
- Integraatiotestit: kaksi rinnakkaista worktree-tehtävää, samaan tiedostoon kohdistuva lock-konflikti, 429/retry, test-porttitörmäys.
- Benchmark: lineaarinen vs. rinnakkainen seinäkelloaika, onnistumisaste, merge-konfliktit, kustannus.

## Avoimet päätökset

- Tehtävägraafin formaatti: sisäinen dataluokka vs. JSON/YAML-tiedosto.
- Lock-taso: tiedosto vs. moduuli/symboli.
- Merge-politiikka: automaattinen merge vihreälle vs. aina käyttäjän hyväksyntä.
- Async-ajuri: `asyncio` + threadpool rajapintoihin vai prosessipohjainen worker-malli.
- LAN concurrency: GPU/VRAM-pohjainen rajoitus vs. staattinen `max_concurrency`.
