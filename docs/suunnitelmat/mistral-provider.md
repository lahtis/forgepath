# Mistral AI:n provider-integraatio

Mistral Studion tekstimallit käyttävät nykyistä HTTP-sovitinta. Mistralin vastausten, virheiden ja kiintiöiden käsittely on toteutettu ja testattu simuloiduilla vastauksilla. Live-varmennus odottaa Studio-avainta. [Käyttöönotto ja live-testin komento](../fi/providerit/mistral.md)

## 1. Varmenna API-sopimus

- Käytä `GET /v1/models` mallin löytämiseen ja `POST /v1/chat/completions` tavalliseen tekstikutsuun. Säilytä nykyinen `base_url`-, `model`-, `api_key_env`- ja `timeout`-skeema sekä avaimen luku ympäristöstä. Aja ensimmäinen testi valinnaisena, yhdellä Studio-avaimella ja synteettisellä kehotteella. Kirjaa tarkka mallitunnus ja varmista vastaustekstin muoto nykyisellä pyyntöparametrien joukolla. [Mallit](https://docs.mistral.ai/api/endpoint/models) · [Chat](https://docs.mistral.ai/api/endpoint/chat)
- `core/providers/openai_compat.py` poimii Mistralin vastauksen `message.content`-listasta tekstiosat järjestyksessä. Merkkijonovastaus välitetään sellaisenaan. Testi kattaa myös listan, josta tekstiosat puuttuvat. [Vastausmuodot](https://docs.mistral.ai/inference/conversations/chat-completion)

## 2. Yhtenäistä virheiden normalisointi

- `core/errors/providers.py` määrittelee Mistralin virhesäännöt ja tunnistaa tarjoajan API-osoitteesta myös käyttäjän valitsemalla aliaksella. Sovittimen JSON-virheet ja reitittimen HTTP-virheet käyttävät samaa tunnistusta.
- Käsittele tavallinen Mistral-virheobjekti, sisäkkäinen `error`, `detail`-merkkijono ja `detail`-validointilista. Säilytä `provider_code` merkkijonona, myös silloin kun koodissa on Workflows-etuliite `WF_`. Hyväksy `raw_status_code` HTTP-statuksen lähteeksi vain dokumentoidussa virherakenteessa, kun arvo on kelvollinen HTTP-virhestatus. Säilytä kuljetuskerroksen todellinen HTTP-status diagnostiikassa. Käytä tuntemattomille alakoodeille tavallista HTTP-kartoitusta. [Virherakenteet](https://docs.mistral.ai/resources/error-glossary) · [Workflows-virhekoodit](https://docs.mistral.ai/studio/workflows/managing-workflows-in-production/error-codes)

| Mistralin koodi | Agentin koodi | Reititys |
| --- | --- | --- |
| `1000`, `1100`, `3800` | `SERVICE_UNAVAILABLE` | Tilapäinen häiriö, käytä nykyistä viivettä ja varapalvelua. |
| `3505`, `3801` | `SERVICE_UNAVAILABLE` | Kohdista kapasiteettihäiriö mallille ja kirjaa se erilleen asiakaskiintiöistä myös HTTP `429` -vastauksessa. |
| `1300` | `RATE_LIMIT_EXCEEDED` tai `QUOTA_EXCEEDED` | Lyhyt ikkuna voi sallia rajatun uusinnan. Otsakkeen ilmoittama nollakiintiö tai täyttynyt kuukausikiintiö ohjaa varapalveluun. |
| `2300`, `2301`, `2302`, `2303`, `2304`, `2308` | `QUOTA_EXCEEDED` | Käytä varapalvelua. Alakoodi kertoo kenen raja tai mikä laskutusvirhe esti pyynnön. |
| `1500` | `INVALID_REQUEST` | `1500` kattaa sekä virheellisen että puuttuvan mallitunnuksen. Tarkista tunnus mallilistalta ennen karanteenin harkitsemista. |
| `3051`, `3054` | `INVALID_REQUEST` | Raportoi kenttä- tai näytteenottoasetus. |
| `3059` | `REQUEST_TOO_LONG` | Raportoi kontekstirajan ylitys. |

Varmista, että `core/errors/classify.py`, `core/router.py`, pooli ja `core/trace_report.py` käyttävät normalisoitua luokkaa. Raportin HTTP `429` -määrä voi sisältää myös kapasiteettihäiriöt. Kiintiötapahtumien määrä perustuu virheluokkaan. [Mistralin virhesanasto](https://docs.mistral.ai/resources/error-glossary)

## 3. Mittaa kiintiöt ennen ennakoivaa reititystä

- Kerää onnistuneista vastauksista ja virheistä jo nykyisin poimitut `x-ratelimit-*`-otsakkeet ja `Retry-After`. Varmenna yhdellä onnistuneella live-pyynnöllä, mitkä otsakkeet malli ja työtila palauttavat. Käytä virhetilanteisiin avaimettomia, dokumentoituja tai anonymisoituja vasteita. Jos live-virhe osuu kohdalle luonnostaan, tallenna vain tarvittava metadata.
- `core/rate_limits.py` jäsentää vain yksikön ja ikkunan nimeävät otsakkeet. Esimerkiksi `x-ratelimit-limit-req-minute` kuvaa minuuttirajaa ja arvo `0` on tunnettu arvo. Epäselvä `X-RateLimit-Remaining` säilyy raakahavaintona. Puuttuvat arvot jäävät tuntemattomiksi ja `Retry-After` jäsennetään nykyisellä jäsentimellä. [Virhesanasto](https://docs.mistral.ai/resources/error-glossary) · [Tunnetut rajoitukset](https://docs.mistral.ai/resources/known-limitations)
- Kiintiö voi olla yhteinen organisaatiolle tai työtilalle. Nykyinen reitittimen kiintiöavain koostuu perusosoitteesta, mallista ja API-avaimen ympäristömuuttujan nimestä. Yhdistä havaintoja vain varmennetun yhteisen kiintiön perusteella. Viiveen ja uusintojen tulee mahtua nykyisiin odotus- ja ajobudjetteihin. Ohita pitkäksi aikaa estetty vaihtoehto reitityksessä, kun havaittu raja tai jäljellä oleva käyttövara perustelee sen.
- Käytä nykyisiä jäljitys- ja SQLite-rakenteita. Tarkista, että jäljityksestä voi yhdistää tarjoajan, mallin, HTTP-statuksen, alakoodin, virheluokan, kiintiöikkunan, viiveen, uusittavuuden ja mitatut tokenit. Säilytä vain tarvittavat otsakkeet ja metatiedot. Jätä avaimet, kehotteet ja vastaustekstit mittausaineiston ulkopuolelle. [Havainnointi ja auditointi](../fi/havainnointi-ja-audit.md)

## Hyväksymiskriteerit

- [ ] Mallilistaus, teksti, käyttöluvut ja toteutuneen HTTP 200 -vastauksen kiintiöotsakkeet on tarkistettu valinnaisessa live-ajossa. Puuttuvat otsakkeet on kirjattu havaintoina.
- [x] Offline-testit kattavat neljä virherakennetta, tuntemattoman alakoodin, tekstiosalistan ja kuljetusstatuksen säilymisen.
- [x] Reititystestit erottavat lyhyen `1300`-kiintiön, nollakiintiön, kuukausikiintiön, `402`-laskutusrajan ja `3505`/`3801`-kapasiteettihäiriön. Testit kattavat varapalvelun valinnan, `Retry-After`-viiveen ja uusintabudjetin.
- [x] Jäljitys- ja tilatietokantatestit osoittavat, että samanaikaiset kiintiöikkunat säilyvät ja kapasiteettihäiriö jää kiintiötilastoista pois.
- [x] Sama simuloitu HTTP 200 -vastaus testataan ennakoiva reititys pois päältä ja päällä. Reititys ohittaa täyttyneen minuuttikiintiön ennen seuraavaa kutsua, kun reititys on käytössä.
- [ ] Vertaa reititystä live-ajossa samalla mallilla ja kuormalla, kun käytettävät otsakkeet ja niiden saatavuus omalla työtilalla on varmennettu.
