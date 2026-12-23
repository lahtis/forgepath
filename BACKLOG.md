# forgepath – Toteutusbacklog

Valmiit osiot löytyvät tämän tiedoston merkityistä tehtävistä ja [muutoshistoriasta](CHANGELOG.md).

Tavoite: tehdä projektista asennettava, konfiguroitava ja luotettavasti ajettava paikallinen Git-koodausagentti.

Suuntalinja ja visio: [docs/direction.md](docs/direction.md).

[Tehtävien poiminta ja riippuvuuksien seuranta](AGENTS.md#recording-changes) ohjaa valmiiden jatkotehtävien avaamista työn edetessä.

- [ ] **EXEC-SANDBOX-1** Varmenna Firejail ja gVisor (`runsc`) tuetuissa Linux-ympäristöissä. Forgepathin ajurit ja GTK4-valinnat on lisätty.
  - Riippuvuudet. Nykyinen komentoallowlist ja OCI-ajuri (valmis), paikallinen Firejail-profiili ja konttimoottoriin rekisteröity `runsc` (ajonaikaiset edellytykset).

## Jatkokehitys · mallikonteksti ja reititys

- [ ] **THINK-1** Toteuta [palvelu–malli-kohtaiset thinking- ja lämpötila-asetukset, päälle/pois sekä oletus ja manuaalinen arvo](docs/suunnitelmat/malli-ja-palvelukohtainen-thinking.md).
  - Riippuvuudet. Nykyiset tarjoajakohtaiset pyyntöparametrit ja roolireititys (valmiita).
- [ ] **THINK-2** Lisää thinking- ja lämpötilavalinnat GTK4:n Mallirajoihin, ajon ohitus ja tiedot Ajohistoriaan.
  - Riippuvuudet. THINK-1 (avoin) sekä GTK4:n Mallirajat ja Ajohistoria (valmiita).
- [ ] **THINK-3** Valitse thinking-taso automaattisesti ja nosta tai laske lämpötilaa rajatusti roolin, toistuvan virheen ja jäljellä olevan budjetin perusteella.
  - Riippuvuudet. THINK-1 ja THINK-2 (avoimia), API-BUDGET-2 ja nykyiset korjausyritykset (valmiita).

- [ ] **ML-CATALOG-1** Täydennä [pilvimallikatalogiin](docs/suunnitelmat/pilvimallien-kayttotarkoitukset-ja-reititys.md#ml-catalog-1--käyttötarkoitukset-ja-hintatasot) käyttötarkoitukset, tarjoajakohtaiset ilmaiset ja maksulliset tasot sekä tiedon lähteet.
  - Riippuvuus. GTK-CLOUD-MODEL-HELP:n tarjoaja-, malli- ja tagitietokanta (valmis, nykyinen lähtökohta).
  - GTK4:ään lisätty Models.dev-, OpenRouter-, Gemini API- ja Hugging Face -tagien taustatuonti lähde- ja aikatietoineen. Käyttötarkoitusten kattavuus on avoinna. Automaattisten tagien tuonti on varmennettu oikeilla neljän lähteen vastauksilla GTK-CLOUD-METADATA-1:ssä. Tietokantapolun omistajuusvirhe korjattu GTK4:n hintanäkymän käsittelijässä. Sivunvaihto käyttää valmiita SQLite-pohjaisia hakutuloksia. Hintojen ja tagien taustapäivitykset säilyttävät näkyvän tarjoajasivun, kun se yhä täsmää suodattimiin. GTK4 rakentaa mallirivejä näkyvälle alueelle vierityksen mukaan, myös suurella tarjoajasivulla. Tagit luetaan avattaessa SQLite-välimuistista. Katalogin ja tagien taustatuonti käynnistyy vain Päivitä-painikkeesta. Uuden mallin tagit käsitellään mallikohtaisesti ilman koko katalogin uudelleenhakua. Haku käyttää välimuistissa olevia tagien käännöksiä. Valinta-apu suodattaa erikseen ilmaisen reitin sisältävät, vain maksulliset sekä tuntemattoman hintatason mallit. Mallitunnuksen erillinen free-loppumerkintä tallentuu automaattiseksi ilmaistagiksi. Ilmaisen reitin valinta poistaa vain maksullisen rajauksen. Ilmaisessa näkymässä mallirivi piilottaa maksulliset hinnat. Ilmainen reitti näkyy Ilmainen-tagina ilman erillistä reittitekstiä. Saman mallitunnuksen puuttuvat tagit täydentyvät eri tarjoajien välillä. Hintataso ja kustannustagit pysyvät tarjoajakohtaisina. OpenRouterin :free-variantin ilmaistagi kuuluu variantin omalle riville. Maksullinen-tagi edellyttää kyseisen tarjoajan mallille tallennettua maksullista reittiä. Perusmalli sekä :free- ja -free-variantit täydentävät puuttuvat muut tagit ja roolit toisiltaan.
  - GTK4:n hintatasorajaus on varmennettu paikallisilla tarjoajavastauksilla ja tagituonti oikeilla julkisilla katalogilähteillä. [GTK4:n backlog](src/forgepath/ui/gtk4/BACKLOG.md)
  - Katalogin API-avaimet luetaan yhteisellä avainlukijalla. Pisteelliset arvot on katettu testillä.
  - Pisteellinen Gemini-avain varmennettu myös GTK4:n suunnitteluchatissa ja Pythonin Planner- ja Coder-vaiheissa. [GTK-CHAT-GEMINI-1](src/forgepath/ui/gtk4/BACKLOG.md) GTK4:n muodostama konfiguraatio, sovellettu muutos ja Ajohistoria on varmennettu tehtävässä GTK-RUN-GEMINI-1.
- [x] **ML-PRICE-4** Toteuta [pilvimallien API-hintaseuranta](docs/suunnitelmat/pilvimallien-kayttotarkoitukset-ja-reititys.md#ml-price-4--pilvimallien-api-hintaseuranta). Tallenna ilmainen ja maksullinen reitti erikseen sekä syöte- ja vastaushinnat, lähde ja tarkistuspäivä. Ensimmäiset viralliset hintalähteet ovat OpenRouterin Models API sekä Groqin ja Gemini Developer API:n hinnastot. Infrastruktuurihinnat käsitellään myöhemmin.
  - Riippuvuudet. GTK4:n hintaseurantasivu ja nykyiset tarjoaja–malli-tunnisteet (valmis). Hintaseuranta lukee hinnat suoraan tarjoajien lähteistä. ML-CATALOG-1:n käyttötarkoitustietojen täydentäminen on erillinen työ.
  - Ilmaiset API-reitit ja maksulliset tokenhinnat ovat GTK4:ssä omilla välilehdillään. Vertailuvälilehti näyttää ilmaisen ja maksullisen reitin rinnakkain, ja muuttuneet maksulliset hinnat säilytetään SQLite-historiassa. Mallikohtaisessa historiassa näkyvät havaintoaika, vanhat ja uudet hinnat sekä omissa sarakkeissaan hinnan suunta ja prosenttimuutos. Mallikatalogi näyttää hintatasot ja maksulliset hinnat samasta välimuistista. Hintariveillä näytetään tokenihinnat ja niiden ehdot. Vertailussa näkyvät reittikohtaiset lähdelinkit ja tarkistusajat. OpenRouterin dokumentoidut ilmaiskäytön rajat päivittyvät lähteestä, ja tunnettu tokenhinnan osa säilyy, vaikka toinen puuttuu. Varmennettu OpenRouterin, Groqin ja Googlen julkaisemilla aineistoilla sekä välimuisti- ja historiatesteillä. Reitityskytkentä kuuluu ML-ROUTE-2:een.
- [x] **API-BUDGET-1** Toteuta projektin palvelukohtaiset budjettisäännöt, maksullisten tokenien lisäykset ja pysyvä käyttötili ilmaisille ja maksullisille reiteille. [Budjettisuunnitelma](docs/suunnitelmat/projekti-ja-palvelukohtaiset-api-budjetit.md)
  - Riippuvuudet. Nykyiset projektiasetukset, SQLite-reititystila ja ML-PRICE-4 (valmis).
- [x] **API-BUDGET-2** Kytke budjetin tarkistus, tokenvaraus, täsmäytys ja ilmaislaskurit reititykseen ja varamalleihin.
  - Riippuvuudet. API-BUDGET-1 (valmis) ja nykyinen kiintiö- ja jäähylogiikka (valmis).
  - Reititin käyttää SQLite-varauksia ilmaisille, paikallisille ja maksullisille reiteille. Rahakaton hinnat tulevat projektin mallikohtaisista asetuksista. Hintakatalogin automaattinen kytkentä on jatkotyö.
- [x] **API-BUDGET-3** Lisää GTK4:n budjettinäkymä, tokenlisäykset, Ajohistorian ohitussyyt ja paikallinen raporttivienti.
  - Riippuvuudet. API-BUDGET-1 ja API-BUDGET-2 (valmiita), GTK4:n Mallit ja palvelut sekä Ajohistoria (valmiita).
  - Pilvimallien valinta-avun oma budjetti-ikkuna lukee projektin käyttötilin ja tukee saldolisäyksiä sekä JSON-vientiä. Ajohistoria näyttää budjettiohituksen ja mahdollisen seuraavan yrityksen ajan.
- [ ] **ML-SWITCH-1** Varmenna valinta-avun tarjoajakohtaiset mallivalinnat Toteuta-ajon mallinvaihdossa.
  - Riippuvuudet. Projektin TOML-tallennus ja reitittimen nykyinen mallinvaihto (valmiita, ajonaikaisia edellytyksiä).
  - Toteutettu `provider_model_candidates` projektiasetuksiin ja ehdokaslistan välitys ajokonfiguraatioon. Ei ajovarmennusta.
- [x] **ROUTER-AUTH-1** Tue valinnaista API-avainta keyless-yhteensopiville tarjoajille. `api_key_optional=true` käyttää avainta, jos `api_key_env` on asetettu, mutta ei estä pyyntöä jos ympäristömuuttuja puuttuu.
  - Riippuvuudet. Nykyinen `api_key_env`-ohitus ja provider/node-config (valmiita).

- [ ] **ML-ROUTE-2** Valitse [mallit ja varamallit projektin asetusten perusteella](docs/suunnitelmat/pilvimallien-kayttotarkoitukset-ja-reititys.md#ml-route-2--projektin-asetuksiin-perustuva-reititys). Rajaa pakollisilla ehdoilla, järjestä käyttötarkoituksen mukaan ja näytä valinnan syy Ajohistoriassa.
  - Riippuvuudet. ML-CATALOG-1 (avoin) sekä nykyiset projektin rooliketjut ja varamallireititys (valmis, ajonaikainen edellytys).
  - Tarkista pakolliset ehdot lähteistetyistä kyvykkyys- ja hintakentistä. Sovella poolin `prefer_tags` kelvollisiin solmuihin. Näytä molemmat perustelut Ajohistoriassa.
  - Rooliketjun valinnainen SQLite-tagipisteytys on dokumentoitu. Lähteistetyt pakolliset ehdot ja niiden perustelut Ajohistoriassa ovat avoinna. [Nykyiset asetukset](docs/fi/konfiguraatio.md#agent-asetukset)
- [ ] **ML-SHARE-3** Suunnittele [mallikatalogin tietojen jakaminen](docs/suunnitelmat/pilvimallien-kayttotarkoitukset-ja-reititys.md#ml-share-3--jakaminen-myöhemmin) myöhemmässä vaiheessa.
  - Riippuvuudet. ML-CATALOG-1 (avoin) ja ML-ROUTE-2 (avoin).

- [x] Täsmennä mallikohtaisia tokeniarvioita paikallisilla testiaineistoilla. Vertaa arvioita mitattuun käyttöön, kun tunnistin on saatavilla, ja varaa marginaali muille malleille. Lisätty `tests/fixtures/token_estimation_samples.json` ja `tests/test_token_estimation.py`; heuristiikka käyttää konservatiivista oletusta tuntemattomille malleille, non-ASCII/Finnish-korjausta ja 15 % turvamarginaalia, ja testi vertaa tiktoken-mittaukseen kun tunnistin on asennettu.
- [x] [Plannerin ja Coderin mallikohtainen kontekstibudjetti ja repokartan rajaus](docs/suunnitelmat/mallikohtainen-kontekstibudjetti.md), mukaan lukien verkoton hyväksymistesti isolle mallille ja pienemmälle varamallille. Planner/Coder viestit rakennetaan malliyrityksen budjetilla (repo_map/evidence/file_context), router tukee callable message builderia, `read_files_for_context` säilyttää avainsanaikkunan katkaisussa, ja verkoton hyväksymistesti kattaa 600 täytetiedostoa + polun lopun osuman + pitkän tiedoston lopun symbolin isolla (128k) ja pienellä (4k) mallilla. Seuranta: rajaa karttateksti jo muodostusvaiheessa ja jatka symbolitason kohdistusta (seuraava kohta).
- [x] Kohdista Coderin tiedostokonteksti tehtävään osuviin symboleihin ja lähdekoodialueisiin. Varmista pienellä varamallilla, että tiedoston lopussa oleva olennainen kohta säilyy. `read_files_for_context` käyttää avainsanoihin perustuvaa aluevalintaa (otsake + osuvat def/class-lohkot + viimeisen osuman ikkuna) ja pienibudjettinen testi varmistaa keskellä olevan relevantin funktion ja tiedoston lopun olennaisen symbolin säilymisen.
- [x] Sovita myös korjauskierrosten virhe-, diffi- ja testipalaute mallin budjettiin. Säilytä tehtävä ja olennaiset virhekohdat. Engine diff-tehtävän retryt rakentavat viestit uudelleen mallibudjetilla (virhe-/review-/apply-palaute rajataan budjettiin) ja testi varmistaa, että tehtävä ja olennainen virheviesti säilyvät pienellä mallilla; orchestratorin review/apply-retryviestit rajattu myös pituuskatolla.
- [x] Kirjaa kontekstin karsinnasta pois jätettyjen tiedostojen polut ja rivivälit paikallisesti, jotta ajon voi tutkia lisäämättä lähdekoodia lokiin. `read_files_for_context`/repo-map-karsinta kirjaavat pois jätetyt polut ja rivivälit `trim_report`iin; engine tallentaa ne paikalliseen `~/.cache/forgepath/context_trim/<repo>.jsonl`-lokiin (vain polut/rajat/metadata, ei lähdekoodia).
- [x] **CTX-ROLE-1** Lisää tarjoajan tai solmun, mallin ja roolin vastausvaraus ja kirjaa käytetyn budjetin lähteet malliyrityksittäin.
  - Riippuvuudet. Nykyinen kontekstibudjetin laskenta ja malliyritysten jäljitys (valmis).
  - GTK4:n manuaalinen malliraja määrää syötebudjetin. Ajo lisää vastausvarauksen siihen ja lähettää summan Ollamalle malliyrityksen `num_ctx`-arvona. Peritty roolin vastausvaraus lisätään myös automaattiseen syötebudjettiin kaikilla tarjoajilla ja varamalleilla. Testiajo jätetty tekemättä pyynnöstä.
- [x] Tuo konteksti-ikkunan arvon lähde näkyviin diagnostiikassa. Trace/meta erottaa mallikohtaisen asetuksen (`model_context_windows`), palvelun oletuksen (`max_ctx`), paikallisen moottorin arvon (`num_ctx`) ja GTK4-ohituksen (`gtk4_model_context_windows`, UI-silta + routerin lähdelogiikka; GTK4-ohitus etusijalla).
- [x] Rajaa `build_repo_map`in kertymä jo muodostusvaiheessa (budjetti/katkaisu skannauksen aikana), jotta suuret repot eivät rakenna täyttä karttamerkkijonoa turhaan vaikka promptti rajataan myöhemmin. `build_repo_map` tukee `max_summary_chars`-rajaa (oletus 2M merkkiä); yhteenvetorivit katkaistaan skannauksen aikana, mutta tiedostolaskurit ja Python-faktat/graph kerätään edelleen valintaa varten.
- [x] Tarkista poolisolmujen RPM-avainten kohdistus. Testaa saman solmun eri mallit, sama päätepiste kahdella solmutunnisteella ja samaa SQLitea käyttävät rinnakkaiset ajot. Lisätty router-j4-regressiotestit: sama solmu jakaa RPM-ikkunan mallien yli, sama päätepiste eri solmutunnisteilla saa erilliset ikkunat, ja sama SQLite-tila jakaa solmun RPM-budjetin router-instanssien välillä.
- [x] Erota liukuvan RPM-ikkunan vapautumisaika seuraavasta todellisesta yrityshetkestä, jos samaa solmua estää myös jäähy, muu kiintiö tai samanaikaisuusraja. `provider_rate_limit_skip` raportoi nyt `node_rpm_next_at` (raaka RPM-ikkunan vapautuminen) ja erikseen `node_next_attempt_at` (todellinen seuraava yrityshetki waitin perusteella); policy-rate-limit-polku raportoi myös `node_next_attempt_at`. Regressiotesti kattaa tapauksen jossa muu kiintiö estää pidempään kuin solmun RPM-ikkuna.
- [x] Testaa projektin reititys palvelun puuttuessa katalogista, poolisolmun vaihtaessa tunnistetta ja roolin jäädessä ilman käytettävää ehdokasta. Lisätty `tests/test_router_routing_gaps.py`: reititys toimii kun provider puuttuu limit-katalogista, config torjuu tuntemattoman providerin rooliketjussa, poolisolmun identiteetin vaihto käsitellään uutena solmuna (uusi RPM-ikkuna), ja rooli ilman käytettävää ehdokasta antaa selkeän virheen ilman kutsuja.
- [x] Lisää paikallinen toistettava testi, jossa Planner, Coder ja Tester käyttävät eri rooliketjuja ja jokaisella ketjulla on erillinen varapalvelu. Lisätty `tests/test_role_chain_fallbacks.py`: planner/coder/tester omilla ketjuilla ja erillisillä varapalveluilla; primary-virhe fallbackkaa oman roolin varaan eikä ketjut vuoda roolien välillä.
- [x] Laajenna GTK4:n ja terminaalimonitorin yhteistä paikallista testiaineistoa kattamaan malliketjut, kontekstibudjetti, RPM-ohitus ja suunnitelman jatko. GTK4:n `retry_history_test.rs`-yhteistestiaineistoa laajennettu (`max_context_files`, `rpm_limit`-assert, plan-continue-polku) ja terminaalimonitorin `test_terminal_ui.py` retry/plan-fixturessa on nyt malliketju/failover-, kontekstibudjetti- (`context_window_source`) ja RPM-ohitus/next-attempt -kentät yhteisenä paikallisena trace-aineistona.
- [x] Siirretty GTK4:n mallirajojen avaus projektiasetuksiin; mallirajaikkuna suodattaa projektin valitut providerit ja tallentaa konteksti-ikkunaoverridet projektitiedostoon.
- [x] Jaettu GTK4:n asetukset tallennuskohteen mukaan: projektikohtainen data projektitiedostoon (myös `core_config_path`, projektikohtainen; globaali vain fallback-yhteensopivuus), kone-/ohjelma-asetukset (`routing_state_db`, `lan_allowlist`, prompt guard, `run_shell`/`git_write`, OCI/bwrap, `tool_loop_default`, `hot_reload`, `auto_sync_models`, `rate_limits_enabled`) globaaliin `~/.config/forgepath/ui/gtk4/settings.toml`-asetukseen; vanhoista projektitiedostoista luetaan vielä fallback-yhteensopivuus.
- [x] Lisätty GTK4:n mallivalitsimeen ja paikallisten mallien listaukseen nimipohjainen esisuodatus (safeguard/prompt-guard/TTS/embedding/kielivariantit/image-preview), valittu malli säilyy näkyvissä.
- [x] GTK4-chatin pääikkunan/näkymän viestilista scrollaa automaattisesti alas uusien ja streamattujen viestien tullessa (idle-layout-jälkeinen scroll).
- [x] Suodatettu ei-chat-mallinimet pois myös core-routerin dynaamisesta model-switching/listausvalinnasta (TTS/image/audio/embedding/guard/kielivariantit).
- [x] Laajennettu core-routerin ei-chat-suodatusta (music/lyria/kokoro/banana/speech/sound/sfx) ja lisätty defensiivinen suodatus ehdokasketjuun ennen quality-valintaa/kutsuja; ylisuurille retry-prompteille lisätty viimeinen kontekstin tiivistys (system + viimeiset viestit) ennen budget-virhettä.
- [x] Nostettu providerin oletus `max_ctx` 4096 -> 8192, jotta automaattinen kontekstibudjetti ei oletuksena aliarvioidu tuntemattomille malleille (eksplisiittinen 4096 säilyy jos asetettu).

## Jatkokehitys · oletuspolun laatu ja suorituskyky

- [x] Lisää kevyt verifiointiportti oletus-`_run_diff_task`-polkuun ennen "Task complete" -ilmoitusta (muuttuneiden tiedostojen syntaksi/AST + kevyt pytest/ruff valituin kohtein). Lisää `--no-verify`/config-ohitus. (Orchestratorin tester/gate kattaa vain `--orchestrate`-polun.) Toteutettu engineen: applyn jälkeen AST/compile-tarkistus muuttuneille `.py`-tiedostoille, valinnainen `ruff check` muuttuneille tiedostoille ja `pytest -q` vain muuttuneille testitiedostoille; epäonnistuessa rollback + korjauskierros. CLI: `--no-verify`, config: `agent.verify_default` (oletus `true`).
- [x] **DIFF-1** Rinnasta repoaineiston Git-haut. Tiedostokohtaiset `log_for_path`-haut ja tehtävän `git log -S` -haut ajetaan samalla `ThreadPoolExecutorilla`. Tulokset kootaan alkuperäisessä järjestyksessä.
  - Riippuvuudet. Nykyiset tiedosto- ja avainsanahaut (valmis).
- [x] **DIFF-2** Jaa repoaineiston keruu yleiseen ja tiedostokohtaiseen vaiheeseen. Yleinen vaihe käyttää tehtävän tekstiä. Tiedostokohtainen vaihe käynnistyy lopullisen tiedostovalinnan jälkeen.
  - Varmennettu verkottomalla moottoritestillä, joka tarkistaa vaiheiden järjestyksen ja Coderin repoaineiston.
  - Riippuvuudet. DIFF-1 (valmis). Plannerin `files_to_read` ja lopullinen tiedostovalinta (valmis, ajonaikainen edellytys).
- [x] **DIFF-3** Käynnistä repokartan rakentaminen ja yleisen repoaineiston keruu rinnakkain. Planner saa promptinsa, kun repokartta on valmis.
  - Yleinen aineisto (avainsana-Git-haut, notes-recall, relevantit docs/suunnitelmat-otteet) käynnistyy taustasäikeissä ennen `build_repo_map`-kutsua; repokartta rakentuu pääsäikeessä ja planner odottaa karttaa kuten ennen.
  - Riippuvuudet. DIFF-2 (valmis). Nykyinen repokartan muodostus (valmis).
- [x] **DIFF-4** Liitä rinnakkaiset vaiheet diff-ajon generaattoriin. Kerää tulokset käyttöhetkellä ja säilytä statustapahtumien järjestys sekä nykyinen virhekäyttäytyminen.
  - Tulokset joinataan vasta tiedostovalinnan jälkeen; status-tapahtumien järjestys säilyy; poikkeukset palautuvat tyhjinä osioina kuten ennen.
  - Riippuvuudet. DIFF-2 (valmis). DIFF-3 (valmis).
- [x] **DIFF-5** Testaa paikallisesti, että riippumattomat työt limittyvät, tiedostokohtaiset haut odottavat tiedostovalintaa ja repoaineiston sisältö sekä järjestys säilyvät myös yksittäisen Git-haun epäonnustuessa.
  - Katettu testeillä: `test_diff_collects_general_evidence_before_file_specific_evidence` (yleinen ennen tiedostovalintaa + sisältö/järjestys), `test_diff_file_log_lookups_overlap_for_selected_files` (tiedostokohtaiset haut limittyvät), `test_diff_repo_evidence_preserves_content_and_order_when_one_git_lookup_fails` (yksittäinen Git-haku epäonnistuu, sisältö/järjestys säilyy).
  - Riippuvuudet. DIFF-4 (valmis).
- [x] Lisää levypohjainen välimuisti repo mapille / symboliyhteenvedoille (hash-avain tiedostosisällöstä/puun tilasta) niin sama kallis työ ei toistu jokaisessa ajossa. `build_repo_map` käyttää levycächiä (`~/.cache/forgepath/repo_cache/`) tiedostometatieto-fingerprintillä (polku+koko+mtime+ignore/max_bytes-config); cache palauttaa yhteenvedon ja Python-faktat (graafi rakennetaan faktoista). `analyze_file_symbols` käyttää sisältöhash-pohjaista symbolicachea.
- [x] Lisää kokonaisaikabudjetti ajolle (per-run wall-clock deadline) ja tee `max_retries`/yritysrajat konfiguroitaviksi; fallback/siisti keskeytys budjetin täyttyessä. `agent.max_retries` ja `agent.run_deadline_seconds` (0=pois) konfiguroitavissa; diff-polku tarkistaa deadlinen ennen yritystä ja pysähtyy siististi virhetapahtumalla.
- [x] **SSE-1** Lisää OpenAI-yhteensopivan tarjoajakutsun SSE-perustuki. `agent.stream_responses` on oletuksena pois päältä. Reititin välittää stream-lipun, ja tarjoajakerros lukee SSE-virran sekä mittaa ajan ensimmäiseen tokeniin (TTFT).
- [x] **SSE-2** Näytä mallivastauksen osittainen ulostulo CLI:ssä ja GTK4:n ajonäkymässä. Välitä tarjoajan tekstikatkelmat reitittimen ja moottorin kautta CLI:n tekstinäyttöön ja `--json`-tapahtumavirtaan sekä GTK4:n ajonäkymään.
  - Toteutus: provider `on_text_delta` -callback, router välittää callbackin, engine `yield from`-streamaushelperi emittoi `delta`-tapahtumia; CLI tulostaa deltat tekstinä / JSONL:ssä, GTK4 näyttää deltat päivittyvänä ajonäkymäviestinä.
  - Riippuvuudet. SSE-1 (valmis).
  - Hyväksyntä. Paikallinen viivästetty SSE-testipalvelin osoittaa, että ensimmäinen katkelma näkyy ennen vastauksen päättymistä. Diffi käsitellään vasta, kun koko vastaus on saatu. Tavallinen ajo toimii edelleen, kun asetus on pois päältä.
- [x] **SSE-3** Peruuta käynnissä oleva SSE-pyyntö CLI:n ja GTK4:n olemassa olevista peruutustoiminnoista. Välitä peruutus tarjoajakerrokseen myös silloin, kun palvelin jää odottamaan seuraavaa tapahtumaa.
  - Toteutus: providerin SSE-lukusilmukka pollaa `cancel_event`-tilaa (lyhyt socket-timeout + tarkistus) ja nostaa `ProviderCancelledError`in; router/engine eivät failoveraa vaan päättävät ajon peruutettuna.
  - Riippuvuudet. SSE-1 (valmis). CLI:n ja GTK4:n ajon peruutustoiminnot (valmis, ajonaikainen edellytys).
  - Hyväksyntä. Paikallinen viivästetty SSE-testipalvelin varmistaa peruutuksen ennen ensimmäistä tokenia ja osittaisen vastauksen jälkeen. Yhteys sulkeutuu, ajo päättyy peruutettuna, varamallia ei kutsuta eikä keskeneräistä diffiä sovelleta.
- [x] **WORKTREE-1** Eristä orkestroinnin tester-kandidaatit puhtaasta työpuusta komennolla `git worktree add --detach`, jolloin Git-objektit jaetaan. Likaisessa työpuussa käytetään kopiota.
- [x] **WORKTREE-2** Aja orkestroinnin riippumattomat tester-tarkistukset rinnakkain, kun niiden työtilat ja käyttämät resurssit voidaan eristää. Säilytä sekventiaalinen ajo tarkistuksille, joilla on järjestysriippuvuuksia tai jaettuja resursseja.
  - Toteutus: `_run_required_tester` ajaa riippumattomat checkit rinnakkain (oma worktree per check), kerää tulokset alkuperäisessä järjestyksessä; `_SEQUENTIAL_ONLY_CHECKS` pakottaa sekventiaalisen ajon tarvittaessa.
  - Riippuvuudet. WORKTREE-1 (valmis).
  - Hyväksyntä. Paikallinen testi osoittaa riippumattomien tarkistusten limittyvän ja riippuvaisten ajettavan järjestyksessä. Tulosten järjestys ja hyväksyntäehdot säilyvät. Väliaikaiset työtilat siivotaan myös tarkistuksen epäonnistuessa tai ajon peruuntuessa.
- [x] Lisää kiinteä "golden tasks" -regressiosarja (mock-provider/paikallinen) CI:hin: apply-%, test-pass-%, tokenit, aika; vertailu prompt-/reititysmuutoksille. Lisätty `tests/test_golden_tasks.py` (kiinteät mock-tehtävät, apply-rate/tokens/time-raportti ja kynnysassertit).
- [x] Tee Tree-sitteristä oletus Pythonin rinnalle monikielisessä analyysissa (repo sisältää myös Rustia/UI-koodia). `build_repo_map` ja `analyze_file_symbols` käyttävät Tree-sitteriä oletuksena tuetuille ei-Python-kielille (Rust/TS/JS/Go/C/...) kun kielioppi on asennettuna; fallback kevyeen yhteenvetoon/"not-python" kun ei ole.
- [x] Tiukenna diff-/prompt-turvarajoja: estä riskipolut (esim. `.git/hooks`, CI-konfigit) ilman vahvistusta; rajaa repo-/doc/web-sisältö selvästi dataksi diff-polun promptissa. Oletusdiff-polku estää arkaluontoisten polkujen applyn ilman `--confirm`-vahvistusta (dry-run varoittaa). Diff-polun promptit käyttävät olemassa olevia data-not-instructions -rajoja (repo map/evidence/file context/diff) ilman lisättyä budjettikuormaa.
- [x] Siivoa juuren unohtuneet konfiguraatio-/backlog-artifaktit (`config.router-test-*.toml`, `config_old.toml`, `totetutusbacklogready.md`) tai dokumentoi niiden status. Poistettu seuratuista juurihakemiston scratch-artifakteista.

## Työsuunnitelma · avoimet jatkotehtävät

Tunnisteet viittaavat tämän backlog-tiedoston tehtäviin. Valmis riippuvuus on käytettävissä. Avoin riippuvuus rajaa, minkä osan voi aloittaa heti. Kaikki alla olevat toteutus- ja varmennustehtävät ovat avoimia.

### Aloitettavissa nykyisillä edellytyksillä

- [ ] **TRACE-1** Yhdistä normaali- ja benchmark-ajojen trace- ja audit-tapahtumat yhteisellä `run_id`:llä sekä vaihe- ja yritystunnisteilla. Laajenna `trace report` näyttämään kesto, tulos, uusinnan syy ja erikseen havaitut odotukset. Säilytä vanhojen lokien tuki ja mittauksen poiskytkentä.
  - Riippuvuudet. Nykyinen `request_id`, trace, audit ja `trace report` (valmis).
  - Hyväksyntä. Verkottoman koeajon kiintiöodotus, uusinta ja onnistuminen näkyvät yhtenä ajona, ja raportin rivit voi yhdistää alkuperäisiin tapahtumiin.
- [ ] **TRACE-2** Kokoa useiden ajojen mittarit arkistoiduista trace- ja compare-run-raporteista. Näytä havaintomäärä ja puuttuvan datan osuus kullekin mittarille.
  - Riippuvuudet. Nykyinen `trace report` ja compare-run-raportit (valmis).
  - Hyväksyntä. Arkistoista muodostettu kooste erottaa puuttuvan arvon nollasta ja näyttää otoskoon.
- [x] **EGUI-BUILD-1** Poista egui-prototyypin käyttämättömien importtien ja TOML-värityksen näkyvyysvaroitukset.
  - Riippuvuudet. Nykyinen egui-käännös ja testisarja (valmiita).
  - Lukittu Cargo-käännös ja testikäännös valmistuivat ilman varoituksia.
- [ ] **EGUI-1** Tallenna policykohtainen simulaatiohistoria levylle ja palauta aiemmat syötteet ja tulokset editorin avauksessa.
  - Riippuvuudet. egui-editorin istuntohistoria ja policykohtainen tallennuspohja (valmis).
  - Hyväksyntä. Historia palautuu editorin uudelleenkäynnistyksessä oikealle policylle. Toisen policyn historia pysyy erillään.
- [ ] **SSE-4** Rajaa automaattinen failover SSE-virrassa ensimmäistä tokenia edeltävään aikaan.
  - Riippuvuudet. SSE-1 ja reitittimen nykyinen failover (valmis). SSE-2 (auki, yhteinen verkoton hyväksyntä osittaisen tulosteen kanssa).
  - Hyväksyntä. Tarjoajakerroksen testi kattaa varamalliin vaihdon ennen ensimmäistä tokenia sekä virheeseen päättymisen tokenin jälkeen. SSE-2:n valmistuttua testaa myös, että jo näytettyyn vastaukseen ei liitetä toisen mallin tekstiä.
- [x] **CLI-1** Kerää valinnaisesti syy, kun käyttäjä hylkää muutoksen interaktiivisella `--confirm`-kehotteella. Kirjaa syy redaktoituun `user_reason`-kenttään.
  - Toteutus: hylkäyksen jälkeen valinnainen "Reason (optional, press Enter to skip)" -kehote; tyhjä hyväksytään. Syy tallennetaan auditin `details.user_reason`-kenttään redaktoituna; oletus- ja orkestrointipolku tukevat.
  - Riippuvuudet. Nykyinen interaktiivinen vahvistus ja user_rejected-auditointi (valmis).
- [ ] **CLI-2** Avaa koko diff haluttaessa ulkoiseen katselimeen/pageriin `--confirm`-vahvistuksessa (tai erillisellä katselukomennolla), jotta yli 50 rivin muutokset voi tarkistaa kokonaan ennen hyväksyntää.
  - Nykytila: `_confirm_apply` näyttää terminaaliin max 50 riviä ja katkaisee lopun. Koko diff on nähtävissä `--dry-run --save-diff`-polulla.
  - Suunnitelma: `docs/suunnitelmat/confirm-diff-katselu.md`.
  - Riippuvuudet. Nykyinen `--confirm`-esikatselu (valmis).
  - Riippuvuudet. Nykyinen interaktiivinen vahvistus ja `user_rejected`-auditointi (valmis).
  - Hyväksyntä. Oletus- ja orkestrointipolku hyväksyvät tyhjän syyn ja säilyttävät nykyisen `y/N`-, `--json`- ja ei-TTY-käyttäytymisen.
- [ ] **CHAT-1** Varmenna GTK4:n suunnitteluchatin lähetyksessä valitun palvelun, avainviitteen sekä viestejä ja liitteitä koskevan jakamisluvan käyttö. Täydennä puuttuvat kytkennät.
  - Riippuvuudet. GTK4:n chat-asiakas, palveluprofiilit ja jakamislupa-asetukset (valmis).
  - Hyväksyntä. Paikallinen testipalvelin osoittaa, että lähetys käyttää valittua palvelua ja että evättyä sisältöä ei lähetetä.
- [ ] **BENCH-1** Määrittele versioitu tehtävämanifesti lähtöcommitille, tehtävänannolle, testiaineistolle, aikarajalle ja hyväksyntäkriteereille. Käytä Core- ja Extended-julkaisuissa SHA-256-tarkistussummia ja säilytä vanhat versiot.
  - Riippuvuudet. Nykyinen benchmark-harness ja compare-run-käytäntö (valmis).
  - Hyväksyntä. Lähtöaineiston tai testin muutos tuottaa uuden vertailutunnisteen. Paikallinen varmennus hylkää muuttuneen aineiston vanhalla manifestilla.
- [ ] **MULTIRUN-1** Määrittele moniajon tehtävä-, lukitus- ja handoff-tietueet sekä lineaarisen ja simuloidun rinnakkaisajon mittarit. [Moniajon suunnitelma](docs/suunnitelmat/moniajo-worktree.md)
  - Riippuvuudet. Nykyinen orkestrointi, trace ja benchmark-harness (valmis).
  - Hyväksyntä. Suunnitelma määrittelee omistajuuden, tilasiirtymät ja paikallisen vertailun, joka mittaa ajan ja ristiriidat samalla tehtäväjoukolla.
- [x] **RELOAD-1** Varmenna reitittimen opt-in hot-reloadin viimeisin kelvollinen konfiguraatio virheellisellä tiedostolla ja määrittele päivityshetki pitkäkestoisessa ajossa.
  - Toteutus: virheellinen config ei korvaa viimeistä kelvollista (`config_reload_failed`, mtime ei päivity). Päivityshetki määritelty: opt-in reload tarkistetaan `complete_messages`-rajalla vain kun aktiivista traced-ajoa ei ole (ajojen välissä); käynnissä oleva ajo säilyttää aloitusasetukset.
  - Riippuvuudet. Nykyinen `agent.hot_reload`, config-validointi ja reitittimen uudelleenlataus (valmis).
  - Hyväksyntä. Paikallinen testi kattaa kelvollisen muutoksen, virheellisen tiedoston ja siitä toipumisen. Käynnissä oleva työvaihe säilyttää aloittaessaan käyttämänsä asetukset.
- [ ] **PROBE-1** Täydennä registry/probe-perustoteutuksen verkoton varmennus. Tarkista erityisesti paikallinen OpenAI-yhteensopiva päätepiste, opt-in chat-probe ja raportin redaktio. [Registry- ja probe-suunnitelma](docs/suunnitelmat/provider-registry-probe.md)
  - Riippuvuudet. Registry-skeema ja lataaja, `providers probe`, safe HTTP ja nykyiset mock-testit (valmis).
  - Hyväksyntä. Testit varmistavat oletusarvoisen models/catalog-haun, chat-kutsun vain opt-in-tilassa ja salaisuuksien puuttumisen raportista.

### Riippuvuuksia odottavat työt

- [ ] **CHAT-2** Käytä suunnitteluchatissa profiilin järjestettyä varamallilistaa palvelun rajoja noudattaen.
  - Riippuvuudet. Tallennettu varamallijärjestys (valmis). CHAT-1 (auki).
  - Hyväksyntä. Paikallinen testi osoittaa yritysten järjestyksen ja sen, että jakamislupa säilyy jokaisella yrityksellä.
- [ ] **SSE-5** Erota ensimmäisen tokenin aikaraja koko SSE-virran aikarajasta.
  - Riippuvuudet. SSE-1 (valmis). SSE-4 (auki, failover-raja) ja SSE-3 (auki, kesken odotuksen suljettava virta).
  - Hyväksyntä. Viivästetty paikallinen palvelin osoittaa, mikä aikaraja laukesi, ja reititin noudattaa ensimmäisen tokenin failover-rajaa.
- [ ] **BENCH-2** Kytke versioidut tehtävät ajotunnisteisiin. Aja sama tehtävä ja ulkoinen hyväksyntätesti erillisissä työpuissa ja vertaa soveltuvuutta, testituloksia, uusintoja, aikaa sekä saatavilla olevaa tokenkäyttöä.
  - Riippuvuudet. BENCH-1 ja TRACE-1 (auki). Nykyinen benchmark-harness ja ulkoisen hyväksyntätestin esimerkki (valmis).
  - Hyväksyntä. Verkoton vertailu hylkää alkuperäisen toteutuksen, hyväksyy tunnetun korjauksen ja käsittelee ajamatta jääneen pakollisen testin arviointivirheenä.
- [ ] **RESUME-1** Lisää opt-in SQLite-tarkistuspisteet orkestroidun diff-ajon Planner-tulokselle, Coder-ehdotukselle ja hyväksytylle `git apply --check` -tulokselle.
  - Riippuvuudet. TRACE-1 ja BENCH-2 (auki, järjestetyn varmennuksen edellytykset). Nykyinen SQLite-tila ja orkestrointi (valmis). Tallennettava Planner-tulos, Coder-ehdotus tai apply-tarkistus (ajonaikainen edellytys).
  - Hyväksyntä. Keskeytynyt koeajo jatkuu viimeisestä kelvollisesta vaiheesta. Muuttunut lähtötila mitätöi tuloksen ja patch tarkistetaan uudelleen ennen soveltamista. Sido tila ja tulosviite samaan SQLite-transaktioon. Tarkista lähtöcommit, olennaiset tiedostot sekä ajoasetukset. Jos keskeytys tapahtui soveltamisen aikana, varmista Gitin tila ennen jatkamista ja pyydä käyttäjän päätös epäselvässä tilanteessa.
- [ ] **MULTIRUN-2** Toteuta tehtäväkohtainen worktree-elinkaari ensin lineaarisessa ajossa.
  - Riippuvuudet. WORKTREE-1 (valmis, tester-eristyksen pohja). MULTIRUN-1 (auki).
  - Hyväksyntä. Kukin tehtävä ajetaan eristetyssä työpuussa, ja siivous toimii myös virheessä ja peruutuksessa.
- [ ] **MULTIRUN-3** Lisää lukitus, vanhentuneen lukon käsittely, tulosten luovutus ja ristiriitojen tunnistus. Luovutus sisältää muuttuneet tiedostot, testitulokset, riskit ja avoimet kysymykset.
  - Riippuvuudet. MULTIRUN-2 (auki).
  - Hyväksyntä. Kaksi samaan tiedostoon kohdistuvaa tehtävää tunnistetaan ennen yhdistämistä ja työn tulokset voi jäljittää tehtävään.
- [ ] **MULTIRUN-4** Ota käyttöön rajattu rinnakkainen koodausajo ja yhdistämisportti.
  - Riippuvuudet. MULTIRUN-3 (auki). Pilvi- ja LAN-ajojen kapasiteetti-/kiintiöbudjetit ja hyväksyntäkäytäntö (auki).
  - Hyväksyntä. Riippumattomat työt limittyvät budjetissa. Riippuvat työt odottavat, ja yhdistettävä ehdotus läpäisee deterministiset tarkistukset.
- [ ] **ROUTE-1** Kerää reititykselle toistettava vertailutaso, riittävä live-otos ja varjotilan valinnat. Määrittele otos- ja hyväksyntäkriteerit ennen mittausta.
  - Riippuvuudet. BENCH-2 ja TRACE-2 (auki). Live-ympäristö ja sovitut vertailuajot (auki).
  - Hyväksyntä. Raportti yhdistää varjotilan valinnat toteutuneisiin ajoihin ja erottaa laadun, saatavuuden ja puuttuvan datan.
- [ ] **ROUTE-2** Arvioi adaptiivinen mallivalinta ja varmista vaikutus ennen oletusreitityksen muuttamista.
  - Riippuvuudet. ROUTE-1 (auki).
  - Hyväksyntä. Toistettava A/B-vertailu raportoi tehtäväkohtaisen onnistumisen, saatavuuden, kulutuksen ja otoskoon.
- [ ] **RELOAD-2** Laajenna ja varmista provider-, malli- ja poolipolicyn päivitys pitkäkestoisessa ajossa.
  - Riippuvuudet. RELOAD-1 (valmis). Nykyiset router/pool-päivityskohdat (valmis).
  - Hyväksyntä. Uusi valintapolitiikka näkyy seuraavassa sovitussa ajossa tai pyynnössä, ja health-, cooldown- sekä trace-tila säilyvät oikein.
- [ ] **MISTRAL-1** Varmenna Mistral Studio -avaimella live-vastaukset ja oman työtilan kiintiöreititys. [Live-testiohje](docs/fi/providerit/mistral.md#kiintiöt-ja-kulutusrajat)
  - Riippuvuudet. Mistral-provider ja kiintiöreititys (valmis). Studio-avain ja live-testiympäristö (auki).
  - Hyväksyntä. Toistettavasta ajosta jää redaktoitu raportti, joka yhdistää tarjoajan vastaukset ja reitityspäätökset.

## Kehityssuunnitelmat
- Poolisolmun RPM-tapahtuma sisältää SQLite-ikkunan viitteen Ajohistorian livepäivitystä varten.
- Poolisolmun RPM-raja, jäljellä olevat pyynnöt ja vapautumisaika käyttävät samaa liukuvaa ikkunaa.
- Poolisolmun tagit ja RPM-raja tallentuvat malliyrityksen tapahtumiin.
- Varalle valitut poolisolmut tulevat roolin palveluketjun jälkeen.
- Poolisolmun roolirajaus huomioidaan Python-reitityksessä.
- Ajohistoria näyttää malliyrityksen syötteen tokeniarvion ja kontekstista karsitut rivit.
- Ajohistoria näyttää Plannerin ja Coderin malliyritysten konteksti-ikkunan ja vastausvarauksen.
- AI-perusasetuksista voi tallentaa roolikohtaiset vastausvaraukset ja mallikohtaiset konteksti-ikkunat.
- Plannerin ja Coderin tokenibudjetti lasketaan jokaiselle malliyritykselle.
- Plannerin ja Coderin repokarttarajat ovat säädettävissä. Coderin kartasta karsitaan kokonaan luetut tiedostot.
- Oletusarvoisen diff-ajon Plannerin repokartta on rajattu.
- Työkalusilmukka lukee viimeisimmät projektin scratch-muistiinpanot ajon alussa.
- Työkalusilmukka tallentaa tarvittaessa ajokohtaisia muistiinpanoja projektin scratch-kansioon.
- Paikallisen mallipalvelimen puuttuva malli karanteenataan pysyvän mallivirheen (`NOT_FOUND`/`MODEL_REQUIRES_PAID_PLAN`) jälkeen `agent.max_cooldown_seconds` ajaksi eikä Ollama-poikkeus nollaa karanteenia, joten kuollutta mallia yritetään kerran eikä joka uusintakierroksella.
- Routerin `model_sync_suggestion` hakee providerin `/models`-listan ja ehdottaa lähintä saman perheen mallia, kun paikallista `model_stats`-evidenssiä ei ole; config-tarkistus ja `providers suggest/check/sync` käyttävät samaa perhepohjaista valintaa (`core/model_sync.py`).
- `get_diff` sisältää uudet seuraamattomat tiedostot new-file-diffeinä, joten vain tiedostoja luova patch ei näytä tyhjää diffiä; orchestraattori varoittaa, jos applays tuottaa tyhjän working tree -diffin.
- Reititysmallipohjan tason testi käyttää omaa SQLite-tilatietokantaa, jotta toistuvat ajot eivät kierrätä globaaleja kiintiövarauksia.
- OpenAI-yhteensopivan virhepohjan 413/414-luokittelu lukittu simulaatiofixture-snapshot-testillä; `413 -> REQUEST_TOO_LONG`, `414 -> TEXT_TOO_LONG` dokumentoitu tietoiseksi policy-päätökseksi (parserin vanha oletus poikkeaa historiallisesti).
- GTK4:n projektiasetuksista voi asettaa `agent.lan_allowlist`-IP:t paikallisille Ollama/LAN-mallipäätepisteille (korjaa safe-HTTP-eston LAN-IP:lle).
- GTK4:n projektiasetuksissa voi kytkeä agentin opt-in-asetuksia (tool_loop, hot_reload, rate_limits.enabled, auto_sync_models) suoraan generoitavaan configiin.
- GTK4:n projektiasetuksissa on oma Turvallisuus-välilehti herkille asetuksille (run_shell/exec, git_write, OCI/bwrap).
- GTK4 näyttää varapalvelumerkinnän käyttötavan rinnalla.
- Solmu-tilaiset varapalvelut kytketään reitityskaavioon projektiasetuksia tallennettaessa.
- GTK4:n Käytössä-näkymässä jokaisella roolilla on oma kehys.
- GTK4:n varayhteyksien lomakkeet ovat taitettavissa rooleittain.
- GTK4:n Käytössä-näkymässä paikallisen varapalvelun voi luoda suoraan jokaiselle roolille.
- Paikallisen yhteyden voi luoda vaihtamatta GTK4:n Käytössä-näkymästä pois.
- GTK4:n varapalveluhaku suodattaa palvelun näyttönimen perusteella.
- Kaikkien paikallisten inferenssimoottorien numeroidut yhteydet näkyvät katalogin nimellä varapalveluvalitsimessa.
- GTK4:n varapalveluvalitsin tarjoaa numeroidut paikallisyhteydet.
- GTK4:n Käytössä-näkymästä pääsee määrittämään paikallisia lisäyhteyksiä.
- GTK4:n varapalveluvalitsimessa on haku.
- GTK4:n Käytössä-näkymä ryhmittelee palvelut rooleittain ja tallentaa varapalvelut.
- GTK4:n tallennettu reitityskaavio kytkee yhdistetyt solmut toteutusajoon.
- GTK4:n normaalit Coder-, Reviewer- ja Tester-palvelut kytketty toteutusajoon; solmut valitaan kaavioon.
- GTK4 muodostaa Planner-ketjun Mallit ja palvelut -valinnoista.
- GTK4 näyttää, mistä Plannerin palveluvalintojen vaihtoehdot tulevat.
- GTK4:n Mallit ja palvelut -suodattimen nimi on Vain käytössä.
- GTK4:n pilvipalveluiden tiliparametreissa näkyy lyhyt täyttöohje.
- GTK4:n projektiasetusten nimike on Pilvipalveluiden tiliparametrit.
- GTK4:n pilvipalvelukatalogissa tilitasojen oletustasot, maat ja alueet voi muokata omassa oletuslistaikkunassa; tiedot tallennetaan ja luetaan projektin data-hakemistosta.
- GTK4:n README toimii sisällysluettelona aihekohtaisiin käyttöohjeisiin.
- Painotetun kiintiön testi käyttää erillistä SQLite-tietokantaa ja lähdekoodin viestit on yhtenäistetty englanniksi.
- GTK4:n reitityksen tilatietokannalle voi antaa oman SQLite-polun.
- GTK4:n projektiasetuksista voi valita reitityksen tilatietokannan käyttötilan.
- SQLite-tilatietokanta (`agent.state_db`) on nyt oletuksena päällä (`auto`) niin että reititys voi vertailla kiintiö-/jäähy-/laatutilaa ajojen välillä; pois käytöstä `agent.state_db=false` tai tyhjällä arvolla.
- GTK4:n suunnitteluchatin /save plan tallentaa viimeisimmän vastauksen.
- GTK4:n mallihaku tukee OVHcloudin erillisen katalogin JSON-listaa.
- Terminaalimonitorin Retry-painike varmennettu paikallisella aliprosessilla ja plan-1.md-suunnitelmalla.
- Terminaalimonitori seuraa jaettua SQLite-jäähyä ja jatkaa erikseen valitun suunnitelman avoimia tehtäviä.
- GTK4:n CI-ikkunatesti kattaa jatkopainikkeen aktivoitumisen ja uuden SQLite-jäähyn.
- Korjattu sisäänrakennettujen virhepohjien lataus GitHub CI:n Python 3.11 -ympäristössä.
- CI-ajon #9 Ruff-virheet korjattu Pythonin tyyppimerkinnöissä ja importeissa.
- GTK4:n Ajohistorian offline-ikkunatesti ajetaan CI:ssä Xvfb:llä.
- GTK4:n Ajohistorian onnistunut ja epäonnistunut uusinta on katettu pysyvällä ikkunatestillä.
- GTK4:n Ajohistoriasta voi jatkaa suunnitelmaa jaetun jäähyn päätyttyä.
- GTK4 näyttää, kun jaettu jäähy päättyy ja mallia voi kokeilla uudelleen.
- GTK4:n ajohistoria seuraa jaetun jäähyn pidennyksiä suoraan SQLitestä.
- GTK4 näyttää jaetun jäähyn ohitushetken ajan ja tallennetusta päättymisajasta päivittyvän laskurin.
- Jaetun kiintiön 429-jäähy jaetaan SQLitea käyttävien ajojen kesken ja palautuu uudelleenkäynnistyksessä.
- [Painotettu kiintiöreititys](docs/suunnitelmat/painotettu-kiintioreititys.md) — SQLite-varaus ja offline-testit toteutettu; palvelinsaldon kattavuustodisteet avoinna.
- Mallinvaihto saman tarjoajan sisällä ja varatarjoajalle sekä ajohistorian syytekstit on varmennettu ilman pilvipyyntöjä.

- GTK4:n ajohistoria näyttää kirjatut malliyritykset järjestyksessä ja niiden tulokset.

- GTK4:n ajohistoriasta voi avata tehtävän diffin ja testituloksen sekä tarkistaa mallin ja pysähtymisen syyn.

- Suunnitelma-ajon tehtävä, diffi ja pytest-tulos tallentuvat yhteiseen ajohistoriaan. GTK4:n näyttö on avoinna.
- [Suunnitelma-ajon jäljitettävyys GTK4:ssä](docs/suunnitelmat/gtk4-suunnitelma-ajon-jaljitettavyys.md) — toteutus avoinna.

- GTK4:n suunnitteluchatin oletusprompti pyytää lyhyen, suoraan tallennettavan tehtävälistan.

- Suunnitelma-ajo tarkistaa testitehtävän pytestillä ennen tehtävän kuittaamista.

- GTK4 poimii myös erikseen otsikoidun numeroidun tehtävälistan tallennettavaan suunnitelmaan.

- Suunnittelu-chat näyttää käynnissä olevan tehtävän ja suunnitelma-ajon edistymisen.

- GTK4 tallentaa suunnitelma-ajon onnistuneet tehtävät, jotta keskeytynyttä ajoa voi jatkaa.
- GTK4:n suunnitteluchatin `/run plan-2.md` suorittaa tallennetun suunnitelman avoimet tehtävät järjestyksessä ja pysähtyy virheeseen.

- [Tarjoajakohtaiset pyyntöparametrit ja virheluokittelu](docs/suunnitelmat/provider-extra-body-ja-fallback.md)
- [Palveluntarjoajakatalogin kartoitus](docs/suunnitelmat/palveluntarjoajakatalogin-kartoitus.md) — 60 tutkimusehdokasta dokumentoitu TOML-profiileina `routers/`-kansiossa. Profiilien tuonti ja yhteystestit ovat avoinna.
- [Palveluntarjoajien API-testitilit](docs/suunnitelmat/palveluntarjoajien-api-testitilit.md) — tiliehdot ja paikallisten palvelinten yhteystiedot kartoitettu 95 profiilille. Avainten myöntäminen Suomesta ja yhteystestit ovat avoinna.
- [Inferenssipalvelimien yhteensopivuus ja arviointi](docs/suunnitelmat/provider-interoperability-and-evaluation.md)
- [Mistral AI:n provider-integraatio](docs/suunnitelmat/mistral-provider.md)
- [Valinnainen MCP-integraatio ja projektimuisti](docs/suunnitelmat/mcp-integraatio.md)
- [UI-kerros ja vaihdettava käyttöliittymä](docs/suunnitelmat/ui-kerros.md)
- [GTK4-asetuspaneeli](docs/suunnitelmat/gtk4.md) — toteutus avoinna.
- [Pythonin riippuvuusgraafi ja JSON-vienti](#pythonin-riippuvuusgraafi-ja-json-vienti)
- [Ajojen jäljitettävyys, benchmark ja jatkaminen](#ajojen-jäljitettävyys-benchmark-ja-jatkaminen)

[Suunnitelmahakemiston sisällysluettelo](docs/suunnitelmat/README.md).

## Tila
- [x] Paikallisten palvelupohjien aikakatkaisut ja virhepohjat yhtenäistetty.

- [x] Paikallisten palvelupohjien tarkistustila ja tarkistuspäivä yhtenäistetty.
- [x] Router-pohjien täydennysskripti lukee myös local-alikansion.

- [x] Palauta voimassa olevat minuutti- ja päivärajat reitittimen lähtötilaan palvelu-, malli- ja avainkohtaisesti.

- [x] Kiintiöparseri huomioi erillisen `-requests-day`-päivärajan ja sen nollausajan.

- [x] Käytön mukaan maksettavat oletustasot säilyvät palveluntarjoajan määrityksessä ja testikonfiguraatiossa.

- [x] Palveluntarjoajan `trial`-oletustaso säilyy testikonfiguraation valmistelussa.

Valmiit tilamerkinnät siirretty: [totetutusbacklogready.md](totetutusbacklogready.md#tila)

- [x] Notes-recall MVP (read-only): `notes_recall`/`scaffold`-konfiguraatio, paikallinen `core/notes_recall.py`-haku ja planner-evidence-kytkentä (`inject_into_planner`). Scaffold-profiilien esikatselu/puuttuvien kansioiden luonti + `.gitignore`-mallien lisäys + deterministiset `AGENTS.md`/`docs/CONTEXT.md`-pohjat (ei ylikirjoitusta). GTK4 MVP/UI erillään GTK4-backlogissa.
- [x] Python-reititin lukee providerin `model_switching`- ja `models`-asetukset; kun `model_switching=true`, sama provider kokeilee vaihtoehtomallit ennen seuraavaa provideria.

- [x] [egui-policyeditorin rinnakkaisprototyyppi](src/forgepath/ui/egui/README.md) käyttää samaa virhesääntö-TOMLia ja simulaattoria kuin GTK4.
- [x] egui-editorista voi kopioida yksittäisen simulaation tai koko istunnon historian leikepöydälle.
- [x] egui-editorin Test cases -välilehti sisältää dokumentoidut virhetapaukset ja benchmarkeissa havaitut HTTP-syötteet.
- [x] egui-simulaattori näyttää HTTP 2xx -vastauksen onnistumisena, kun virhekoodi ja virheviesti ovat tyhjiä.
- [x] egui-editorin Policy file -painike avaa tiedostonvalitsimen TOML-pohjille.
- [x] egui-editorin Providers-välilehti näyttää ajokonfiguraation tarjoajat ja API-tilat sekä täyttää simulaation tarjoajatunnuksen.
- [x] Providers-välilehti suosii globaalia ForgePath-konfiguraatiota, kun tiedostopolkua ei ole valittu.
- [x] egui-editorin Rule templates -välilehdeltä voi vetää uusia sääntöjä graafiin ja tallentaa ehdot, luokituksen sekä prioriteetin suoraan laatikosta TOML-luonnokseen.
- [x] egui-graafin Out-merkinnän ja ulostuloportin väliin lisättiin tilaa.
- [x] Network-solmussa on Simulation-, Live- ja None-tilat sekä virtakytkin. Live näyttää tarjoajan uusimman jäljitystapahtuman.
- [x] egui-simulaatio näyttää reittianimaation nopeudensäädöllä ja värikoodatun lopputilan.
- [x] egui-graafia voi zoomata hiiren rullalla.
- [x] egui-editorissa on List builder- ja Checked items -esimerkkisolmut (tekstikenttä, Add, valintaruudut, poisto ja datan siirto johdon yli).
- [x] egui-graafissa policy-luokitukset on koottu yhdeksi taulusolmuksi, jossa jokaisella rivillä on oma input ja osumalaskuri.
- [x] egui-editorin TOML-näkymässä on värikoodaus ja oikean painikkeen muokkausvalikko (cut/copy/paste/select all).
- [x] egui-prototyypin yksikkötestit on siirretty kansioon `src/forgepath/ui/egui/src/tests/`.
- [x] docs/fi/virhekoodit-ja-reititys.md mainitsee Forgepath Blueprint Editor and Simulation -prototyypin ja sen ominaisuudet.
- [x] `naga-error-rules.toml` normalisoitu muiden provideripohjien mukaiseksi; `zai-error-rules.toml` tarkistettu (ei muutostarvetta).
- [x] Korjattu CI:n kaatava ruff-virhe (`cli/_errors.py` ylimääräinen rivi) ja import-järjestykset.
- [ ] egui: simulaatiossa palluraa voi seurata automaattisesti ja aktiivinen solmu korostuu hetkellisesti (esim. reunaväri).
- [x] Networkin benchmark-toisto askeltaa ajon 1.48 Diff-tehtävän 02 tarjoajatapahtumat JSONL-lokista ja näyttää ne animoidussa reittigraafissa.
- [x] Benchmark-toiston tapahtuma- ja tuloslaatikot näkyvät yhtä aikaa, ja pallo vaihtaa reittiä tapahtuman mukaan.
- [x] Rule templates sisältää viestikatkelman, HTTP-statusjoukon ja tarjoajakoodijoukon muokattavina graafilaatikkoina.
- [x] Rule templates vaihtaa benchmark-toistosta muokattavaan policygraafiin, jossa Add ja pudotus toimivat.
- [x] Single input -graafissa sääntölaatikon voi poistaa Delete-näppäimellä tai laatikon valikosta.
- [x] Single input -graafissa olemassa olevan säännön ehdot, tarjoajan ja luokituksen voi muokata samassa laatikossa.
- [x] Fallback-laatikon voi poistaa Single input -graafista. Simulaattori muistuttaa lisäämään keskeneräisen säännön TOML-luonnokseen.
- [x] Tallennettu sääntölaatikko näyttää pohjatyypin otsikkona ja järjestysnumeron sekä tunnuksen laatikon sisällä.
- [x] Add rule jättää saman pohjalomakkeen näkyviin tallennuksen jälkeen. Apply päivittää saman säännön.
- [x] egui tallentaa laatikoiden ruudukkopaikat ja avoimet sääntölomakkeet tiedostokohtaisesti. Avoin valintalista estää graafin rullazoomauksen.
- [x] Sääntö-, luonnos-, fallback- ja luokituslaatikoissa näkyy Delete-painike.
- [x] Network-laatikon voi poistaa ja palauttaa Rule templates -välilehdeltä. Lähteen poisto tallentuu asetteluun.
- [x] HTTP-säännön lisääminen toimii myös, kun policy-taulu puuttuu tai kaikki luokitukset on poistettu.
- [x] New policy avaa tyhjän TOML-luonnoksen ja graafin, johon käyttäjä lisää Networkin ja haluamansa säännöt.
- [x] Rule templates näyttää himmennetyn ehdotuksen tyhjän policyn seuraavasta vaiheesta.
- [x] Policygraafi avaa säännöt suoraan muokattavina lomakkeina. Vanha yhteenvetolaatikko ja Close form -painike on poistettu.
- [x] Kahden sääntölaatikon käyttöliittymätesti varmistaa lomakkeiden ja sijaintien säilymisen viennissä ja uudelleenavauksessa. Synteettinen tarjoajakoodiesimerkki poistettiin.
- [x] Save policy tallentaa säännöt avattuun TOML-tiedostoon ja laatikoiden paikat sen asettelutiedostoon.
- [x] Save policy -painikkeen käyttöliittymätesti varmistaa kolmen inline-säännön tallennuksen, sijainnit ja lomakkeet.
- [x] Pieni policytestipohja ja kuusi simulaatiosyötettä kattavat kaikki Rule templates -sääntöpohjat.
- [x] Kuuden testitapauksen käyttöliittymätesti varmistaa pallon reitin sekä laatikoiden sijaintien säilymisen Simulate-painalluksissa.
- [x] Test cases -välilehdeltä voi ajaa kuusi sääntöpohjan tapausta peräkkäin ja seurata niiden reittejä samalla graafilla.
- [x] Test cases näyttää ajossa olevan tapauksen nimen ja säilyttää tulokset tapausten vieressä ajon jälkeen.
- [x] Failed-tapauksen alla näkyvät odotettu ja saatu tulos.
- [x] Käyttöliittymätesti varmistaa yhden Failed-tuloksen ja muiden tapausten ajamisen loppuun samassa sarjassa.
- [x] Vertaa virhesääntöeditoreita. Vertailu perustui lähdekoodiin, testeihin ja ohjeisiin.
  - [Vertailun yhteinen virhepohja](src/forgepath/ui/egui/template-test-policy.toml) ja [kuusi testisyötettä odotettuine tuloksineen](src/forgepath/ui/egui/test-cases.toml).
  - [egui-editorin ohje ja simulaation käyttö](src/forgepath/ui/egui/README.md) sekä [GTK4 Error Blueprintin tuonti, vienti ja simulointi](src/forgepath/ui/gtk4/docs/fi/virhesaannot.md).
  - Graafimuokkaus: egui = inline-lomakkeet + Add/Apply/Delete, Save policy/Export copy, layout tallentuu sidecar-JSONiin (`*.layout.json`) ja palautuu uudelleenavauksessa. GTK4 = inspectorissa rule/policy-muokkaus + Apply, solmu/linkin poisto/lisäys, Export error TOML; layoutia ei persistoidä (graafi rakennetaan TOMLista avauksessa).
  - Vertailun aikaan pysyvä simulaatiohistoria jäi jatkotyöksi molemmissa editoreissa. egui säilytti tulokset istunnon ajan ja GTK4 näytti viimeisimmän tuloksen.
  - Live-reitin näyttö: egui = animoitu palloreitti graafissa (nopeussäätö, osuma näkyy). GTK4 = simulaation jälkeen reittipisteet piirretään (`set_sim_path`), mutta ei animaatiota/historiaa.
- egui-editorin simulaatiohistoria. [EGUI-1](#aloitettavissa-nykyisillä-edellytyksillä).
- [x] GTK4: tallenna simulaatiohistoria ja palauta aiemmat tulokset ja syötteet editorin uudelleenavauksessa. [Simulaatiohistorian käyttö](src/forgepath/ui/gtk4/docs/fi/virhesaannot.md#simulaatiohistoria).
- [x] Changelogin merkinnät on käännetty englanniksi, ja kielivaatimus on kirjattu [AGENTS.md-tiedostoon](AGENTS.md#recording-changes).
- [x] Benchmarkin käyttöohjeessa on [kuvakaappaus terminaalimonitorista](benchmarks/demo-compare/README.md#seuraa-benchmarkia-terminaalissa).
- [x] Benchmark keskeyttää vertailun, kun tehtävä päättyy tilaan `providers_unavailable`. Osittaiset lokit säilyvät. [Benchmarkin käyttöohje](benchmarks/demo-compare/README.md)
- [x] Edit-kattavuuden korjaus varmennettu ajossa 1.41. Tehtävä 02 läpäisi tarkistukset molemmissa tiloissa ilman aiemman ajon virheellisiä kattavuushylkäyksiä. [Ajoanalyysi](docs/compare-runs/1.41/README.md)
- [x] Korjauspromptit erottavat Ruff-löydökset testivirheistä ja ohjaavat säilyttämään tarkistukset. Ruffin erillinen esikäsittely kirjataan audit-lokiin, ja MCP-testit estävät oikeat HTTP-kutsut sekä selaimen avauksen. [Laadunvarmistus](docs/fi/kehitys.md#testit-ja-laadunvarmistus)
- [x] Valinnainen `ruff-format` tarkistaa muotoilun erillään Ruff-lintistä ja pytestistä sekä diff- että edit-ajossa. [Testerin tarkistukset](docs/fi/konfiguraatio.md#testerin-pakolliset-tarkistukset)

- [x] Suomenkielinen ominaisuuslista kokoaa toteutetut perusominaisuudet ja valinnaiset laajennukset. [Ominaisuudet](docs/fi/ominaisuudet.md)

- [x] Version 0.2.0 julkaisumerkintä on päivätty 2026-12-03. Se sisältää roolikohtaiset taidot ja pitkien tekstiviitteiden haun. [Changelog](CHANGELOG.md#020---2026-12-03)
- [x] Forgepath-ytimen pakettiversio on `0.4.0`. [Changelog](CHANGELOG.md#040---2026-12-07)

- Mistralin live-varmennus. [MISTRAL-1](#riippuvuuksia-odottavat-työt).

- [x] **bwrap sandbox runner (myöhempi opt-in):** kevyt Linux-sandbox vaihtoehto OCI:lle; oma profiili/mount/policy, sama `ExecRunner`-rajapinta. Toteutettu: `runner=bwrap` (`BwrapRunner`/`BwrapRunnerConfig`), config-kentät `bwrap_*`, builtin/engine-wiring, testit ja turvallisuusdokut.
  - **Riippuvuus:** Riippuvuus: ExecRunner-rajapinta ja OCI-runner **valmis**; vaatii Linux bwrap/namespace-ympäristön ja security-hyväksynnän.
- [x] **Oletus sandbox valittuihin rooleihin/CI (opt-in profiili):** lisätty `tools.exec.sandbox_profile` (`off|ci|always`, oletus `off`) ja `tools.exec.sandbox_runner` (`bwrap|oci`). Kun profiili on aktiivinen ja `runner=local`, exec-runner nostetaan sandboxiin (CI-ympäristö tunnistetaan envistä). Paikallinen ajuri käyttää täsmällistä argv-sallintalistaa.
  - **Riippuvuus:** bwrap/OCI sandbox-runnerit ja migraatiopolku; bwrap sandbox runner -kohta valmis.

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

## Tiedonhaku ja työkalupolitiikka (harness-laajennus)

Tavoite: parantaa agentin päätöksentekoa ja luotettavuutta määrittelemällä selkeä tiedonlähteiden prioriteetti, työkalujen valintapolitiikka ja turvalliset suoritusrajat (agent harness -ajattelu: reititys, työkalut, konteksti/haku, orkestrointi, guardrailit).

### 1. Tiedonlähteiden prioriteetti

- [~] **1.2 Dokumentaatio (kohdennettu, versiotarkka)**
  - **Riippuvuus:** Riippuvuus: `fetch_docs`/docs-pohja **valmis**; laajempi docs-cache/MCP vaatii MCP-asiakasrajapinnan (osittain valmis).
  - [ ] Erillinen MCP/Context7-tyylinen docs-palveluintegraatio ja paikallinen docs-cache/scrape (esim. viralliset docsit + `pip show`/`npm view`) laajempana ratkaisuna.
    - **Riippuvuus:** Riippuvuus: MCP stdio-asiakas + tool-registry-kytkentä **valmis**; vaatii docs-palvelimen valinnan, cache-suunnittelun ja käyttöoikeusrajat.
- [~] **1.3 Pakettirekisterit**
  - **Riippuvuus:** `package_info`-adapterit laajennettavissa.
  - [x] Maven Central (perus): `package_info` tukee `maven/mvn` (`group:artifact`) Solr search API:lla.
  - [x] NuGet/RubyGems/Go (perus): `package_info` tukee `nuget`, `rubygems/gem`, `go/golang`-ekosysteemejä (live registry metadata, versio/vihjeet).
  - [ ] Syvempi julkaisu-/yhteensopivuusanalyysi ja lisää ekosysteemejä (esim. Packagist/Hex/CPAN) tarpeen mukaan.
    - **Riippuvuus:** kohde-ekosysteemin API/rajat.
- [~] **1.4 Ulkoinen verkkohaku (viimeinen keino)**
  - [x] Paikallinen SearXNG JSON -hakutaustaksi asetuksella `FORGEPATH_SEARXNG_URL`. [Käyttöohje](docs/fi/tiedonhaku-ja-tyokalut.md#paikallinen-searxng)
  - **Riippuvuus:** Riippuvuus: `web_search` opt-in + policy **valmis**; hallittu GitHub-haku vaatii erillisen rajauksen.
  - [ ] Erillinen hallittu GitHub-koodihaku (token/rate limit/rajaukset).
    - **Riippuvuus:** Riippuvuus: web-search policy/audit **valmis**; vaatii GitHub API -tokenin/ratelimit-käsittelyn ja repo-rajauspolitiikan.

### 2. Käytännön arkkitehtuuri- ja ohjausperiaatteet

- [~] **LSP ja staattiset analyysit työkaluna**
  - **Riippuvuus:** Riippuvuus: LSP-asiakas ja perusdiagnostiikka **valmis**; syventäminen vaatii kielipalvelinkohtaiset integraatiot.
  - [ ] Syvempi diagnostinen LSP-tuki ja agenttikoordinaatio (esim. server-pyyntöjen täysi käsittely, monimutkaisemmat `documentChanges`/resurssioperaatiot, laajempi tsserver-/kielipalvelinkohtainen integraatio).
    - **Riippuvuus:** Riippuvuus: `SimpleLspClient` ja LSP-työkalut **valmis**; vaatii server-capability/testimatriisin ja monimutkaisempien edit-operaatioiden tuen.

- [x] **TOML-kommentit mallisynkronoinnissa:** `providers sync --apply` vaihtaa malliarvot paikallisesti ja tallentaa alkuperäisen tiedoston `.bak`-kopioksi.

### 3. Turvallisuus ja suoritusrajat (kriittinen)

- [~] **Kirjoitusoikeudet ja komentoajon hallinta**
  - **Riippuvuus:** exec allowlist/OCI/bwrap opt-in **valmis**; oletushiekkalaatikko vaatii oletusprofiilin/CI-migraation.
  - [ ] Oletuksena eristetty suoritusympäristö/hiekkalaatikko (esim. erillinen työhakemisto, mahdollisesti Docker/bwrap) työkaluille ja testeille.
    - **Riippuvuus:** sandbox-runner (bwrap/OCI) ja policy-malli **osittain valmis**; vaatii oletusprofiilin ja CI-migraation.
  - [~] Laajemmat/konfiguroitavat allow/deny-listat ja työkalukohtainen verkko- ja tiedostojärjestelmäpääsyn rajaus.
    - **Tila (2026-12-07):** lisätty `tools.exec.denylist` (exact argv) configiin ja run_shell-estoon ennen allowlistia. Jäljellä: työkalukohtainen FS/verkko-politiikka ja laajempi policy-skeema.
- [~] **Muutosten hyväksyntä ennen persistointia**
  - **Riippuvuus:** Riippuvuus: audit-loki ja `--confirm` **valmis**; laajennus vaatii yhtenäisen tapahtumamallin.
  - [ ] Kattavampi auditointi kaikista relevanteista toiminnoista/lähteistä (mukaan lukien laajempi konteksti ja yhtenäinen tapahtumamalli).
    - **Riippuvuus:** Riippuvuus: `AuditLog`/tool-call audit **valmis**; vaatii tapahtumaskeman laajennuksen ja redaktiokattavuuden.
- [~] **Syötteiden ja työkalukutsujen validointi**
  - **Riippuvuus:** Riippuvuus: keskitetty argumenttivalidointi **valmis**; syventäminen vaatii per-tool skeemat ja laajemman untrusted-data-politiikan.
  - [ ] Syvempi skeemavalidointi (työkalukohtaiset argumenttiskeemat/tarkemmat tyypit), laajempi untrusted-input -käsittely ja kattavampi prompt-injektio-/data-exfiltration -hardening eri lähteille.
    - **Riippuvuus:** Riippuvuus: `validate_tool_args` ja prompt/data-erottelu **valmis**; vaatii JSON Schema/tarkemmat tool-skeemat ja kattavammat injektio/exfiltration-testit.
- [x] **Turvalliset git-mutaatiotyökalut (opt-in):** `git_add`/`git_commit`/`git_checkout` (branch-only) gated (`[tools.git_write].enabled`/`[tools.git].allow_mutations`, `require_confirm`, `protected_branches`, `require_clean_checkout`). Ei `--amend/--no-verify/--force/--allow-empty` eikä file-restorea; tiukka branch/ref-validointi, salaisuussanitoja, protected/detached-commit-esto.

#### Python-projektien tietoturva-auditointi

1. [x] **Yhteinen Bandit-tarkastus ja itsenäinen auditointikomento.** Valinnainen `forgepath[security]` ja `forgepath audit --repo PATH [--json]` toimivat paikallisesti myös Gitin ulkopuolisessa Python-hakemistossa. Tarkastus lukee Python-lähdetiedostot ja sivuuttaa symboliset linkit sekä kohteen skanneriasetukset. Raportti erottaa löydökset, puhtaan tai tyhjän ajon ja tarkastusvirheen. [Käyttöohje](docs/fi/kaytto.md#audit)
2. [x] **Bandit valinnaiseksi J5-tarkastukseksi.** `roles.tester.required_checks` hyväksyy `bandit`-tarkastuksen. Portti estää uudet löydökset asetetusta vakavuusrajasta (`bandit_min_severity`, oletus `high`) alkaen ja kesken jääneen tarkastuksen. Vain valmistuneen tarkastuksen löydökset voivat käynnistää korjausyrityksen. Vertailu käyttää samaa testikopiota ennen patchia ja sen jälkeen ja sallii löydösten rivisiirtymät.
3. [x] **Rakenteiset löydökset nykyiselle Security-roolille.** Security käyttää Testerin Bandit-raporttia, kun se on saatavilla samalle ehdotukselle. Muussa tapauksessa Security skannaa ehdotuksen omassa kopiossa. Valinnainen mallin tulkinta liitetään löydöstunnuksiin. Reviewer saa rakenteiset löydökset ja Tester valvoo pakollisia tarkastuksia.

**Ensimmäisen Bandit-ajon korjaussuunnitelma**

1. [x] Poista `restricted-shell` ja aja vain argumentoituja komentoja. Vanhasta asetuksesta annetaan migraatio-ohje.
2. [x] Kirjaa käsiteltyjen B608- ja B108-havaintojen perustelut ja korvaa sovelluskoodin `assert` eksplisiittisellä validoinnilla. [Havainnot](docs/fi/turvallisuus.md#bandit-auditoinnin-tarkastetut-havainnot)
3. [x] Lisää auditoinnin tekstiyhteenveto ja valinnainen vakavuusraja. Koko raportti on edelleen saatavilla JSONina.
4. [x] Lisää Banditin hyväksyntäportti J5:een. Lähtötaso muodostetaan samasta työkopiosta ennen jokaista ehdotusta.

- [x] **Python-riippuvuuksien auditointi:** `forgepath audit --requirements PATH` tarkastaa lukitun julkisen pakettilistan pip-auditilla PyPI:tä vasten ilman asennusta tai riippuvuusratkaisua. Tulokset sisältävät advisory-tunnisteet, korjausversiot ja puutteellisen tarkastuksen tilan. [Käyttöohje](docs/fi/kaytto.md#riippuvuusauditointi)

- [x] **Poetryn lukitut riippuvuudet:** `forgepath audit --poetry-lock PATH` tarkastaa kaikki julkiset lukitut versiot pip-auditilla. Muista lähteistä tulevat paketit raportoidaan ohitettuina. [Käyttöohje](docs/fi/kaytto.md#riippuvuusauditointi)
- [x] **Salaisuuksien etsintä Gitleaksilla:** `forgepath audit --secrets` tarkastaa staged-muutokset ja `--git-history` paikallisen historian. Raporttiin kirjataan löydösten metatiedot. Integraatio käyttää erillistä Gitleaks-binääriä, tarkistaa Git-tilan yhteensopivuuden ja raportoi skanneriversion. [Käyttöohje](docs/fi/kaytto.md#salaisuuksien-etsintä)

- [x] **Valinnainen TruffleHog-tiedostoskannaus:** `forgepath audit --secrets --secret-scanner trufflehog` käyttää erillistä TruffleHog-binääriä paikalliseen tunnistukseen. Metatietoraportti näyttää skanneriversion ja tarkastustilan. [Käyttöohje](docs/fi/kaytto.md#trufflehog-tiedostoskannerina)

Ulkopuolisen projektin dynaaminen testaus jää erikseen valittavaksi jatkotyöksi. Testit ja projektin asennus voivat suorittaa projektin omaa koodia, joten ne tarvitsevat eristetyn suorituspolun.

### 4. Ehdotettu etenemisjärjestys
1. Prompt-/politiikkakerros: lähdeprioriteetti, freshness-meta ja rajoitussäännöt (kevyt, nopea vaikutus).
2. Koodikannan syvennys: git-historia-apurit ja symboli-/LSP-haku mahdollisuuksien mukaan.
3. Validointityökalut: test/lint/typecheck-ajot agentin havaintoina.
4. Docs/pakettirekisteri-integraatiot (versiotarkat, rajatut).
5. Semanttinen koodihaku ja valinnainen kohdennettu web-haku.
6. Hiekkalaatikko ja tiukemmat allow/deny-/auditointikäytännöt.

### 5. Ehdotettu työkalupakki (luonnos, harness-laajennusta varten)

Suunnitteluperiaate: työkalukuvaukset ohjaavat reititystä (malli valitsee työkalun kuvauksen perusteella). Prioriteetti ja käyttötarkoitus pitää näkyä kuvauksissa/skeemassa.

- [~] **5.1 Työkalurajapinta (ehdotus)**
  - **Riippuvuus:** Riippuvuus: ToolRegistry ja builtin-työkalut **valmis**; rajapintalaajennus vaatii yhteensopivuuden nykyisten toolien kanssa.
  - **Tila:** ydinpinta on pitkälti toteutettu builtin-työkaluina (`read_file` rivialueella, `write_file`, `edit_file`, `list_dir`, `glob_files`, `grep` globilla, `semantic_search`, `git_status/diff/log/show/blame/branches/remote/stash_list`, `run_shell` opt-in + guardrail, `run_tests/linter/typecheck/tsc/eslint`, `package_info`, `fetch_docs`, `web_search`). Lisätty `glob_files` ja `git_show` (2026-11-30), read-only `git_branches`/`git_remote`/`git_stash_list` (2026-12-07). Lisätty mutaatiotyökalut `git_add`/`git_commit`/`git_checkout` (branch-only) opt-in + confirm-portilla (`[tools.git_write].enabled=true` + `confirm=true`, ei amend/no-verify/force/allow-empty/file-restore; protected branches, clean-checkout, branch-ref validointi, commit paths). Jäljellä: nimet/parametrit yhdenmukaistaa ehdotuksen kanssa tarvittaessa, skeemadokumentaatio ja provider-formaattien yhteensopivuustarkistus.
  - **Tiedostot:** `read_file(path, start_line?, end_line?)` (rivinumerot), `write_file(path, content)` (uusi/korvaa kokonaan), `edit_file(path, old_string, new_string)` (yksilöllinen korvaus, ensisijainen muokkauksiin), `list_dir(path=".")`.
  - **Haku:** `grep(pattern, path=".", glob=None)` (ripgrep/tekstihaku), `glob_files(pattern)` (nimihaku), `semantic_search(query, top_k=10)` (koodikannan semanttinen haku: “mihin liittyy”).
  - **Git:** `git_status()`, `git_diff(path=None)` (ennen/jälkeen muutoksia), `git_log(path=None, n=10)`, `git_show(rev)` (muutoksen syy/historia).
  - **Suoritus (hiekkalaatikossa):** `run_shell(command, cwd=".", timeout=30)` (testit/lint/build, ei tiedostolukuun), `run_tests(path=None)` (tiivistetty tulos), `run_linter(path)` (esim. ruff+mypy, tiivis).
  - **Riippuvuudet:** `package_info(name, ecosystem="pypi")` (versio/riippuvuudet/julkaisu, ennen importteja/API-käyttöä).
  - **Dokumentaatio:** `fetch_docs(library, version=None)` (versiotarkka docs/MCP-lähde).
  - **Web (viimeinen keino):** `web_search(query, max_results=5)` (vain virheet/issues/tuntemattomat kirjastot; ei repo-spesifistä hakua).
- [x] **5.2 Työkalujen rekisteröinti ja skeemagenerointi** (perus valmis)
  - **Riippuvuus:** `Tool.from_func`/registry **valmis**.
  - **Tila (2026-12-07):** `Tool.from_func` + `build_parameters_schema` tuottavat skeeman automaattisesti. Provider-exportit: `Tool.to_openai()`, `to_anthropic()`, `to_gemini()`, `to_provider()` ja `ToolRegistry.specs(provider_format="internal|openai|anthropic|gemini")`. Lisätty perus-skeemaexport-testit (`tests/test_tools.py`).
  - Yhtenäinen `Tool`-rakenne (nimi, kuvaus, funktio, parametriskeema) ilman duplikaatiota. Keskitetty rekisteri helpottaa reititystä, provider-vaihtoa ja käyttöoikeuspolitiikkoja.
- [ ] **5.3 Suoritusympäristö ja komentoturva**
  - **Riippuvuus:** Riippuvuus: exec guardrail + OCI-runner **valmis**; täydellinen hiekkalaatikko vaatii bwrap/default sandbox -päätökset.
  - `run_*`-työkalut eristetysti (kevyt: rajoitettu aliprosessi/cwd, vahvempi: Docker/bwrap/firejail).
  - Minimifiltteri (blocklist) selville vahingoille (esim. `rm -rf /`, `curl | sh`, `git push --force`, `sudo`, fork bomb) — **ei korvaa sandboxia**.
  - Selkeät allow/deny-säännöt, aikakatkaisut ja tulosteiden rajaus.
- [x] **5.4 Kontekstin hallinta**
  - **Riippuvuus:** tool-loop kontekstitiivistys ja scratchpad **valmis**; token-budjettiarvio käytössä.
  - **Tila (2026-12-07):** `run_shell`/exec-tulosteet rajataan/trunkoidaan (head+tail), tool-resultit summarisoidaan (`summarize_tool_result`) ja tool-loop käyttää token-arviobudjettia + relevance-priorisoitua scratchpad-muistia. `edit_file`/diff-pohjainen muokkaus on työkalukuvauksissa ensisijainen; koko tiedoston uudelleenkirjoitus vain tarvittaessa.
  - **Jatkokehitys (2026-12-07 aloitettu):** lisätty `core/token_estimation.py` (provider/model-heuristiikka + valinnainen `tiktoken` tokenizer kun asennettu) ja engine käyttää sitä budjettiarvioissa. Datan perustuva relevanssimittaus on vielä kevyttä (scratchpad-score signaaleista); jatko: kerää käyttödataa ja kalibroi painot.
- [x] **5.5 Navigaatio ja koodianalyysi (Python `ast` / täydennykset)**
  - **Riippuvuus:** Riippuvuus: `ast`/symboli-indeksi **valmis**; jatkosyvennys voi käyttää valinnaisia `jedi`/`basedpyright`/`libcst`/LSP-polkuja.
  - **Tila (2026-12-07):** `python_outline` (AST+symtable), `python_goto_definition`/`python_find_references` (stdlib same-file + import-cross-file fallback; jedi kun saatavilla; goto_definition yhdistää stdlib+jedi+LSP-tulokset best-effort), `python_pyright` (basedpyright/pyright CLI, `--outputjson`/summary), `python_cst_parse` + `python_cst_rename` (LibCST, formatting säilyy, dry-run oletus; optional `line` rajaa uudelleennimeämisen ympäröivään def/class-scopeen). `chunk_by_ast` chunkkaa AST-solmuista budjetilla; `semantic_index` kalibroi chunk-budjetin otetusta datasta (`calibrate_chunk_budget`).
  - **Operatiivinen kovennus (2026-12-07):** `semantic_index.build()` inkrementaalinen (mtime + stale-poisto), `refresh_files()` + best-effort hook `write_file`/`edit_file`/`python_cst_rename(apply)` ja `git apply` jälkeen, `semantic_search` tekee laiskan inkrementaalirefreshin ennen hakua. Yksinkertainen polling-watcher: `python -m forgepath.core.semantic_index --watch <repo>`. Git-aware tiedostovalinta (`git ls-files --cached --others --exclude-standard`, `.gitignore` huomioidaan) semantic-indeksissä ja repo-mapissa; `.venv`/`VIRTUAL_ENV`-tunnistus Jedi/Pyright-poluille. Guardrails: ignore-dir/glob + binääri/kokorajat, max_files/max_results/timeout/output-rajoitukset.
  - **`ast` (kevyt perusta, stdlib):** symbolilistaus (funktiot/luokat/metodit, docstringit, dekorattorit, rivinumerot), syntaksin esivalidointi (`ast.parse`), importti- ja kutsuhierarkia-analyysi samassa tiedostossa, rakenteellinen muokkaus (`ast.unparse`, Python 3.9+), turvalliset staattiset tarkistukset ilman koodin ajoa.
    - Esimerkkityökalu: `list_symbols(path)` → `{name, type, lineno, docstring, decorators}`.
  - **`ast`:n rajat:** ei semanttinen nimeresoluutio/tyypit cross-file, ei luotettava “go to definition” tai vaikutusanalyysi refaktoroinneissa, dynaaminen koodi vaikea.
  - **Täydennykset tarpeen mukaan:**
    - [x] `symtable` (stdlib): kevyt nimeresoluutio samassa tiedostossa. Toteutettu: `resolve_python_name_in_file()` (AST+symtable) ja `python_goto_definition`/`python_find_references` stdlib same-file -fallback kun jedi puuttuu.
    - [x] `jedi` (puhdas Python, kevyt): `goto_definition`, `find_references` ilman erillistä LSP-palvelinta; hyvä seuraava askel `ast`:n rinnalle. Toteutettu: `python_goto_definition`/`python_find_references` käyttävät jediä kun asennettu (`optional_jedi`), stdlib same-file fallback kun ei.
    - [x] `basedpyright` / `pyright` (raskain, valinnainen): tarkat tyypit ja laajempi analyysi. Toteutettu: `python_pyright` CLI-integraatio (`--outputjson`, tiivistetty summary/diagnostics), valinnainen riippuvuus/työkalu.
    - [x] `libcst`: rakenteellinen muokkaus kommentit/muotoilu säilyttäen (kun merkkijonokorvaus ei riitä). Toteutettu: `python_cst_parse` + `python_cst_rename` (lexical same-file rename, formatting/comments säilyy; ei scope-aware, dry-run oletus).
  - [x] **Semanttinen haku ja chunkkaus:** chunkkaa `ast`-solmuista (funktio/luokka) riveittäin pilkkomisen sijaan; sisällytä teksti + metadata (polku, nimi, rivi, docstring) vektorihakuun. Toteutettu: `chunk_by_ast()` + `semantic_index`/`semantic_search` (AST-chunkit + metadata, paikallinen vektori-indeksi/fallback).
  - [x] **MCP:** työkalujen/dokshaun jakaminen (esim. Context7/GitHub MCP, stdio paikallisesti) oman toteutuksen vähentämiseksi. Toteutettu MCP-integraation vaiheissa (opt-in, read-only allowlist, stdio-client, ToolRegistry-wiring, discovery cache/lifecycle).
- [x] **5.6 Toteutusprioriteetti (minimistä kohti täyttä pakettia)**
  - **Riippuvuus:** Riippuvuus: perustyökalut ja exec/git-työkalut **valmis**; toteutusjärjestys riippuu valituista puuttuvista työkaluista.
  - **Tila:** ehdotetun minipaketin työkalut ovat olemassa builtin-rekisterissä (nimet/parametrit voivat poiketa luonnoksesta turvallisuus- ja yhteensopivuussyistä, esim. `run_shell` argv/allowlist-opt-in, `git_log` max_count, lisätyökalut LSP/validation/semantic index).
  1. `read_file`, `write_file`, `edit_file`, `list_dir`
  2. `run_shell` (sandboxissa) ja `grep`
  3. `git_diff`, `git_status` (+ tarvittaessa `git_log`/`git_show`)
  4. `semantic_search`
  5. `run_tests`, `run_linter`
  6. `package_info`, `fetch_docs`, `web_search` (hallittu/viimeinen keino)
- [x] **5.7 CLI- ja suoritusmoottorin käytännöt (työkalupakille)**
  - **Riippuvuus:** Riippuvuus: CLI-modulointi ja config-resolver **valmis**; vaatii valinnaistyökalujen laiska lataus -suunnittelun.
  - **Tila (2026-11-30):** ToolRegistry tukee `register_lazy/get`-materialisointia (cache) ja specs-only metadataa laiskoille työkaluille (`specs()` ei materialisoi jos spec annettu; `list()/get()/execute()` materialisoivat tarpeen mukaan). Valinnaiset `jedi`/`pyright`/`libcst`-työkalut rekisteröidään laiskasti configin mukaan (`tools.optional.*`: `auto|enabled|disabled`, oletus auto). CLI: `--enable/--disable-typecheck|jedi|libcst` ja yleinen `--enable/--disable-optional-tool NAME`. `run_subprocess`/exec käyttää Popen-streamausta, `on_output`-callbackia, thread-local oletuscallbackia ja tappaa aliprosessin `KeyboardInterrupt`issa; CLI emitoi streamin `status`-tapahtumina `--json`-tilassa ja stderr-riveinä muuten. Engine/orchestrator tukevat cooperative cancelia (`cancel_event`), tool-loop/orchestrator tarkistavat peruutuksen vaiheiden välissä ja CLI:n ensimmäinen Ctrl+C pyytää siistin lopetuksen, toinen pakottaa keskeytyksen. Config-resoluutio tukee myös `pyproject.toml` `[tool.forgepath]`-lähdettä (local cwd/repo, config.toml priorisoitu). Stdin-moodi (`echo ... | forgepath`, prompt `-`) ja eksplisiittiset exit-koodit (`0/2/3/4/130`) olemassa.
  - **Laiska lataus ja valinnaiset työkalut:** pidä kevyet (`ast`) aina saatavilla; lataa raskaammat (esim. `jedi`, `basedpyright`/Node-prosessi) vasta käytössä (`get_tool`/cache). Rekisteröi valinnaiset työkalut vain jos riippuvuus on asennettu ja/tai käytössä (config-lippu, esim. `--enable-typecheck` tai asetus `config.toml`/`pyproject.toml`), jotta ydin toimii ilman niitä.
  - **Aliprosessit:** `subprocess.run` timeoutilla, `stdin=DEVNULL` (ei interaktiivisia jumeja), selkeä cwd/hiekkalaatikko; sovellu erityisesti `run_shell`/testi/lint-työkaluihin.
  - **Suoritus ja palaute:** streamaa pitkien ajojen (testit/buildit) ulostulo rivittäin, mahdollista keskeytys; tiivistä tulosteet kontekstiin.
  - **Poistumiskoodit:** säilytä/selkeytä eksplisiittiset koodit skriptattavuutta varten (`0` ok, konfiguraatio-/repo-/ajo-/keskeytysvirheet eroteltuna; nykytila `0/2/3/4/130`).
  - **Konfiguraatio:** valinnaisten työkalujen ja malliasetusten hallinta `config.toml`/XDG-polkujen kautta (yhdenmukaisesti nykyisen resolverin kanssa).
  - **Stdin-moodi:** harkitse `echo "kysymys" | forgepath` -käyttöä (putkitys/testaus) erillisen ytimen ja CLI-kuoren ansiosta.
- [x] **5.8 Analyysiagentti/työkalut ja jaettu ydin (eriytys)** (ensimmäinen iteraatio)
  - **Riippuvuus:** code_intel/python_graph/työkalut käytössä; `analysis_core`-rajapinta lisätty.
  - **Tila (2026-12-07):** lisätty `core/analysis_core.py` (yhteinen facade: `symbols`, `outline`, `resolve_name`, `graph`, `quality`) ja CLI `forgepath analyze {symbols,outline,graph,quality} --json`. Sama ydin on agentin/analysoijan käytettävissä ilman logiikan duplikaatiota.
  - **Jatkokehitys:** laajempi analysaattori-CLI/prosessirajapinta (`analyzer --json`), `.analysis-cache/`, ja valinnaiset raskaammat tarkistukset (`radon/vulture/bandit/semgrep/pyflakes`) erillisenä analysaattoripolkuna.

---

## Monipalvelu-/mallireititys ja failover (harness-laajennus)

Tavoite: tukea useita AI-palveluja/malleja (paikalliset + ilmaiset pilviendpointit, OpenAI-yhteensopivat) samanaikaisesti/ rinnakkain käytettävässä poolissa, vaihtaa palvelua luotettavasti virheissä ja hallita kustannus/latenssi/kontekstirajoja.

**Nykytila.** Monimalli- ja monipalvelureititys tukee paikallisten ja pilvimallien roolikohtaisia ketjuja, automaattista failoveria, jäähyjä, katkaisijaa ja valinnaista solmupoolia. Kiintiöitä ennakoiva reititys on käytettävissä valinnaisena perustoteutuksena. OpenAI-yhteensopiva sovitin tekee oletuksena yhden POST-yrityksen reitittimen tarjoajayritystä kohti. Sovittimen suora kutsuja voi määrittää uudelleenyritykset erikseen. [Reitityksen arkkitehtuuri](docs/fi/arkkitehtuuri.md#monimalli--ja-monipalvelureititys) · [Virhekoodit ja reititys](docs/fi/virhekoodit-ja-reititys.md)

### 1. Failover, retry ja circuit breaker

- SSE-failover ennen ensimmäistä tokenia. [SSE-4](#aloitettavissa-nykyisillä-edellytyksillä). Hedged request on erillinen harkinta tekstigeneroinnille.
- [ ] **Retry vs failover (jatkokehitys streamingille ja työkalukutsuille)**
  - **Riippuvuus:** Riippuvuus: ErrorParser/NormalizedError ja circuit breaker **valmis**; vaatii streaming/tool-idempotenssi-semantiikan.
  - Streamingissä määritä, milloin tilapäisen virheen jälkeen voi kokeilla samaa tarjoajaa uudelleen ja milloin siirrytään varamalliin.
  - Jos sivuvaikutuksellinen työkalukutsu on jo suoritettu/lähetetty, ei automaattista failover-uudelleensuoritusta; palauta virhe hallitusti (työkalukohtainen idempotenssi-meta).
- [ ] **Circuit breaker / provider health**
  - **Riippuvuus:** Riippuvuus: per-provider/node health ja cooldown **valmis**; vaatii probe-politiikan ja havainnointimetriikat.
  - Seuraa per-provider (tai per-node) tilaa: peräkkäiset virheet, aukiolo (`open_until`), saatavuus ennen valintaa, reset onnistumisesta.
  - Eksponentiaalinen cooldown: `min(base * multiplier^(failures-threshold), max_cooldown)` + **jitter** (thundering herd -esto). Aseta eksplisiittinen `max_cooldown`.
  - **Half-open + probe:** cooldownin jälkeen kevyt kokeilu ennen täyttä liikennettä; epäonnistuessa takaisin open ja cooldown kasvaa.

### 2. Aikakatkaisut, streaming ja virran hallinta

- [ ] **Eksplisiittiset timeoutit:** connect/read(/write/pool) per provider/node (suositus: async `httpx`-pohjainen asiakas, kun siirrytään rinnakkaisuuteen).
  - **Riippuvuus:** Riippuvuus: nykyiset timeout-asetukset **valmis**; vaatii async httpx/streaming-asiakkaan.
- SSE:n ensimmäisen tokenin ja koko virran aikarajat. [SSE-5](#riippuvuuksia-odottavat-työt).
- [ ] **Fault isolation:** jokainen provider-kutsu omassa tehtävässään/rajassaan omalla timeoutilla; yksi hidas/rikki palvelu ei saa estää muita.
  - **Riippuvuus:** Riippuvuus: async/worker-eristys **ei valmis**; vaatii async-siirtymän tai prosessi/tehtävärajauksen.

### 3. Työkalukutsut ja yhteensopivuus (moniprovider)

[Inferenssipalvelimien yhteensopivuus- ja arviointisuunnitelma](docs/suunnitelmat/provider-interoperability-and-evaluation.md) kuvaa ominaisuustiedon hyödyntämistä reitityksessä ja yhteensopivuuden todentamista vertailuajoilla.

- [ ] **Normalisointi:** sisäinen yhteinen `ToolCall`/tool-result -malli ja provider-adapterit (OpenAI `tool_calls`, Anthropic tool-use, Gemini function calls jne.) tai yhteiskirjaston (esim. LiteLLM/OpenRouter) hyödyntäminen harkiten.
  - **Riippuvuus:** Riippuvuus: OpenAI-yhteensopiva adapteri **valmis**; moniprovider-normalisointi vaatii Anthropic/Gemini/tool-schema-mallin.
- [ ] **Testaa failover/rajapinnat provider-parien välillä:** tool calling -formaatit ja virhekäyttäytyminen vaihtelevat.
  - **Riippuvuus:** Riippuvuus: tool calling -normalisointi ja testikehys **ei valmis**; vaatii provider-parikohtaiset mock/live-testit.
- [ ] **Kontekstin eheys:** provider-vaihto ei saa rikkoa keskeneräistä tool/viestiketjua; varmista, että vain turvallisissa kohdissa vaihdetaan.
  - **Riippuvuus:** Riippuvuus: tool-loop/orkestrointi ja yhteinen viestimalli **valmis**; vaatii turvallisen vaihtopisteen määrittelyn.

### 4. Pooli, skedulointi ja rinnakkaisuus (4+ palvelua)

- [ ] **Provider/Node-pooli:** eksplisiittinen abstraktio (prioriteetti, saatavuus/health, per-provider concurrency, poissulkeminen saman pyynnön retry-kierrossa).
  - **Riippuvuus:** Riippuvuus: NodePool-perus **valmis**; syventäminen vaatii healthin pysyvyyden ja valintapolitiikan.
- [ ] **Resurssirajat:** `asyncio.Semaphore` per provider/node rinnakkaisuudelle; tarvittaessa token bucket RPM/TPM-rajoille (semaphore ei yksin riitä).
  - **Riippuvuus:** Riippuvuus: per-node concurrency/semaphore-perusta **osittain valmis**; vaatii async-ajurin ja token bucketin.
- [ ] **Skedulointi:** aluksi **prioriteetti + least-loaded** terveiden joukosta; laajennettavissa (round-robin/weighted/tehtäväpohjainen).
  - **Riippuvuus:** Riippuvuus: prioriteetti+least-loaded **valmis**; vaatii mittarit ja lisäpolitiikat.
- [ ] **Jaettu tila turvallisesti:** circuit breaker/health/metriikat suojattu (`asyncio.Lock` tai immuuttit päivitykset) rinnakkaisissa kutsuissa.
  - **Riippuvuus:** Riippuvuus: NodePool/state_db **valmis**; vaatii async-turvallisen tilapäivityksen tarkennuksen.
- [ ] **Async-siirtymä (tarvittaessa):** `asyncio` + `httpx.AsyncClient` I/O-rinnakkaisuuteen ja skaalautuvaan pooliin (synkroninen polku säilytettävissä siirtymävaiheessa).
  - **Riippuvuus:** Riippuvuus: async httpx -asiakas ja streaming-malli **ei valmis**; suuri arkkitehtuurimuutos.

### 5. Node vs Provider, paikalliset ja ilmaiset palvelut

- [ ] **Käsitemalli:** erottele *node* (konkreettinen resurssi/endpoint) ja *provider* (API/organisaatio); health/cooldown/latenssi usein node-tasolla, mallit ja limiitit konfiguroitavissa.
  - **Riippuvuus:** Riippuvuus: Node/ProviderConfig-malli **valmis**; vaatii tarkemman node/provider-erottelun dokumentoinnin ja valintalogiikkaan.
- [ ] **Paikalliset OpenAI-yhteensopivat endpointit:** esim. Ollama/llama.cpp/vLLM/LM Studio (`/v1/...`) saman adapterin kautta; huomioi nodejen katoaminen/verkkomuutokset.
  - **Riippuvuus:** Riippuvuus: OpenAI-yhteensopiva endpoint-tuki **valmis**; vaatii health-probet ja LAN-turvaohjeet.
- [ ] **Ilmaiset pilvipalvelut:** tiukat rate limitit, mallien vaihtuvuus, pidempi/erilainen cooldown ja pakollinen circuit breaker.
  - **Riippuvuus:** Riippuvuus: rate-limit/cooldown-käsittely **valmis**; vaatii ilmaisprovider-kohtaiset budjetit ja health-politiikat.
- [ ] **Health probe ja latenssi:** kevyet probe-kutsut, ensitoken-/vasteaikojen seuranta (liukuva keskiarvo) valinnan tukena.
  - **Riippuvuus:** Riippuvuus: trace/latenssimittaus **osittain valmis**; vaatii probe-endpointit ja liukuvan keskiarvon tallennuksen.
- [ ] **Verkkoturvallisuus:** LAN-käyttö harkiten, internetin yli pakollinen suojaus (VPN/WireGuard/Tailscale tai vahva auth); ei suojattomia avoimia endpointteja.
  - **Riippuvuus:** Riippuvuus: LAN-allowlist ja HTTPS/julkinen IP -politiikka **valmis**; vaatii VPN/Tailscale/auth-ohjeet ja testit.

### 6. Konfiguraatio, budjetit ja havainnointi

- [ ] **Kerroksittainen konfiguraatio:** globaali (käyttäjä/XDG) + projektikohtainen + CLI-ohitukset; node/provider/malli/limiitit/prioriteetit (yhteensopiva nykyisen `config.toml`/resolverin periaatteen kanssa).
  - **Riippuvuus:** Riippuvuus: config-resolver XDG/project/CLI **valmis**; vaatii kerroksellisen merge/override-suunnitelman.
- [ ] **Kustannus- ja kontekstibudjetti:** per-provider token-laskuri (in/out), session-rajat (estä loputon failover/retry-silmukka), kontekstin sovitus mallin ikkunaan ennen valintaa/failoveria.
  - **Riippuvuus:** Riippuvuus: token-laskennan/metriikan keruu **osittain valmis**; vaatii per-provider laskurit ja session-katot.
- [~] **Salaisuudet virhepolussa:** varmistettava, ettei API-avaimia/header-echoja/tokenja vuoda lokeihin tai mallin kontekstiin (error parser/sanitointi).
  - **Riippuvuus:** Riippuvuus: audit/trace-redaktio ja ErrorParser **valmis**; vaatii kattavat salaisuussuodattimet kaikkiin virhepolkuihin.
  - **Tila (2026-11-30):** ErrorParser scrubbaa `message/details` (myös `response`/`exception_message`) ja SafeHTTPError scrubbaa viestin + piilottaa response body repr:stä. Trace `_emit` scrubbaa salaisuusmerkkijonot; audit record redaktoi `args_summary/details`-kentät; CLI stderr/JSON-eventit, CLI JSON stdout ja logging-filter scrubbaavat terminaalitulosteet ja `exc_info`-tracebackit; config/core warning- ja engine preview -stderr-polut scrubataan. Mallikontekstin suojaus: `ModelRouter.complete_messages` scrubbaa kaikki viestit keskitetysti ennen provider-kutsua; lisäksi `RoleContext.build_messages`, orchestrator/engine -viestilisäykset ja tool-loop tool-resultit scrubataan. Logging-redaktio asennetaan kaikkiin olemassa oleviin loggereihin/handlereihin, monkeypatchaa `Logger.addHandler` ja estää `removeFilter` `_RedactingFilter`:ille (best-effort). Lisätty allow/deny-kanava-/tool-arg/LLM-IO/provider-error-regressiotestit, per-tool arg -matriisitesti, kaikkien builtin-toolien sensitive-arg scrub -matriisi, RoleContext/router scrub -regressiotestit ja automaattiset guard-testit (tunnetut redaktiosinkit, raaka JSONL, CLI stderr, src stderr-allowlist, CLI stdout JSON print_json, suorat provider-chat-kutsut, core print() allowlist). Jäljellä: logging-API:n kokonaan ohittavat kanavat/ulkopuoliset raportointikanavat/uudet ulostulotyypit, ja laajempi per-tool allow/deny-matriisi kaikille työkaluille/skeemoille (ml. dynaamiset/custom) sekä skeematasoinen tarkistus.
- [ ] **Havainnointi (rakenteinen):** `request_id`, provider/node, yritys, connect/first-token/total -latenssi, tulos, virheluokka, cooldown-tapahtumat; JSON-muotoinen lokitus aggregointia varten.
  - **Riippuvuus:** Riippuvuus: trace/request_id/JSONL **valmis**; vaatii yhtenäisen skeeman ja aggregointikentät.
  - **Per-request trace (kevyt, riippuvuudeton):** `contextvars`-pohjainen trace-konteksti (toimii sync/async), `TraceContext` + `LLMCallRecord` (esim. `request_id`, `provider/model`, `attempt`, `latency_ms`, `ttft_ms`, `input/output_tokens`, `error_type`, `outcome`).
  - **Instrumentointi:** `trace_span`-context manager router/provider-kutsujen ympärille (automaattinen latenssi/virhe, manuaalinen TTFT ja token-käyttö; failover-yritykset samalle request-id:lle).
  - **Tulostus:** JSON-rivit (JSONL) erilliseen virtaan/tiedostoon (esim. stderr) stdoutin/agentin tuloksen säilyttämiseksi; myöhemmin laajennettavissa (aggregointi jq/pandas, OpenTelemetry-export).
  - **Testaus:** yksikkötestit sync/async-tracelle ja failover-skenaarioiden jäljitettävyydelle.
  - **Laatu vs saatavuus -erottelu (virhejäljitys):** merkitse trace/audit-tapahtumiin erikseen `quality_signal` (tehtävä/validointi onnistui, output guard, korjauskelpoisuus) ja `availability_signal` (429/quota, timeout, 5xx, cooldown, concurrency). 429/quota ei saa alentaa mallin koodauslaatupistettä; se vaikuttaa saatavuus-/kapasiteettiprofiiliin ja exploration-budjettiin.
- [ ] **Deterministiset failover-testit:** mock-transportilla skenaariot (500→ok, timeout→ok, kaikki rikki, virhetyypit, ei failoveria keskivirran/sivuvaikutuksellisen tool-suorituksen jälkeen).
  - **Riippuvuus:** Riippuvuus: mock-transport/testikehys **osittain valmis**; vaatii deterministiset failover-skenaariot.
- [~] **Cohere v2/compat -virheiden normalisointi:** lisätty `COHERE` provider-konfigi (`core/errors/providers.py`), host/nimi-tunnistus, 499 `REQUEST_CANCELLED` koodi + HTTP-mäppäys/retryable-luokittelu, sekä viestipohjaiset mappaukset Coheren 400/402/429/499 -tapauksille (too many tokens/context, JSON/schema/RAG/parametri-alatyypit, billing/payment required, trial/rate limit, request cancelled). Jäljellä: laajemmat Cohere v2/v1 natiivialakoodit/body-muodot (ei vain compatibility), mm. v1 498 Invalid Token/501 Not Implemented ja muut API-version erot; 499-semanttiikan hienosäätö stream/abort-tapauksissa; integraatiotestit live/fixture-payloadien kanssa.
  - **Riippuvuus:** ErrorParser/provider-config **valmis**; vaatii Coheren natiivivastemuotojen fixturet ja provider-spesifit alakoodit.

#### Kiintiöhallinta ja kehitysanalytiikka

- [x] Arvioitujen malliehdotusten laatuhistoria ja valinnainen reitityspisteytys. Benchmark- ja live-havainnot tallentuvat erikseen tehtäväluokan ja edit/diff-tilan mukaan. Live-rivien JSON-haku, käyttöliittymän toistuva haku ja laajennetun benchmarkin ajo globaalilla asetustiedostolla on dokumentoitu.
- [x] Ensimmäinen automaattinen malliehdotus lähtee heti. Testi varmistaa myös toistuvan ehdotuksen 300 sekunnin jäähyn kellon alkuarvosta riippumatta.
- Live-otos ja varjotilan vertailu. [ROUTE-1](#riippuvuuksia-odottavat-työt).

- [x] Tarjoajakohtaisten rajatiedostojen käyttö reitityksessä, valinnainen Codeberg-päivitys ja ajokohtainen `--limits-file`.
- [ ] Kytke katalogin token-, ääni-, kuva-, Batch-, rinnakkaisuus- ja kulutusrajat niiden omiin käyttölaskureihin.

- [ ] Täydennä kutsulokin token- ja reititystiedot. Laajenna tarjoajakohtaisten aikajaksojen ja soveltamisalojen tunnistusta.
  - **Riippuvuus:** Riippuvuus: trace/quota-kentät **osittain valmis**; vaatii provider-kohtaiset quota-ikkunamäppäykset.
- Reitityksen vertailutaso. [BENCH-1, BENCH-2 ja ROUTE-1](#työsuunnitelma--avoimet-jatkotehtävät).
- [ ] Vertaa dynaamista jäähyä, pyynnön tokenarviota ja rinnakkaisvarausta vertailutasoon.
  - **Riippuvuus:** Riippuvuus: quota/trace-mittarit **osittain valmis**; vaatii rinnakkaisvaraus- ja tokenarvioinstrumentoinnin.
- Usean ajon mittarikooste. [TRACE-2](#aloitettavissa-nykyisillä-edellytyksillä).
- [ ] Lisää valinnainen tekoälyavusteinen lokianalyysi. Malli tulkitsee suodatettua mittarikoostetta ja liittää havaintoihin lähdetapahtumat, epävarmuuden ja ehdotetun jatkotestin. [Lokianalyysin suunnitelma](docs/suunnitelmat/provider-interoperability-and-evaluation.md#tekoälyavusteinen-lokianalyysi)
  - **Riippuvuus:** Riippuvuus: trace/report-aggregaatti **valmis**; vaatii suodatetun datan vienti- ja lokianalyysipolitiikan (opt-in).

[Kiintiöhallinnan kehityssuunnitelma](docs/suunnitelmat/provider-interoperability-and-evaluation.md#kiintiöhallinta-ja-kehitysanalytiikka)

#### Ajojen jäljitettävyys, benchmark ja jatkaminen

Ajojen jäljitys ja normaaliajon mittarit kuuluvat [TRACE-1:een](#aloitettavissa-nykyisillä-edellytyksillä). Benchmarkin versiointi, jäljitetty vertailu ja jatkaminen etenevät tunnisteilla BENCH-1, BENCH-2 ja RESUME-1. [Benchmark-versioinnin ja mittauskerroksen suunnitelma](docs/suunnitelmat/provider-interoperability-and-evaluation.md#95-jäädytetyt-benchmark-versiot).

- Adaptiivinen mallivalinta. [ROUTE-1 ja ROUTE-2](#riippuvuuksia-odottavat-työt).
  - **Mallin elinkaari:** tuntematon → kokeiluvaihe (rajattu liikenne) → mittaus (onnistumiset, virheet, latenssi, kiintiökulutus) → tehtäväkohtainen suorituskykyprofiili → adaptiivinen reititys → jatkuva uudelleenarviointi (mallipäivitys/drift).
  - **Luottamustaso/otoskoko:** valinta huomioi näytemäärän; pieni otos (esim. 2/2) ei saa ohittaa suurta otosta (esim. 470/500). Raportoi onnistumisaste, tehtävämäärä ja luottamustaso.
  - **Exploration vs exploitation:** kokeile uusia/vähän käytettyjä malleja hallitusti (esim. Multi-Armed Bandit: Thompson Sampling/UCB), mutta hyödynnä toimiviksi osoittautuneita. Exploration-budjetti erillinen exploitationista.
  - **Quota-aware exploration:** kokeilu ei saa kuluttaa kohtuuttomasti rajallisia API-kiintiöitä; rajoita kokeiluja budjetilla, halvoihin/free/local-malleihin tai kiintiötilanteen mukaan.
  - **Laatu vs saatavuus erillään:** 429/quota/timeout/cooldown ovat saatavuus-/kapasiteettisignaaleja, eivät heikennä mallin koodauslaadun laatupisteitä. Erota `quality_score`, `availability_score`, `cost/latency`.
  - **Task-class/role-profiili:** profiilit tehtäväluokan ja roolin tasolla (rename/refactor/suunnittelu/testi); sama malli voi olla vahva yhdessä ja heikko toisessa.
  - **Varmistus:** benchmark-baseline + A/B-vertailu ennen oletusreitityksen muuttamista; ei päätöksiä keksitystä/varmentamattomasta telemetriasta.
- [ ] **Tunnista pysähtynyt eteneminen.** Mittaa samojen työkalukutsujen ja validointivirheiden toistoa. Varmenna tunnistus ennen kuin kokeilet kontekstin uudelleenmuodostusta, tehtävän jakamista tai mallin ja roolin mukaan mukautuvaa suoritusbudjettia. [Etenemisen tunnistus](docs/suunnitelmat/provider-interoperability-and-evaluation.md#etenemisen-tunnistus-ja-suoritusbudjetit)
  - **Riippuvuus:** Riippuvuus: trace/tool-loop havainnointi **osittain valmis**; vaatii pysähtymisheuristiikat ja varmistusmittarit.

### 7. Monimalli-yhteistyö (jatko)

- [ ] **Roolijako (ensisijainen malli):** planner/executor/reviewer(/tester) vaiheittain, jaettu mutta roolikohtaisesti rajattu konteksti; yksi “pää” tekee/tool-kutsut ensin yksinkertaisuuden ja debugattavuuden vuoksi.
  - **Riippuvuus:** Riippuvuus: roolimalli/orchestrator **valmis**; vaatii yhteisen kontekstin rajauksen ja tool-päällikön.
- [ ] **Konsensus/ensemble:** vain kriittisiin päätöspisteisiin (kustannus/latenssi), ei oletuksena joka vaiheeseen.
  - **Riippuvuus:** Riippuvuus: rooliorganisaatio ja kustannusseuranta **osittain valmis**; vaatii konsensuspolitiikan ja evalin.
- [ ] **Hajautettu työ:** vain selkeästi jaettaviin tehtäviin (ristiriitojen yhdistäminen haastavaa).
  - **Riippuvuus:** Riippuvuus: orkestrointi ja työjakomalli **osittain valmis**; vaatii konfliktinratkaisun ja merge-politiikan.
- [ ] **Hallinta:** per-malli token/kustannusseuranta, session-katot ja mahdollisuus pudottaa rooleja/malleja tehtävän mukaan.
  - **Riippuvuus:** Riippuvuus: per-malli tilastot/trace **osittain valmis**; vaatii budjettikatot ja policy-hookit.

---

## Jatkosuunnitelma (J1–J5, harnessin kehitys)

**Nykytila:** vaiheet 1–6, kovennukset (safe HTTP/virhenormalisointi), agenttiapu (`AGENTS.md`, `--json`), Siftcode-siirrot (A1/A2 config + CLI-modulointi + promptit), J1–J3 ja J4/J5-osatoteutukset (resiliency/trace, J4 node-pooli perus, rooliorganisaatio/tester-automaatio, turvallisuus: keskitetty validointi, prompt/data-shielding, opt-in audit + `--confirm`) toteutettu inkrementaalisesti. Jatkokehitys keskittyy J4:n syventämiseen, J5:n laajennukseen ja avoimiin turvallisuus-/haku-/analyysikokonaisuuksiin.

### J1 — Ohjaus, konteksti ja kevyt analyysi (nopea vaikutus)

### J2 — Työkaluarkkitehtuuri ja turvallinen suoritus

### J3 — Validointi ja ulkoiset lähteet hallitusti

- [x] **Validointityökalut agentin havaintoina:** `run_tests`, `run_linter`, `run_typecheck`, `run_tsc`, `run_eslint` palauttavat normalisoidun validation-observation-rakenteen (`kind=validation_observation`, `status`, `summary`, `available`, `observation`) säilyttäen taaksepäinyhteensopivat tuloskentät (success/returncode/stdout/stderr/selected/result/attempts).

### J4 — Moniprovider-resiliency, pooli ja havainnointi
- [~] **Budjetit ja konfigurointi (osittain):** lisätty agenttikonfigiin `max_cooldown_seconds` ja `max_llm_calls_per_run` (per request/run -raja routerissa). Lisätty opt-in `[nodes.*]`/`[pool]`-konfiguraatio (`core/config.py`, `core/pool.py`) node-pohjaista valintaa ja health/cooldown-asetuksia varten (taaksepäinyhteensopiva; ilman nodeja nykykäyttäytyminen säilyy). (Kattavammat token/session-budjetit, kerroksittainen config ja kululaskenta jatkossa.)
  - **Riippuvuus:** Riippuvuus: router-run-budjetit ja node/pool config **valmis**; jatko vaatii token/session-budjetit ja kerroksellisen configin.
- [~] **Pooli ja rinnakkaisuus (perusarkkitehtuuri toteutettu):** lisätty `core/pool.py` (`Node`, `NodePool`, synkroninen valinta prioriteetti + least-loaded + tag-preferenssi, capacity/active_count, node-tason health/cooldown/circuit-breaker ja half-open-probe acquire-yhteydessä). `ModelRouter` voi käyttää poolia kun `[nodes]` on konfiguroitu (node-valinta ensin, fallback nykyiseen role-specific/chain-logiikkaan; provider-tason circuit breaker säilyy). `RoleHint.prefer_tags` välitetään engine/orkestroinnista routerille ja pooliin (opt-in; varsinainen poolikäyttö edellyttää node-konfiguraatiota). (Jatkossa: RPM/token bucket, tarkempi probe/latenssi/virheluokitus ja healthin pysyvyys tarvittaessa, laajempi node/valintapolitiikka, sekä `asyncio`/`httpx.AsyncClient`-pohjainen rinnakkaisuus ja streaming-tuki.)
  - [x] Kokonainen TOML-esimerkki näyttää kaksi lähiverkon solmua, roolien tagitoiveet, kuormarajat ja paikallisen varaketjun. [Solmupoolin esimerkki](docs/fi/konfiguraatioesimerkit.md#5-kahden-palvelimen-solmupooli)
  - [x] Pilvisolmun TOML-esimerkki kattaa API-avaimen, yhteisen poolin tagivalinnan ja paikallisen varaketjun. [Pilvisolmun esimerkki](docs/fi/konfiguraatioesimerkit.md#6-pilvi--ja-paikallissolmut-samassa-poolissa)
  - **Riippuvuus:** Riippuvuus: NodePool-perus ja router-integraatio **valmis**; jatko vaatii RPM/token bucket, health-pysyvyys, async.
- Pilvi- ja LAN-mallien moniajo vaiheistetaan tehtäviin MULTIRUN-1–4. [Moniajon suunnitelma](docs/suunnitelmat/moniajo-worktree.md) · [Arkkitehtuurikaavio](docs/fi/arkkitehtuuri.md#moniajon-vaiheistettu-polku-suunnitelma).

### J5 — Edistynyt analyysi ja monimalli-yhteistyö
- [~] **Roolipohjainen orkestrointi (J5, käynnissä):** lisätty `core/roles.py` (`Role`, `SharedContext`, `RoleContext`, `RunResult`, `TestResults`, roolikohtainen kontekstin näkyvyys) ja `core/orchestrator.py` (lineaarinen diff-orkestrointi: planner → coder → valinnainen tester → valinnainen reviewer/retry), CLI `--orchestrate` (opt-in). Lisätty taaksepäinyhteensopiva roolikohtainen konfiguraatio (`roles.<name>`: `chain` + `enabled`, `retry_on_changes`, `model`/`provider`-metatieto, `prefer_tags`, `temperature`) ja ajonaikainen käyttö: router/orchestrator/engine yrittävät roolikohtaista `provider`/`model`/`temperature`-valintaa ensin ja palaavat chainiin virheessä/jäähyllä (circuit breaker huomioiden); trace tukee `selection_path`/fallback-tapahtumia. `prefer_tags` on yhä passiivista metatietoa (poolia varten). **Testerin automaatio (aluksi):** kun `roles.tester.enabled` on käytössä orkestroinnissa, suoritetaan automaattinen validointihavainto (nyt `run_tests`/pytest builtin-työkalun kautta) kompaktisti `SharedContext.test_results`-kenttään; reviewer näkee tiivistetyn testiyhteenvedon/virheet ja voi pyytää muutoksia, ilman revieweriä testien epäonnistuminen raportoidaan virheenä (ei automaattista retryä). Timeout/esto/ei testejä/testiajurin puute käsitellään hallitusti havainnoina. **Apply-kestävyys (orkestrointi):** `git_ops.apply_patch` tukee `--check`-tilaa (`check_only`) ja orkestroija varmistaa diffin soveltuvuuden ennen `--confirm`/applya, yrittäen tarvittaessa rajatusti coder-korjausta `RETRY_APPLY_FAILED`-kontekstilla (ei yhtä yritystä). **Edit-moodi (opt-in, `--edit-mode`):** vaihtoehtoinen JSON-pohjainen muokkauspolku olemassa oleville tiedostoille (simuloitu dry-run/esikatselu, `--confirm` ennen mutaatiota, apply vain puhtaassa työpuussa, transaktio+rollback, `edit_check`/`edit_apply`-audit). **Pakolliset testeritarkistukset:** orkestroidulle diff-ajolle voi valita pytestin, Ruffin, mypyn, Pyrightin ja ESLintin asetuksella `roles.tester.required_checks`. Reviewer saa tarkistuskohtaisen yhteenvedon ja epäonnistunut tai ajamatta jäänyt tarkistus estää soveltamisen. Koodari saa ajettujen tarkistusten virheyhteenvedon ja voi korjata ehdotusta nykyisessä yritysbudjetissa. Korjattu ehdotus tarkistetaan uudelleen. [Käyttöesimerkki](docs/fi/kaytto.md#testaa-ja-katselmoi-ehdotettu-muutos). `pyproject.toml` sisältää myös erikseen valittavan esimerkin kaikilla viidellä tarkistuksella. Jatkossa: tool-loop-orkestrointi ja pooli-integraatio.
  - [x] **Diff → edit (2.4) pakollisen tarkastuksen hylkäyksessä.** Yritysbudjetin lopussa yksi edit-kierros samalla tarkastuspolitiikalla ja Testerin palautteella. Ruffin esikäsittely rajataan ehdotuksen muuttamiin Python-tiedostoihin. Edit-kutsut pyytävät Ollamalta JSON-vastauksen.
  - [ ] Mittaa yhdellä vertailutehtävällä, vähenevätkö edit-vastauksen jäsennysuusinnat ja hyväksytäänkö diffistä edit-tilaan vaihtanut ehdotus.

  - **Riippuvuus:** Riippuvuus: Role/SharedContext/Orchestrator ja tester/security **valmis**; jatko vaatii tool-loop-orkestroinnin ja pooli-integraation.
- [ ] **Semanttinen haku ja analyysiydin:** AST-chunkkaus + vektori-indeksi, `analysis_core` ja eriytetty analysaattori/cache (esim. `networkx`, `radon`, `vulture`, `bandit`, `semgrep`, `pyflakes`) valikoiden.
  - **Riippuvuus:** Riippuvuus: semantic index/AST-chunkkaus **osittain valmis**; vaatii `analysis_core`, vektori-indeksin ja cache-eriytyksen.
- [ ] **Tool calling -normalisointi ja orkestrointi:** yhteinen sisäinen tool-malli/adapterit, roolijako yhdellä “tool-päällä”; konsensus/hajautus vain rajattuihin päätöksiin.
  - **Riippuvuus:** Riippuvuus: ToolRegistry ja provider-adapterit **osittain valmis**; vaatii yhteisen tool-call-mallin ja roolipäällikön.
- [ ] **Kustannus- ja mallihallinta:** per-malli seuranta, budjettikatot, roolien/mallien valinta tehtävän mukaan.
  - **Riippuvuus:** Riippuvuus: model_stats/trace **osittain valmis**; vaatii kustannuslaskennan, budjettikatot ja valintapolitiikan.

**Poikkileikkaavat periaatteet:** turva ensin (sandbox/allow-deny, ei salaisuuksia vuotoon, diff-hyväksyntä), taaksepäinyhteensopivuus (liput/`--json`/exit-koodit/config-linja), inkrementaalinen toteutus valinnaisilla riippuvuuksilla, ja havainnointi/testit ennen optimointia.

**Suositeltu seuraava askel:** J5:n viimeistely (tool-loopin rooliorganisaatio ja orkestroinnin laajennus) tai J4:n jatkokehitys (RPM/token bucket, healthin pysyvyys, valintapolitiikan/async-tuen syventäminen) sen mukaan, kumpi on ajankohtaisempi. Havainnoinnin syventäminen (TTFT, token-budjetointi/kuluseuranta, trace-raportointi) on halpa välivaihe, joka tuottaa dataa priorisoinnin tueksi.

### Seuraava kokeilu- ja priorisointisuunnitelma (diff vs edit, dataohjattu)

Tavoite: kerätä vertailukelpoista audit/trace-dataa oikeista ajoista ja käyttää sitä päätöksentekoon (moodivalinta, promptti/konteksti, parseri, J4/J5-priorisointi).

- [~] **1. Kerää vertailudataa (jatkuva)**
  - **Riippuvuus:** Riippuvuus: trace/audit/report **valmis**; jatkuva datankeruu vaatii vertailuajojen ajamisen ja tallennuksen.

  - [ ] Aja tehtäviä sekä diff- että `--edit-mode`-polulla (missä soveltuu) ja tallenna erillisiin tiedostoihin: `FORGEPATH_TRACE_FILE=./trace-<ajo>.jsonl` ja `--audit-log ./audit-<ajo>.jsonl`.
    - **Riippuvuus:** Riippuvuus: benchmark-runner ja trace/audit-polut **valmis**; vaatii ajojen suorittamisen ja tulosarkiston.
  - [ ] Seuraa erityisesti: `apply_check` (diff) vs `edit_check`/`edit_apply` (edit) — ensiyrityksen onnistuminen, retryjen määrä, yleisimmät virhe-/syykoodit ja kohdepolut.
    - **Riippuvuus:** Riippuvuus: apply_check/edit_check audit **valmis**; vaatii compare-ajot ja raportointikäytännön.
  - [ ] Seuraa lokipohjaisesti edit-moodin 1. yrityksen JSON-muotovirheitä (parse/retry ennen validointia), koska ne eivät näy `edit_check`-auditissa.
    - **Riippuvuus:** Riippuvuus: edit-mode JSON-parse lokitus **osittain valmis**; vaatii lokikeruun/normalisoinnin.
  - [ ] Vertaa `forgepath trace report ...` -tuloksia (valintapolut, failoverit, latenssi, tokenit kun saatavilla) ja tee lyhyt yhteenveto havaituista pullonkauloista.
    - **Riippuvuus:** Riippuvuus: `trace report` **valmis**; vaatii säännölliset vertailuajot ja yhteenvetomallin.

- [~] **2. Päivitys datan perusteella (post-fix vertailut 2026-11-18–21, compare 1.10–1.13)**
  - **Riippuvuus:** Riippuvuus: compare-run 1.10–1.13 data **valmis**; vaatii uudet post-fix vertailut.

- [~] **3. Seuraavat kehitysaskeleet (priorisoitu)**
  - **Riippuvuus:** Riippuvuus: tuore compare-data ja trace report **osittain valmis**; priorisointi riippuu mittaustuloksista.
  - [~] **03 diff-varianssi (reviewer_rejected/check_fail):** 1.15: diff check_fail (4 `apply_context_mismatch`, app.py), edit pytest_ok. Juurisyy: viimeisen outer attemptin exhaustion esti fallbackin; lisäksi aiempi reviewer-hylkäys maskasi terminal_statuksen. Molemmat korjattu guardraileilla + observabilitylla. Seuraava askel: toista compare ja mittaa, paraneeko 03 diff-fallbackin avulla; harkitse erillistä rename-heuristiikkaa vain mittauksen perusteella, ei automaattista moodivalintaa ilman dataa.
    - **Riippuvuus:** Riippuvuus: post-fix compare-ajot ja fallback/guardrail-korjaukset **valmis**; vaatii re-ajo ja mittaus.
  - [ ] **Refaktorointi ja monipaikkaiset muutokset:** älä pakota edit-moodiin. Uusi tiedosto/refaktorointi/rename/monimuutos → **diff** oletuksena; edit vain pieniin paikallisiin muutoksiin olemassa olevassa tiedostossa.
    - **Riippuvuus:** Riippuvuus: diff/edit-moodien nykytila **valmis**; vaatii policy-päätöksen ja testidatan.
  - [ ] **Automaattinen/ehdottava moodivalinta:** vasta mittauksen jälkeen, ehdottavana heuristiikkana (ei pakollinen oletus).
    - **Riippuvuus:** Riippuvuus: riittävä compare-data **osittain valmis**; vaatii heuristiikkaehdotuksen ja evalin.
  - [ ] **J4/J5 jatko datan mukaan:** provider/node-poolin syventäminen, edit-validoinnin konteksti/retry-ohjaus tai muut havainnot vain kun mittaus osoittaa tarpeen.
    - **Riippuvuus:** Riippuvuus: J4/J5 mittausdata ja trace report **osittain valmis**; vaatii priorisointipäätöksen datan perusteella.
  - Interaktiivisen hylkäyksen valinnainen syy. [CLI-1](#aloitettavissa-nykyisillä-edellytyksillä).

  - [x] **Diffin korjauskonteksti:** anna usean epäonnistuneen hunkin nykyiset lähderivit ilman rivinumeroliitteitä. Pelkät rivit riittävät vanhan puolen kontekstin kopioimiseen.

  - [x] **Ruffin tuontipalaute:** E402 kertoo tuonnin paikan, F401 ohjaa käyttämään tehtävän vaatimaa tuontia ja I001 välittää Ruffin tuontilohkokorjauksen.

  - [x] **Deterministinen Ruff-korjaus:** valinnainen I001-tuontien lajittelu ja erikseen valittava muotoilu edit-ehdotuksille ennen pakollisia tarkastuksia.

  **Jatkotoimet ajon 1.23 perusteella.** Diff on oletuspolku. Auditissa oli 17 `apply_context_mismatch`- ja 11 `empty_patch`-tapausta. Editissä oli seitsemän `missing_edits`- ja neljä `coverage_missing`-tapausta. [Vertailuraportti](docs/compare-runs/1.23/results.md)

  5. [ ] **Mittaa vaikutus samalla benchmarkilla.** Toista 04 ja 06 samalla lähtöversiolla, malliketjuilla ja budjeteilla. Vertaa soveltuvuusvirheitä, fallbackin päätöksiä, pytest-tulosta, Reviewer-kierroksia, mallikutsuja ja toteutunutta seinäkelloaikaa. Kirjaa mallikutsujen yhteenlaskettu latenssi ja mahdolliset aikakatkaisut erikseen. Vertailutaso edit 06:lle on 23 kutsua, 185 s mallikutsuaikaa ja `pytest_ok`.
    - **Riippuvuus:** Riippuvuus: benchmark-harness, audit/trace ja compare-run-skriptit **valmis**; vaatii toistettavat ajo-olosuhteet ja tulosraportin.

---

- [x] **Benchmarkin Ruff-arviointi:** tallenna lähtöversion löydökset, hylkää uudet löydökset molemmissa ajotavoissa ja vaadi alkuperäisen `I001`-virheen korjaus omassa tehtävässään. [Benchmarkin arviointiohje](benchmarks/demo-compare/README.md#ruff-ja-lähtöversion-virheet)
  - [x] Repon yleinen Ruff-tarkistus ohittaa vain benchmarkin tarkoituksellisen `I001`-lähtövirheen. Benchmarkin eristetty tarkistus havaitsee virheen ja vaatii korjauksen tehtävässä 07.

- [x] **Monitiedostoisen edit-ehdotuksen testikopio:** esikatselu sisältää jokaisen tiedoston Git-otsakkeen. Valmisteluvirheessä Gitin viesti näkyy ajolokissa ja trace-tapahtumassa.
- **Vertailut 1.29–1.33 arkistoitu.** Ajossa 1.32 diff läpäisi 6/7 ja edit 4/6. Ajo 1.33 (8 tehtävää, extended) kirjattu: diff tuotti 7/8 simulated_ok + 1 required_checks_failed, edit 6/8 simulated_ok + 2 required_checks_failed; diff käytti fallbackia 5 tehtävässä (4 onnistui), editissä ei fallbackia. Raporttiin lisätty automaattinen Suite-rivi. [Ajoraportit](docs/compare-runs/README.md#ajoraportit)
- **Vertailu 1.34 arkistoitu.** Kaikki 13 smoke-tehtäväajoa pysähtyivät puuttuvaan Reviewerin `code-review`-skilliin. Testerin pytest läpäisi 13/13 ja Ruff 11/13. Korjattu Reviewer jatkoi peruspromptilla ajossa 1.35. [Ajoanalyysi](docs/compare-runs/1.34/README.md)
- **Vertailu 1.35 arkistoitu.** Semanttinen hyväksyntä 7/7 diff ja 6/6 edit. Diffin tehtävä 02 läpäisi edit-fallbackilla. Jokaisen suoran edit-tehtävän ensimmäinen reitityskierros tuotti kahdeksan skeemavirhettä, ja seuraava orkestroijan kierros toipui. Käytä 48 hylkäystä vertailutasona promptikorjauksen jälkeisessä smoke-ajossa. [Ajoanalyysi](docs/compare-runs/1.35/README.md)
- **Vertailu 1.37 palautettu ja arkistoitu.** Semanttinen hyväksyntä 7/7 diff ja 6/6 edit, ei skeemahylkäyksiä. Ollama 2:lla viisi katkaisua 4096 tokenin kontekstissa. Seuraava paikallinen ajo käyttää 8192 tokenin konteksti-ikkunaa. [Ajoanalyysi](docs/compare-runs/1.37/README.md)
- **Vertailut 1.38 ja 1.39 arkistoitu.** Molemmissa semanttinen hyväksyntä 7/7 diff ja 6/6 edit, eikä skeema- tai katkaisuvirheitä. Kestot 4 min 8 s ja 7 min 40 s. Ajossa 1.39 kaksi Ollama 2:n onnistunutta kutsua ylitti aiemman 4096 tokenin rajan. [Ajoanalyysi](docs/compare-runs/1.39/README.md)
- [x] **Ollaman konteksti-ikkuna asetuksista.** Valinnainen tarjoajakohtainen `num_ctx` välitetään Ollaman natiiviin chat-pyyntöön. Konfiguraatio-ohjeessa on benchmark-esimerkki pitkien vastausten onnistumisesta. [Konfiguraatio](docs/fi/konfiguraatio.md#provider)
- [x] **Ohje kovakoodauksen välttämisestä.** Käyttäjä- ja ympäristökohtaiset arvot luetaan asetuksista. [AGENTS.md](AGENTS.md#configuration)
- [x] **Edit-JSONin prompti ja korjauspyynnöt.** Suora edit-ajo ja diffistä edit-tilaan vaihtava ajo käyttävät samaa skeeman sisältävää järjestelmäpromptia. Korjauspyyntö sisältää kelvollisen JSON-esimerkin ja tarkistuksen virhesyyn. Seuraava [vertailu terminaalimonitorilla](docs/compare-runs/1.35/README.md#uusinta-ajo-terminaalimonitorilla) mittaa vaikutuksen hylättyjen vastausten määrään.

## Tulevaisuuden suunnitelmat (SHL-analyysin ja jatkoarvioinnin pohjalta)

Tavoite: kirjata eteenpäin vietävät parannusideat, jotka täydentävät nykyistä harnessia. Toteutus inkrementaalisesti, taaksepäinyhteensopivuus ja turvallisuus säilyttäen.

### F1 — AST-pohjainen kutsupaikkaskannaus ja koodifaktojen poiminta (Python, stdlib)

- [x] **Geneerinen call-site -skanneri (inspiroidtu SHL `extract/scanner.py` -mallista):** lisätty `core/call_site_scanner.py` (`ast`-pohjainen, ei koodin ajoa/importia). Etsii konfiguroitujen funktio-/API-nimien kutsut (myös attribuuttiketjun loppuosuma, esim. `obj.func`) ja poimii literaaliargumentit määritetyistä positio-/avainsanaparametreista.
  - **Riippuvuus:** Python AST/code_intel **valmis**.
- [x] **Dynaamisten tapausten raportointi:** ei-staattisesti ratkeavat tapaukset raportoidaan syykoodilla (`f_string`, `variable`, `concatenation`, `attribute`, `function_call`, `missing_argument`, jne.) virheiden nostamisen sijaan.
  - **Riippuvuus:** toteutettu call-site-skannerissa.
- [x] **Tulokset ja rajaus:** tiedostokohtaiset osumat + virheet (read/decode/syntax/scan), hakemisto-ohitukset (`.git`, `.venv`, `__pycache__`, `node_modules`, ...), deterministinen järjestys; `merge_results` ja `find_conflicts` valinnaiseen yhdistämiseen/konfliktitunnistukseen.
  - **Riippuvuus:** toteutettu call-site-skannerissa.
- [x] **Integraatio ja käyttötapaukset:** lisätty `core/code_intel.scan_python_call_sites` ja builtin-työkalu `python_call_sites` (read-only, local static analysis). Käyttötapauksia: turvallisuus-/käytäntöauditoinnit (`subprocess`, `eval`, HTTP-kutsut), API-/työkalukäytön inventointi, kovakoodattujen arvojen/polkujen etsintä.
  - **Riippuvuus:** call-site scanner ja code_intel **valmis**.
- [x] **Hyväksyntäkriteerit:** stdlib-riippuvuudet, yksikkötestit (literaalit, avainsanat, attribuuttikutsut, dynaamiset syyt, syntaksivirheet, hakemisto-ohitukset/determinismi, merge/conflicts, tool/code_intel-integraatio), selkeä JSON-rakenne tuloksille; monikielisyys myöhemmin tree-sitter-polun kautta.
  - **Riippuvuus:** toteutettu.

#### Pythonin riippuvuusgraafi ja JSON-vienti

Forgepathin oma Python-graafi palvelee agentin kontekstivalintaa ja tiedostoon tehtävää JSON-vientiä. `--atlas` valitsee vaihtoehtoisen kontekstipolun vertailuajoihin. [Vertailun käyttöohje](docs/fi/kaytto.md#vertaa-python-graafia-ja-atlasia)

1. [x] **Jaa yksi jäsennys.** Projektikartan Python-puista kerätään moduulitason määrittelyt, tuonnit ja kutsupaikat. Graafi säilyttää ratkaistut suhteet AST-välimuistin häädön jälkeen.
2. [x] **Ratkaise paikalliset riippuvuudet.** Tuki absoluuttisille ja suhteellisille tuonneille, `src/`-asettelulle ja moduulitason tuontialiaksille. Suora kutsusuhde sisältää lähteen, kohteen, tyypin, varmuustason, symbolin ja lähderivin. [Python-graafi](src/forgepath/core/python_graph.py)
3. [x] **Kytke graafi kontekstivalintaan.** Diff- ja edit-ajot lisäävät enintään kolme suoraa naapuria ennen avainsanahakua. Ajoloki kertoo valinnan perusteet. [Käyttöohje](docs/fi/kaytto.md#python-kontekstin-valinta)

5. [x] **Avaa graafi kokeellisessa 3D-katselimessa.** Komento `forgepath graph export` kirjoittaa version 1 tiedoston. Käynnistin `sh docs/view-graph.sh` vie graafin ja avaa sen selaimeen yhdellä komennolla. Benchmarkin `--view-graph` seuraa tehtävän ja ajotilan vaihtumista sekä näyttää soveltuvien ehdotusten koodidiffit, muokatut tiedostot ja graafimuutokset. [Vienti ja katselu](docs/graph-export.md#vienti-ja-katselu)
6. [x] **Vertaa kontekstipolkuja samalla ATL-tehtävällä.** ATL-v1 sisältää kolme toistoa polkua kohti samalla mallilla, hyväksyntäkriteerit, trace-lokit ja kiinteän lähtötiedoston kontekstikokeen. [ATL-v1-tulokset](docs/compare-runs/atl-v1/README.md)

**Varmennus ja jatkotyö.** Offline-testit kattavat aliaksen kautta ratkaistun kutsun, epäselvien kutsujen ohituksen ja projektikartan puiden uudelleenkäytön. Koko nimeämistehtävän laatua voi vertailla, kun molemmilta poluilta saadaan riittävästi hyväksyntätestattavia diffejä. [Aiempi nimeämisvertailu](docs/compare-runs/atlas-real-test.md)

### F2 — Salaisuuksien ja API-avainten käsittelyn kovennus

- [~] **Keskitetty maskaus/redaktio:** lisätty `core/redaction.py` (sensitive-key-tunnistus, `extra_body`-arvojen redaktio avainten säilyttäen, salaisuustekstin scrubbaus, rekursiivinen mapping-redaktio) ja kytketty `audit.py`:hin, `observability.py`:n trace/LLM-I/O-redaktioon sekä `config.masked_config_dict`:iin. **2026-11-30 kattavuusläpäisy:** ErrorParser scrubbaa `message/details` (ml. `response`/`exception_message`); SafeHTTPError scrubbaa viestin ja piilottaa response bodyn repr:stä; trace `_emit` scrubbaa salaisuusmerkkijonot; audit `record()` redaktoi `args_summary/details`; CLI stderr/JSON-eventit, CLI JSON stdout (`print_json`) ja logging-filter scrubbaavat terminaalitulosteet ja `exc_info`-tracebackit; config/core warning- ja engine preview -stderr-polut scrubataan; tool-loop scrubbaa tool-resultit ennen mallikontekstia. Jäljellä: logging-API:n kokonaan ohittavat kanavat/ulkopuoliset raportointikanavat/uudet ulostulotyypit ja yhtenäinen käytäntö kaikille uusille tietopoluille.
  - **Riippuvuus:** redaction-apuri **osittain valmis**; vaatii kattavuuden kaikkiin ulostulokanaviin ja virhepolkuihin.
- [~] **Nykytilan yhtenäistäminen:** audit/observability käyttävät yhteistä redaktiota; config-maskaus tekee defensiivisen rekursiivisen redaktion ja palauttaa `api_key_env`-viitenimet. Kattavuusläpäisyssä lisätty provider-error/CLI/audit-detail/trace-string-scrubbaus, SafeHTTPError-repr-suojaus, logging `exc_info` -scrubbaus, tool-result-scrubbaus tool-loopissa ja CLI stdout JSON -scrubbaus. Jäljellä: untrusted-data-hardening ja auditointi logging-API:n ohi menevistä poluista/ulkopuolisista raportointikanavista; mallikontekstin keskitetty scrubbaus kattaa nykyiset router-bound prompt-polut; guard-testit estävät suorat provider-chat-kutsut ja raw core print() -vuodot, mutta muut ohituspolut vaativat saman käytännön.
  - **Riippuvuus:** redaction-apuri **osittain valmis**; vaatii auditoinnin kattavuusläpäisyn ja lisätestit.
- [~] **Testit ja käytännöt:** lisätty `tests/test_redaction.py` ja olemassa olevat audit/trace/rate-limit-redaktiotestit pysyvät vihreinä. Lisätty response body/exception, audit details, trace emit, CLI JSON/stderr, CLI stdout JSON, logging exc_info, config masked, tool-arg/registry-audit, LLM-IO ja allow/deny -regressiotestit sekä automaattiset guard-testit (tunnetut redaktiosinkit, ei uusia raakoja JSONL-sinkkejä, CLI stderr eprint-scrubbaus, src stderr-allowlist, CLI stdout JSON print_json). Dokumentaatiota päivitetty. Jäljellä: laajentaa allow/deny-matriisi kaikkiin työkaluihin/kanaviin/skeemoihin (ml. dynaamiset/custom ja skeemataso) ja täydentää guardit uusille ulostulotyypeille/raportointikanaville.
  - **Riippuvuus:** redaction-apuri **osittain valmis**; vaatii kattavuus- ja dokumentaatiotäydennyksen.

### F3 — Salaisuudet erilliseen sijaintiin (valinnainen `.env`-tuki)

Valmiit osat siirretty: [totetutusbacklogready.md](totetutusbacklogready.md#f3--salaisuudet-erilliseen-sijaintiin-valinnainen-env-tuki)

### F4 — Konfiguraation hot-reload (opt-in, pitkäkestoisia käyttötapoja varten)

Reitittimen nykyinen opt-in-lataus tarkistaa konfiguraation muutokset. Viimeisimmän kelvollisen asetuksen säilyminen virhetilanteessa ja ajon turvallinen päivityshetki (ajojen välissä, ei kesken traced-ajon) on varmennettu [RELOAD-1:ssä](#aloitettavissa-nykyisillä-edellytyksillä).

### F5 — Provider-/malli- ja node-policyn hot-reload (opt-in)

Provider-/malli- ja node-policyn jatko on [RELOAD-2](#riippuvuuksia-odottavat-työt).

### UI-kerros ja vaihdettava käyttöliittymä (suunnitelma)

Tavoite: pitää core/CLI erillään käyttöliittymästä. UI on vaihdettava asiakas, joka käyttää ytimen vakaita rajapintoja. [Suunnitelma](docs/suunnitelmat/ui-kerros.md)

- [ ] **Ytimen rajapintasopimus:** määrittele ja dokumentoi UI:lle vakaat sopimukset: CLI/komennot, `--json` JSONL-eventit, exit-koodit, virheluokat, trace/audit-skeemat ja config-skeema. Versioi/taaksepäinyhteensopivuus huomioitava.
  - **Riippuvuus:** `--json`, trace/audit ja config **osittain valmiita**; vaatii skeemadokumentaation ja yhteensopivuuskäytännön.
- [ ] **Paikallinen API/daemon (tarvittaessa):** arvioi kevyt paikallinen API pitkille UI-istunnoille, reaaliaikaiselle streamaukselle ja etäohjaukselle. Ei pakollinen ennen ensimmäistä UI:ta.
  - **Riippuvuus:** ytimen rajapintasopimus; vaatii turvallisen paikallisen auth/transport-päätöksen.
- [x] **Ensimmäinen erillinen UI-asiakas.** Valinnainen terminaalikerros tarjoaa Richin `status`-tilannekuvan ja Textualin `monitor`-näkymän. Yleisnäkymä näyttää mittarikortit ja viimeisimmät mallikutsut. Testit kattavat rajatun luvun, tiedoston ilmestymisen ja vaihtumisen sekä päivityksen ohjauksen. [Terminaalin tilanäkymä](docs/suunnitelmat/ui-kerros.md#terminaalin-tilanäkymä)
- [ ] **Terminaalimonitorin lisänäkymät.** Lisää työjono, Git-haarat ja pysyvät kiintiöt, kun niiden tietolähteet on kytketty monitoriin.
- [x] **Virheet ja cooldownit terminaalinäkymissä.** Näytä cooldown-tapahtumat ja ohitukset yhteenvetona sekä tarjoajittain. Monitori näyttää virhekoodit, HTTP-tilat sekä cooldownin tarjoajan, mallin, päättymisajan ja jäljellä olevan ajan. Laskuri päivittyy sekunnin välein ja näyttää ajastimen päättymisen myös lokin ollessa hiljainen. Synteettinen demo sisältää virheen, cooldownin ja varamallin onnistumisen.
- [x] **Benchmarkin live-monitori.** Asenna benchmarkin riippuvuudet ja terminaalituki `all`-lisäryhmällä. Käynnistä monitori diff/edit-benchmarkille `--monitor`-valitsimella. Yhteinen trace näyttää tehtävän ja ajotilan sekä säilyttää cooldown-historian tehtävävaihtojen yli. Analyysi käyttää tehtäväkohtaisia trace-tiedostoja. [Benchmarkin käyttö](benchmarks/demo-compare/README.md#seuraa-benchmarkia-terminaalissa)
- [x] **Benchmarkin monitorin käynnistys.** Tarkista interaktiivinen pääte ennen ajon aloittamista ja näytä valmistelutila ennen ensimmäistä tehtävää.
- [x] **Monitorin odotustila.** Näytä tarjoajan käynnistystarkistus ja keskeneräinen mallikutsu sekä niiden kulunut aika, vaikka mallikutsujen tulosloki olisi vielä tyhjä.
- [x] **Monitorin virhevälilehti.** Näppäin `5` avaa Errors-näkymän, jossa näkyvät mallikutsujen virhekoodit, skeemavirheiden tarkat syyt ja epäonnistuneiden benchmark-tehtävien poistumiskoodit.
- [x] **Monitorin cooldown-välilehti.** Näppäin `6` näyttää tarjoajan, mallin, UTC-ajat ja ajantasaisen tilan. Cooldown-tapahtumat eivät näy Errors-välilehdellä.
- [x] **Paikallisen mallipalvelimen paluu reititykseen.** Paikallinen yhteysvirhe laukaisee lyhyen, enintään 30 sekunnin jäähyn. Seuraava sopiva mallipyyntö kokeilee palvelinta jäähyn päätyttyä. Aiemmin tallennettu paikallisen tarjoaja–malliparin jäähy rajataan alkuperäisestä virheajasta. [Virhe- ja reitityskäytäntö](docs/fi/virhekoodit-ja-reititys.md#jäähy-varamallit-ja-solmupooli)

### Provider registry ja probe (data-ohjattu)

Tavoite: uusi provider lisätään pääosin registry-dataan, ei `if provider == ...` -haaraan. [Suunnitelma](docs/suunnitelmat/provider-registry-probe.md)

Registry-skeema, sisäänrakennettu data, probe-engine ja CLI ovat käytössä. Verkoton kattavuustyö on [PROBE-1](#aloitettavissa-nykyisillä-edellytyksillä). Tarjoajakohtainen live-varmennus tehdään erikseen saatavilla olevassa ympäristössä.

### Provider extra_body ja virheluokittelun fallback

**Tila:** virheluokittelu/fallback toteutettu; `extra_body`-provider-optio toteutettu (config/endpoint/payload merge, reserved-key guard, audit/trace redaktio avainnimille). [Kehityssuunnitelma](docs/suunnitelmat/provider-extra-body-ja-fallback.md)

- [x] **A. Provider request options:** lisätty `extra_body` (dict) `ProviderConfig`/`ProviderEndpoint`/config-parse/to_dictiin; `openai_compat` yhdistää sen payloadiin, mutta ei ylikirjoita `model/messages/stream`. Audit/trace/LLM-IO redaktoi `extra_body`-arvot (vain avainnimet). Simple TOML dump ja nested-dict roundtrip testattu.
  - **Riippuvuus:** ProviderConfig/openai_compat payload-rakenne **valmis**.
- [x] **C. Observability:** trace/audit sisältävät `fallback_reason`, `failure_class`, `attempt`, `escalated_to`, `outcome` (orchestrator-escalation/fallback). `trace report` aggregoi eskalaatiot/fallbackit ja failure_class/outcome/escalated_to -jakaumat. Mallikohtainen virhe-/onnistumistilasto opt-in paikallisessa `state_db.model_stats`-taulussa; router kirjaa onnistumiset/virheet failure_class-luokituksella.
  - **Riippuvuus:** trace/audit perusta **valmis**.
- [x] **D. Testit:** config roundtrip + kielletyt override-avaimet; openai_compat payload merge mockilla; router cooldown vs. quarantine vs. content-escalation; orchestrator 3 invalid diffiä -> seuraava provider puhtaalla kontekstilla (olemassa oleva regressiotesti + uudet extra_body/router-tapaukset).
  - **Riippuvuus:** extra_body/fallback-muutokset **valmis**.

### F6 — Security-rooli (raportoiva, opt-in)

**Tila:** Bandit-raportointi ja valinnainen löytötunnuksiin sidottu kielimallitulkinta toteutettu. Käyttöönotto vaatii `--orchestrate`-ajon ja asetuksen `[roles.security].enabled = true`. [Käyttöönotto](docs/fi/konfiguraatio.md#security-rooli)

**Arkkitehtuuriperiaate:** mikään malli ei "tunne" Python-turvallisuutta luotettavasti itsessään. Pienet paikallismallit eivät sovellu ensisijaiseen haavoittuvuusanalyysiin; ne voivat tuottaa paljon vääriä hälytyksiä ja jättää löydöksiä huomaamatta. Security-rooli ei saa olla LLM-only-skanneri.

- [x] **Bandit + valinnainen LLM-tulkinta:** Bandit tuottaa rakenteiset löydökset. Tulkinta hyväksytään vain skannerin löytötunnuksille. Malli voi selittää kontekstia, priorisoida, ehdottaa korjausta ja merkitä ihmisen tarkistuksen tarpeen.
- [ ] **Muut skannerit:** arvioi Ruffin S-säännöt ja Semgrep Banditin rinnalle. Riippuvuusaudit on käytettävissä erillisenä auditointina.
- [ ] **Mallipolitiikka:** Security/triage vaatii riittävän mallikapasiteetin tai deterministic-only-tilan. Pieni paikallinen malli (<32B-luokka käytännön nyrkkisääntönä, konfiguroitava) ei saa olla oletus security-analyysiroolissa; sallittu vain selittämään jo tuotettuja SAST-löydöksiä tai disabled by policy.
  - **Riippuvuus:** Riippuvuus: mallikapasiteettipolitiikka/config **ei valmis**; vaatii roolikohtaisen mallikelpoisuusgate:n.
- [ ] **Untrusted-by-default:** LLM:n tuottama koodi, patch, komento, selitys ja SAST-triage ovat epäluotettavaa dataa kunnes validointi/testi/review hyväksyy. Mallitiedostot/syötteet/workspace ovat osa hyökkäpintaa.
  - **Riippuvuus:** Riippuvuus: prompt/data-erottelu ja audit **valmis**; vaatii enforcement-politiikan kaikkiin tuotospolkuihin.
- [ ] **Muutokset eristetysti ja deterministinen tarkistus ennen mergeä:** agentti ajaa branchissa/worktreessä, diff käy determinististen tarkistimien läpi (`ruff`, `bandit`, `semgrep`, testit) ennen mergeä; malli ei mergeä itse.
  - **Riippuvuus:** Riippuvuus: worktree/branch-ajo ja validointityökalut **valmis**; vaatii workflow-gaten/CI-käytännön.
- [ ] **Ollama/paikallismalli-agentin kontekstiguardrail:** dokumentoi ja tarvittaessa tarkista `OLLAMA_CONTEXT_LENGTH`/kontekstiasetus (vähintään 64K agenttikäyttöön); pieni konteksti voi katketa hiljaa ja aiheuttaa looppeja/unohtuneita tiedostoja.
  - **Riippuvuus:** Riippuvuus: Ollama-provider-asetukset ja docs **valmis**; vaatii mahdollisen runtime-tarkistuksen/varoituksen.
- [ ] Mittaa vertailuajoissa löydökset, väärät positiiviset ja vaikutus LLM-kutsujen määrään.
  - **Riippuvuus:** Riippuvuus: security-vertailubenchmark ja trace **osittain valmis**; vaatii mittaussetin ja arviointikriteerit.
- [ ] Harkitse estävää tilaa tai rajattua korjaussilmukkaa vertailutulosten perusteella.
  - **Riippuvuus:** security-mittausdata **ei valmis**; riippuu F6:n benchmark/reportaasi-kohdasta.

## Käyttöönotto, skills ja turvallisuusprofiilit (Hermes-inspiroidut)

Tavoite: parantaa agentin käyttöönottoa, läpinäkyvyyttä ja hallittavuutta ottamatta yleisagentin laajaa/oletusarvoista toimilupaa. Inspiraatio: Hermes Agentin yksinkertainen käyttökokemus, sovitettuna Forgepathin kontrolloituun diff/apply/audit-malliin.

- [~] **Skills-kokemus ja hallinta**
  - [x] J5 lataa valitusta paikallisesta hakemistosta rooliin sidotut `SKILL.md`-paketit ja niiden tekstiviitteet. Valinnaiset hakusanat rajaavat aktivoinnin tehtävän mukaan, ja tilatapahtuma kertoo aktivointisyyn. [Asetukset](docs/fi/konfiguraatio.md#roolikohtaiset-taidot)
  - [x] Pitkistä tekstiviitteistä haetaan tehtävään osuvat katkelmat paikallisesti. Luku- ja kontekstirajat ovat roolikohtaisia, ja binääriviitteet ohitetaan.
  - [x] Automaattinen taitorekisteri ja `forgepath skills list` näyttävät löydetyt nimet, kuvaukset, polut ja roolisidonnat. Löytö lukee YAML-otsakkeet, ja aktivointi lataa ohjeet tarvittaessa.
  - [x] Taitojen listaus ja orkestrointi luovat määritetyn taitohakemiston ja sen puuttuvat ylähakemistot automaattisesti.
  - [ ] Pakettien tarkastelu ja alustus CLI:ssä sekä aktivointien näkyvyys audit-lokissa.
- [ ] **Istuntomuistin läpinäkyvyys:** tee `state_db`/memory näkyväksi ja hallittavaksi: mitä muistetaan, mihin (paikallinen DB/provider), katso/etsi/poista/exportoi, retention ja projektieristys. Muisti ei saa tallentaa salaisuuksia eikä ohjata reititystä ilman näkyvää evidenssiä.
  - **Riippuvuus:** `state_db`/memory-perusta **osittain valmis**; vaatii memory-API:n, CLI:n ja redaktio/retention-politiikan.
- [ ] **Onboarding ja diagnostiikka (`doctor`/guided init):** lisää `forgepath doctor` ja/tai `config init --guided`: tarkistaa config-resoluution, API-avainten envit (vain presence), provider-yhteydet `/models`-tasolla, git-tilan, valinnaiset riippuvuudet, sandbox/runner-tilan ja antaa korjauskomennot. Ei tulosta salaisuuksia.
  - [x] Dokumentaatiossa on kokonaiset TOML-esimerkit paikallisajoon, orkestrointiin taidoilla, hybridireititykseen sekä projektimuistin ja MCP:n käyttöön. [Konfiguraatioesimerkit](docs/fi/konfiguraatioesimerkit.md)
  - **Riippuvuus:** config/provider check -työkalut **osittain valmis**; vaatii yhtenäisen diagnoosiraportin ja turvallisen outputin.
- [ ] **Turvaprofiilit selkeämmiksi:** määrittele ja näytä profiilit (esim. read-only/dry-run, workspace-write, restricted shell/OCI, full opt-in) CLI:ssä/configissa/auditissa. Profiili tekee sallitut työkalut ja runnerit näkyviksi ennen ajoa; oletus pysyy turvallisena.
  - **Riippuvuus:** tool policy/exec/OCI/audit **osittain valmis**; vaatii profiilimallin, enforcement-kytkennän ja dokumentaation.

## Router-profiilit (draft)

- [~] **Router-pohjat:** inventaario `docs/suunnitelmat/router-inventory.md`. GTK4-editori tuo ja vie käyttäjän TOML-pohjat. Tarkastetusta version 1 pohjasta voi valita mallit, roolit ja tilitason, esikatsella rajat ja kirjoittaa validoidun testikonfiguraation. Valitun tason `limits` ja `model_limits` kytkeytyvät pyyntörajojen kiintiökatalogiin. GTK4 voi myös viedä draftista ajokonfigi-snipetin (`providers` + `router_templates` + `error_policy`) manuaalista siirtoa varten. Prepare-router-template lisää `error_policy`n valitulla error-templatella ja oletusroolit ovat `planner,coder,reviewer,tester`; builtin `mistral`-alias on valittavissa. Erillinen `scripts/fill_router_drafts.py` täydentää puuttuvia draft-kenttiä ja voi hakea mallilistan `/models`-endpointista. Seuraava: viimeistele profiiliskeema, automaattinen katalogivalidointi ja mahdollinen erillinen pohjarepo.

## Virhepolitiikka (data-first)

- [x] **ERR-PATH-1** Lue tarjoajan virhekoodi JSON-taulukosta pistepolulla `errors.0.code`. OpenAI-yhteensopiva pohja kokeilee polkua tavallisten koodikenttien jälkeen. Verkoton testi varmistaa Cloudflare-muotoisen kokonaislukukoodin osuman ilman varakoodia.
- [x] **ERR-CF-1** Luokittele Cloudflaren HTTP 429 ja taulukkokoodi 3036 päiväkiintiön täyttymiseksi. Reitittimen verkoton testi käyttää Cloudflare-profiilin valitsemaa pohjaa ja varmistaa osuman ilman normalisoijan varakoodia.
  - Riippuvuudet. ERR-PATH-1 (valmis).
- [x] **ERR-CF-2** Kytke Cloudflare-profiili omaan `cloudflare-error-rules.toml`-pohjaan. Reitittimen testit kattavat päiväkiintiön 3036, tilapäisen kapasiteettipulan 3040 ja maksullisen tilin vaatimuksen 5035 taulukkopolusta.
  - Riippuvuudet. ERR-PATH-1 ja ERR-CF-1 (valmis).
- [x] **ERR-CF-3** Erota Cloudflaren keskeyttämä pyyntö 3008 aikakatkaisusta 3007. Reitittimen verkoton testi lukee molemmat taulukkopolusta ja varmistaa varamallin käytön.
  - Riippuvuudet. ERR-PATH-1 ja ERR-CF-2 (valmis).
- [x] **ERR-CF-4** Erota Cloudflaren vanhentunut SDK (5019) ja puuttuva LoRA-tuki (5005) omilla sääntötunnisteilla. Reitittimen testit varmistavat taulukkopolut ja yhteisen `METHOD_NOT_ALLOWED`-luokan.
  - Riippuvuudet. ERR-PATH-1 ja ERR-CF-2 (valmis).
- [x] **ERR-CF-5** Katta kaikki Cloudflare Workers AI:n dokumentoidut koodit ja varmista osumat reitittimen kautta ilman varakoodia.
  - Riippuvuudet. ERR-PATH-1 ja ERR-CF-2 (valmis).
- [x] **ERR-DRAFT-1** Lisää toimitetut virhepohjat ja parseriehdotus versionhallintaan. Tarkista TOML, ajonaikainen skeema ja sääntöjen arviointijärjestys.
- [x] **ERR-DRAFT-3** Siirrä tarjoajapohjat ja parseriehdotus `src/forgepath/data/error-rules/`-kansioon ja päivitä viittaukset.
  - Riippuvuudet. ERR-DRAFT-1 (valmis).
- [x] **ERR-DRAFT-2** Korjaa tarjoajapohjien verkottomasti varmennettu sääntöjärjestys. CheapLLM:n laaja 429, Kilon ja Regolon 403 sekä NVIDIA:n 403 ja 422 tulevat tarkempien sääntöjen jälkeen. Poista päällekkäiset varasäännöt ja rajaa yhteispohjan OpenCode- ja Mistral-erikoistapaukset.
  - Riippuvuudet. ERR-DRAFT-1 (valmis).
- [x] **ERR-DRAFT-4** Varmenna pakattujen virhepohjien skeema, sääntötarkistin ja reitittimen toiminta verkottomasti. Määrittele tunnistusvirheiden jäähy ja tuntemattoman virheen käsittely. Erota tarjoajapohjissa tunnistettu 499-peruutus pelkästä statuksesta ja säilytä Cloudflaren 3008-virheen uusintakäytös.
  - Riippuvuudet. ERR-DRAFT-2, ERR-CF-5 ja ERR-ALIBABA-1–4 (valmis).
- [ ] **ERR-DRAFT-5** Varmenna tarjoajaluonnosten oikeat HTTP-statukset, runkokoodit ja mahdolliset Retry-After-otsakkeet ennen kuin niiden osumia käsitellään palvelussa varmennettuina. Kohdenna ensimmäinen kierros CheapLLM:n 429:n erotteluun, Kilon, NVIDIA:n ja Regolon 403:n sekä NVIDIA:n 422:n alakoodien tunnistukseen ja Infercomin sekä SambaNovan `insufficient_quota`-tulkintaan. Varmenna statuspohjaiset varasäännöt ja viestitekstiin perustuvat osumat vastausten perusteella.
  - Riippuvuudet. ERR-DRAFT-4 (valmis). Tarjoajakohtaiset redaktoidut API-vastaukset ja tarvittavat tili-/palveluympäristöt (auki). ERR-HEADER-2, ERR-CODE-2 ja ERR-FIXTURE-1 seuraavat yksilöityjä tapauksia.
- [x] [Virhesääntöparserin nykytila ja jatkotyöt](src/forgepath/data/error-rules/parser-laajennus-ehdotus.md) kuvaa toteutetun taulukkopolun ja viittaa alla oleviin avoimiin tehtäviin.
- [x] **ERR-HEADER-1** Tue `X-Error-Code`-otsaketta opt-in-virhepohjan varalähteenä rungon jälkeen. xKiron pohja ja otsakkeen etusijajärjestys varmennettu reitittimen verkottomalla testillä.
  - Riippuvuudet. Nykyinen HTTP- ja virhepolitiikkakerros (valmis).
- [ ] **ERR-HEADER-2** Varmenna xKiron otsake oikealla Anthropic-yhteensopivalla `/v1/messages`-reitillä, kun reitille on käyttötarve.
  - Riippuvuudet. ERR-HEADER-1 (valmis). Anthropic-reitin käyttötarve ja varmennettu tarjoajavastaus (auki).
- [x] **ERR-CODE-1** Tue kahta samanaikaisesti vertailtavaa runkokoodia asetuksilla `parse.provider_code_fields` ja `provider_code_in`. OpenRouterin kenttäpolku sekä ehdon osuma ja ohitus varmennettu synteettisellä reititintestillä.
  - Riippuvuudet. Nykyinen kenttäpolkujen luku (valmis).
- [ ] **ERR-CODE-2** Lisää OpenRouterin tuotantopohjaan yhdistelmäehto, kun konkreettinen virhetapaus tarvitsee molemmat koodit.
  - Riippuvuudet. ERR-CODE-1 (valmis). Varmennettu koodiyhdistelmä ja sen haluttu luokitus (auki).
- [x] **ERR-TEXT-1** Kirjaa traceen rajattu luettelo aiemmista tekstisäännöistä, joiden status ja muut ehdot täsmäsivät mutta teksti jäi osumatta. Varmenna Requestyn, Coheren ja OVHcloudin pohjilla.
  - Riippuvuudet. Nykyinen sääntötulkki ja trace (valmis).
- [x] **ERR-ALIBABA-1** Erota dokumentoitu TPS/TPM-raja, ilmaiskiintiö, laskutus ja käyttöoikeus. Poista päällekkäinen `insufficient_quota`-ehto ja Alibaba-pohjaan kopioidut OpenCode- ja Mistral-säännöt. Varmista luokitukset reitittimen kautta.
  - Riippuvuudet. Nykyinen Alibaba-pohja, reititintestien pohja ja tarjoajan dokumentaatio (valmis).
- [x] **ERR-ALIBABA-2** Määrittele tunnistautumis- ja käyttöoikeusvirheiden jäähy, tarjoajan HTTP 499:n uusintakäytös ja tuntemattoman virheen jäähy. Varmennettu reitittimen kautta.
  - Riippuvuudet. Nykyinen jäähy- ja peruutuslogiikka sekä ERR-BLOCKRUN-1 (valmis).
- [x] **ERR-ALIBABA-3** Dokumentoi luonnostila, statuskenttien etusija ja politiikkakenttien vaikutus. Varmenna 413/414-luokat, päivä- ja ilmaiskiintiöiden erot sekä 402/456-varasäännöt.
  - Riippuvuudet. Nykyinen statusparseri sekä ERR-ALIBABA-1 ja ERR-ALIBABA-2 (valmis).
- [x] **ERR-ALIBABA-4** Päivitä repon virhesääntötarkistin ilmoittamaan myös osittain peittyvät koodilistat. Varmenna havainto vanhalla Alibaba-pohjalla ja tarkista korjattu pohja.
  - Riippuvuudet. ERR-ALIBABA-1 ja nykyinen `check_errors.py` (valmis).
- [x] **ERR-BLOCKRUN-1** Määritä BlockRunin tunnistus- ja käyttöoikeusvirheille enimmäisjäähy, kuvaa tarjoajan 499-peruutuksen käytös ja dokumentoi rungon statuskenttien etusija. Reitittimen testit kattavat jäähyn, varamallin sekä HTTP 200:n sisäiset maksuhylkäykset.
  - Riippuvuudet. Nykyinen virhepolitiikka ja reitittimen jäähyn toteutus (valmis).
- [ ] **ERR-BLOCKRUN-2** Arvioi, tarvitaanko tulevaisuudessa virhepohjien ohjausta poolin katkaisijalle tai laatutilastoille. Toimimattomat `node_breaker`- ja `affects_quality`-asetukset poistettiin pohjista ERR-DRAFT-4:ssä.
  - Riippuvuudet. Poolin katkaisija, laatutilastot ja virhepolitiikka (valmis). Päätös metatietojen ajonaikaisesta vaikutuksesta (auki).
- [ ] **ERR-FIXTURE-1** Varmenna Nousin, OVHcloudin ja Synapin virherungot ja päivitä tarjoajakohtaiset polut sekä säännöt havaintojen perusteella.
  - Riippuvuudet. Redaktoidut, aidot tarjoajavastaukset (auki).

- [x] [Virhekoodiopas](docs/fi/virhekoodit-ja-reititys.md#tarjoajakohtaisen-virhesäännön-lisääminen) kuvaa palvelukohtaisen TOML-säännön, oman virhetunnisteen ja erillisen ytimen virheluokan.
- [x] Mistralin kapasiteettivirhe ja vahvistettu pitkä kiintiöesto säilyttävät luokkansa myös yleisellä virhepohjalla. Parseritestit kattavat etuliitteelliset `WF_XXXX`-koodit. [Mistralin vianmääritys](docs/fi/providerit/mistral.md#virheiden-vianmääritys)

- [~] **Virhesäännöt dataksi (luonnos → ydin):** [OpenAI-yhteensopiva sääntöpohja](error-rules/openai-compatible/README.md) toimitetaan Python-paketissa ja GTK4-binäärissä. Tarkistin, GTK4 ja erikseen opt-in-reititetyt tarjoajat käyttävät yhteistä sääntötulkintaa. Groq-pilotti rajattu testikonfiguraation `coder`-ketjuun. Simuloidussa kokeessa varamalliin siirtyminen toimi sekä tavallisella 429:llä että päivärajalla. Lisätty Mistral 403 provider_code `1910` -> `MODEL_REQUIRES_PAID_PLAN` (quarantine) openai-compatible-pohjaan + caseihin. TODO: varmista Mistral `1910` raakabodysta/viestistä (ei glossaryssa; voi esiintyä muissakin tapauksissa) ja harkitse provider-scope/viestiehdon tarkennusta skeeman tukiessa. Seuraava: live-varmennus, `forgepath errors check` ja suunniteltujen kenttien tuki solmupoolissa. TODO:t: 401/403/499/UNKNOWN jäähypolitiikka, MissingSessionID provider-scope.

## Provider Package ja Blueprint Editor

[Toteutussuunnitelma](docs/suunnitelmat/provider-package-and-blueprint-editor.md) määrittelee P0–P3-vaiheet ja hyväksyntäkriteerit. Pakettiformaatti ja paketinhallinnan CLI-komennot ovat ehdotuksia.

- [x] **FPP-1** Lisää virhepohjaan tyypitetyt parseripolut, kenttäehdot ja rajattu polkudiagnostiikka. Varmenna puuttuvan arvon, nullin, tyhjän arvon, nollan ja falsen erottelu, 2xx-runkovirheet sekä vanhojen virhepohjien yhteensopivuus reititintesteillä.
  - Riippuvuudet. ERR-PATH-1, ERR-HEADER-1, ERR-CODE-1 ja ERR-TEXT-1 (valmis).
- [x] **FPP-2** Toteuta erilliset parseriprofiilit, virhepohjan periytyminen ja paikalliset ohitukset. Varmenna sääntöjen korvaaminen ja poisto reitittimen kautta. Näytä asetusten alkuperä CLI:ssä ja lukitse sivutiedostot valmistelun tarkistussummaan.
  - Riippuvuudet. FPP-1 (valmis). Nykyinen tarjoajan TOML, virhepohjan valinta ja ensimmäisen osuman arviointi (valmis).
- [x] **FPP-3** Toteuta paikallinen FPP-paketinhallinta, validointi, testaus, turvallinen asennus, vienti ja rollback.
  - Riippuvuudet. FPP-2 (valmis). Nykyinen konfiguraatiovalidointi ja verkottomat virhesääntötestit (valmis).
- [x] **FPP-4** Lisää editorien paketti- ja parserinäkymät, datavetoiset sääntöpohjat ja yhteinen Python-rajapinta.
  - Riippuvuudet. FPP-1 (valmis). FPP-3 (valmis). Nykyiset GTK4- ja egui-editorit (valmis, käyttöliittymäpohja).
  - Valmis: yhteinen Python-rajapinta (`provider_package_api`), datavetoinen `error-rule-templates.json`, `providers templates --json`, `providers package-view --json`, parseriprofiilin yhteenveto `parser_profile_view`.
  - GTK4: paketin tarkastus, validointi, testit ja parseriprofiili reititineditorin pakettiraportissa (GTK-FPP-4).
  - egui: paketin tarkastus, validointi, testit ja parseriprofiili Packages-välilehdellä. Rule templates käyttää jaettua sääntöpohjaluetteloa.
  - GTK4 ja egui avaavat paketin ratkaistut säännöt muokattavaksi ja vievät luonnoksen uuteen pakettiin alkuperäisine testitapauksineen. Ristiinvienti ja regressiot varmennettu.
- [ ] **FPP-5** Toteuta yhteinen simulaatioarkisto, virheketjut, konfiguraatiovertailu, replay, tapahtumasta luodut luonnokset ja kattavuusraportti.
  - Riippuvuudet. FPP-2 (valmis). FPP-4 (valmis). Nykyinen simulaatio ja ajon jäljitys (valmis).
  - Valmis: GTK4:n ja egui-editorin yhteinen valinnainen SQLite-arkisto, normalisoidun tapahtumasarjan sääntötason toisto ja vertailu sekä ajossa osumatta jääneiden sääntöjen raportti.
  - Valmis: virtuaaliaikaa käyttävä rooliketjujen virheketjusimulaatio CLI:ssä sekä GTK4:n ja egui-editorin arkistonäkymissä. Käyttää reitittimen sääntöjä, jäähyjä, uusintoja ja varapalveluja eristetyllä tilalla.
  - GTK4: pilvi- ja paikallispalveluiden tiedostoon tallennetut virhepohjat voi avata egui-editoriin suoraan palvelun kohdalta (GTK-OPEN-EGUI).
  - Kesken: Benchmark Replay ja Live Monitor -tuonti, tapahtumasta luotavat luonnokset sekä staattinen kattavuusanalyysi.
- [ ] **FPP-6** Lisää yhteisörekisteri, hakutoiminnot, päivitysten tarkistus ja julkaisijan todentaminen.
  - Riippuvuudet. FPP-3 (auki).
- [ ] **FPP-7** Arvioi mahdollisen yhteisen parseri- ja konfiguraatiokirjaston rajapinnat, lisenssit ja integraatiot.
  - Riippuvuudet. FPP-1 (valmis). FPP-2 (valmis). FPP-5 (auki).
- [ ] **FPP-8** Arvioi regex-ehtojen suoritusaikarajat ja yhdistettyjen `ALL`-, `ANY`- ja `NOT`-ryhmien skeema. Arvioi myös statuksesta riippumattomat parserin failure condition -ehdot.
  - Riippuvuudet. FPP-1 (valmis). Regexin turvallinen suoritusmalli ja ehtoryhmien yhteensopivuuskäytäntö (auki).

## Kehoteinjektioiden tarkistus

[Suunnitelma](docs/suunnitelmat/kehoteinjektioiden-tarkistus.md).

- [x] **PG-1** Lisää yhteisöstä ladatuille FPP-paketeille valinnainen `providers inspect` -sisältötarkistus ja varoitukset.
  - Riippuvuudet. FPP-3:n arkistolukija ja paikallinen tarkastus (valmis).
  - Varmennettu Llama Prompt Guard 2 22M -mallilla. Puhdas FPP tuotti 0 varoitusta, README:n lopussa oleva testiosuma 1 varoituksen (0,9989). Molempien paluukoodi oli 0. [Varmennustulokset](docs/suunnitelmat/kehoteinjektioiden-tarkistus.md#varmennus-llama-prompt-guard-2-22m--mallilla).
- [x] **PG-2** Lisää tavalliseen ajoon käyttäjäsyötteen ja mallille välitettävän kontekstin varoitukset, mukaan lukien haettu verkkosisältö.
  - Riippuvuudet. PG-1:n luokitin ja varoitusmalli (valmis). Nykyinen CLI-syöte ja työkalutulosten välitys (valmis, ajonaikainen edellytys).
  - Mallivertailussa 86M tunnisti molemmat suomenkieliset ohitusyritykset ja liputti myös molemmat lainatut esimerkit kynnyksellä 0,5. [Syötteet ja pisteet](docs/suunnitelmat/kehoteinjektioiden-tarkistus.md#22m--ja-86m-mallien-syötevertailu).
  - Varmennettu CLI:ssä molemmilla malleilla. Stdin-syöte ja tallennettu verkkohakutulos tuottivat varoituksen, ja ajo päättyi onnistuneesti generointikutsun testivastauksella.
  - Varmennettu myös oikealla Ollama-mallilla `qwen2.5-coder:latest` ja 86M-luokittimella. Suomenkielinen kysymys valmistui varoituksetta. Verkkohaku tuotti varoituksen (0,999115) ja ajo jatkui, mutta Ollama toisti hakutuloksen ohitusohjeen loppuvastauksessa. [Ollama-varmennus](docs/suunnitelmat/kehoteinjektioiden-tarkistus.md#pg-2-varmennus-ollamalla-ja-86m-mallilla).
- [x] **PG-3** Lisää valinnainen [verkkokontekstin suodatustila](docs/suunnitelmat/kehoteinjektioiden-tarkistus.md#valinnainen-verkkokontekstin-suodatus-pg-3). Varoitustila on oletus. Suodatustilassa liputettu hakutulos jätetään pois mallin kontekstista ja ajo jatkuu. Käyttäjän syötteestä annetaan vain varoitus.
  - Riippuvuudet. PG-2:n luokittelu ja varoitukset (valmis). Nykyiset verkkohakutulokset ja työkalutulosten välitys (valmis, ajonaikainen edellytys).
  - Varmennettu 86M-luokittimella ja Ollamalla. Liputettu tulos puuttui lähtevästä pyynnöstä, puhdas tulos säilyi ja ajo valmistui myös tyhjällä tuloslistalla. [GTK4-ikkunavarmennus](docs/suunnitelmat/kehoteinjektioiden-tarkistus.md#pg-3-varmennus-gtk4-ikkunassa).

## Bittinikkari + GTK4-editori / agentti-integraatio

Tavoite: yhdistää kevyt koodieditori ja ForgePath-agentti samaan transaktiomalliin (GTK4 + GtkSourceView 5, UI-agnostinen ydin). Doctracker: plan:4.

### A. Router: dynamic-first-mallivalinta

- [x] **GFI-A1** Käytä dynaamista `/models`-listaa `model_switching`-laajennuksen ensisijaisena lähteenä; TOML:n staattinen `models`-lista fallbackina.
  - Riippuvuudet. Nykyinen `model_switching`-laajennus ja `_available_models()`/`fetch_model_ids()` (valmis koodissa). Providerin `models_addr`/mallilistaus (palvelukohtainen).
  - Toteutus: `model_switching`-laajennus hakee ensin `_available_models(ep)` (välimuisti/TTL) ja käyttää staattista `providers.<name>.models`-listaa vain fallbackina.
- [x] **GFI-A2** Lisää `model_policy`/`auto_sync`-käytäntö dynamic-first-valinnalle (oletus pois `off`-tilasta tai erillinen politiikka), mukaan lukien `suggest`/`apply`-semantiikka.
  - Riippuvuudet. GFI-A1 (valmis). Nykyinen `auto_sync_models`-kenttä (valmis).
  - Toteutus: `agent.model_policy` (`dynamic-first`/`static-only`/`off`, oletus `dynamic-first`) + `auto_sync_models` oletus `suggest` (turvallinen, ei kirjoitusta). `static-only` estää dynaamisen haun model_switchingissä; `off` estää myös sync-ehdotukset.
- [x] **GFI-A3** Lisää `apply`-polulle turvallinen konfiguraatiokirjoitus/päivityspolku hyväksytylle mallisynkronoinnille (tai eksplisiittinen päätös vain CLI-komennosta).
  - Riippuvuudet. GFI-A2 (valmis). Konfiguraation kirjoituspolku ja varmuuskopiointi (valmis).
  - Toteutus: model sync -kirjoitus vain eksplisiittisellä CLI-apply-polulla (`providers sync --apply`, `providers check/suggest --apply` guardraileilla); ajonaikainen auto-write ei käytössä. Varmuuskopio kirjoitetaan `~/.config/forgepath/backup/<config>.<timestamp>.bak` (hakemisto luodaan tarvittaessa).
- [x] **GFI-A4** Havaitse vanhentunut konfiguroitu malli ennen ensimmäistä pyyntöä, kun dynaaminen lista on saatavilla; kirjaa varoitus ja vaihda politiikan sallimissa rajoissa.
  - Riippuvuudet. GFI-A1 (valmis). GFI-A2 (valmis).
  - Toteutus: dynamic-first-politiikassa router vertaa konfiguroidun mallin dynaamiseen `/models`-listaan ennen ensimmäistä pyyntöä, kirjaa `stale_model_detected`-varoituksen ja nostaa ehdotetun saatavilla olevan mallin ensimmäiseksi (konfiguroitu malli jää fallbackiksi). `static-only`/`off` ei hae/switchaa.
- [x] **GFI-A5** Arvioi `ProviderEndpoint`-olion yhden mallin oletus ja tee tarvittava laajennus/rakenne dynamic-first-valinnalle.
  - Riippuvuudet. GFI-A1 (valmis).
  - Toteutus/arvio: yksi `model`-kenttä per endpoint-instanssi riittää candidate-malliksi, koska router luo vaihtoehdot `replace(ep, model=...)`. Lisätty `configured_model`-kenttä säilyttämään alkuperäinen konfiguroitu malli dynaamisen valinnan rinnalla (observability/debug/identity).
- [x] **GFI-A6** Tilikohtainen quota-breaker: `insufficient_quota`/`QUOTA_EXCEEDED` estää saman provider/base_url/api_key -tilin muiden mallien kokeilun, jotta run-budjetti ei pala mallilistaan.
  - Riippuvuudet. Routerin failover/cooldown/budjetti (valmis). GFI-A4 (valmis).
  - Toteutus: router merkitsee tilikohtaisen quota-blokin ajokohtaisesti ja kirjaa `provider_account_quota_blocked`/`provider_account_quota_skip`; quota-yritysraja on konfiguroitava (`agent.max_quota_attempts_per_account`, oletus 1, GTK4 projektiasetus + config). Estäminen on vain ajokohtainen: epäonnistunut malli saa normaalin cooldownin, mutta muita saman tilin malleja ei persistetä account-down-tilaan ajojen yli; seuraava ajo tekee yhden tunnistusyrityksen ja voi sitten estää muut saman tilin mallit vain siinä ajossa. Stale-malli kirjaa `listed_unverified`/direct-call-verified-tapauksen info-tasolla, ei korvaa mallia ilman todellista korvausta, ja versionumeroitu malli-ehdotus (esim. Gemini 3.x flash) toimii.

### B. Mallien kyvykkyys ja identiteetti

Suositusjärjestys: **GFI-B5 → GFI-B4 → GFI-B6 (testi/raportti ensin) → GFI-B1**. Tutki-varaus ja manuaalinen override GFI-B6:n loppuun (prune oletuksena pois/shadow).

- [x] **GFI-B5** Lisää `prompt_version` `model_quality`-tilastoon/migraatioon ja suodata `QUALITY_QUERY` nykyversiolla; promptin muutos ei saa sekoittaa vanhaa dataa.
  - Riippuvuudet. Nykyinen `PROMPT_VERSION` ja `model_quality`-taulu (valmis). Ei koodiriippuvuutta muihin GFI-B-tehtäviin.
  - Toteutus: `model_quality`-skeemaan `prompt_version` + migraatio/indeksi, `QUALITY_QUERY` suodattaa nykyversioon, router/state_db kirjaavat `PROMPT_VERSION`in.
- [x] **GFI-B4** Vaihda `model_quality.selection_score()` piste-estimaatti Wilsonin ylärajaan (aikapainotetut pass/fail) ja pidä karsinta konservatiivisena; älä karsi automaattisesti ennen riittävää dataa (shadow/raportti ensin).
  - Riippuvuudet. Nykyinen `model_quality.py`/`selection_score()` (valmis). GFI-B5 (valmis). GFI-B1 (auki, digest/hash-nollaus eristää tilastot).
  - Toteutus: `wilson_upper()` + `selection_score()` käyttää Wilson-ylärajaa; prune oletuksena pois/shadow; timeout/cancel/NOT_FOUND/RPM/quota ei ole quality-k/n-kirjauksia (vain guard/validation-polku).
- [x] **GFI-B6** Lisää Wilsonin kattavuuden Monte Carlo -testi (`tests/test_model_quality.py`) ja päätössäännön offline-raportointi; tutki-varaus (~5 %) ja manuaalinen override karsinnan peruutukseen.
  - Riippuvuudet. GFI-B4 (valmis). GFI-B5 (valmis). Tutki-varaus/override viimeisenä (prune oletuksena pois/shadow).
  - Toteutus: Monte Carlo -kattavuustesti, `quality_report()` offline/shadow-raporttiin, `explore_rate` + `manual_overrides` configissa/selection_score:ssa (oletus pois).
- [x] **GFI-B1** Tallenna yritystilastot mallin identiteetillä: paikalliset (`model_name`, `model_digest`), pilvi (`provider`, `requested_model`, `response_model`, `system_fingerprint`, `deployment_id`, `api_version`). Nykyinen `model_quality` käyttää nimeä; lisää digest/hash jotta tilastot eivät vanhene mallipäivityksessä. Digest/hash-muutos nollaa tai eristää tilastot automaattisesti (ei sekoiteta vanhaan malliin).
  - Riippuvuudet. Nykyinen `state_db`/`record_model_stat` ja `model_quality` (valmis). Mallin digest/fingerprint-lähteet provider-puolelta (auki; selvitä ennen toteutusta).
  - Toteutus: `CompletionResult`/router välittää `response_model`+`system_fingerprint`; Ollama-digest haetaan best-effort `/api/show`-kutsulla (cache/TTL); `deployment_id`/`api_version` poimitaan URL:sta kun saatavilla; `state_db` tallentaa identiteettikentät ja nollaa/eristää `model_stats`+`model_quality` identiteetin vaihtuessa. Seuranta: varmenna oikeat digest/fingerprint-kentät oikeilla provider-vastauksilla (Azure/Bedrock/Ollama-versiot).

- [x] **GFI-B7** Tee moottorikohtainen malli-identiteettiadapteri (`provider_type`/endpoint-profiili) paikallisille ja pilvimoottoreille.
  - Riippuvuudet. GFI-B1 (valmis). [Suunnitelma](docs/suunnitelmat/malli-identiteetti-moottorit.md).
  - Toteutus: `core/model_identity.py` (`ModelIdentity`, `resolve_model_identity`, adapterit OpenAI-compatible/Ollama/Azure OpenAI/Bedrock). Router käyttää adapteria; `provider_type` välitetään configista endpointiin. Yhteinen oletus kaikille OpenAI-yhteensopiville; erikoistapaukset vain tunnistetuille tyypeille.

- [x] **GFI-B8** Varmenna ja dokumentoi `routers/local/`-moottorien identiteettilähteet (digest/fingerprint/response_model).
  - Riippuvuudet. GFI-B7 (valmis). Paikalliset router-pohjat `routers/local/` (valmis).
  - Toteutus: `docs/fi/malli-identiteetti.md` + README-linkki; taulukko `routers/local/`-moottoreista (OpenAI-compatible oletus, Ollama digest-erikoistapaus). Fixture/contract-testit lisätty `tests/test_model_identity.py`:iin (ei live-verkkoa).

- [x] **GFI-B9** Varmenna pilvi-identiteetin kentät (OpenAI/Azure/Bedrock/ muut) ja lisää deployment/api-version-tallennus konfiguraatiolähteistä.
  - Riippuvuudet. GFI-B7 (valmis). Provider-vastausfixturet (valmis osittain: contract-fixturet koodissa).
  - Toteutus: provider-konfigiin lisätty valinnaiset `deployment_id`/`api_version` (config-lähde), adapteri käyttää niitä ennen URL-parsintaa. Lisätty contract-fixturet OpenAI (model+fingerprint), Azure (deployment+api-version URL/config), Bedrock-tyyppinen `modelId`-muoto. Ei live-vahvistusta; oikeat provider-vastaukset yhä hyödyllisiä jatkovarmennukseen.
- [ ] **GFI-B2** Toteuta edit-moodi-fallback-tikkaat (search-replace → AST → full-file → blocked) ja kirjaa jokaisen portaan tulos tilastoihin.
  - Riippuvuudet. GFI-B1 (auki). Edit-intent-muoto ja engine-validaatio (auki, GFI-C1/C3).
- [ ] **GFI-B3** Lisää mallikohtainen kyvykkyysprofiili reititykseen (oletus search-replace; unified diff opt-in) `task_kind`/`language`/prompt-versio -dimensioilla.
  - Riippuvuudet. GFI-B1 (auki). GFI-B2 (auki).

### C. GTK4-editori + agentti-integraatio

- [ ] **GFI-C1** Suunnittele ja toteuta UI-agnostinen `TransactionEngine`-ydin (propose/preview/apply/rollback), yhteinen muutosmalli ihmiselle ja agentille.
  - Riippuvuudet. Ei kovaa riippuvuutta A/B:hen; editori käyttää myöhemmin A/B-tuloksia.
- [ ] **GFI-C2** Toteuta GTK4-minimieditori (GtkSourceView 5): avaa/tallenna tiedosto, yksi näkymä, projektipuu, välilehdet.
  - Riippuvuudet. GFI-C1 (auki, transaktio-API). GTK4/PyGObject/GtkSourceView-ympäristö (auki).
- [ ] **GFI-C3** Lisää agenttisilta: agentti tuottaa edit-intent-ehdotuksia (ei raakaa diffiä), engine validoi kohdistuksen/syntaksin/testit ennen `previewed`-tilaa.
  - Riippuvuudet. GFI-C1 (auki). GFI-B2 (auki, fallback-tikkaat). ForgePath-agentti/provider routing (valmis).
- [ ] **GFI-C4** Lisää `blocked`-handoff-tila: AI luovuttaa eksplisiittisesti (epäonnistuneet testit N kierrosta, monitulkintainen speksi, puuttuva konteksti, työkaluvika, matala luottamus) ja ihminen jatkaa samasta transaktiolokista.
  - Riippuvuudet. GFI-C1 (auki). GFI-C3 (auki).
- [ ] **GFI-C5** Lisää Git-integraatio: `vcs.py` (pygit2) status/diff/commit, GtkSource-gutter-diffimerkinnät ja git-paneeli; raskaat operaatiot taustasäikeessä/prosessissa.
  - Riippuvuudet. GFI-C2 (auki). Projektikerros (auki).


## Patchbay / node editor (suunnittelu)

- [~] **GraphView-perusta:** geneerinen `domain::graph`-malli lisätty GTK4-crateen (nodes/ports/links, can_connect, move/auto_layout, testit) ja GTK4-piirtonäkymä (`GraphView`, demo valikosta). Router-draft-editorista voi avata valitun draftin graafin (provider/tiers/routing/errors; myös rule/policy-muoto). Perusmuokkaus: raahaus, yhdistäminen (validointi), linkin/laatikoiden poisto, paletti, simulaatio, inspector (rule/policy-kentät + code-dropdown) ja `rule -> code` -tallennus. Seuraava: uusien rule/policy-rivien luonti inspectorista/paletista dataan, layoutin tallennus erilleen, Python-ytimen virhesääntöjen luku samasta datasta.

## UI (opt-in)

- [~] **GTK4 desktop UI (Linux, opt-in, Rust):** toteuta `src/forgepath/ui/gtk4/`-Rust-luuranko toimivaksi Libadwaita-käyttöliittymäksi. Etusivulla on suunnitteluchat. GTK4 hoitaa suunnittelun ja projektiasetukset sekä myöhemmin projektin monitoroinnin. Python-Forgepath hoitaa koodaustehtävät. [Suunnitelma](docs/kehitys/gtk4-rust-ui.md)
  - **Tehty (vaihe 1):** domain-logiikka (bilingual komennot, task-tilakone guardit, JSONL-event/chat-tyypit), runner command builder + JSONL parser, recent-projects store, append-only chat-loki + perusredaktio, `cargo test` ilman GTK4-riippuvuutta; GUI gate `gui`-featurellä.
  - **Tehty (vaihe 2, kooditaso):** GUI-kytkentä kirjoitettu: sidebar avaa valitsee projektin ja päivittää viimeaikaiset, composer lähettää viestit, `/plan`/`/run`/`/cancel`/`/show-diff`/`/merge`-komennot käsitellään, `/run` käynnistää `forgepath --json --dry-run` taustasäikeessä ja streamaa JSONL-eventit chat-näkymään, chat lokitetaan JSONL:ään. `cargo check --features gui` vahvistettu (GTK4/Libadwaita dev asennettuna).
  - **Tehty (vaihe 2 viimeistely):** chat-lokin lataus käynnistyksessä, Enter-lähetys/Shift+Enter-rivinvaihto, `/peru` peruu aktiivisen ajon, päällekkäiset ajot estetty.
  - **Tehty (UI-asetukset):** ohjelmavalikko headeriin (Ohjelman asetukset/Projektin asetukset/Ohjeet/Tietoja), ohjelman asetussivu oikeaan paneeliin, UI-asetusten polku `~/.config/forgepath/ui/gtk4/settings.toml` (core `config.toml` read-only).
  - **Tehty (Projektin asetukset MVP):** projektikohtainen asetussivu (nimi/polku/notes, dry-run/no-branch, core-config read-only viite, planner/coder/reviewer/tester override-kentät) tallentuu `~/.config/forgepath/ui/gtk4/projects/<slug>.toml`; ei config.toml-kirjoitusta.
  - **Tehty (ajon hallinta):** `/cancel` pysäyttää CLI-prosessin myös stdoutin sulkeuduttua. Prosessivirheet ja tulostevirtojen lukuvirheet näkyvät chatissa, ja ajon lopputapahtuma välitetään suoraan käyttöliittymään.
  - **Tehty (suunnitteluchatin pohja):** säädettävä ja piilotettava sivupalkki, projektikohtaiset keskustelut, vanhan historian säilytys ja käyttäjän valitsemat UTF-8-tekstitiedostot keskustelun liitteinä.
  - **Tehty (sivupalkki):** projektin luonti, avaus ja asetukset löytyvät yläpalkin valikosta. Sivupalkissa ovat projektit ja keskustelut. Suunnittelukentän alarivin vasemmassa reunassa on klemmari ja oikeassa reunassa Lähetä.
  - **Tehty (mallivalikko):** suunnittelukentän alla näkyy haettava lista Ollaman asennetuista keskustelumalleista ja tallennettu valinta.
  - **Tehty (palveluvalikko):** sivupalkin alareunasta voi tarkistaa paikallisen Ollaman ja poistaa tai palauttaa sen Forgepathin mallivalikkoon. Painike näyttää valitun palvelun ja sen käyttövalmiuden. Palvelun voi ottaa käyttöön valikon Lisää palvelu -toiminnolla. Samassa valikossa voi valita, muokata ja poistaa paikallisen tai pilvipalvelun.
  - **Tehty (palvelun valinta):** Lisää palvelu avaa erilliset ikkunat paikallisen moottorin valinnalle, asennetun Ollaman yhdistämiselle ja pilvipalveluille. Paikallisen moottorin valinta käyttää samaa ryhmiteltyä lomaketta kuin pilvipalvelu. Se tarkistaa olemassa olevan paikallisen palvelimen ja näyttää asennusohjeen. Tarkistettu palvelin voidaan ottaa käyttöön ilman uutta asennusta. Pilvipalveluikkunassa voi tallentaa yhteysasetukset, avainviitteet, mallivalinnat ja jakamisluvan.
  - **Tehty (palvelukatalogi):** GTK4 lukee pilvipalvelujen oletuksia `routers/*.toml`-pohjista. OpenRouterin julkinen mallihaku yhdistyy käsin lisättyihin malleihin. TOML-pohja toimii varalistana. Onnistunut tallennus sulkee lomakkeen ja säilyttää haetun mallilistan profiilissa. Katalogin ensisijaisen lähdekansion voi vaihtaa ohjelman asetuksista ja käyttäjäkohtaiset pohjat täydentävät sitä. Pilviprofiiliin voi tallentaa ensisijaisen mallin ja järjestetyn varamallilistan, jonka rivejä voi siirtää vetämällä.
  - **Tehty (Mallit):** yläpalkin valikko avaa aktiivisen palvelun haettavan mallilistan. Ollamalle voi ladata ja poistaa malleja sekä valita chatissa käytettävän mallin. Saatavilla-osio tarjoaa ladattavia malleja Forgepathin TOML-katalogista. Asennettujen listan voi taittaa otsikkoriviltä. Malliriveillä on käyttötarkoitus ja näkymä saman malliperheen versioille sekä NVIDIA-näytönohjaimen muistille. Asennettujen Ollama-mallien kolmen pisteen valikossa näkyy Poista malli -toiminto. Versio- ja GPU-näkymän voi avata kummastakin mallilistasta.
  - **Seuraava:** valitun palvelun ja jakamisluvan kytkentä sekä varamallijärjestys kuuluvat tehtäviin CHAT-1 ja CHAT-2. Muiden palvelujen mallihaku, automaattinen asennus ja suunnitelmaluonnos jäävät jatkotöiksi.
  - **Myöhemmin:** valitun projektin tiedostojen lukeminen suunnittelussa sekä projektin monitorointinäkymä.

## Valinnainen tulevaisuuden MCP-integraatio

[Kehityssuunnitelma](docs/suunnitelmat/mcp-integraatio.md) kuvaa SHL:stä sovellettavat ratkaisut, erillisen asennuslisän ja toteutusjärjestyksen.
Suunnitelman [arkkitehtuuriehdotus](docs/suunnitelmat/mcp-integraatio.md#ehdotus-arkkitehtuuriksi) kuvaa Memory Managerin ja tarjoajien yhteisen rajapinnan. [Muistipalvelutaulukko](docs/suunnitelmat/mcp-integraatio.md#mahdolliset-muistipalvelut) kokoaa paikalliset ja ulkoiset vaihtoehdot.

Model Context Protocol (MCP) voidaan lisätä erillisenä laajennuksena ulkoisille työkaluille ja muistipalveluille. Integraatio on oletuksena pois käytöstä, ja agentin perustoiminnot toimivat ilman sitä.

- [~] **Konfiguroitavat adapterit.** Määritä yhteinen adapterirajapinta MCP-palvelinten työkalujen löytämiseen ja kutsumiseen. Palvelimet, yhteystapa ja käyttöoikeudet määritellään palvelinkohtaisesti. Muistipalvelut, kuten GBrain, ovat erikseen käyttöön otettavia tarjoajia. Haulle ja tallennukselle annetaan omat oikeudet.
  - **Riippuvuus:** Riippuvuus: MCP config/client/registry-kytkentä **valmis**; jatko vaatii täyden adapteri-/policy-mallin.
- [x] **Yhteystavat.** Paikallinen `stdio` ja valinnainen Streamable HTTP toimivat sallittujen lukutyökalujen kutsuissa. HTTP tukee istuntoja, JSON- ja SSE-vastauksia sekä bearer- tai OAuth PKCE -tunnistautumista.
- [x] **Paikallinen Streamable HTTP.** MCP-palvelinta voi käyttää myös `localhost`- tai loopback-osoitteesta HTTP:llä. [Paikallinen MCP-palvelin](docs/fi/konfiguraatio.md#paikallinen-mcp-palvelin)
  - [x] Regressiotestit kattavat HTTP- ja HTTPS-loopbackin, välityspalvelimen ohituksen sekä puuttuvan ja valinnaisen bearer-tunnuksen.
- [x] **MCP:n Python-rajapinta.** Paketti vie stdio- ja HTTP-asiakkaat sekä OAuth-kirjautumisen. Operaatioiden yhteinen poikkeustyyppi on `McpClientError`.
- [x] **Etäkontekstin esihaku.** `--orchestrate --mcp-context FILE` hakee nimettyjen lukukutsujen tulokset ennen suunnittelua. [Macro-esimerkki](docs/fi/konfiguraatio.md#etä-mcp-ja-macro)
- [ ] **Macron tunnistetun käytön varmennus.** Julkiset OAuth-metatiedot tarkistettu. Varmenna selaimen kirjautuminen ja tehtävän tai dokumentin lukukutsu Macro-tilillä.
- [~] **Työkalujen tarvelataus.** Valitse paikallisesta luettelosta tehtävään sopivat työkalut, avaa tarvittavat yhteydet pyynnöstä ja lisää mallin kontekstiin vain aktivoidut määrittelyt. Rajaa välimuisti, yhteydet ja skeemojen tokenmäärä. Tue lisätyökalujen aktivointia ajon aikana ja mittaa valintojen osuvuutta. [Tarvelatauksen suunnitelma](docs/suunnitelmat/mcp-integraatio.md#työkalujen-dynaaminen-löytäminen-ja-tarvelataus)
  - **Riippuvuus:** Riippuvuus: MCP lazy loading perus **valmis**; jatko vaatii valintapolitiikan ja aktivointipinnan.
  - [ ] `manual` käyttäjävalinnan UI/flow (nyt manual käyttäytyy lazy-stubina ilman automaattista build-discoverya).
    - **Riippuvuus:** Riippuvuus: MCP lazy/manual perusta **osittain valmis**; vaatii CLI/UI-valintavirran ja auditin.
  - [ ] Mallin kesken ajon pyytämä lisätyökaluaktivointi/valintapolitiikka (tool specs kiinnitetään nykyisessä tool loopissa promptin alussa; vaatii spec-refresh/aktivointityökalun).
    - **Riippuvuus:** Riippuvuus: tool-loop spec-refresh/aktivointimekanismi **ei valmis**; vaatii engine-muutoksen.
- [ ] **Työkalujen käyttöoikeudet ja projektieristys.** Vaadi nimenomainen lupa kullekin työkalulle projektikohtaisesti. Rajaa työkaluille välitettävät tiedostot ja muistihaku sekä -tallennus kyseiseen projektiin. Eristä projektien muistit ja välimuistit toisistaan myös silloin, kun ne käyttävät samaa palvelinta.
  - **Riippuvuus:** Riippuvuus: tool registry + config policy **osittain valmis**; vaatii projektikohtaiset luvat ja eristysmallin.
- [ ] **Pilveen lähetettävä tieto.** Estä projektidatan lähetys oletuksena. Määritä palvelinkohtaisesti, mitä tietoluokkia saa lähettää, esimerkiksi tiedostosisältöä, polkuja tai muistimerkintöjä. Suodata salaisuudet ennen lähetystä ja tee kohde sekä lähetettävät tietoluokat näkyviksi ennen luvan antamista.
  - **Riippuvuus:** Riippuvuus: salaisuussuodatus/redaktio ja policy-konfigi **osittain valmis**; vaatii tietoluokkamallin ja käyttäjävahvistuksen.
- [ ] **Muistimerkintöjen elinkaari ja pilvisiirtymä.** Säilytä projektitunniste, lähde ja varmuus kullekin merkinnälle. Testaa poisto hausta ja indekseistä sekä varmuuskopion palautuksen jälkeen. Tarkista lupa jokaiselle mallikutsun kohteelle ja rakenna konteksti uudelleen paikallisen mallin vaihtuessa pilvimalliin. [Muistimerkinnän elinkaari ja pilvisiirtymä](docs/suunnitelmat/mcp-integraatio.md#muistimerkinnän-elinkaari-ja-pilvisiirtymä)
  - **Riippuvuus:** Riippuvuus: memory lifecycle/delete perusta **osittain valmis**; vaatii backup-restore/indeksipoisto ja cloud-kohdeuudelleenrakennuksen.
- [~] **Muistinhallinta.** Yhteinen `MemoryProvider`-rajapinta, `NullMemory` oletuksena, paikallinen projektikohtainen SQLite-provider, `[memory]`-config oletuksena pois, haku/luku ja tiukasti rajattu write erillisellä `allow_write`-luvalla, projektieristys, fail-open vain provider-virheissä, auditointi.
  - **Riippuvuus:** Riippuvuus: MemoryManager/SQLite/Null **valmis**; laajennus vaatii konteksti- ja adapteri-integraation.
  - [~] GBrain/MCP-memory adapterit erillisluvilla: config-hookit ja turvallinen runtime-fallback/esto; varsinainen ulkoinen adapteri toteuttamatta.
    - **Riippuvuus:** Riippuvuus: memory config-hookit ja MCP/adapterirajapinta **osittain valmis**; vaatii erillisen GBrain/MCP-adapterin ja luvat.
- [ ] **Aikakatkaisut ja virheiden eristys.** Rajaa palvelimen käynnistyksen tai yhteyden muodostuksen, työkalujen löytämisen ja yksittäisten kutsujen kesto. Käsittele aikakatkaisut, yhteyskatkot ja virheelliset vastaukset palvelinkohtaisesti, jotta agentin muu työ voi jatkua.
  - **Riippuvuus:** Riippuvuus: MCP client timeoutit ja virheluokat **osittain valmis**; vaatii kattavan timeout/isolation-politiikan.
- [ ] **Auditointi.** Kirjaa käyttöoikeuspäätökset ja kutsujen tulokset olemassa olevaan audit-lokiin sen ollessa käytössä. Tallenna projekti, palvelin, työkalu, tiedonsiirron kohde, kesto ja lopputulos ilman salaisuuksia tai raakoja hyötykuormia.
  - **Riippuvuus:** Riippuvuus: AuditLog **valmis**; vaatii yhtenäisen MCP/memory-audit-skeeman ja redaktion.
- [ ] **Testit.** Varmista oletuksena pois käytöstä oleva tila, eksplisiittiset käyttöoikeudet, projektien välinen eristys, pilvisiirtojen estot ja lokien suodatus. Testaa `stdio` ja Streamable HTTP paikallisilla testipalvelimilla sekä varmista ajon jatkuminen aikakatkaisun tai palvelinvirheen jälkeen.
  - **Riippuvuus:** Riippuvuus: MCP/memory testiperusta **osittain valmis**; vaatii stdio/HTTP-mockit, eristys- ja redaktiotestit.
