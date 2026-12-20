# Projekti- ja palvelukohtaiset API-budjetit

Projekti voi sallia tietyn palvelun maksullisen API-reitin ja rajata siihen käytettävät tokenit. Ilmaisen reitin kutsut kertyvät omaan laskuriinsa. Molemmista näkyvät samassa näkymässä toteutunut käyttö, voimassa olevat rajat ja eston syy. Hintakatalogiin suunniteltu kytkentä käyttää [API-hintaseurantaa](pilvimallien-kayttotarkoitukset-ja-reititys.md#ml-price-4--pilvimallien-api-hintaseuranta).

## Maksullinen reitti

- **Lisää tokeneita** kasvattaa Forgepathissa projektille ja palvelulle kohdistettua tokenimäärää. Anna määrä ja halutessasi päiväys, voimassaoloaika ja selite, esimerkiksi ostotositteen viite. Lisäys tallennetaan omana tapahtumanaan. Virheellisen lisäyksen voi oikaista uudella tapahtumalla.
- Valitse jatkuva saldo tai jaksoittain uusiutuva tokenraja. Jaksollisessa vaihtoehdossa näytä alkamis- ja päättymisaika sekä seuraava nollautuminen. Rajaton maksullinen käyttö vaatii erillisen nimenomaisen asetuksen.
- Aloita yhteisestä syöte- ja vastaustokenien saldosta. Kirjaa syöte-, vastaus- ja mahdolliset välimuistitokenit erikseen, kun tarjoaja erittelee ne. Jätä optio erillisille syöte- ja vastausrajoille ilman että nykyiset saldot vaativat migraation.
- Valinnainen rahakatto on toinen raja tokenbudjetin rinnalla. Laske kustannusarvio mallin ja reitin syöte- ja vastaushinnasta. Säilytä valuutta ja hinnan lähde sekä tarkistusaika käytön yhteydessä. Puuttuva sovellettava hinta estää kutsun, jos rahakatto on käytössä. Pelkkä tokenraja voi toimia tuntemattomalla hinnalla, jolloin kulutus rahassa näkyy tuntemattomana.
- Forgepathin lisäys on paikallinen määräraha. Tarjoajan ostetut krediitit, laskutuksen tila ja tilin jäljellä oleva saldo ovat erillisiä tietoja. Jos saldotieto kirjataan käsin tai haetaan myöhemmin tarjoajalta, näytä lähde ja havaintoaika. Säilytä tarjoajan ilmoittama saldo sen omassa yksikössä.

## Ilmainen reitti

- Laske pyynnöt sekä syöte-, vastaus- ja kokonaistokenit. Näytä käyttö tarjoajan ilmoittaman minuutti-, päivä- tai muun kiintiöjakson mukaan, kun jakso tunnetaan. Tuntemattomalle rajalle näytä mitattu käyttö.
- Säilytä erillään projektin oma laskuri, tarjoajan julkaistu oletusraja ja mahdollinen tililtä tai vastausotsakkeesta havaittu raja. Näytä lähde ja havaintoaika. Tilitason havainto voi sisältää myös Forgepathin ulkopuolisia kutsuja.
- Käyttäjä voi asettaa oman ilmaisen reitin enimmäiskäytön. Ilmaiskaistan loppuminen odottaa rajan vapautumista tai siirtää kutsun sallittuun varareittiin. Maksullinen varareitti tarvitsee saman luvan ja budjetin kuin ensisijainen maksullinen reitti.
- Mallin ilmainen ja maksullinen reitti säilyvät erillisinä, vaikka mallitunnus olisi sama. Paikallinen reitti voi käyttää samaa token- ja pyyntöseurantaa omalla reittityypillään.

## Tallennusvaihtoehdot

| Tieto | Tallennus | Käyttö |
| --- | --- | --- |
| Palvelun käyttöoikeus, tokenraja tai jakso, valinnainen rahakatto | Projektin oma asetustiedosto | Näkyvä, käsin muokattava sääntö. Uuden projektin maksullinen käyttö avataan erikseen. |
| Tokenlisäykset ja oikaisut | Paikallinen SQLite, projektin ja palvelutilin mukaan | Pysyvä tapahtumahistoria. Jäljellä oleva saldo johdetaan lisäyksistä, vanhenemisista ja käytöstä. |
| Ilmainen ja maksullinen käyttö, keskeneräiset varaukset | Paikallinen SQLite samassa tietokannassa | Käyttö säilyy käynnistysten yli. Rinnakkaiset ajot tekevät varaukset transaktiona. |
| Tarjoajan kiintiö-, saldo- ja jäähyhavainto | Nykyinen reititystila sekä aikaleimattu havainto | Projektin käyttö voidaan näyttää erikseen jaetun tilin rajoista. |
| Vienti ja varmuuskopio | Asetusten TOML-vienti ja erillinen käyttöraportti CSV/JSON; täydellinen palautus SQLite-varmuuskopiosta | Raportin avaaminen tai asetusten tuonti ei lisää tokenia saldoon. Vientiin ei liitetä API-avaimia. |

Käytä pysyvää projektitunnusta, palvelu- tai yhteysprofiilin tunnusta ja reittityyppiä. Käyttötapahtumaan liitetään lisäksi malli, ajon ja yrityksen tunnisteet sekä aikaleima. Sama tarjoajatili voi palvella useita projekteja: kunkin projektin budjetti rajaa sen omaa käyttöä, ja tilin jaettu kiintiö rajoittaa kaikkia projekteja yhteisesti. Toteutuksessa arvioidaan nykyisen `StateDB`:n varaus- ja täsmäytysrajapintojen laajennus ennen uuden tietokannan harkintaa.

## Näytettävät tiedot

| Kenttä | Sisältö |
| --- | --- |
| **Käytössä** | Palvelu ja reitti sallittu, pois käytöstä tai käyttöoikeus tuntematon. |
| **Myönnetty ja jäljellä** | Lisätty tai jaksolle myönnetty määrä sekä käytettävissä oleva saldo. Ilmaiselle reitille näytetään tunnettu kiintiö. |
| **Käytetty** | Pyynnöt ja tokenit valitulla jaksolla. Syöte ja vastaus erikseen. |
| **Varattu** | Keskeneräisten kutsujen varaukset. Vähennä ne käytettävissä olevasta määrästä. |
| **Kulutus** | Rahamääräinen kustannusarvio valuutoittain, sekä lähde ja tieto siitä, perustuuko luku ilmoitettuun vai arvioituun tokenmäärään. Tarjoajan ilmoittama toteutunut maksu näkyy erikseen, jos se on saatavilla. |
| **Jäähy (cooldown)** | Jäähyn syy ja päättymisaika. Näytä erikseen pyyntökiintiö, samanaikaisuusraja, budjettiraja ja tarjoajan saldoeste. |
| **Seuraava yritys tai rajajakso** | Aikaisin tiedossa oleva yrityshetki, kiintiön nollautuminen tai budjetin uusiutuminen. Jos saldo vaatii lisäystä, näytä se. |
| **Viimeksi päivitetty** | Käytön ja hintojen tarkistusaika, lähde ja puuttuva tai vanhentunut tieto. |

Avaa erillinen ikkuna kohdasta **Pilvimallien valinta-apu → API-budjetit ja käyttö**. Näytä projektin yhteenveto ja palvelukohtaiset ilmaiset ja maksulliset rivit. GTK4:n Ajohistoria näyttää jokaisen yrityksen valinnan tai ohituksen syyn. Näytä lähestyvän rajan varoitus myös silloin, kun käyttö on vielä sallittu.

## Kutsun elinkaari

1. Reititin tarkistaa reitin käyttöluvan, projektin budjetin sekä palvelutilin tunnetut kiintiöt ja jäähyn. Sama tarkistus tehdään jokaiselle varamallille.
2. Ennen lähetystä varataan arvioitu syöte ja kutsulle sallittu vastausmäärä. Rahakattoa varten varataan lisäksi kustannusarvio. Rinnakkaiset prosessit varaavat samasta SQLite-tilasta.
3. Vastauksesta kirjataan toteutuneet tokenit, kun ne ilmoitetaan, ja ylimääräinen varaus vapautetaan. Lähettämättä jääneen pyynnön varaus vapautetaan. Epävarman tai puuttuvan käyttötiedon kohdalla säilytetään näkyvä arvio, kunnes tapahtuma voidaan täsmäyttää. Pelkkä epäonnistunut HTTP-kutsu ei osoita veloituksen määrää.
4. Sama yritys täsmäytetään vain kerran myös ajon uudelleenkäynnistyksen jälkeen. Jos toteutunut käyttö ylittää varauksen, kirjataan todellinen määrä ja pysäytetään seuraava maksullinen kutsu, kunnes budjetti riittää. Käyttäjä näkee ylityksen.

## Toteutusjärjestys ja hyväksyntä

1. **API-BUDGET-1 – Tallennus.** Lisää projekti–palvelu–reitti-säännöt, tokenlisäykset ja käyttötapahtumat. Kahden projektin saldot pysyvät erillään myös käynnistyksen jälkeen. Oikaisu, jakson vaihto ja saldojen uudelleenlaskenta ovat toistettavia.
2. **API-BUDGET-2 – Reititys ja täsmäytys.** Toteuta ilmaiset laskurit ja maksullisen reitin varaus, täsmäytys sekä ohitussyy. Verkoton testi kattaa kaksi rinnakkaista ajoa, maksullisen varamallin eston, ilmaisen kiintiön vapautumisen, lähettämättä jääneen kutsun ja puuttuvan käyttötiedon.
3. **API-BUDGET-3 – GTK4 ja raportit.** Lisää tokenien kirjaus, yllä kuvatut kentät, Ajohistorian ohitussyy ja paikallinen raporttivienti. Varmenna, että saldon lisäys ja ilmaisreitin laskuri näkyvät oikein ikkunan tai ohjelman uudelleenavauksen jälkeen.

## Toteutettu tallennusrajapinta

Projektin Forgepath-konfiguraatioon voi tallentaa pysyvän budjettitunnuksen ja palvelujen reittisäännöt. Alla `example-provider` on palvelu- tai yhteysprofiilin tunniste ja jakson alku on Unix-aikaleima sekunteina.

```toml
[api_budgets]
project_id = "oma-projekti"

[api_budgets.services.example-provider.paid]
enabled = true
mode = "balance"

[api_budgets.services.example-provider.free]
enabled = true
mode = "period"
period_start = 1797724800
period_seconds = 86400
token_limit = 100000
```

`StateDB.api_budgets` käyttää nykyistä SQLite-tietokantaa. Rajapinnan `allocate`, `correct` ja `record_usage` tallentavat tapahtuman omalla tunnisteellaan. `summary` laskee käytön ja jäljellä olevan tokenmäärän uudelleen valitulle ajanhetkelle. Vanheneva saldo käytetään ensin. Käytössä olevan lisäyksen oikaisu voi aiheuttaa näkyvän alijäämän. Tuntemattomasta käytöstä jää erillinen epävarman kutsun laskuri. API-BUDGET-2 kytkee reitityksen ja varaukset seuraavasti. API-BUDGET-3 käyttää tätä kirjanpitoa GTK4:n erillisessä budjetti-ikkunassa.

## Toteutettu reitityskytkentä

Kun `api_budgets.project_id` asetetaan, Forgepath kirjaa myös ilmaiset ja paikalliset kutsut. Maksullinen reitti edellyttää käyttölupaa ja budjettisääntöä. Reitti määräytyy päätepisteen `tier`-arvosta (`free`, `paid` tai `local`). Sääntö etsitään ensin määritetyn poolisolmun tunnisteella, muutoin tarjoajan tunnisteella. SQLite-tila tarvitaan budjetoidussa ajossa.

Ennen lähetystä varataan tokenit. Lähettämättä jäänyt kutsu vapauttaa varauksen. Puuttuva käyttöluku kirjataan arvioituna. Keskeytyneestä prosessista jäänyt avoin varaus näkyy `StateDB.api_budgets.pending`-kyselyssä. Sen voi täsmäyttää samalla `settle`-rajapinnalla. Avoin varaus lasketaan mukaan käytettävissä olevaan saldoon. Budjettiohitus kirjataan `provider_api_budget_skip`-tapahtumana. Jakson vaihtuessa reititin voi yrittää uudelleen nykyisen kiintiöpolitiikan odotus- ja uusintarajoissa.

Rahakatto käyttää tällä hetkellä projektissa annettua mallikohtaista hintaa. Hinnat ovat valuutan pienimpiä yksiköitä miljoonaa tokenia kohti. Esimerkin arvot ovat havainnollistavia.

```toml
[api_budgets.services.example-provider.paid]
enabled = true
mode = "balance"
money_limit_minor = 400
currency = "USD"

[api_budgets.services.example-provider.paid.prices."example-model"]
input_minor_per_million = 25
output_minor_per_million = 100
source = "Tarjoajan hinnasto, tarkistettu 2026-12-20"
```

Varaukseen tallennetaan käytetty hintaversio. Maksullinen kutsu estyy, jos rahakatto on käytössä ja sovellettava hinta tai jakson aiempi kustannustieto puuttuu. Automaattinen hintakatalogin kytkentä on jatkotyö. Budjetti-ikkuna näyttää arvioidun kustannuksen valuutan pienimmissä yksiköissä, käytössä tallennetut hintalähteet ja hinnattomien pyyntöjen määrän.

## GTK4:n käyttöönotto

Valitse projekti pääikkunassa ja avaa **Pilvimallien valinta-apu → API-budjetit ja käyttö**. Ikkuna käyttää samaa konfiguraation ja SQLite-tilan valintaa kuin GTK4:n suunnitelma-ajo. Aseta projektin TOML-tiedostoon `api_budgets.project_id` ja pidä `agent.state_db` käytössä. Aseta valinnaiset palvelu- ja reittisäännöt samaan TOML-tiedostoon.

Valitse palvelu ja reitti. Käytössä olevan maksullisen `balance`-reitin lisäys kirjataan heti paikalliseen saldoon. Valinnainen vanhenemispäivä tarkoittaa kyseisen päivän alkua UTC-ajassa. Päivitä-painike lukee ajan tasalla olevan käyttötilin. Ikkunassa näkyvät reitille kohdistettavat tallennetut malli- ja solmujäähyt. Tarjoajatilin yhteiset kiintiöohitukset näkyvät Ajohistoriassa, kun ajo havaitsee ne. JSON-vienti sisältää valitun projektin kaikki raportoidut reitit.

Komentorivillä saman raportin saa komennolla `forgepath api-budgets report --repo POLKU --config ASETUKSET`. Raportti sisältää yhteenvedon. Täydellinen varmuuskopio tehdään SQLite-tietokannasta.
