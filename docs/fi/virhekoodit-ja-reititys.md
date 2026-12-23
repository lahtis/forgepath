# Virhekoodit ja mallien reititys

Reititin valitsee seuraavan käyttökelpoisen mallin, kun mallikutsu epäonnistuu. Virheen luokka määrää, ohitetaanko epäonnistunut malli vain tämän kutsun aikana vai asetetaanko se jäähylle (cooldown) myös tulevia kutsuja varten.

HTTP-status kertoo kutsun lopputuloksen. JSON-rungon `error.code`, `error.type`, `code` tai `type` voi tarkentaa syyn. `ErrorParser` muodostaa virheen perustiedot. Tarjoajalle valittu TOML-virhepohja voi määrittää virhekoodin ja jäähyn uudelleen vastaustietojen perusteella. Käsittely kattaa HTTP-virheet sekä adapterin tunnistamat JSON-virheet HTTP `200` -vastauksissa.

## HTTP- ja JSON-virheet

Taulukko kuvaa oletuskäsittelyä. Tarjoajakohtaiset poikkeukset voi määrittää [TOML-virhepohjassa](#tarjoajakohtaisen-virhesäännön-lisääminen).

| HTTP | JSON-koodi tai viesti | Agentin koodi | Reitityspäätös |
|---|---|---|---|
| 400 | `invalid_request_error` tai pelkkä status | `INVALID_REQUEST` | Kokeile seuraavaa mallia. Pyynnön virhe ei aiheuta jäähyä. |
| 400 tai muu | `MissingSessionID`, `missing_session_id` | `MISSING_SESSION_ID` | Kokeile seuraavaa mallia. Tarkista OpenCode-istunnon vaatimukset. |
| 401 | `invalid_api_key`, `authentication_error` tai pelkkä status | `AUTH_FAILED` | Kokeile seuraavaa mallia ja tarkista tunnistautuminen. |
| 402 | `InsufficientBalanceError`, `insufficient_quota`, `insufficient_balance`, `insufficient_credits` tai pelkkä status | `QUOTA_EXCEEDED` | Kokeile seuraavaa mallia. Käytä mallin jäähynä `agent.max_cooldown_seconds`-arvoa. |
| 403 | `model_requires_paid_plan` | `MODEL_REQUIRES_PAID_PLAN` | Ohita kyseinen tarjoaja–mallipari 24 tunniksi ja kokeile seuraavaa mallia. |
| 403 | `FreeTierError` | `AUTH_BLOCKED` | Kokeile seuraavaa mallia. Tarkista, salliiko palvelu käytetyn asiakkaan. |
| 403 | `permission_error` tai pelkkä status | `ACCESS_DENIED` | Kokeile seuraavaa mallia ja tarkista palvelun käyttöoikeus. |
| 404 | `model_not_found` tai pelkkä status | `NOT_FOUND` | Ohita tarjoaja–mallipari 24 tunniksi. Tarkista mallin tunniste ja API-osoite. |
| 405, 409 | Pelkkä status | `METHOD_NOT_ALLOWED`, `ALREADY_EXISTS` | Pyyntöön liittyvä virhe. Kokeile seuraavaa mallia ilman jäähyä. |
| 408 | Pelkkä status | `TIMEOUT` | Kokeile seuraavaa mallia ja käytä tilapäisen virheen jäähyä. |
| 413 | `context_length_exceeded` tai pelkkä status | `REQUEST_TOO_LONG` | Pyyntö/konteksti liian suuri. Kokeile seuraavaa mallia ilman jäähyä. Tarkista pyynnön pituus, jos ongelma toistuu. |
| 414 | Pelkkä status | `TEXT_TOO_LONG` | URI liian pitkä (harvinainen). Kokeile seuraavaa mallia ilman jäähyä. |
| 422 | Viesti `Endpoint is unavailable` tai koodi `endpoint_unavailable` | `ENDPOINT_UNAVAILABLE` | Kokeile seuraavaa mallia ja käytä tilapäisen virheen jäähyä. |
| 422 | Muu viesti tai pelkkä status | `INVALID_REQUEST` | Kokeile seuraavaa mallia ilman jäähyä. |
| 429 | `FreeUsageLimitError`, `free_daily_limit_reached` | `DAILY_LIMIT_EXCEEDED` | Käytä palvelun ilmoittamaa odotusaikaa, enintään 24 tuntia, ja kokeile seuraavaa mallia. Oletus on 24 tuntia. |
| 429 | `payment_required`, `credit_balance_exhausted` tai muu tunnettu kiintiökoodi | `QUOTA_EXCEEDED` | Käsittele samalla kiintiöpolitiikalla kuin HTTP `402`. |
| 429 | `concurrency_limit_reached` | `CONCURRENCY_LIMIT_EXCEEDED` | Kokeile seuraavaa mallia. Jäähy alkaa korkeintaan viiden sekunnin perusarvosta. |
| 429 | `rate_limit_exceeded`, `rate_limit` tai pelkkä status | `RATE_LIMIT_EXCEEDED` | Kokeile seuraavaa mallia. Reitittimen jäähyn perusarvo on 30–300 sekuntia. |
| 456 | Pelkkä status | `QUOTA_EXCEEDED` | Käsittele samoin kuin HTTP `402`. |
| 499 | `request_cancelled` tai viesti `request cancelled` | `REQUEST_CANCELLED` | Kokeile seuraavaa mallia. Tilapäinen ja retryable (esim. Cohere peruutettu/katkennut pyyntö); käyttäjän oma peruutus ei saa aiheuttaa turhaa automaattista uudelleenajoa ylemmällä tasolla. |
| 500, 502, 503, 504, 529 | `server_error`, `overloaded_error` tai pelkkä status | `SERVICE_UNAVAILABLE` | Kokeile seuraavaa mallia ja käytä tilapäisen virheen jäähyä. |

Tunnettu tarkentava JSON-koodi ratkaisee yleensä virheluokan. Esimerkiksi HTTP `429` ja `insufficient_quota` käsitellään kiintiövirheenä. HTTP `402` käsitellään kiintiövirheenä myös ristiriitaisella JSON-koodilla. Tavallinen HTTP `422` luokitellaan pyyntövirheeksi. Ilmaus `endpoint is unavailable` tunnistetaan myös osana pidempää viestiä tai pelkästä tekstirungosta.

Jotkin API:t palauttavat HTTP `200` -vastauksessa numeerisen virhestatuksen JSON-kentässä. OpenAI-yhteensopivassa määrityksessä vain ylimmän tason `code` ja `status` voivat toimia HTTP-statuksen varalla. Tällöin `http_status` kertoo rungosta luetun virhestatuksen ja jäljityslokin `meta.response_http_status` säilyttää todellisen HTTP-statuksen. Sisäkkäinen `error.code` voidaan säilyttää diagnostiikassa myös silloin, kun se on numero. Ollaman merkkijonomuotoisessa `error`-kentässä teksti säilyy virheviestinä ja HTTP-status määrää luokan.

Myös odottamattoman HTTP-statuksen, kuten `201` tai `202`, JSON-rungosta luetaan virhekoodi. Julkinen ja paikallinen HTTP-polku käyttävät samaa kokorajaa virherungolle ja välittävät myös `Retry-After`-otsakkeen.

HTTP-sovitin välittää statuksen, rajatun virherungon ja kiintiöotsakkeet. Virheparseri käyttää `Retry-After`-otsaketta, ja reititin käsittelee muut kiintiöotsakkeet.

OpenCoden dokumentaatio rajaa ilmaistason keskustelumallit OpenCodeen. Ulkopuolinen asiakas voi saada HTTP `403` -vastauksen myös API-avaimella. Agentti käsittelee tämän käyttöoikeusvirheenä ja jatkaa seuraavaan konfiguroituun malliin. [OpenCode Inference API](https://opencode.ai/docs/console/api/inference/)

## Jäähy, varamallit ja solmupooli

- Reitittimen jäähy kuuluu konfiguroidulle tarjoaja–malliparille. Tilapäisen virheen jäähyn perusarvo on `agent.cooldown_seconds`. Toistuvat tilapäiset virheet pidentävät odotusta eksponentiaalisesti. Odotusaika vaihtelee hieman ja sitä rajaa `agent.max_cooldown_seconds`.
- Kun yhteyden muodostaminen sallittuun paikalliseen tai lähiverkon mallipalvelimeen epäonnistuu (`LOCAL_CONNECTION_FAILED`), jäähy on peräkkäisillä virheillä 5, 10, 20 ja enintään 30 sekuntia. Pienempi `agent.max_cooldown_seconds` rajaa odotusta edelleen. Reititin siirtyy heti varamalliin ja kokeilee paikallista palvelinta seuraavalla sille sopivalla mallipyynnöllä jäähyn päätyttyä. Sama lyhyt viive koskee paikallisen solmun uutta yhteysvirheestä johtuvaa jäähyä. Aiemmin tallennettu tarjoaja–malliparin pitkä paikallinen yhteysjäähy rajataan virheen tallennusajasta.
- Kiintiö-, päivä- ja mallirajoitukset eivät kasvata eksponentiaalisen jäähyn tasoa. Saldon tai kiintiön loppuessa jäähy määräytyy `agent.max_cooldown_seconds`-asetuksesta, vaikka vastauksessa olisi `Retry-After`.
- `Retry-After` luetaan sekunteina tai HTTP-päiväyksenä myös HTTP `200` -vastauksesta, jonka JSON-runko ilmoittaa virheestä. Tilapäisissä virheissä annettu viive toimii jäähyn alarajana konfiguroituun ylärajaan asti. Päivärajan oletus on 24 tuntia virheen havaitsemisesta. Otsake voi lyhentää odotusta.
- `temporary` kertoo, voiko tilanne korjaantua odottamalla. `retryable` kertoo, voiko saman pyynnön uusia viiveen jälkeen. Päiväraja on tilapäinen ja ohjaa varamalliin. Saldon loppuminen edellyttää tilin tilanteen muuttumista ja ohjaa kiintiöpolitiikkaan.
- Solmupooli käyttää samaa virheluokitusta. Tilapäiset solmuvirheet sekä kutsu- ja rinnakkaisuusrajat voivat laukaista solmun katkaisijan, kun `pool.failure_threshold` täyttyy. Pyyntö-, käyttöoikeus-, malli-, kiintiö- ja tuntemattomissa virheissä solmun muut mallit pysyvät käytettävissä. Tavallisessa kutsurajassa `pool.base_cooldown_seconds` rajataan 30–300 sekuntiin ennen muita jäähyn laskennan vaiheita.
- Mallikutsu voi kokeilla solmupoolia, roolikohtaista valintaa ja roolin varaketjua. Oletuksena varaketjun järjestys määrää, mitä mallia kokeillaan seuraavaksi, ja epäonnistunut yhdistelmä ohitetaan saman kutsun ajan.
- Reitittimen yksi mallipalveluyritys tekee oletuksena yhden POST-yrityksen. Suoraan kutsuttavalle OpenAI-sovittimelle voi antaa erikseen `retries`-arvon.

## Ennakoiva reititys

Ota kiintiöihin perustuva reititys käyttöön lisäämällä `config.toml`-tiedostoon nämä asetukset. Pelkkä `enabled = true` riittää käyttöönottoon. Muut arvot ovat oletuksia.

```toml
[agent.rate_limits]
enabled = true
reserve_fraction = 0.10
min_requests = 0
min_tokens = 0
priority_weight = 0.10
cost_weight = 0.10
latency_weight = 0.10
reset_weight = 0.05
max_wait_seconds = 30.0
max_retries = 2
```

Reititin arvioi solmuja ja varaketjun malleja jäljellä olevan kiintiön, palautumisajan, konfiguroidun prioriteetin ja hinnan sekä mitatun latenssin perusteella. Puskurin alittanut malli jää varalle. Tuntematon kiintiö sallii kutsun, ja nollaan kulunut kiintiö ohjaa varamalliin palautumiseen asti. Jos nollaan kulunut kiintiö on ainoa tieto, havainto vanhenee 60 sekunnissa. Kiintiöhavainnot kertyvät samaan reitittimeen API-osoitteen, mallin ja avaimen ympäristömuuttujan mukaan.

Kun tilapäinen `429` estää kutsun, reititin kokeilee ensin muita käytettävissä olevia malleja. Jos mikään vaihtoehto ei onnistu, se voi odottaa aikaisintaan vapautuvaa mallia ja yrittää uudelleen. Se käyttää `Retry-After`-otsaketta ja loppuun kuluneiden kiintiöiden ilmoitettuja palautumisaikoja. Ilman näitä tietoja se käyttää tavallista jäähyä. `max_wait_seconds` rajaa saman kutsun yhteenlasketun odotusajan ja `max_retries` uusintakierrosten määrän. Saldon tai päiväbudjetin loppuminen käyttää edellä kuvattua virhepolitiikkaa.

Pythonissa `await router.complete_async(role, system_prompt, user_prompt)` ja `await router.complete_messages_async(role, messages)` ajavat reitityksen ja HTTP-kutsut työntekijäsäikeessä. Peruutus keskeyttää odotuksen ja estää seuraavan yrityksen. Jo aloitettu HTTP-kutsu päättyy vastaukseen tai aikakatkaisuun.

## Mallien auto-sync-signaali (opt-in)

Kun `agent.auto_sync_models` on `suggest` tai `apply`, router voi lähettää `model_sync_suggestion`-trace-eventin pysyvän mallivirheen (`PROVIDER_PERMANENT_MODEL`, esim. `NOT_FOUND`/malli poistunut) yhteydessä. Eventti on pelkkä signaali: se ei muuta configia eikä reititysketjua.

- **Kentät:** `provider`, `model`, `failure_class`, `error_code`, `suggested_model`, `suggestion_confidence`, `evidence`, `hint`.
- **Evidenssi:** ensisijaisesti paikallinen `state_db.model_stats` (sama provider, eri malli, vähimmäisotos). Jos sitä ei ole, router kysyy providerin `/models`-listan (5 s timeout, 10 min välimuisti) ja ehdottaa lähintä saman malliperheen vaihtoehtoa (esim. `qwen2.5-coder:7b` puuttuvalle `qwen2.5-coder:14b`:lle). Ehdotus ei kirjoita configia eikä muuta ketjua.
- **Jäähy:** Ensimmäinen ehdotus lähtee heti. Sama tarjoajan, mallin ja virheluokan yhdistelmä voi tuottaa uuden ehdotuksen aikaisintaan 300 sekunnin kuluttua.
- **Seuraava askel:** aja `forgepath providers suggest --task-class <luokka>` tai `check --suggest`; `--apply` vain kun `agent.auto_sync_models=apply` ja guardrailit täyttyvät.

## Puuttuva malli paikallisessa mallipalvelussa

Pysyvä mallivirhe (`NOT_FOUND`, `MODEL_REQUIRES_PAID_PLAN`) karanteenataan myös Ollama-päätepisteille. Cloud-päätepisteellä karanteeni on 24 tuntia; paikallisella mallipalvelimella se rajataan `agent.max_cooldown_seconds`-asetukseen, koska mallin voi korjata pullaamalla. Ollama-poikkeus ei enää nollaa tätä karanteenia, joten puuttuvaa mallia yritetään kerran eikä joka uusintakierroksella. Yhteysvirheet (`LOCAL_CONNECTION_FAILED`) säilyvät nopeasti palautuvina.

`trace report` aggregoi signaalit kenttään `model_sync_suggestions` (`total`, `by_provider`, `by_reason`).

## Forgepath Blueprint Editor and Simulation (prototyyppi)

`src/forgepath/ui/egui/` sisältää erillisen egui-pohjaisen prototyypin (Forgepath Blueprint Editor and Simulation) virhesääntöjen muokkaamiseen ja simulointiin. Se käyttää samaa TOML-virhepohjaa ja ForgePathin Python-sääntömoottoria kuin muu työkalu. Prototyyppi ei käynnistä tarjoajapyyntöjä eikä ota luonnosta käyttöön.

Käynnistys repon juuresta (ForgePath asennettuna samaan ympäristöön):

```bash
python -m pip install -e .
cargo run --locked --manifest-path src/forgepath/ui/egui/Cargo.toml
```

Editorissa on:

- **Policy TOML**: muokattava TOML-luonnos, värikoodaus, tekstin maalaus ja oikean painikkeen valikko (Cut/Copy/Paste/Select all). Tallennus avattuun tiedostoon tai vienti uuteen kopioon validoidaan ForgePathilla.
- **Graafi**: säännöt, fallback ja luokitukset näkyvät solmuina. Hiiren rulla zoomaa graafia. Säännön voi raahata, valita ja poistaa; asettelu tallentuu policy-tiedoston viereen.
- **Simulaatio**: HTTP-status, tarjoaja, body-koodi ja viesti syötetään käsin tai Test cases -välilehdeltä. Simulaatio näyttää osuman, luokituksen ja cooldownin. Pallura kulkee reittiä pitkin (vihreä onnistuminen, keltainen cooldown, punainen virhe ilman cooldownia). Nopeutta voi säätää ja reitin voi toistaa.
- **Test cases**: valmiit dokumentaatio- ja benchmark-syötteet, jotka voi täyttää simulaattoriin.
- **Providers**: näyttää ajokonfiguraation tarjoajat, mallit, roolit, API-tilat ja erikseen asetetut virhepolitiikat. Tarjoajatunnus voidaan siirtää simulaattoriin.
- **Rule templates**: vedä tai lisää sääntöpohja (HTTP-status, tarjoajan virhekoodi, viestikenttä jne.) ja täytä ehdot, luokitus ja prioriteetti laatikossa.
- **Policy classifications**: kaikki luokitukset yhdessä taulusolmussa. Jokaisella rivillä on oma In-portti ja osumalaskuri. Laskuri kasvaa, kun simulaation pallura saapuu riville tai live-tilassa havaitaan uusi samaan virhekoodiin osuva tapahtuma. Laskurit ovat istuntokohtaisia.
- **Network-solmu**: Simulation/Live/None-tila. Live lukee ForgePathin JSONL-jäljen uusimman tarjoajatapahtuman. Benchmark replay toistaa tallennetun tapahtumasarjan.
- **Esimerkkisolmut**: List builder ja Checked items näyttävät listan muokkauksen (valintaruudut, poisto) ja datan siirron johdon yli.

Lisätiedot ja vertailupohja: [src/forgepath/ui/egui/README.md](../../src/forgepath/ui/egui/README.md).

## Vianhaku ja uuden koodin lisääminen

1. Etsi epäonnistunut kutsu jäljityslokista. `error_code` kertoo agentin virhekoodin ja `http_status` virheen statuksen. Kun palvelu antaa oman virhekoodin tai kelvollisen `Retry-After`-otsakkeen, ne näkyvät kentissä `meta.provider_code` ja `meta.retry_after`. Jälkimmäinen kertoo palvelun pyytämän viiveen sekunteina. `circuit_open` kertoo reitittimen laskeman jäähyn keston ja `provider_cooldown_skip` kertoo, mikä malli ohitettiin jäähyn vuoksi. `provider_down`-tapahtuman yksityiskohdissa näkyy myös palvelun oma virhekoodi, kun se on saatavilla.
2. Tarkista CLI:n poistumiskoodi erikseen. Jos varamalli onnistuu, yksittäinen API-virhe ei tee ajosta epäonnistunutta. Esimerkiksi HTTP `402` on palvelun vastaus, kun taas CLI:n poistumiskoodi `4` kertoo agenttiajon virheestä.

[Konfiguraatio](./konfiguraatio.md#agent-asetukset) · [Havainnointi ja auditointi](./havainnointi-ja-audit.md) · [CLI:n poistumiskoodit](./kaytto.md#poistumiskoodit)

### Tarjoajakohtaisen virhesäännön lisääminen

Lisää tunnistusehto GTK4:n Error Blueprintissä tai suoraan TOML-virhepohjaan. Voit liittää tarjoajan uuden alakoodin olemassa olevaan Forgepath-koodiin, kuten `RATE_LIMIT_EXCEEDED`, tai määrittää oman `code`-tunnisteen ja sille vastaavan `[policy.<koodi>]`-taulun.

```toml
schema_version = 1
kind = "openai_compatible"

[[rule]]
id = "upstream-busy"
when = { status = 503, body_code_in = ["upstream_busy"] }
code = "UPSTREAM_BUSY"

[policy.UPSTREAM_BUSY]
temporary = true
cooldown = "transient"
retry_after = "floor"
```

Ajonaikainen parseri lukee virhekoodin `parse.body_code_fields`-poluista järjestyksessä. Pistepolun nollasta alkava numeerinen osa osoittaa JSON-taulukon alkioon. Esimerkiksi `errors.0.code` lukee Cloudflare Workers AI -virherungon ensimmäisen virheen koodin. Objektissa numeerinen osa luetaan avaimena. Kokonaislukukoodi, kuten `3036`, annetaan säännölle merkkijonona `"3036"`. Sisäänrakennettu OpenAI-yhteensopiva pohja kokeilee taulukkopolkua tavallisten koodikenttien jälkeen.

Cloudflare-profiili valitsee oman `builtin:cloudflare`-pohjan, jonka lähdetiedosto on `src/forgepath/data/error-rules/cloudflare-error-rules.toml`. Pohja luokittelee HTTP 429:n ja koodin `3036` päiväkiintiön täyttymiseksi (`DAILY_LIMIT_EXCEEDED`), HTTP 429:n ja koodin `3040` tilapäiseksi kapasiteettipulaksi (`SERVICE_UNAVAILABLE`) sekä HTTP 403:n ja koodin `5035` maksullisen tilin vaatimukseksi (`MODEL_REQUIRES_PAID_PLAN`). Valitse aiemmin tuodulle Cloudflare-konfiguraatiolle `builtin:cloudflare` ja luo konfiguraatio uudelleen, jos vanha pohja oli lukittu tarkistussummalla. [Cloudflare Workers AI:n virhekoodit](https://developers.cloudflare.com/workers-ai/platform/errors/)

Cloudflaren HTTP 408 ja koodi `3008` luokitellaan tarjoajan keskeyttämäksi pyynnöksi (`REQUEST_CANCELLED`). Koodi `3007` luokitellaan aikakatkaisuksi (`TIMEOUT`). Molemmissa tapauksissa reititin jatkaa varamalliin, kun sellainen on määritetty. [Cloudflare Workers AI:n virhekoodit](https://developers.cloudflare.com/workers-ai/platform/errors/)

Cloudflaren HTTP 405 -virheissä vanhentunut SDK (`5019`) näkyy jäljityksessä sääntönä `cf-deprecated-sdk-5019` ja puuttuva LoRA-tuki (`5005`) sääntönä `cf-lora-unsupported-5005`. Molempien virheluokka on `METHOD_NOT_ALLOWED`.

Cloudflare-pohja antaa dokumentoiduille mallin tunnistusvirheille, käyttörajoille ja pyyntövirheille omat sääntötunnisteet. Esimerkiksi puuttuvat hienosäätötiedostot (`3039`), virheellinen data (`5004`) ja puutteellinen pyyntö (`3003`) näkyvät erillisinä osumina luokassa `INVALID_REQUEST`. [Cloudflare Workers AI:n virhekoodit](https://developers.cloudflare.com/workers-ai/platform/errors/)

Virhepohja voi määrittää `parse.body_code_header = "X-Error-Code"`. Parseri lukee ensin rungon kentät, sitten yksiselitteisen otsakearvon ja viimeiseksi normalisoidun varakoodin. Otsakkeen nimi täsmätään kirjainkoosta riippumatta. `parse.provider_code_fields` lukee erillisen rungon koodin, jota verrataan `provider_code_in`-ehdolla. Jos samassa säännössä on myös `body_code_in`, kummankin ehdon pitää täyttyä.

`attempts_status_any` täsmää, jos vähintään yhden upstream-yrityksen kokonaislukustatus löytyy ehdon listasta. Oletuslukupolku on `attempts[].status`. Vaihtoehtoiset polut voi määrittää `parse.attempts_status_fields`-listassa. Esimerkiksi `when = { status = 503, attempts_status_any = [429] }` edellyttää ulompaa HTTP 503 -statusta ja vähintään yhtä upstream-yritystä, jonka status on 429.

Ajohistorian trace-kenttä `meta.error_rule_text_misses` näyttää enintään viisi aiempaa tekstisääntöä, joiden status ja muut ehdot täsmäsivät, jos valittu sääntö perustui muihin ehtoihin tai osumaa ei tullut. Kenttään tallentuu sääntötunnisteet.

Virhepohjissa autentikointi- ja käyttöoikeusvirheet käyttävät `agent.max_cooldown_seconds`-arvoa. Tuntemattomalle virheelle ei aseteta tarjoaja–malliparin jäähyä. Tarjoajakohtainen luonnos luokittelee HTTP 499:n peruutukseksi, kun rungon koodi tai viesti kertoo peruutuksesta. Yhteinen OpenAI-pohja säilyttää HTTP 499:n statuspohjaisen tulkinnan. `retryable` kuvaa virheen uusintakelpoisuutta, ja reititin voi kokeilla seuraavaa määritettyä mallia saman kutsun aikana. Poolisolmun katkaisija ja laatutilastot käyttävät omia ajonaikaisia sääntöjään.

Säännöt arvioidaan tiedostojärjestyksessä. Lisää tarkka HTTP-statuksen ja alakoodin yhdistelmä ennen yleistä statussääntöä. Simuloi sekä tarkka osuma että pelkkä status Blueprintissä. Valitse pohja testikonfiguraatiossa tarjoajan `error_policy`-asetuksella. Koeajon `meta.error_policy` ja `meta.error_rule` näyttävät käytetyn pohjan ja osuman. `error_code` näyttää säännön palauttaman koodin. [Käyttöönottoesimerkki](./konfiguraatioesimerkit.md#virhepohjan-pilotti-yhdelle-tarjoajalle)

Forgepathin sisäisen virheluokituksen laajentaminen on ytimen kehitystyötä. Kun uusi virheluokka tarvitsee oman käsittelyhaaran ytimen reitityksessä, määritä yhteinen koodivakio `core/errors/codes.py`:ssä ja lisää luokitus `core/errors/classify.py`:hin. TOML-pohjan oma tunniste saa yleisen reititysluokan HTTP-statuksen ja virheen ominaisuuksien perusteella. Pohjan politiikka määrää sille asetetun jäähyn.

### Tyypitetty parseriprofiili

Tarjoajan virhepohjan `[parse]`-taulu voi määrittää ensisijaisen koodin, toissijaisen koodin, viestin ja HTTP 2xx -runkoon sijoitetun virhestatuksen omilla polkulistoillaan.

```toml
[parse]
code_paths = [["errors", 0, "code"], ["error", "code"]]
provider_code_paths = [["errors", 0, "upstream_code"]]
message_paths = [["errors", 0, "message"]]
status_paths = [["errors", 0, "status"]]
trace_paths = true
```

Polkulista käydään järjestyksessä läpi. Objektin avain annetaan merkkijonona. Taulukon indeksi voi olla nollasta alkava kokonaisluku tai sitä vastaava numeromerkkijono. `code_paths`, `provider_code_paths` ja `status_paths` ohittavat vastaavat vanhat pistepolkulistat, jos molemmat on määritetty. Numeraalinen koodi muunnetaan merkkijonoksi. `status_paths` voi tunnistaa normaalissa JSON-vastauksessa tai SSE-tapahtumassa virheen, kun HTTP-status on 2xx ja valitussa kentässä on 400–599-arvo. Trace säilyttää alkuperäisen HTTP-statuksen.

Säännön `when.fields` voi yhdistää vanhoihin ehtoihin. Kaikkien ehtojen tulee täyttyä.

```toml
[[rule]]
id = "upstream-busy"
code = "SERVICE_UNAVAILABLE"
[rule.when]
body_code_in = ["busy"]
fields = [
    { source = "body", path = ["errors", 0, "temporary"], op = "eq", value = true },
    { source = "http_status", op = "eq", value = 200 },
]
```

Tietolähteet ovat JSON-objekti `body`, normalisoitu viesti `text`, `status`, alkuperäinen `http_status`, `body_code`, toissijainen `provider_code`, `provider`, `model`, sallitun `x-error-code`-otsakkeen sisältävä `headers`, `request` (`role`, `attempt`) ja `exception` (`type`). Tyhjä tai puuttuva `path` valitsee lähteen itse. Simulaatiossa samat lähteet annetaan JSON-syötteen kenttinä.

Operaattorit ovat `exists`, `not_exists`, `is_null`, `is_empty`, `type_is`, `eq`, `ne`, `in`, `not_in`, `contains`, `starts_with`, `ends_with`, `gt`, `gte`, `lt` ja `lte`. Tyyppinimet ovat `string`, `number`, `boolean`, `array`, `object` ja `null`. Vertailut käyttävät skalaarisia arvoja. `contains` tarkistaa merkkijonon sisältämän tekstin, taulukon skalaarisen alkion tai objektin avaimen. `is_empty` kattaa tyhjän merkkijonon, taulukon ja objektin. Puuttuva arvo osuu vain `not_exists`-ehtoon. JSON-null, tyhjä arvo, nolla ja `false` pysyvät erillään.

Valinnainen `meta.error_parser_paths` näyttää koodin lähteen, valitut polut ja enintään kolme ohitettua polkua poimintaa kohti. Kenttään kirjataan redaktoidut polut ja arvon tilat. Sääntöosuma tai varasääntö näkyy kentässä `meta.error_rule`.

### Erillinen parseriprofiili ja periytyvä virhepohja

Tarjoajan virhepohja voi periä yhteisen pohjan tai paikallisen TOML-tiedoston ja liittää erillisen parseriprofiilin. Esimerkiksi `errors.toml` voi sisältää vain tarvittavat muutokset yhteiseen OpenAI-pohjaan.

```toml
schema_version = 1
extends = "builtin:openai-compatible"
parser_profile = "file:parser.toml"
disable_rules = ["concurrency-429"]

[[rule]]
id = "rate-limit-429"
when = { status = 429 }
code = "RATE_LIMIT_EXCEEDED"

[policy.RATE_LIMIT_EXCEEDED]
backoff_growth = false
```

`parser.toml` sisältää `schema_version = 1` ja `[parse]`-taulun. Suhteelliset tiedostoviittaukset ratkaistaan ne ilmoittavan tiedoston hakemistosta. Sama syntaksi toimii ilman `file:`-etuliitettä. Virhepohjan oma `[parse]` ohittaa sen sivutiedoston vastaavat asetukset. `[router_templates.<tunnus>]` voi samalla kytkeä tarjoajalle erillisen `parser_profile`-tiedoston ja viimeiseksi soveltuvan `error_overrides`-TOML-kerroksen. Näiden polut ratkaistaan ajokonfiguraation hakemistosta. Paikallinen ohitus voi sisältää `[parse]`- ja `[policy]`-asetuksia, sääntöjä, poistettavia sääntötunnisteita ja varasäännön.

Kunkin kerroksen uudet säännöt sijoitetaan perittyjen sääntöjen eteen niiden omassa tiedostojärjestyksessä. Samanniminen sääntö korvataan kokonaan aiemmalla paikallaan. `disable_rules` poistaa luetellut perityt säännöt. Parseriasetukset ja politiikat yhdistetään avaimittain. Pistepolku ja sen tyypitetty vastine käsitellään samana asetuksena eri kerroksissa. Jos kerros määrittää molemmat, tyypitetty polku valitaan.

Tarkasta ratkaistu parseri, sääntöjärjestys, politiikat ja niiden lähdetiedostot:

```sh
forgepath errors resolve ENDPOINT --config config.toml
```

`origins` näyttää parseriavainten, sääntöjen, poistojen, politiikka-avainten ja varasäännön alkuperän. `core:defaults` tarkoittaa parserin tai reitittimen oletusta. Kerrostetun pohjan virheosuman tracessa `meta.error_policy_origin` näyttää sääntö- ja jäähyasetuksen lähteen.

Tarjoajamallin valmistelu lukitsee yhteisen SHA-256-tunnisteen kaikkiin luettuihin kerroksiin. Tarkistussumma mitätöityy, jos viitattu tiedosto muuttuu. Yksittäisen virhepohjan nykyinen tarkistussumma säilyy yhteensopivana. `routers prepare` voi lukea viittaukset tarjoajan `template_selection`-taulusta, kun JSON-pyynnön `profile_path` osoittaa käytetyn tarjoajaprofiilin sijainnin.

### Alibaba Model Studion virhepohja

Alibaba dokumentoi HTTP 429:n koodit `Throttling.AllocationQuota` ja `insufficient_quota` tokeninopeusrajoiksi. Pohja käyttää niille `RATE_LIMIT_EXCEEDED`-luokkaa, kun viesti ei ilmoita ilmaiskiintiön loppumisesta. Ilmaiskiintiöön viittaava 429 ja HTTP 403:n `AllocationQuota.FreeTierOnly` saavat luokan `QUOTA_EXCEEDED`. Tavallinen 403 `access_denied` saa käyttöoikeusluokan. Päiväkiintiön yhteensopivuussääntö ja välittäjien 402/456-varasäännöt käsitellään erikseen. [Alibaba Model Studion virhekoodit](https://www.alibabacloud.com/help/en/model-studio/error-code-start)

Tunnistautumis- ja käyttöoikeusvirheille käytetään `agent.max_cooldown_seconds`-asetuksen mukaista jäähyä. HTTP 499 luokitellaan peruutukseksi, kun koodi tai viesti osoittaa peruutuksen. Muun 499-vastauksen varaluokka on `UNKNOWN_ERROR`. Kummassakin tapauksessa jäljitys merkitsee virheen ei-uudelleenyrityskelpoiseksi, ja määritetty varamalli voidaan silti kutsua samassa ajossa. Molempien politiikkojen tarjoajajäähy on pois käytöstä.

### BlockRunin virhepohja

BlockRunin pohja käyttää tunnistautumis- ja käyttöoikeusvirheille `agent.max_cooldown_seconds`-asetuksen mukaista jäähyä. Tarjoajan palauttama HTTP 499 merkitään traceen ei-uudelleenyrityskelpoiseksi. Reititin voi silti kokeilla seuraavaa mallia samassa kutsussa. Käyttäjän käynnistämä ajon peruutus käsitellään erikseen.

Kun adapteri on tunnistanut HTTP 2xx -rungon virheeksi, sääntöjen status valitaan ensimmäisestä kelvollisesta 400–599-arvosta järjestyksessä `status`, `code`. Virhekoodi luetaan erikseen. Esimerkiksi `{"status": 402, "code": "PAYMENT_UNFUNDED"}` osuu BlockRunin maksusääntöön, ja trace säilyttää alkuperäisen HTTP-statuksen. Tuntematon 402-alakoodi osuu yleiseen kiintiösääntöön.

### Paikallisen tarjoajan virhemääritys

Oletusparserissa tarjoajan nimi `local` tai etuliite `local-` tai `local_` valitsee `LOCAL`-määrityksen. Muilla nimillä Ollama ja localhost-osoitteet käyttävät tavallista OpenAI-yhteensopivaa virhemääritystä.

Paikallinen HTTP-polku hyväksyy loopback-osoitteet ja erikseen sallitut sisäiset isäntänimet. Tavalliset lähiverkon IP-osoitteet, kuten `192.168.x.x`, jäävät tämän sallintalistan ulkopuolelle. Julkisille tarjoajille käytetään HTTPS-polkuja.

## Tarjoajakohtaiset rajatiedostot

Router-pohjan käyttöönotossa valittu tilitaso voi tuoda kiintiöitä suoraan testikonfiguraatioon. Esimerkiksi `[provider.tier0.limits]` määrittää tason mallien yleisarvot ja `[provider.tier0.model_limits."malli"]` korvaa annetut kentät yhdelle mallille. Jos palvelulla on myös mallien yhteinen raja, sen voi ilmoittaa erikseen `[provider.tier0.shared_limits]`-taulussa. Reititin varaa näistä pyyntökiintiöitä (`rpm`, `rpd` ja kokonaislukuiset `rps`-arvot). Tokenrajat säilyvät katalogissa. Komentorivin `--limits-file` voi korvata tuodun katalogin samalle tarjoajatunnukselle. [GTK4:n käyttöönotto](../../src/forgepath/ui/gtk4/docs/fi/palveluntarjoajakatalogi.md#pohjien-tuonti-ja-käyttöönotto)

> **Ero provider-registryyn/probeen:** `limits/*.json` on reitityksen/quota-politiikan dataa. Provider-registry ja `forgepath providers probe` ovat discovery/metatietoa (endpointit, mallit, capabilityt, varmistettu tila). Probe-raportti ei ole limit-file, eikä se saa automaattisesti muuttaa reitityksen quota-politiikkaa. Limit-draftin vienti, jos sellainen lisätään, on aina eksplisiittinen ja merkitsee tuntemattomat arvot `null`:ksi.

Lisää olemassa olevaan `[agent.rate_limits]`-tauluun:

```toml
use_provider_files = true
download_provider_files = false
limits_dir = "limits"
```

Oletushakemisto on `~/.config/forgepath/limits/` (XDG:tä käytettäessä sen ForgePath-hakemisto). `limits_dir` on suhteessa globaaliin ForgePath-asetushakemistoon. Myös absoluuttinen polku käy. Molemmat valinnat ovat oletuksena pois päältä. `download_provider_files = true` sallii päivitykset validoituun välimuistiin. [Codebergin rajatiedostot](https://codeberg.org/lahtis/forgepath/raw/branch/main/limits/)

```sh
forgepath "Tehtävä" --repo . --dry-run --limits-file ~/omat-rajat.json
```

Oma JSON korvaa tarjoajan koko katalogin ajon ajaksi myös asetusten ollessa pois päältä. Valinnan voi toistaa eri tarjoajille. Virheellinen tiedosto hylätään ennen tarjoajakutsuja. Ajon sisällä reititin valvoo pyyntökiintiöitä liukuvissa aikaikkunoissa. Yhteiset pyyntökiintiöt jaetaan samaa rajapintaa ja avainasetusta käyttävien mallien kesken. API:n vastausotsakkeista havaitut rajat huomioidaan edelleen. Muut katalogin mittarit ovat reitittimen saatavilla metatietona.

### Tuetut tarjoajat

| Tunniste | Sisäänrakennetut tasot ja rajat |
|---|---|
| `groq` | `free`, `developer`. Free sisältää varaluvut pyyntö- ja äänirajoille. Tarkista organisaatiosi arvot ennen käyttöä. [Groqin käyttörajat](https://console.groq.com/docs/rate-limits) |
| `xai` | `tier_0`. Lataa tiedostosta mallikohtaiset rajat ja mahdolliset `tier_thresholds`-kulutuskynnykset. [xAI:n käyttörajat](https://docs.x.ai/developers/advanced-api-usage/async#rate-limits) |
| `gemini` | `free`, `tier_1`, `tier_2`, `tier_3`. Valitse projektin todellinen taso ja tuo kiintiöarvot Google AI Studiosta. Päiväkiintiö nollautuu Tyynenmeren aikaa keskiyöllä. [Geminin käyttörajat](https://aistudio.google.com/docs/rate-limits) |
| `openai` | `free`, `build`, `launch`, `grow`. Tuo organisaation, projektin ja mallin rajat OpenAI Platformista. Osa malleista jakaa kiintiön. [OpenAI:n käyttörajat](https://developers.openai.com/api/docs/guides/rate-limits) |
| `openrouter` | `default`, `free`, `credited_free`, `standard`, `business`, `enterprise`. Valitse maksuttomille mallivarianteille `free` tai `credited_free` tilin krediittihistorian mukaan. Molemmissa on yhteinen 20 RPM:n raja ja vastaavasti 50 tai 1 000 RPD:n raja. [OpenRouterin käyttörajat](https://openrouter.ai/pricing#usage-and-rate-limits) |
| `sambanova` | `free`, `developer`, `enterprise`. Free ja Developer sisältävät julkiset rajat malleille `gpt-oss-120b` ja `gemma-4-31B-it`. Developer-tason 20 miljoonan tokenin päiväbudjetti on tilin yhteinen. [SambaNovan käyttörajat](https://docs.sambanova.ai/docs/en/models/rate-limits) |
| `ollama`, `ollama-2` | Kummallakin ForgePathissa määritetyllä palvelimella on oma `local`-taso ja oma tiedosto. Rinnakkaisuus ja jonon koko riippuvat kyseisen Ollama-palvelimen asetuksista. [Ollaman palvelinasetukset](https://docs.ollama.com/faq#how-does-ollama-handle-concurrent-requests) |

Tuntematon raja näkyy Pythonissa arvona `None` ja JSONissa arvona `null`. Käytä tarjoajan konsolin arvoja, jos ne eroavat julkisista varaluvuista.

### Tarjoajakohtainen JSON

Tallenna yksi `<tarjoaja>.json`-tiedosto hakemistoon `~/.config/forgepath/limits/`. xAI:n tiedostonimi on `x-ai.json`. Lataaja hyväksyy myös aiemman `xai.json`-nimen ja molemmat tarjoajatunnukset. Alla oleva `ollama-2.json` kuvaa palvelinta, jonka rinnakkaisuus on määritetty kolmeksi. Käytä oman palvelimesi arvoja.

```json
{
  "schema_version": 1,
  "provider": "ollama-2",
  "default_tier": "local",
  "tiers": {
    "local": {
      "concurrent_requests": 3,
      "shared_limits": {
        "max_queued_requests": 64
      },
      "models": {},
      "model_overrides": {}
    }
  }
}
```

Tuetut rajakentät ovat `rps`, `rpm`, `rpd`, `tpm`, `tpd`, `ipm`, `audio_minutes_per_minute`, `audio_minutes_per_hour`, `audio_minutes_per_day`, `concurrent_requests`, `concurrent_sessions`, `max_queued_requests` ja `batch_enqueued_tokens`. Kentät `spend_usd_per_10_minutes` ja `monthly_billing_cap_usd` asetetaan tasolle. Valinnainen `updated_at` on aikavyöhykkeen sisältävä ISO 8601 -aikaleima. `notes` sisältää kuvailevaa tietoa.

## Mallien laatupisteet

Laatuhistoria tallentuu paikalliseen SQLite-tietokantaan, kun `[agent]`-asetuksissa on esimerkiksi `state_db = "auto"`. Arviointi seuraa reitittimen ja orkestroidun koodausajon tarkistamia ehdotuksia. Hyväksytty laatuhavainto edellyttää suoritettua automaattista tarkistusta. Sisältötarkistuksessa tai suoritetuissa testeissä hylätty ehdotus merkitään epäonnistuneeksi. Kiintiöohitukset, puuttuvat testityökalut ja verkko-ongelmat eivät kasvata laatuaineiston otosta. Tavallinen diff-ajo voi hyödyntää pisteitä. Onnistumiset kertyvät orkestroiduista ajoista, joissa Tester suorittaa tarkistukset.

```toml
[agent.model_quality]
mode = "shadow"
prune = false
min_samples = 20
min_pass_rate = 0.60
```

Varjotila kirjaa vertailun trace-lokiin ja säilyttää tavallisen reitityksen. Asetus `mode = "rank"` lisää laatupisteen live-reitityksen järjestykseen. `mode = "off"` poistaa laatuhistorian keruun ja vertailun. Eksplisiittinen roolivalinta sekä kyvykkyys-, saatavuus- ja kiintiötarkistukset ovat edelleen käytössä.

Laatuhistoria ryhmitellään tarjoajan, mallin, tehtäväluokan, `edit`/`diff`-tilan ja lähteen mukaan. Pisteet huomioivat viimeiset 90 päivää, painottavat tuoreita havaintoja ja vähentävät pisteitä korjauskierroksista ja kestosta. Saman mallin korjauskierrokset samassa ajossa muodostavat yhden otoksen. Ajo saa onnistumisen, jos vähintään yksi sen ehdotus läpäisee tarkistukset. Live-järjestyksessä benchmark-pistettä voidaan käyttää siihen asti, kunnes malli on saavuttanut live-otoksen vähimmäismäärän.

Mallin identiteetti tallennetaan tilastoihin, jotta mallipäivitys ei sekoita vanhaa ja uutta dataa. Paikallisille Ollama-moottoreille digest haetaan best-effort-tavalla `/api/show`-kutsulla (välimuisti/TTL). Muut paikalliset OpenAI-yhteensopivat moottorit (esim. `llama.cpp`, `vLLM`, `LM Studio`, `LocalAI`) käyttävät ainakin vastauksen `model`- ja `system_fingerprint`-tietoja, kun palvelin niitä palauttaa; digest-kenttää ei oleteta ilman moottorikohtaista lähdettä. Pilvipalveluissa tallennetaan saatavilla olevat `response_model`, `system_fingerprint` sekä URL:sta poimittu `deployment_id`/`api-version` (esim. Azure-tyylinen deployment-osoite). Identiteetin muuttuessa tilastorivi nollataan/eristetään uudelle identiteetille.

Karsinnan voi ottaa erikseen käyttöön `rank`-tilassa. Se koskee roolin tarjoajaketjua ja vaatii vähintään `min_samples` arvioitua live-ajoa samalla mallilla, tehtäväluokalla ja tilalla sekä alituksen tasoitetussa onnistumisasteessa. Jos karsinta poistaisi koko ketjun, ketju pidetään käytössä. Benchmarkissa laatupisteet eivät muuta ajojärjestystä.

```sh
FORGEPATH_TASK_CLASS=bug_fix forgepath "Korjaa virhe" --orchestrate --dry-run
forgepath providers quality --task-class bug_fix --mode diff --json
```

Ilman tehtäväluokkaa live-ajot kirjataan luokkaan `unclassified`, jossa karsinta on pois käytöstä. Raportti näyttää benchmark- ja live-tulokset erikseen. [Laajempi benchmark](../../benchmarks/demo-compare/README.md)

Pelkät live-rivit voi poimia JSON-raportista `jq`:lla:

```sh
forgepath providers quality --task-class bug_fix --mode diff --json \
  | jq '.quality | map(select(.source == "live"))'
```

JSON-komento palauttaa tilannekuvan SQLite-tietokannasta. Käyttöliittymä voi kutsua komentoa uudelleen ajon aikana ja suodattaa `quality`-taulukosta rivit, joiden `source` on `live`. Pisteet päivittyvät, kun uusi arvioitu ehdotus tallentuu. Tyhjä taulukko tarkoittaa, että valitulle tehtäväluokalle ja tilalle ei vielä ole suodatukseen sopivia havaintoja.
