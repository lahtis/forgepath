# Pilvimallien käyttötarkoitukset, hintatasot ja projektikohtainen reititys

Tavoite on käyttää mallien tunnettua soveltuvuutta ja projektin omia vaatimuksia jo ennen mallikutsua. Forgepath valitsee tehtävälle sopivan mallin projektissa käytössä olevista tarjoajista. Sama valinta tehdään myös varamalleille, jotta ajo ei kuluta yrityksiä malleihin, joiden tiedetään olevan vääränlaisia tehtävään.

GTK4:n **Pilvimallien valinta-apu** toimii lähtökohtana. Sen SQLite-tietokanta `~/.config/forgepath/data/help.sql` sisältää tarjoajat, mallit ja mallikohtaiset tagit. Mallin tunniste on tarjoajan tunnuksen ja tarjoajan oman mallitunnuksen yhdistelmä. Projektin käytössä olevat tarjoajat, roolit ja varaketjut tulevat projektiasetuksista.

## ML-CATALOG-1 — Käyttötarkoitukset ja hintatasot

- Täsmennä käyttötarkoitustagit ja Forgepath-rooleihin sopivuus. Esimerkkejä ovat koodaus, arkkitehtuuri, testaus, turvallisuustarkastus ja luokittelu. Säilytä tagien englanninkieliset tunnisteet ja käännettävät näyttönimet.
- Tallenna mallin tarjoajakohtainen saatavuus. Mallilla voi olla ilmainen taso, maksullinen taso, molemmat tai tuntematon saatavuus. Ilmaistason olemassaolo ja sen saatavuus käyttäjän tilille ovat eri tietoja. Tarkat hinnat ja hinnoitteluhistoria jäävät myöhemmäksi.
- Tallenna tiedon lähde ja tarkistuspäivä. Käyttäjän merkintä, tarjoajan dokumentaatio ja toteutuneen ajon havainto pitää voida tunnistaa erikseen. Tekoälyn arvio voidaan ottaa talteen käyttäjän vahvistamana merkintänä.
- Näytä valinta-avussa käyttötarkoitus, hintatasot ja tietojen lähde. Haku voi rajata käyttötarkoituksen ja hintatason perusteella. Säilytä vanhat tagit tietokannan päivityksessä ja käsittele puuttuvat hintatiedot tuntemattomina.

Hyväksyntä. Sama mallitunnus voi olla yhdellä tarjoajalla ilmainen ja toisella maksullinen. Yhdelle tarjoajan mallille voi merkitä molemmat tasot, ja vanhat merkinnät näkyvät edelleen.

## ML-ROUTE-2 — Projektin asetuksiin perustuva reititys

- Lisää projektille valinta, käyttääkö reititys katalogitietoja. Projekti voi rajata käytössä olevat tarjoajat, roolit, vaaditut ominaisuudet ja sallitut hintatasot. Nykyinen rooliketju toimii lähtökohtana ja tasatilanteiden järjestyksenä.
- Rajaa ehdokkaat ensin projektin pakollisilla ehdoilla. Käytä sen jälkeen käyttötarkoitusta ja roolisopivuutta ehdokkaiden järjestämiseen. Vahvistettu yhteensopimattomuus sulkee mallin pois. Puuttuva soveltuvuustieto sallii mallin varavaihtoehtona. Tiukassa ilmaistilan rajauksessa tuntematon hintataso ei riitä.
- Rajaa sekä ensisijainen malli että varamallit samoilla pakollisilla ehdoilla. Jos yhdellä mallilla on molemmat hintatasot, tiukka rajaus edellyttää, että juuri ilmainen reitti voidaan valita. Kiintiöiden, jäähyjen ja kontekstibudjetin tarkistukset säilyvät ajossa.
- Kirjaa Ajohistoriaan valinnan, ohituksen ja varamalliin vaihdon syy. Jos hyväksyttävää mallia ei löydy, kerro, mikä projektin ehto esti valinnan.

Hyväksyntä. Projektin ilmaiseen Coder-reittiin valitaan koodaukseen sopiva, projektissa käytössä oleva ilmainen malli. Maksulliset ja vahvistetusti yhteensopimattomat mallit ohitetaan myös varaketjussa. Tuntemattomasta soveltuvuustiedosta voi jäädä varavaihtoehto, jos mallin tiedetään täyttävän pakolliset ehdot. Ominaisuuden ollessa pois käytöstä nykyinen reititys toimii ennallaan.

## ML-SHARE-3 — Jakaminen myöhemmin

Suunnittele erillinen vienti ja tuonti tarjoaja- ja mallitunnisteille, käyttötarkoituksille, hintatasoille ja tiedon lähteille. Jaettavaan aineistoon ei sisälly projektiasetuksia, tilikohtaisia rajoja tai tunnistetietoja. Käyttäjä näkee ja hyväksyy tuotavat muutokset ennen kuin ne yhdistetään paikalliseen tietokantaan. Jakaminen etenee vasta, kun mallikatalogin ja reitityksen tietotarpeet ovat vakiintuneet.
