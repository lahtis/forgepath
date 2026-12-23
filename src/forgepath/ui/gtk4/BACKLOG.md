# GTK4 UI – backlog

- **GTK-STARTUP-LOG** Poista työpöydän vanha atk-bridge-moduulimerkintä Forgepathin GTK4-prosessista ennen GTK:n alustusta. Ajovarmennusta ei tehty pyynnöstä.

- [x] **API-BUDGET-3** Avaa projektin API-budjetit ja käyttö Pilvimallien valinta-avun omasta kohdasta erilliseen ikkunaan.
  - Riippuvuudet. API-BUDGET-1, API-BUDGET-2, GTK-CLOUD-MODEL-HELP ja Ajohistoria (valmiita).
  - Ikkuna näyttää reittikohtaisen käytön, varaukset ja saldon. Maksulliseen jatkuvaan saldoon voi kirjata paikallisen tokenlisäyksen. Raportin voi tallentaa JSON-tiedostoon.

- [x] **ML-PRICE-4** Varmenna julkiset hintalähteet ja näytä vertailussa reittikohtainen lähde ja tarkistusaika.
  - Riippuvuudet. GTK-CLOUD-MODEL-HELP ja tarjoajien julkiset hintalähteet (valmis).
- **GTK-CLOUD-MODEL-HELP** Avaa pilvimallien valinta-apu päävalikosta. Kukin sivu ja kysymys koskee yhtä palvelua. Ikkunan yläreunan mallitunnushaku suodattaa myös mallirivit. Haku voidaan rajata valitun projektin aktiivisiin palveluihin. Projektin tarjoajavalinnat luetaan uudelleen valinta-avun avautuessa. SQLite säilyttää tarjoajat, mallit ja tagit omissa tauluissaan. Myös tagittomat mallit säilyvät. Vain merkityt mallit rajaa näkymän valitun projektin tarjoajiin. Mallirivin valinta tallentuu valitun projektin TOML-tiedostoon Tallenna-painikkeella. Toteuta käyttää mallivaihdossa tarjoajakohtaista ehdokaslistaa (ML-SWITCH-1). Rooliruutu käyttää tietokannassa tarjoaja–malli-avainta. Sivutus on mallilistan alla. Malliluettelot säilyvät välimuistissa, ja GTK4 rakentaa rivit näkyvälle alueelle vierityksen mukaan. Vasemman sivupaneelin painikkeet vaihtavat mallivalinnan ja hintaseurantasivun välillä. Ilmaiset ja maksulliset API-reitit näkyvät eri välilehdillä ja rinnakkain yhdessä Vertailu-taulukossa, jonka ensimmäinen sarake on tarjoaja. Mallin nimi ja tunnus näkyvät vierekkäin omissa sarakkeissaan. Leveää vertailutaulukkoa voi vierittää vaakasuunnassa. Haku suodattaa tarjoajan nimellä, mallin nimellä ja mallitunnuksella. Syötehinta-otsikko järjestää maksulliset halvimmasta alkaen. Tuntematon käyttöraja merkitään viivalla. Automaattiset hintatagit näyttävät syöte- ja vastaushinnan sijoituksen kaikkien tarjoajien maksullisiin hintoihin nähden. Samat värit ja tagit näkyvät pilvimallien valinta-avussa. Syöte- ja vastaushinnan tageilla voi suodattaa mallilistaa erikseen tai yhdessä. Hintatagien näyttönimet on käännetty suomeksi ja englanniksi. Hintatuonti tallentaa ilmaiset ja maksulliset reitit automaattisina tageina erillään käyttäjän merkinnöistä. Hintatagit näkyvät mallirivillä ja valittuina Muokkaa tageja -ikkunassa. Taulukon voi järjestää kaikkien tarjoajien halvimpien reittien mukaan tai rajata maksullisiin ja järjestää syöte- tai vastaushinnalla. SQLite säilyttää maksullisten hintojen muutokset. Vain tallennetun hintamuutoksen sisältävän mallin tarjoajan nimen vieressä oleva hintahistoriapainike avaa rivin mallin hintahistorian omaan suljettavaan ikkunaan. Syöte- ja vastaushinnan muutossarakkeissa näkyvät suuntanuolet ja prosentit. Hinnan lasku on vihreä ja nousu punainen. Hintatekstin siistimisen merkkiliteraalivirhe korjattu. Voimassa olevat hinnat, tulevat hinnat, voimaantulopäivät ja hinnoitteluehdot näytetään erillisissä sarakkeissa. Kaikkien tarjoajien mallirivit ja hintatiedot esitetään ilman rivitystä. Leveät hintataulukot vierittyvät vaakasuunnassa. Molemmat luetaan SQLite-välimuistista ja päivitetään taustalla. Ilmaisten reittien taulukossa mallin nimi, mallitunnus ja käyttörajat näkyvät omissa sarakkeissaan. Maksullisissa reiteissä on erilliset syöte- ja vastaushintasarakkeet. Mallirivi näyttää samasta välimuistista hintatason ja maksulliset tokenhinnat. Valinta-avun pääikkunan voi suurentaa. Mallikohtaiset lisätagit ja roolit tallennetaan valinta-avun pääikkunasta SQLite-tietokantaan englanninkielisillä tunnisteilla. Mukana ovat turvallisuustarkastus ja auditoinnin tagit. Mallirivin Gemini-kysymys sisältää kaikki tarjolla olevat roolit ja lisätagit sekä mallin omat merkinnät. Roolit valitaan tagi-ikkunassa ja näytetään mallirivillä pieninä tageina.
  - Riippuvuus. Projektin tarjoajavalinnat ja palvelukatalogin mallit (valmis).

- [x] **GTK-CLOUD-METADATA-1** Varmenna pilvimallien automaattiset ominaisuustagit GTK4:n valinta-avussa.
  - Riippuvuudet. GTK-CLOUD-MODEL-HELP:n mallitietokanta (valmis) ja julkiset mallikatalogit (ajonaikainen edellytys).
  - Toteutettu Models.dev-, OpenRouter-, Gemini API- ja Hugging Face -taustatuonti, SQLite-välimuisti, haku ja lukitut tagit muokkausikkunassa. Varmennettu 2026-12-23 GTK4-ikkunasta oikeilla Models.dev-, OpenRouter-, Gemini API- ja Hugging Face -vastauksilla. [Testi ja lähdekohtaiset osumat](docs/fi/kehitys.md#pilvimallien-katalogilähteiden-varmennus). Tietokantapolun omistajuusvirhe korjattu GTK4:n hintanäkymän käsittelijässä. Sivunvaihto käyttää valmiita SQLite-pohjaisia hakutuloksia. Hintojen ja tagien taustapäivitykset säilyttävät näkyvän tarjoajasivun, kun se yhä täsmää suodattimiin. GTK4 rakentaa mallirivejä näkyvälle alueelle vierityksen mukaan, myös suurella tarjoajasivulla. Tagit luetaan avattaessa SQLite-välimuistista. Katalogin ja tagien taustatuonti käynnistyy vain Päivitä-painikkeesta. Uuden mallin tagit käsitellään mallikohtaisesti ilman koko katalogin uudelleenhakua. Haku käyttää välimuistissa olevia tagien käännöksiä. Valinta-apu suodattaa erikseen ilmaisen reitin sisältävät, vain maksulliset sekä tuntemattoman hintatason mallit. Mallitunnuksen erillinen free-loppumerkintä tallentuu automaattiseksi ilmaistagiksi. Ilmaisen reitin valinta poistaa vain maksullisen rajauksen. Ilmaisessa näkymässä mallirivi piilottaa maksulliset hinnat. Ilmainen reitti näkyy Ilmainen-tagina ilman erillistä reittitekstiä. Saman mallitunnuksen puuttuvat tagit täydentyvät eri tarjoajien välillä. Hintataso ja kustannustagit pysyvät tarjoajakohtaisina. OpenRouterin :free-variantin ilmaistagi kuuluu variantin omalle riville. Maksullinen-tagi edellyttää kyseisen tarjoajan mallille tallennettua maksullista reittiä. Perusmalli sekä :free- ja -free-variantit täydentävät puuttuvat muut tagit ja roolit toisiltaan.
  - Katalogin API-avaimet luetaan yhteisellä avainlukijalla. Pisteelliset arvot on katettu testillä.

- [x] **GTK-CLOUD-REFRESH-SCOPE-1** Kytke Päivitä pilvimallit -ikkunan ilmainen-, maksullinen- ja tuntematon-valinnat päivityksen rajaukseen.
  - Riippuvuudet. Nykyinen päivitysikkuna ja erilliset tagi- ja hintapäivitykset (valmiita).
  - Valitut hintatasot rajaavat sekä katalogi- ja tagipäivityksen että hintakirjaukset. Varmennettu GTK4-ikkunasta Xvfb:llä ja paikallisilla tarjoajavastauksilla. Julkisten lähteiden ajovarmennus on kirjattu tehtävään GTK-CLOUD-METADATA-1.

Tämä backlog koskee vain Forgepathin GTK4/Libadwaita-käyttöliittymää (`src/forgepath/ui/gtk4/`).
Python CLI/core -backlog on repojuuressa: `../../../BACKLOG.md`.

- [x] **GTK-FPP-5-CHAIN** Aja virtuaaliajan reititysskenaario Blueprintin arkistoriviltä.
  - Riippuvuudet. GTK-FPP-5-ARCHIVE ja Pythonin `errors chain` (valmis).
- [x] **GTK-FPP-5-ARCHIVE** Lisää Blueprintiin yhteisen simulaatioarkiston tallennus, toisto ja vertailu.
  - Riippuvuudet. Pythonin simulaatioarkiston CLI ja nykyinen Blueprint-simulaatio (valmis).
- [x] **GTK-FPP-4** Avaa tarjoajapaketti reititineditorissa ja näytä paketin tiedostot, validointi, testit ja parseriprofiili.
  - Riippuvuudet. FPP-3 ja Pythonin pakettiraportti (valmis, ajonaikainen edellytys).
  - Paketin säännöt voi tuoda Blueprintiin ja viedä takaisin uuteen pakettiin regressiotapauksineen.
- [x] **GTK-OPEN-EGUI** Avaa pilvi- tai paikallispalvelun TOML-virhetiedosto suoraan egui-editoriin.
  - Riippuvuudet. GTK-SETTINGS-EGUI ja egui-editorin käynnistys tiedostopolulla (valmis).
- [x] **GTK-LIMITS-2** Lisää Mallirajoihin mallin vastausvaraukset rooleittain ja Ajohistoriaan toteutuneet budjetit sekä niiden lähteet.
  - Riippuvuudet. GTK-LIMITS-1:n asetusten tallennus ja Pythonin CTX-ROLE-1 (valmis).
  - Vastausvarausrivit käyttävät kontekstirivin asettelua. Otsikko täyttää vapaan tilan ja numerokenttä pysyy oikeassa reunassa.
  - Roolikohtaiset vastausvaraukset näkyvät suoraan mallin kehyksessä. Samanlainen **Manuaalinen**-valinta ottaa oman arvon käyttöön konteksti-ikkunalle ja kullekin roolille. Numerokenttä lukee manuaalisen arvon tarjoaja–malli–rooli-avaimella. Kun valinta on pois päältä, kentässä näkyy aina 0. Vastausvaraukset ja konteksti-ikkunoiden ylikirjoitukset tallennetaan projektin asetuksiin, joista GTK4 lisää ne Pythonin ajokohtaiseen TOML-tiedostoon. Manuaalinen malliraja on syötebudjetti. Ajo lisää vastausvarauksen siihen ja käyttää summaa Ollaman `num_ctx`-arvona.
- [x] **GTK-LIMITS-1** Säilytä Mallirajat-ikkunan muokkaukset suodatuksessa ja sivunvaihdossa sekä näytä tallennetut kontekstirajat uudelleen avattaessa.
  - Riippuvuudet. Nykyinen GTK4:n mallikohtaisten kontekstirajojen tallennus (valmis).
- [x] **GTK-SETTINGS-EGUI** Lisää Ohjelman asetuksiin egui-editorin ohjelmatiedoston polku ja tiedostonvalitsin.
  - Riippuvuudet. Nykyinen GTK4:n ohjelma-asetusten näkymä ja tallennus (valmis).
- [x] **GTK-SETTINGS-1** Sijoita Ohjelman asetuksissa kentän otsikko ja säätimet samalle riville. Lisää riviväli ja varmista käännös molemmilla GUI-ominaisuuden valinnoilla.
  - Riippuvuudet. Nykyinen GTK4:n ohjelma-asetusten näkymä ja Cargo-ominaisuus `gui` (valmis).
- [x] **GTK-SETTINGS-2** Asettele Projektin asetusten Yleiset-, Mallit ja palvelut- sekä Turvallisuus-välilehtien kentät otsikoiden viereen ja lisää asetusrivien väliä.
  - Riippuvuudet. Nykyiset GTK4-projektiasetukset ja ohjelma-asetusten riviasettelu (valmis).
  - Tallennus ja uudelleenavaus varmennettu käynnissä olevassa GTK4-ikkunassa virtuaalinäytöllä. Yleiset-välilehdellä säilyivät projektin nimi ja tietokantapolku, Mallit ja palvelut -välilehdellä poolisolmun Coder-rooli ja varasolmuvalinta sekä Turvallisuus-välilehdellä Prompt Guardin käyttöönotto, mallihakemisto ja verkkohakutulosten suodatustila.
  - Otsikoiden ja kenttien rivitys varmennettu 480 pikselin GTK4-ikkunassa kaikilla kolmella välilehdellä, myös palveluiden Paikalliset- ja Käytössä-näkymissä.
- [x] **GTK-PG-3** Lisää Prompt Guardin 22M- ja 86M-malleille erillinen latausikkuna sekä RAM- ja CPU-pohjainen suositus.
  - Riippuvuudet. GTK-PG-1:n mallihakemistovalinta, yhteinen latauksen tilatyyppi ja Pythonin Transformers-luokitin (valmis). Hugging Face CLI ja mallien käyttöoikeus (ajonaikainen edellytys).
  - Mallisuositus, lataus ja käyttöön valinta varmennettu GTK4-ikkunassa eristetyllä `hf`-testiohjelmalla. Metan mallilataus edellyttää käyttäjän mallikohtaista käyttöoikeutta.
- [x] **GTK-PG-1** Lisää Turvallisuus-välilehdelle projektikohtainen Prompt Guard -valinta ja paikallinen mallihakemisto.
  - Riippuvuudet. Pythonin PG-2-varoitukset ja `[prompt_guard]`-asetukset (valmis, ajonaikainen edellytys).
  - Varmennettu käynnissä olevassa GTK4-ikkunassa virtuaalinäytöllä. Päälle/pois-valinta säilyi tallennuksen ja asetusten uudelleenavaamisen jälkeen. Samalla syötteellä GTK4:stä käynnistetty Ollama-toteutusajo antoi varoituksen 86M-luokittimen ollessa käytössä. Pois-tilassa varoitusta ei tullut. Molemmat koeajot tuottivat vastauksen.
- [x] **GTK-PG-2** Lisää Turvallisuus-välilehdelle verkkohakutulosten varoitus- ja suodatustila. Varoitus on oletus.
  - Riippuvuudet. GTK-PG-1:n projektiasetukset (valmis). Pythonin PG-3-suodatus ja `[prompt_guard].web_mode` (valmis, ajonaikainen edellytys).
  - Varmennettu GTK4-ikkunassa virtuaalinäytöllä. Molemmat tilat säilyivät tallennuksen ja uudelleenavaamisen jälkeen. Varoitustilan Ollama-pyyntö sisälsi molemmat testitulokset. Suodatustilan pyyntö sisälsi puhtaan tuloksen, ja Ollama vastasi sen viitearvolla.
- [x] AI-perusasetusten palveluvalinta alkaa tyhjänä. Ajohistoria näyttää RPM-ikkunan jäljellä olevat pyynnöt ja vapautumisajan.
- [x] Ajohistoria näyttää poolisolmujen tagit ja RPM-rajan malliyrityksen rivillä.
- [x] Poolisolmut näyttävät paikallisuus- ja RPM-tagit. CI:n ikkunatesti varmistaa Plannerin varasolmuun siirtymisen ja syyn Ajohistoriassa.
- [x] Liitetylle poolisolmulle voi valita ensisijaisen tai varakäytön. AI-perusasetusten automaattinen ja manuaalinen tila valitaan pudotusvalikosta.
- [x] Liitetyn poolisolmun roolia ja projektiliitosta voi muokata Mallit ja palvelut -näkymässä.
- [x] Solmupoolissa voi luoda ensimmäisen solmun ja liittää tallennetun solmun projektiin.
- [x] Solmupoolissa voi valita solmun ja muokata osoitetta, malleja ja rajoja lomakkeella.
- [x] Solmupoolin asetukset voi avata ja tallentaa suoraan ajon käyttämään Python-konfiguraatioon.

- Firejail ja gVisor (runsc) lisätty Turvallisuus-välilehden eristysvalintoihin. Paikallinen ajovarmennus avoinna.

## Viimeistellyt virhepohjat

- [x] **GTK-ERROR-2** Avaa Virheenkäsittely-valikon tiedostopohjat Ohjelman asetuksissa valitussa ulkoisessa egui-editorissa.
  - Riippuvuudet. GTK-ERROR-1:n tiedostopohjavalikko ja egui-editorin ohjelmapolku (valmis).
- [x] **GTK-ERROR-1** Näytä Virheenkäsittely-valikossa projektin, Forgepathin lähdepuun ja jaetun asetuskirjaston tiedostopohjat.
  - Riippuvuudet. Nykyinen virhepohjan TOML-lukija ja Error Blueprint -valinta (valmis).
- [x] Cloudflare Workers AI:n oma sisäänrakennettu virhepohja voidaan valita ja avata GTK4:ssä.

## Jatkokehitys · AI-asetukset, solmupooli ja Ajohistoria

- [ ] Näytä AI-perusasetuksissa taulukko tallennetuista malliohituksista. Lisää haku sekä toiminnot uuden ohituksen lisäämiseen ja valitun ohituksen poistamiseen.
- [ ] Näytä Automaattinen-tilassa käytettävä tokeniarvo ja sen lähde aktiiviselle projektille. Testaa, että projektin vaihtaminen päivittää tiedot.
- [ ] Ryhmittele palvelu- ja mallivalikot paikallisiin ja pilvipalveluihin. Näytä paikallisen yhteyden nimi ja mallin tunniste sekä erottele saman moottorin eri instanssit.
- [ ] Lisää mallihakuihin tieto listan lähteestä ja viimeisestä päivityksestä. Päivitä lista käyttäjän pyynnöstä ja säilytä tallennettu valinta tilapäisen hakuvirheen yli.
- [ ] Näytä konfiguraatioon tallennetut mutta projektiin liittämättömät solmut Mallit ja palvelut -näkymässä, jotta niitä voi liittää samasta paikasta.
- [ ] Lisää solmupoolilomakkeeseen solmun kopiointi, uudelleennimeäminen ja poistaminen. Näytä ennen poistamista projektit, joiden liitoksiin muutos vaikuttaa.
- [ ] Näytä solmun muokkaamattomat tiedot, kuten tyyppi ja API-avaimen ympäristömuuttujan nimi, projektin solmurivillä tarpeen mukaan.
- [ ] Säilytä solmupoolilomakkeen tallentamattomat muutokset, kun solmun valintaa vaihdetaan, tai tarjoa niiden tallentaminen ennen vaihtoa.
- [ ] Lisää projektiin liitetyille poolisolmuille järjestys roolin sisällä ja näytä esikatselussa, mihin normaali palveluketju ja varasolmut sijoittuvat.
- [x] Näytä Ajohistoriassa RPM:n tallennettu tilanne ja erillinen live-lukema, kun yhteinen SQLite-tila on käytössä. Päivitä näkymä myös toisen ajon kuluttaessa pyyntöpaikan tai paikan vapautuessa.
- [ ] Näytä Ajohistorian malliyrityksessä erikseen RPM-rajoitus, muu kiintiö, samanaikaisuusraja ja jäähy. Kerro, mikä niistä estää seuraavan pyynnön.
- [ ] Lisää Ajohistoriaan suodatus projektin, roolin, mallin, varavaihdon ja pysähtymissyyn mukaan. Säilytä tehtävän diffi ja testitulos saman ajon yhteydessä.
- [ ] Näytä varamallin kohdalla budjetin muutos edelliseen yritykseen sekä polut ja rivivälit, jos moottori tallensi karsinnan tarkemmat tiedot.
- [ ] Tarkista näppäimistökäyttö, ruudunlukijan kenttänimet ja virheviestien näkyvyys solmupooli- ja AI-asetuslomakkeissa.
- [ ] Lisää CI:n GTK4-ikkunatesti myös tilanteelle, jossa varasolmun RPM-ikkuna on valmiiksi täynnä ja ajo jatkuu, kun seuraava paikka vapautuu.

## Käytännöt

- Kirjaa GTK4 UI -muutokset myös `CHANGELOG.md`-tiedostoon (`Unreleased`).
- Pidä kirjauskieli changelogissa englanniksi; backlog voi olla suomeksi.
- Pienet suunnitelmat voi kirjata suoraan tähän backlogiin.
- Isommat suunnitelmat tehdään `docs/fi/suunnitelmat/`-kansioon; backlogiin lisätään viittaus/linkki suunnitelmaan.
- Kun tehtävä valmistuu, päivitä tila tähän backlogiin samassa commitissa.

## Nyt
- [x] Error Blueprint tallentaa simulaatiohistorian. Vanhan tuloksen voi avata ja syötteen täyttää uudelleen. [Käyttöohje](docs/fi/virhesaannot.md#simulaatiohistoria).
- [x] Lisää paikallisyhteyksille oma mallikenttä, jotta kaksi paikallista palvelinta (esim. kaksi Ollamaa) voi käyttää eri malleja. Tyhjä arvo käyttää moottorin oletusmallia.
- Paikalliset-välilehden moottorihaku on moottorivalikon sisällä.
- [x] Lisää Käytössä-näkymä ja roolikohtaiset varapalvelut.
- [x] Kytke tallennetun reitityskaavion solmut roolikohtaisiin toteutusajoihin.
- [x] Kytke normaalit Coder-, Reviewer- ja Tester-palvelut toteutusajoon.
- [x] Yhtenäistä lähdekoodin kiinteät virhe- ja ohjetekstit englanniksi.
- [x] Tue omaa SQLite-tiedostoa reitityksen tilatietokantana.
- [x] Lisää reitityksen tilatietokantavalinta projektiasetuksiin.
- [x] Tallenna suunnitelma myös chatin /save plan -komennolla.
- [x] Nouda mallien tunnisteet myös OVHcloudin erillisen katalogin JSON-listasta.
- [x] Varmenna jatkopainikkeen tila jäähyn päättyessä ja uuden jäähyn alkaessa.
- [x] Aja Ajohistorian offline-ikkunatesti automaattisesti CI:ssä.
- [x] Testaa Ajohistorian uusinta onnistumis- ja virhetilanteessa paikallisella testiohjelmalla.
- [x] Jatka suunnitelmaa Ajohistorian Kokeile uudelleen -painikkeella.
- [x] Näytä jaetun jäähyn päättyminen samassa näkymässä.
- [x] Päivitä jaetun jäähyn päättymisaika SQLite-tietokannasta.
- [x] Näytä ajohistorian jaetun jäähyn päättymisaika ja päivittyvä laskuri.
- [x] Näytä painotetun kiintiön ohitussyy ja epäselvä kulutus ajohistoriassa.
- [x] Varmenna mallinvaihtoketjun järjestys ja näkyvät virhesyyt ilman pilvipyyntöjä.

- [x] Ajohistoria näyttää malliyritykset, varalle vaihdot ja ohitetut tarjoajat syineen.

- [x] Ajohistoria näyttää tehtävän viimeisimmän mallin ja lopputilan sekä avaa diffin ja testituloksen.

- [x] Suunnitelma-ajon tehtävä, diffi ja pytest-tulos tallentuvat samaan ajohistoriaan.
- [ ] Yhdistä tehtävä, diffi ja tarkistus samaan ajoon. Näytä toteutunut mallivalinta ja pysähtymisen syy chatissa. Katso [kehityssuunnitelma](../../../../docs/suunnitelmat/gtk4-suunnitelma-ajon-jaljitettavyys.md).

- [x] Suunnitteluchatin oletusprompti ohjaa mallia tuottamaan suoraan ajettavan Markdown-tehtävälistan.

- [x] Suunnitelma-ajon testitehtävän kuittaus vaatii onnistuneen pytest-ajon.
- [ ] Kytke katalogin mallinvaihtovalinta ja erikseen valitut varamallit Python-ajon reititykseen. Testaa saman tarjoajan mallinvaihto erikseen tarjoajien välisestä varareitityksestä.

- [x] Erikseen otsikoitu Markdown Task Checklist tallentuu ajettavaksi tehtävälistaksi myös numeroituina riveinä.
- [x] Lisää suunnitelma-ajoon `/pause`. Anna nykyisen tehtävän valmistua, tallenna onnistumisesta `[x]` ja pysähdy ennen seuraavaa tehtävää. `/run` jatkaa ensimmäisestä avoimesta tehtävästä.

- [x] Suunnitelma-ajo näyttää tehtävän nimen ja valmiiden sekä jäljellä olevien tehtävien määrät.

- [x] Suunnitelma-ajo merkitsee onnistuneet tehtävät valmiiksi ja jatkaa seuraavalla ajolla avoimista tehtävistä.

- [x] CI testaa virtuaalinäytöllä suunnitelman käynnistämisen tiedostonimellä ja jatkamisen komennolla /run.
- [x] AI-perusasetuksista voi tallentaa roolikohtaiset vastausvaraukset ja mallikohtaiset konteksti-ikkunat.
- [x] Ajohistoria näyttää malliyrityksen syötteen tokeniarvion ja kontekstista karsitut rivit.
- [x] Ajohistoria näyttää Plannerin ja Coderin malliyritysten konteksti-ikkunan ja vastausvarauksen.
- [x] AI-perusasetuksissa valitaan palvelu ja malli valikoista ja tokeniasetuksen voi palauttaa automaattiseksi.
- [x] AI-perusasetuksissa voi säätää Plannerin ja Coderin repokarttarajat.
- [x] Pelkkä /run jatkaa viimeisintä suunnitelmaa tai käynnistää projektin ainoan tallennetun suunnitelman.
- [x] /continue jatkaa projektin viimeisintä suunnitelma-ajoa ensimmäisestä avoimesta tehtävästä.
- [x] /run hyväksyy suunnitelmatiedoston ja suorittaa avoimet tehtävät järjestyksessä ja pysähtyy virheeseen.

- [x] Suunnitelman tehtävälista poimii vain tehtävärivit ja / show tunnistetaan komentona.
- [x] /show näyttää tallennetun suunnitelman chatissa.

- [x] Suunnitteluvastaus ja tehtävät voi tallentaa projektin docs/plans-kansioon.

- [x] Keskustelun ja runnerin virheilmoitukset voi kopioida kerralla.

- [x] GTK4-runner löytää myös kehityskansion virtuaaliympäristöön asennetun CLI:n.

- [x] Suunnitteluchatin käyttäjäkohtainen prompti muokattavissa omassa ikkunassa.

- [x] Suunnitteluchatin prompti ohjaa ohjelmistoarkkitehtuuriin aktiivisen projektin pohjalta.

- [x] Projektin Plannerin ensisijainen palvelu ja varapalvelu kytketty toteutusajoon.

- [x] Suunnitteluchatin palvelu ja malli valitaan pääikkunasta.

- [x] Suunnitteluchatissa valinnainen Planner-varapalvelu.

- [x] Vain käytössä -suodatin on haun alla oikeassa reunassa.

- [x] Projektin palveluhaussa on Vain käytössä -suodatin.

- [x] Vanhat roolikohtaiset malliohitukset poistettu projektiasetuksista.

- [x] Projektiasetusten otsikko ja tallennusrivi on sisennetty lomakkeen tasalle.

- [x] Numeroiduista paikallisyhteyksistä tallennetaan vain Normaali- ja Solmu-valinnat.

- [x] Paikallisia moottoreita voi lisätä projektiin useita numeroituja yhteyksiä.

- [x] Eri Ollama-osoitteet voidaan valita projektille erikseen.

- [x] **GTK-CHAT-GEMINI-1** Varmenna pisteellinen Gemini-avain suunnitteluchatissa.
  - Riippuvuudet. OpenAI-yhteensopiva suunnitteluchat ja yhteinen API-avaimen lukija (valmiita).
  - Korjattu Gemini-perusosoitteen käsittely ja Forgepathin `.env`-avaimen luku. Varmennettu aidolla Gemini-vastauksella GTK4:n chat-ikkunassa.
- [x] **GTK-RUN-GEMINI-1** Varmenna pisteellinen Gemini-avain GTK4:n `/run`-komennossa.
  - Riippuvuudet. GTK4:n ajokohtainen konfiguraatio, Pythonin toteutusajo ja Ajohistoria (valmiita). Gemini-tilin avain ja käytettävissä oleva malli (ajonaikaisia edellytyksiä).
  - Varmennettu aidolla Gemini-ajolla väliaikaisessa repossa. [Uudelleenajo ja tarkistukset](docs/fi/kehitys.md#gemini-toteutusajon-ja-ajohistorian-varmennus).
- [x] Normaali Planner -palvelu on valittavissa suunnitteluchatiin ja Solmu-palvelut kaavion valikkoon.
- [ ] Kytke muut normaalit roolit Python-ajoon sekä tallenna ja suorita projektin reitityskaavio.

- [x] Mukautetun palvelun lista näyttää vain tarkistetut pilvipalvelupohjat.
- [x] Paikallisen moottorin valitsin lukee katalogin moottorit ilman tuplia.

- [x] Palvelukatalogin käyttämättömän tuonnin käännösvaroitus korjattu.

- [x] Paikalliset moottoripohjat ovat routers/local-kansiossa.

- [x] Projektin palvelulista näyttää vain tarkistetut palvelumääritykset.
- [x] Palvelun käyttötapavalinnat ovat Normaali ja Solmu.

- [x] Projektin palveluhaussa on erilliset Paikalliset- ja Pilvipalvelut-valinnat.

- [x] Projektin roolimallit ja pilvipalvelut samalla Mallit ja palvelut -välilehdellä.

- [x] Projektikohtaiset roolien malliohjaukset omalla välilehdellään.

- [x] Kaikki rakenneprofiilit lisäävät oletuksiin tarkan `.env`-säännön.

- [x] Kaikki rakenneprofiilit sisältävät `docs/`-kansion.

- [x] Rust–GTK4-rakenneprofiilin oletuskansiot sisältävät `docs/` ja `src/core/`.

- [x] Forgepathin omat .gitignore-otsikkokommentit eivät näy tunnisteina.

- [x] Uuden projektiasetustiedoston nimi säilyttää projektin nimen kirjoitusasun.

- [x] Projektiasetukset tallentuvat projects-kansioon projektin nimellä.

- [x] Uuden projektin ikkunassa voi valita projektin rakenteen ja luoda profiilin kansiot.

- [x] GTK4:n projektilista tallentuu Forgepathin käyttäjäasetusten projects-kansioon.

- [x] Rakenne-osioon voi lisätä omia kansioita monirivisestä kentästä.

- [x] Rakenneprofiilin kansiot ja niiden tila näkyvät tunnisteina ennen luontia.

- [x] Kansiorakenne ja .gitignore-editori ovat samassa taitettavassa Rakenne-osiossa.
- [x] Rust- ja monorepoprofiilit ohittavat myös alikansioiden Cargo-käännöstuotokset.

- [x] Siistitty .gitignore-osion tunnisteet ja monirivinen lisäyskenttä.

- [x] .gitignore-editori tallentaa lisätyt rivit automaattisesti.

- [x] Rakenteen luonti täydentää .gitignore-oletukset ja luo Python modular -profiilin .github-hakemiston.

- [x] Projektin Rakenne-osio luo profiilin puuttuvat kansiot ilman mallikutsua.

- [x] Rakenneprofiili valitaan projektin asetuksista ja sitä käytetään /rakenne-komennoissa ja .gitignore-oletuksissa.

- [x] .gitignore-editorissa voi valita Scaffold-profiilin ja lisätä sen puuttuvat oletusrivit.

- [x] Projektiasetusten .gitignore-osion voi taittaa kiinni.

- [x] Projektiasetusten .gitignore-rivit näkyvät rivittyvinä tunnisteina.

- [x] Projektiasetusten .gitignore-editori tukee monirivistä liittämistä ja rivikohtaista poistamista.

- [x] Projektin pilvipalvelut -ikkuna tallentaa palvelukohtaisen Normaali- tai Solmuna-valinnan.
- [ ] Kytke projektin käyttötapavalinnat suoraan käyttöön ja reitityskaavioon. [Kehityssuunnitelma](docs/fi/suunnitelmat/projektin-pilvipalveluiden-kaytto.md).

- [x] Projektin palveluvalikossa on erilliset Kokeilu-, Käytön mukaan- ja Ilmainen + käytön mukaan -suodattimet.

- [x] Projektin osoiteparametrien haettava palveluvalikko, tilitasosuodatin ja kenttäkohtaiset vihjeet.

- [x] Palvelukohtaiset osoiteparametrit projektiasetuksissa ja niiden käyttö mallilistaa noudettaessa.

- [x] Nouda kokeilee julkista mallilistaa myös tunnistautuville palveluille.

- [x] Mallilistan nouto osaa lukea avaimen Forgepathin käyttäjäkohtaisesta .env-tiedostosta.

- [x] Nouda tukee katalogin tunnistautumistapaa ja ympäristöavainta samalla HTTPS-palvelimella.

- [x] Anthropic-mallilistan nouto käyttää asetettua ympäristöavainta ja versiopäätettä.

- [x] Pilvipalvelukatalogin ikkuna muistaa koon ja suurennustilan ja käyttää tavallisia ikkunapainikkeita.

- [x] Pilvipalvelukatalogin ikkunan voi suurentaa ja palauttaa otsikkopalkista.

- [x] Virheenkäsittelypohjan viite tallentuu TOML-tiedoston loppuun.

- [x] Virheenkäsittelypohjan valinta tallentuu palvelun määritykseen ja avautuu testikonfiguraation oletukseksi.

- [x] Katalogin ja Omien palveluiden mallinvaihtovalinta tallentuu provider.model_switching-kenttään.

- [x] Mallilistan Nouda-painike täydentää katalogin mallirivejä julkisesta HTTPS-päätepisteestä.

- [x] Palvelukatalogin tunnistautumistavan valikko ja erillinen tunnistautumisohje.

- [x] Yhteysosion kenttäjärjestys alkaa nimellä, maalla, alueella ja tunnisteella.

- [x] Palveluntarjoajan maa ja alue valitaan haettavista valikoista. Tallennettu arvo näkyy ensimmäisenä.

- [x] Palvelun tallennuspainikkeen nimi on Tallenna kummassakin näkymässä.

- [x] Katalogi ja Omat palvelut tallentavat omaan kansioonsa. Katalogista voi viedä erillisen kopion Omiin palveluihin.

- [x] Estä oman palvelun ylikirjoitus vanhasta tai avaamattomasta lomakkeesta.

- [x] Katalogi avaa samalla palveluntarjoajan tunnisteella tallennetun oman version.

- [x] Käytön mukaan maksettavat oletustasot säilyvät palveluntarjoajan määrityksessä ja testikonfiguraatiossa.

- [x] Pilvipalveluntarjoajat: Katalogi ja Omat palvelut, oletustasona myös Kokeilu (`trial`).
- [ ] Siirrä katalogi myöhemmin verkkoon.
- [x] Notes-recall + scaffold MVP: asetusskeema (`notes_recall`/`scaffold`), read-only recall-paneeli planning-chatissa, `/rakenne`-esikatselu/luonti (kansiot + `.gitignore`-mallit), scaffold-profiilin GUI-valinta, Uusi projekti -ikkunan “Luo .gitignore” -valinta (oletus päällä), projektiasetusten `.gitignore`-editori (lisää/poista/tallenna/palauta profiilin oletukset), deterministinen `AGENTS.md`/`docs/CONTEXT.md`-pohjien luonti (`/rakenne` + uusi projekti). Suunnitelma: [docs/fi/suunnitelmat/notes-recall-ja-profiilit.md](docs/fi/suunnitelmat/notes-recall-ja-profiilit.md). Jatkossa: tarkempi Rust/Python-yhteinen recall, GUI-asetukset notes-recallille, custom-profiilin muokkaus.
- [x] Yhtenäistetty config-polku `~/.config/forgepath/ui/gtk4/settings.toml` (GTK4 settings käyttää tätä polkua; hakemistot luodaan tallennuksessa).
- [x] Yhtenäistetty cache-polut `~/.cache/forgepath/ui/gtk4/`-rakenteeseen (mallikatalogit + ladatut mallit). Ei vanhojen polkujen fallbackia/migraatiota (ei muita käyttäjiä vielä).
- [ ] Siirrä i18n Fluent-rakenteeseen ennen kielten kasvua. Suunnitelma: [docs/fi/suunnitelmat/fluent-i18n.md](docs/fi/suunnitelmat/fluent-i18n.md). (Migraatio 1 tehty: Fluent-riippuvuudet + `src/i18n/`-pohja + FI/EN `.ftl`-embed. Migraatio 2 aloitettu: common-napit/tilat/hintit FI/EN + avainpariteettitesti. Common-hintit/napit kytketty keskeisiin widgetteihin, dialogeihin ja valikkoon. Models/providers/chat/settings/misc-avaimet lisätty FTL:ään. Migraatio 4 aloitettu: model_manager + model_picker kytketty i18n-avaimiin; provider picker/setup/local setup/cloud provider -tekstejä kytketty laajasti i18n-avaimiin; composer/sidebar/app.rs kytketty. strings.rs kutistettu minimishimiksi (Lang+compat), kenttädata poistettu.)
- [x] Poista `Strings`-shim kokonaan: allekirjoitukset/kutsut siirretty `Lang`-tyyppiin, `Rc<Strings>`/`strings::strings(...)` poistettu, `src/ui/strings.rs` ja `pub mod strings;` poistettu.
- [x] Siivottu app.rs:n näkyvät kovakoodatut UI-tekstit (projektiasetukset, asetussivu, router draftit/toiminnot/tilaviestit, error blueprint inspector/simulaatio, uuden projektin placeholderit) Fluent-avaimiksi; i18n-kutsutyyli yhtenäistetty (`Lang` + `t()`/`I18n`).
- [x] Siivottu router-draft-lomakkeen kenttäotsikot/placeholderit (provider/research/tier), policy-editorin pienet kentät ja panic-fallback-teksti i18n-avaimiksi.
- [x] Lokalisoitu graph-editorin paletin näkyvät tekstit ja viimeiset app.rs:n käyttäjälle näkyvät kovakoodatut viestit (sääntö/policy-inspector, uuden projektin config-kommentti).
- [x] Mallit-näkymän UX: asennetut mallit järjestetään yläosaan (aktiivinen ensin), rivillä näkyy selkeä tila (`Käytössä`/`Asennettu`) ja valinta päivittää saman näkymän paikallaan.
- [x] GPU-tunnistus laajennettu: NVIDIA (`nvidia-smi`) + AMD (`rocm-smi`, best-effort) + nimi-fallback `lspci`:stä (muistikäyttö ei aina saatavilla).
- [x] Mallivaihtoehdot/tiedot: Mallit-näkymän >> avaa erillisen tietoikkunan (inline-kortti jäi huomaamattomaksi), näyttää variantit/kvantisoinnit + GPU-tilan + heuristisen ‘paras tähän koneeseen’ -suosituksen VRAMin perusteella (rajattu).
- [x] Pieni Mallit-näkymän saavutettavuusläpikatsaus/korjaukset: ruudunlukijan nimi+kuvaus >>-napille ja latauksen etenemispalkille, tilarooli tilatekstille, varianttien latausnapeille selkeä tavoitekuvaus, asennus-/käytössä-tila näkyy tekstinä (ei vain väri).
- [x] Etusivun moottorin tilapiste: vihreä=valmis, punainen=ongelma (tekstitila säilyy saavutettavuuden vuoksi).
- [x] Viimeisimmät projektit: näytä vain projektikansion nimi (koko polku tooltipissä/tunnisteena).
- [~] Keskustelurivien valikko (pieni alku): oikea klikkaus + `...`-nappi, toiminnot Nimeä uudelleen/Poista. Kesken: kopioi, arkistoi, siirrä, kiinnitä (vaatii lisää metatietoa/UX-päätöksen).
- [x] Suunnitteluchat kytketty valittuun malliin/provideriin (Ollama `/api/chat`, OpenAI-yhteensopiva `/chat/completions`), erillään `/run`-agenttipolusta. [~] Jatkokehitys: streaming, parempi virhe-/avainohjaus, kontekstin rajaus, keskeytys.
- [~] MCP (ensimmäinen viipale chatissa): Streamable HTTP + Bearer env -avain + `tools/list`-haku + tool-nimien kartoitus/override.
  - [x] Komennot: `/muisti hae|haku`, `/muisti tallenna [--title --tag]`, `/muisti lue <uuid>`, `/muisti kysy <kysymys>`, `/muisti tilat`, `/muisti työkalut`
  - [x] Space-scope + ensure/create (`space_id`/`space_name`), ignoredFields-varoitus ja virheluokittelu
  - [x] API-avain env:stä tai `.env`-tiedostosta (`env_file`, `~`-tuki), MCP-client tunnistautuu nimellä `forgepath`
  - [x] Opt-in automaattinen muistikonteksti chattiin (`mcp.auto_context=true`)
  - [ ] Asetusten UI, useampi palvelin, MCP osaksi mallin tool-loopia, sessioiden uusiokäyttö, REST-fallback
- [x] Malliperhe-ryhmitys: sarjaversiot (esim. `glm-5.3`/`glm-5.4`, `llama3.1`/`llama3.2`) tunnistetaan samaan sarjaan, jos ne löytyvät katalogista.
- [ ] Jäljellä vain teknisiä tunnisteita/lyhenteitä (esim. rpm/rpd/tpm/tpd, porttinimet, action-id:t) ja ei-UI-lokitekstejä; ei lokalisoida ilman käyttäjäarvoa.
- [ ] Erottele GTK4 UI:n omat suunnitelmat/dokumentit `docs/fi/`-alle ja pidä ne ajan tasalla.

## Valmiit

- [x] Oma GTK4 UI -changelog (`CHANGELOG.md`).
- [x] Oma GTK4 UI -backlog (`BACKLOG.md`).

## Palveluntarjoajapohjien editori

- [x] Ryhmittele Router draft -lomake: yhteys ja mallit auki, tilitasot, tarkistustiedot, TOML/kaavio, vienti ja virheenkäsittely avattavissa erikseen. Tarkistus, tallennus ja tilaviestit pysyvät näkyvissä. Selkeät FI/EN-kenttäotsikot ja saavutettavat nimet.
- [ ] Jatkokehitys: lomakkeen ja TOML-editorin muutostilan selkeä seuranta sekä kenttäkohtaiset validointivirheet.

- [x] Tilitasojen RPM/RPD/TPM/TPD-kenttien FI/EN-työkaluvihjeet ja ruudunlukijakuvaukset selittävät yksiköt ja numeroiden syöttötavan.

- [x] Tarkistuksen tila valitaan FI/EN-pudotusvalikosta. Nykyiset TOML-tilat sekä mahdolliset omat/tyhjät arvot säilyvät pohjaa avattaessa.

- [x] Router-pohjille ja GTK4:n omille reititinpohjille erilliset lähdevalinnat: vain yhden kansion tiedostot kerrallaan, lähdepolku ja muokattavan pohjan polku näkyviin. Katalogikansion asetus huomioidaan; tallennus päivittää listan.

- [x] Groq-pohjan validointi: oletustaso `provider.tier` on valinnainen, eikä sitä tulkita `tier0`/`tier1`-tilitasotaulukoksi uudelleenladattaessa. Tunnisteen pakollisuus säilyy; kenttävihjeet selittävät eron nimeen. Regressiotestit lisätty.

- [x] Käyttöliittymän nimeäminen: Palveluntarjoajat, Palveluntarjoajakatalogi ja Omat palveluntarjoajat. Tallennus-, tuonti-, vienti- ja tilatekstit yhtenäistetty FI/EN; `routers/`-polut säilyvät teknisinä niminä.

- [x] Virheenkäsittelyn oletus on OpenAI-compatible. Mistralin oma pohja säilyy erikseen valittavana; listan päivitys säilyttää käyttäjän nykyisen valinnan.

- [x] API-avaimen ympäristömuuttujan Ehdota nimeä -painike: tunnisteesta esim. `nvidia` → `NVIDIA_API_KEY`, nimestä jos tunniste puuttuu. FI/EN-vihje ja ruudunlukijakuvaus; ehdotus jää muokattavaksi.

- [x] Tarkistuspäivä täyttyy paikallisella päivämäärällä (`YYYY-MM-DD`), kun valitaan Tarkistettu tai Tarkistettu tilikohtaisilla rajoilla. Tiedoston/TOML:n avaus säilyttää tallennetun päivän; päivää voi muokata käsin.

- [x] Oletustason valintalaatikko: ei oletusta, free, paid (tilaus tai käytön mukaan) ja local. Olemassa olevat omat arvot säilyvät; palvelukohtaiset tilitasot määritellään erikseen.

- [x] Palvelukatalogin alueet, erilliset API-osoitteet, mallikohtainen samanaikaisuus ja Neuron-kiintiö.
- [ ] Valitse yhteysprofiili ja käyttötila erillisessä käyttöikkunassa.

- [x] Palveluntarjoajan maa ja alue näkyvät yhteysosiossa ja käyttävät katalogin olemassa olevia arvoja.
