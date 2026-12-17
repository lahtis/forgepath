# ForgePath – Provider Package & Blueprint Editor Development Plan

**Tila** · Suunnitelma

**Kohde** · ForgePathin ErrorParser, Rule Engine, Policy Engine, tarjoajakonfiguraatio ja Blueprint Editor

**Ehdotettu pakettiformaatti** · ForgePath Provider Package (`.fpp`)

**Periaatteet** · Deklaratiivinen data, modulaarinen rakenne ja Pythonin standardikirjasto

## Tavoite

Tarjoajien API-poikkeamat voidaan analysoida, simuloida, korjata, testata ja jakaa konfiguraationa silloin, kun yleinen skeema pystyy ilmaisemaan tarvittavan käytöksen. OpenAI-yhteensopivat rajapinnat voivat käyttää eri virhekoodeja, runkorakenteita ja palautumiskäytäntöjä.

Käsiteltäviä piirteitä ovat HTTP-status, sisäkkäiset JSON-objektit ja taulukot, HTTP 200 -virheet, otsakkeet, kiintiö- ja palautumisajat, tunnistautuminen, mallien saatavuus ja palautumispolitiikat. Hyväksytty konfiguraatio voidaan ottaa käyttöön seuraavassa ajossa.

## Arkkitehtuuri

```mermaid
flowchart LR
    API[Provider API] --> Parser[ErrorParser]
    Parser --> Rules[Rule Engine]
    Rules --> Policy[Policy Engine]
    Policy --> Runtime[ForgePath Runtime]
    Editor[Blueprint Editor] --> CLI[Python CLI]
    CLI --> Parser
    CLI --> Simulation[Simulator ja testiajo]
    CLI --> Packages[Provider Package Manager]
    Packages --> FPP["Provider Package (.fpp)"]
    Monitor[Live Monitor ja Replay] --> Simulation
```

ErrorParser poimii ja normalisoi tiedon. Rule Engine luokittelee virheen ja Policy Engine määrittää palautumisen. ForgePath Runtime vastaa reitityksestä ja suorituksesta. Python tarjoaa yhteisen toteutuksen. GTK4 ja egui käyttävät sitä CLI:n tai myöhemmin määriteltävän yhteisen rajapinnan kautta.

## Nykyinen toteutus

| Ominaisuus | Tila |
| --- | --- |
| Provider TOML, `schema_version` ja virhepohjan valinta | Toteutettu. |
| Objektikentät ja taulukkoindeksit virhepolitiikan parserissa | Toteutettu pistepoluilla kuten `error.code` ja `errors.0.code`. |
| Otsake ja kaksi erillistä runkokoodia | Toteutettu opt-in `X-Error-Code` -varalähde, `provider_code_fields` ja `provider_code_in`. |
| Virhesäännöt ja diagnostiikka | Ensimmäinen osuma, jäähypolitiikat, rajattu tekstiehtojen osumadiagnostiikka sekä verkottomat reititin- ja regressiotestit ovat käytössä. |
| GTK4- ja egui-editorit | Sääntöjen muokkaus ja simulaatio ovat käytössä. egui tallentaa policykohtaisen graafiasettelun. GTK4:llä on oma pysyvä simulaatiohistoria. |
| Live Monitor ja benchmark-tulokset | Ajoseuranta ja tallennettujen vertailutulosten tarkastelu ovat käytössä. Tapahtumasarjan toisto yhteisellä virhesimulaattorilla on suunnitelmassa. |
| Tyypitetty parseriprofiili | Toteutettu virhepohjan `[parse]`-taulussa. Profiili tukee tyypitettyjä polkuja, kenttäehtoja, 2xx-runkovirheitä ja valinnaista polkudiagnostiikkaa. |
| Yhteinen simulaatioarkisto ja datavetoiset editoripohjat | Suunnitelmassa. |
| FPP-tuonti, -vienti ja -asennus | Suunnitelmassa. |
| Yhteisön pakettirekisteri | Paikallisen paketinhallinnan jälkeinen vaihe. |

Toteutus hyödyntää nykyistä [parseria](../../src/forgepath/core/provider_error_policy.py), [sääntömoottoria](../../src/forgepath/core/error_rules.py), [GTK4:n Error Blueprintiä](../../src/forgepath/ui/gtk4/docs/fi/virhesaannot.md) ja [egui-editoria](../../src/forgepath/ui/egui/README.md).

## A · ErrorParserin yleistäminen

Nykyiset pistepolut säilyvät. Parseriprofiili käyttää tyypitettyjä polkusegmenttejä. Polku voi kulkea objektien ja taulukkojen läpi, ja skeema määrittää, miten kokonaisluku ja numeerinen merkkijono käsitellään objektissa ja taulukossa. Virheelliset polut, negatiiviset indeksit, boolean-indeksit ja rajojen ulkopuoliset indeksit käsitellään hallitusti. Kenttäehdot erottavat puuttuva arvo, JSON-null, tyhjä merkkijono, nolla ja `false`. Vanhojen ehtojen tulokset varmistetaan regressiotesteillä.

```toml
code_paths = [
    ["error", "code"],
    ["errors", 0, "code"],
    ["response", "error_code"],
    ["code"],
]
message_paths = [
    ["error", "message"],
    ["errors", 0, "message"],
    ["message"],
]
```

| Operaattori | Käyttö |
| --- | --- |
| `exists`, `not_exists` | Arvon löytyminen tai puuttuminen |
| `eq`, `ne`, `in`, `not_in` | Yhtäsuuruus ja joukkoon kuuluminen |
| `contains`, `starts_with`, `ends_with` | Sisältö ja merkkijonon alku tai loppu |
| `gt`, `gte`, `lt`, `lte` | Numeerinen vertailu |
| `is_null`, `is_empty`, `type_is` | Null-arvo, tyhjä arvo ja tietotyyppi |
| `regex` | Ehdollinen laajennus, jonka turvallisuus ja suoritusaikarajat arvioidaan ensin |

Ehtoryhmät `ALL`, `ANY` ja `NOT` kuuluvat myöhempään laajennukseen. Sääntöjen tietolähteitä ovat HTTP-status, JSON- tai tekstirunko, sallitut HTTP-otsakkeet, tarjoajan koodit, poikkeustiedot sekä rajattu tarjoaja-, malli- ja pyyntömetadata. `body_code`- ja `provider_code`-kentät säilyvät erillisinä sääntömoottorille.

Valinnainen polkudiagnostiikka näyttää valitut polut, koodin lähteen ja rajatun määrän ohitettuja polkuja. Trace kirjaa normalisoidun virheen ja sääntöosuman. Alla on esimerkki näistä kentistä, kun Cloudflare-vastaukselle käytetään tyypitettyä profiilia ja polkudiagnostiikka on kytketty päälle.

```json
{
  "provider": "cloudflare",
  "http_status": 429,
  "error_code": "DAILY_LIMIT_EXCEEDED",
  "meta": {
    "provider_code": "3036",
    "error_rule": "cf-daily-neurons-3036",
    "error_parser_paths": {
      "code_source": "body",
      "code": {"selected": ["errors", 0, "code"], "misses": []}
    }
  }
}
```

## B · Tarjoajakonfiguraatio

Nykyinen tarjoajan TOML toimii paketin pääkonfiguraationa. Alla on ehdotettu lisäys [Cohere-profiiliin](../../routers/cohere.toml). FPP-2 toteuttaa parseri- ja ohitustiedostojen viittaukset sekä tehokkaan sääntöjärjestyksen. Paketin metatiedot ja testitiedoston kytkentä kuuluvat paketointivaiheeseen. Paketin lisenssin päättää sen julkaisija.

```toml
[template_selection]
error_template = "builtin:openai-compatible"
parser_profile = "file:parser.toml"
error_overrides = "file:error-rules.toml"
test_cases = "file:test-cases.toml"

[package]
version = "1.0.0"
license = "MIT"
description = "Cohere provider configuration"
```

Ratkaisujärjestys on ytimen oletukset → `extends`-ketjun virhepohjat → valittu virhepohja ja erillinen parseriprofiili → paikallinen `error_overrides`. Korvaava sääntö säilyttää perityn säännön paikan, uudet säännöt arvioidaan ensin, ja `disable_rules` poistaa valitut perityt säännöt. Politiikka yhdistetään kentittäin. Komento `forgepath errors resolve` näyttää ratkaistut asetukset ja niiden alkuperän. Katso [käyttöohje ja viittausesimerkit](../fi/virhekoodit-ja-reititys.md#erillinen-parseriprofiili-ja-periytyvä-virhepohja).

## C · ForgePath Provider Package

FPP on UTF-8-nimiä käyttävä ZIP-arkisto, jonka konfiguraatio on TOMLia ja graafiasettelu JSONia. Paketti sisältää deklaratiivista dataa.

```text
cohere-1.0.0.fpp
├── cohere.toml                 # Pääkonfiguraatio
├── parser.toml                 # Valinnainen
├── error-rules.toml            # Valinnainen
├── error-rules.toml.layout.json # Valinnainen
├── test-cases.toml             # Valinnainen
├── models.toml                 # Valinnainen
├── checksums.json
├── README.md
└── LICENSE
```

Pienin paketti sisältää pääkonfiguraation ja pakolliset paketointimetatiedot. Ohjelmiston versio, TOML-skeeman versio, pakettiformaatin versio, paketin oma versio ja sääntömoottorin ominaisuusvaatimukset määritellään erikseen. Yhteensopiva pakettipäivitys voidaan asentaa nykyiseen ForgePath-versioon.

Tallennus sovitetaan nykyiseen XDG-rakenteeseen. Ehdotetussa rakenteessa asennetut tiedostot ja paikalliset muokkaukset pidetään erillään.

```text
~/.config/forgepath/
├── providers/
│   ├── cohere/
│   │   ├── cohere.toml
│   │   ├── parser.toml
│   │   └── error-rules.toml
│   └── cloudflare/
├── provider-overrides/
└── provider-packages/
    ├── installed/
    ├── staging/
    └── backups/
```

## D · Provider Package Manager

Ehdotettu Python-komponentti `provider_packages/` vastaa metatiedoista, arkiston käsittelystä, validoinnista, asetusten ratkaisemisesta, asennuksesta, viennistä ja turvallisuusrajoista. Rekisteriasiakas kuuluu myöhempään vaiheeseen. Alustavat CLI-komennot sovitetaan nykyiseen `providers`-komentoperheeseen.

```sh
forgepath providers pack cohere
forgepath providers inspect cohere-1.0.0.fpp
forgepath providers validate cohere-1.0.0.fpp
forgepath providers test cohere-1.0.0.fpp
forgepath providers install cohere-1.0.0.fpp
forgepath providers list
forgepath providers export cohere
forgepath providers remove cohere
forgepath providers rollback cohere
```

1. Tarkista arkiston polut, tiedostotyypit, tarkistussummat ja purkurajat.
2. Pura erilliseen väliaikaiseen hakemistoon. Validoi TOML, JSON ja ohjelmiston yhteensopivuus.
3. Ratkaise periytyvät asetukset ja suorita mukana toimitetut deklaratiiviset testit.
4. Näytä muutokset, erityisesti uudet verkkokohteet ja tunnistautumisviittaukset, ja pyydä käyttäjän hyväksyntä.
5. Asenna atomisesti, säilytä palautusversio ja ota hyväksytty konfiguraatio käyttöön seuraavassa ajossa.

Validoinnin, testin tai asennuksen epäonnistuessa käytössä oleva konfiguraatio säilyy.

## E · Blueprint Editor

Pakettinäkymä tarjoaa uuden paketin luonnin, tuonnin, validoinnin, testiajon, viennin ja asennuksen. Se näyttää tarjoajatunnuksen, version, yhteensopivuuden, pääkonfiguraation, parseriprofiilin, virhesäännöt, graafiasettelun ja testit sekä ratkaistujen asetusten alkuperän.

Parser Blueprint -näkymässä käyttäjä tarkastelee redaktoitua raakavastausta JSON-puuna, valitsee kentän ja esikatselee polun, tyypin, muunnoksen, virhe-ehdon, vaihtoehtoiset polut ja normalisoidun tuloksen. Näkymä näyttää ketjun vastauksesta poimittuun arvoon, sääntöosumaan ja palautumispolitiikkaan. Tallennettava tulos on deklaratiivinen konfiguraatio.

Rustin kovakoodattuja sääntöpohjia siirretään asteittain yhteiseen määrittelyyn. Python määrittää tuetut kentät, operaattorit ja validoinnin. GTK4 ja egui muodostavat kentät määrittelyn perusteella. Vapaa TOML-muokkaus säilyy.

```toml
schema_version = 1

[[template]]
id = "provider_error_code"
label = "Provider Error Code"
description = "Match a provider-specific error code"

[[template.field]]
key = "body_code"
type = "string"
required = true

[[template.field]]
key = "status"
type = "integer"
required = false
min = 100
max = 599

[[template.field]]
key = "provider"
type = "string"
required = false
```

## F · Simulaatio, replay ja analysointi

| Toiminto | Tavoite |
| --- | --- |
| Yksittäinen simulaatio, eräajo ja regressiotestit | Varmista parseritulos, sääntö, politiikka ja odotettu reitityspäätös. |
| Virheketjujen simulointi | Toista esimerkiksi A:n 429 ja jäähy, B:n 503 ja vaihto, sitten C:n 200. Käytä virtuaalista aikaa sekä tuotannon jäähy- ja kiintiötilasta eristettyä tilaa. |
| Konfiguraatiovertailu | Aja sama tapahtumasarja kahdella konfiguraatiolla. Raportoi läpäisy, tuntemattomat virheet, uusinnat, väärät jäähyt ja testivirheet. |
| Benchmark Replay ja Live Monitor | Käytä redaktoituja tallennettuja tapahtumia ja näytä uuden konfiguraation arvioitu vaikutus eristettynä. |
| Create Rule from Event | Luo tapahtumasta sääntö-, parseriprofiili- tai testiluonnos käyttäjän tarkistettavaksi. Aktivointi vaatii käyttäjän hyväksynnän. |
| Kattavuusanalyysi | Näytä päällekkäiset tai peittyneet säännöt, laajat ehdot, puuttuvat fallbackit, testaamattomat säännöt, käyttämättömät luokitukset sekä virheelliset tyypit, operaattorit ja viittaukset. Raportoi epävarmat tulkinnat varoituksina. |
| Yhteinen simulaatioarkisto | Tee arkistoinnista valinnainen ja käytä Pythonin `sqlite3`:a. |

Arkiston tietueeseen kuuluvat tunniste, ajankohta, tarjoaja ja malli, puhdistettu API-vastaus, parserin tulos ja profiili, osunut sääntö, politiikka, konfiguraation versio ja tarkistussumma, odotettu ja toteutunut tulos, testin onnistuminen ja virheketjun tunniste.

GTK4 ja egui käyttävät samaa `forgepath errors archive` -rajapintaa. Komento lukee JSON-pyynnön vakiosta ja palauttaa JSON-raportin. Oletustiedosto on `$XDG_DATA_HOME/forgepath/simulation-archive.sqlite` tai `~/.local/share/forgepath/simulation-archive.sqlite`. `--db` valitsee erillisen arkiston esimerkiksi testeihin.

- `record` vastaanottaa `rules`-säännöstön ja järjestetyn `events`-listan (1–100 tapahtumaa). Tapahtuma sisältää `input`-objektin sekä valinnaisen `expected`-objektin, jonka kentät ovat `rule_id`, `code` ja `cooldown`. Ajoon voi liittää `label`-nimen ja `version`-version.
- `list` palauttaa uusimmat ajot. `limit` ja `before` tukevat sivutusta.
- `replay` vastaanottaa ajon `id`:n. Se käyttää tallennettua säännöstöä ja ilmoittaa, vastaako tulos alkuperäistä tallennusta.
- `compare` vastaanottaa ajon `id`:n, uuden `rules`-säännöstön ja valinnaisen `version`-version. Raportti sisältää molempien säännöstöjen tarkistussummat, muuttuneet konfiguraatio-osiot ja tapahtumakohtaiset erot.

Tallennus ja toisto arvioivat puhdistetut normalisoidut syötteet erillään reitittimen ajonaikaisesta tilasta. Editorien painikkeet tallentavat yhden tapahtuman. CLI tukee järjestettyjä sarjoja. Valmiiden trace-tiedostojen tuonti on jatkotyö.

### Reitityksen virheketjut virtuaaliajassa

Aja `forgepath errors chain skenaario.json` tai valitse Blueprintin arkistonäkymästä **Aja reititysskenaario…** (egui **Run routing scenario…**). Skenaario käyttää samoja reitittimen virhesääntöjä, kiintiöotsakkeita, jäähyjä ja varapalvelun valintaa kuin tavallinen rooliketju. Virtuaalikello etenee vastausviiveillä, reitittimen odotuksilla ja kutsujen välillä määritetyillä aikasiirtymillä. Vakiosiementen ansiosta myös jäähyn satunnaisvaihtelu toistuu. Simulaatiossa on oma muistissa oleva reitittimen tila.

```json
{
  "cooldown_seconds": 10,
  "providers": {
    "a": {"responses": [{"status": 429, "headers": {"Retry-After": "5"}}, {"status": 200}]},
    "b": {"responses": [{"status": 503}]},
    "c": {"responses": [{"status": 200}, {"status": 200}]}
  },
  "chains": {"coder": ["a", "b", "c"]},
  "requests": [
    {"expect": {"provider": "c", "outcome": "success"}},
    {"advance_seconds": 2, "expect": {"provider": "c"}},
    {"advance_seconds": 3, "expect": {"provider": "a"}}
  ]
}
```

- `providers` määrittää kunkin tarjoajan vastausjonon. Tarjoajalle voi antaa `model`-tunnisteen ja ratkaistun `error_policy`-säännöstön JSON-objektina. Vastaus voi sisältää `elapsed_seconds`-viiveen, `headers`-otsakkeet ja 4xx- tai 5xx-virheen `body`-rungon. 2xx-vastaus edustaa onnistunutta mallivastausta. Tyhjentyvä vastausjono ilmoitetaan skenaariovirheenä.
- `chains` määrittää roolikohtaisen tarjoajajärjestyksen. `requests` sisältää kutsut järjestyksessä. Kutsun rooli on oletuksena `coder`. `expect` voi tarkistaa valitun tarjoajan ja tuloksen (`success`, `failed` tai `unavailable`).
- `rate_limits` voi asettaa `enabled`, `max_wait_seconds` ja `max_retries`. `epoch` on virtuaalinen Unix-alkuaika HTTP-päivämäärille, oletuksena 1.1.2026 UTC. Raportin ajat ovat sekunteja skenaarion alusta.

Raportti näyttää yritysjärjestyksen, normalisoidun virhekoodin, mahdollisen sääntöosuman, jäähyt, uusintaodotukset ja odotusten täyttymisen. Tämä skenaariomuoto kuvaa staattisia rooliketjuja ja otsakkeista tulkittuja kiintiöitä. Solmupoolit, dynaaminen mallihaku ja tuotantohistorian tuonti ovat erillisiä työnkulkuja.

## G · Pakettien tietoturva

| Riski | Hallinta |
| --- | --- |
| Arkiston polkujen ylitys, symboliset linkit ja suoritettava sisältö | Validoi arkiston jäsenet ennen purkua. Hyväksy ainoastaan sallitut tiedostotyypit ja kohdehakemistoon jäävät polut. |
| Purkamisen resurssikuorma | Rajaa koko, tiedostomäärä ja puretun aineiston koko. |
| Avainten vuoto ja verkkokohteen muuttuminen | Tarkista viennissä salaisuudet. Näytä `base_url`, `models_addr`, tunnistautumisotsakkeet ja muut verkkokohteet. Uusi kohde edellyttää erillistä hyväksyntää ennen salaisuuden välittämistä. |
| Virheelliset säännöt, toistuvat uusinnat ja kiintiörajojen sivuuttaminen | Validoi skeema, suorita testit ja säilytä paikalliset pakolliset ajo- ja kiintiörajat. |
| Vioittunut paketti tai epäonnistunut asennus | Tarkista SHA-256, asenna atomisesti ja säilytä palautusversio. Pidä paikalliset ohitukset erillään. |

Yhteisöpaketteja käsitellään epäluotettavana datana. SHA-256 varmentaa sisällön suhteessa annettuun tarkistussummaan. Julkaisijan todentaminen ja digitaaliset allekirjoitukset kuuluvat rekisterivaiheeseen.

## H · Yhteisön pakettirekisteri

Ensimmäinen verkkorekisteri voi olla Git-repositorio, jossa on `index.json`, versioidut `providers/<id>/<paketti>.fpp`-tiedostot, skeemat ja julkaisuohjeet. Indeksi ilmoittaa skeemaversion, tarjoajatunnuksen, nimen, pakettiversion ja -polun, SHA-256-tarkistussumman ja lisenssin. Ensimmäiset tarjoajaesimerkit ovat Cohere, Cloudflare, Mistral ja Groq.

Ehdotetut komennot ovat `forgepath providers search`, `install <id>`, `check-updates`, `update <id>` ja `update --all`. Tarkista ja näytä päivitykset ennen hyväksyntää. Useat rekisterilähteet ja paikallinen rekisteri voidaan lisätä myöhemmin.

## Riippuvuudet ja modulaarisuus

Python käyttää standardikirjastosta `zipfile`-, `tomllib`-, `json`-, `hashlib`-, `pathlib`-, `tempfile`-, `shutil`-, `sqlite3`-, `urllib.request`-, `datetime`-, `logging`- ja `os`-moduuleja. Mahdollisille säännöllisille lausekkeille arvioidaan `re` ja suoritusaikarajat. TOML-kirjoituksessa käytetään nykyistä kirjoitustoteutusta tai rajattua serialisointia.

Egui hyödyntää nykyisiä `eframe`-, `egui-snarl`-, `rfd`-, `serde`-, `serde_json`-, `toml`-, `toml_edit`- ja `tempfile`-riippuvuuksia soveltuvin osin. Pakettien purkaminen, tietokanta ja sääntötulkinta jäävät Pythonille.

Yleiskäyttöisen ErrorParserin, Rule Enginen, konfiguraatiovalidaattorin ja simulaattorin eriyttäminen voidaan arvioida myöhemmin ForgePathin, SHL:n, Siftcoden ja muiden REST-sovellusten käyttöön. Mahdollinen MIT-lisenssi arvioidaan erikseen tekijänoikeuksien ja riippuvuuksien perusteella. Ensimmäinen versio pitää rajapinnat selkeinä nykyisessä repossa.

## Toteutusjärjestys

| Vaihe | Työ | Hyväksyntä |
| --- | --- | --- |
| **FPP-1 · P0** | Yleinen parseriprofiili, tyypitetyt polut, puuttuvan ja null-arvon erottelu, operaattorit, diagnostiikka ja regressiot. | Nykyiset pistepolut ja virhepohjat läpäisevät testit, ja uudet ehdot voi ilmaista ilman tarjoajakohtaista Python-koodia. |
| **FPP-2 · P0** | Tiedostoviittaukset, periytyminen, prioriteetti, konfiguraation alkuperä ja validointi. | Ratkaistu konfiguraatio näyttää kunkin arvon lähteen ja tukee vanhoja tarjoajaprofiileja. |
| **FPP-3 · P1** | FPP-formaatti, pakkaus, turvallinen avaaminen, tarkastus, testaus, atominen asennus, vienti, varmuuskopio ja rollback. | Paketin voi jakaa, tarkistaa toisessa asennuksessa, ottaa käyttöön seuraavassa ajossa ja palauttaa. |
| **FPP-4 · P1** | Paketti- ja parserinäkymät, datavetoiset pohjat ja yhteinen Python-rajapinta. | Editorissa voi muokata ja simuloida uuden virheen, ajaa regression sekä tuoda ja viedä paketin. |
| **FPP-5 · P2** | Yhteinen arkisto, virheketjut, rinnakkainen konfiguraatiovertailu, replay, kattavuus ja tapahtumasta luotu luonnos. | Sama tapahtumasarja voidaan toistaa deterministisesti ja erot voidaan jäljittää sääntöön ja konfiguraatioversioon. |
| **FPP-6 · P3** | Rekisteri, julkaisuohjeet, haku, lataus, päivitykset ja julkaisijan todentaminen. | Paketin versio, lähde ja eheys voi tarkistaa ennen päivitystä. |
| **FPP-7 · P3** | Arvioi yhteisen kirjaston rajapinnat, riippuvuudet, lisenssit, testit ja integraatiot. | Päätös perustuu käyttötapauksiin ja siihen, että eriytetty osa säilyttää nykyiset regressiotestit. |

## Ensimmäisen kehitysversion hyväksyntä

- Uusi tarjoaja ja sen virhekäytös voidaan määrittää TOMLilla, myös silloin kun virhekoodi on JSON-taulukossa.
- Virheen voi tutkia Blueprint Editorissa ja uuden säännön voi varmentaa regressiotestillä.
- Määritykset voi pakata FPP-tiedostoksi, jakaa ja tarkastaa toisessa asennuksessa.
- Hyväksytty paketti voidaan asentaa seuraavaa ajoa varten ilman lähdekoodimuutosta.
- Epäonnistunut asennus säilyttää nykyisen konfiguraation, ja päivitys säilyttää paikalliset asetukset.
- Jaettava paketti sisältää vain avainviitteet ja sallittua konfiguraatiodataa.
- Nykyiset tarjoajakonfiguraatiot pysyvät yhteensopivina, ja Python-ydin toimii nykyisillä riippuvuuksilla.

Ensimmäinen kehitysversio kattaa paikallisen työnkulun virheen havaitsemisesta analyysiin, muokkaukseen, testaukseen, pakkaamiseen ja asennukseen. Verkkorekisteri, allekirjoitusinfrastruktuuri, automaattinen tekoälysääntöjen generointi ja mahdollinen erillinen kirjasto kuuluvat myöhempään arviointiin. Tavoitteena on, että käyttäjän testattu korjaus voidaan jakaa ilman uutta ForgePath-julkaisua aina, kun poikkeama mahtuu tuettuun skeemaan.
