# Projektiasetukset

Yleiset-, Mallit ja palvelut- sekä Turvallisuus-välilehdillä tekstikentän tai valintalaatikon otsikko on samalla asetusrivillä säätimen vieressä.

## Tallennus ja uudelleenavaus

Paina **Tallenna**, kun olet muuttanut projektin asetuksia. Käynnissä olevassa GTK4-ikkunassa virtuaalinäytöllä varmennettiin, että seuraavat muutokset säilyivät, kun asetukset suljettiin ja avattiin uudelleen.

| Välilehti | Varmennetut asetukset |
| --- | --- |
| Yleiset | Projektin nimi ja reitityksen tietokantapolku |
| Mallit ja palvelut | Poolisolmun Coder-rooli ja varasolmuvalinta |
| Turvallisuus | Prompt Guardin käyttöönotto, mallihakemisto ja verkkohakutulosten suodatustila |

## Pilvipalveluiden tiliparametrit
Täytä palvelun tilitunnus, resurssin nimi, työtila tai alue, jos osoitemalli tarvitsee sitä. Jos palvelun osoite on jo kokonainen, voit jättää tämän osion tyhjäksi.

Avaa **Projektiasetukset → Pilvipalveluiden tiliparametrit**, valitse palvelu haettavasta valikosta ja paina **Lisää palvelu**. Suodattimia ovat Ilmainen, Maksullinen, Kokeilu, Käytön mukaan ja Ilmainen + käytön mukaan. Valikko lukee katalogin ja omat palvelut. Samalla tunnisteella oma määritys määrää nimen ja tilitasot. Osoitekentät yhdistetään molemmista määrityksistä. Näkyviin tulevat vain osoitemallien käyttämät kentät. Arvot ovat valinnaisia projektia tallennettaessa ja kenttien vihjeet kertovat, mistä arvot löytyvät. **Nouda** täyttää aktiivisen projektin arvoilla paikkamerkit `{resource_name}`, `{resource-name}`, `{account_id}`, `{accountid}`, `{account-id}`, `{workspace_id}`, `{workspaceid}`, `{workspace-id}` ja `{region}`. Katalogiin tallentuu osoitemalli.

## Mallit ja palvelut

Avaa **Projektin asetukset → Mallit ja palvelut**. Haun yläpuolelta voit valita **Paikalliset** tai **Pilvipalvelut**. Lista lukee Katalogin ja Omat palvelut ja näyttää vain tarkistetut tai tilikohtaisilla rajoilla tarkistetut määritykset. Oma määritys ratkaisee tarkistustilan, jos tunniste on sama. Paikallinen taso tai alue merkitsee palvelun paikalliseksi. Valitse palvelulle **Ei käytössä**, **Normaali** tai **Solmu** ja tallenna. Valinnat tallentuvat projektin GTK4-asetuksiin. Valitse palvelulle myös rooli. Planner-palvelut valitaan projektin toteutusasetuksiin. Solmu-palvelut voi lisätä reitityskaavioon sen palveluvalikosta. Tallennettu kaavio kytkee yhdistetyt solmut toteutusajoon.

Projektiasetusten **Mallit ja palvelut** -välilehdellä rooli valitaan palveluriviltä. Suunnitteluchat käyttää pääikkunassa valitun palvelun mallia.

Päävalikon **Pilvimallien valinta-apu** näyttää palvelukatalogin pilvimallit yksi tarjoaja kerrallaan. Hae tarjoajaa nimellä, tarjoajatunnuksella tai mallitunnuksella ikkunan yläreunasta. Mallitunnuksella haettaessa sivulla näkyvät osuvat mallirivit. Valitse **Vain merkityt mallit** ja projektin nimi, kun haluat rajata haun kyseisessä projektissa käytössä oleviin pilvipalveluihin. Valinta-apu lukee projektin tarjoajat uudelleen ikkunaa avattaessa. Tyhjennä haku nähdäksesi kaikki mallit ja vaihda sivua mallilistan alla olevilla **Edellinen**- ja **Seuraava**-painikkeilla. Valinta-avun pääikkunan voi suurentaa otsikkopalkista. **Sivupaneeli**-painike piilottaa tai näyttää vasemman paneelin. **Pilvimallien valinta** avaa oikealle mallilistan ja **Pilvipalveluiden hintaseuranta** avaa hintaseurantasivun. Se näyttää OpenRouterin, Groqin ja Google AI Studion ilmaiset ja maksulliset API-reitit omilla välilehdillään. **Vertailu**-välilehti näyttää kaikki tarjoajat samassa taulukossa. Mallin nimi ja tunnus näkyvät vierekkäin omissa sarakkeissaan. Taulukon alareunassa on vaakavierityspalkki. Vertailu merkitsee automaattisesti syöte- ja vastaushinnan halvimman hinnan vihreällä `lowest_cost`-tagilla, väliin jäävät keltaisella `typical_cost`-tagilla ja kalleimman punaisella `highest_cost`-tagilla. Tasahintaiset mallit saavat saman tagin. Käyttöliittymä näyttää nimet Halvin, Tavanomainen ja Kallein tai englanninkieliset vastineet kielivalinnan mukaan. Samat tagit ja värit näkyvät pilvimallien valinta-avussa erikseen syöte- ja vastaushinnan vieressä. **Ilmainen** näyttää mallit, joille hintavälimuisti tuntee ilmaisen API-reitin tai joiden tunnus päättyy erilliseen `free`-merkintään kuten `:free` tai `-free`. Tunnuksesta päätelty `free_tier`-tagi tallentuu SQLiteen mallikohtaisesti lähdemerkinnällä `model_id`. Merkintä kertoo tunnuksen variantista. Käyttörajat ja tilikohtainen saatavuus tulevat tarjoajalta. **Vain maksullinen** näyttää mallit, joille hintavälimuisti tuntee pelkän maksullisen reitin. **Tuntematon** näyttää mallit, joille hintavälimuisti ei tunne API-reittiä. **Ilmainen** ja **Vain maksullinen** ovat vaihtoehtoisia valintoja. Ilmainen reitti näkyy mallirivillä **Ilmainen**-tagina. Kun **Ilmainen** on valittu, **Maksullinen**-tagi jää näkyviin malleille, joilla on molemmat reitit, ja maksulliset syöte- ja vastaushinnat piilotetaan. Maksulliset tokenhinnat tulevat takaisin, kun poistat **Ilmainen**-rajauksen. **Tuntematon** voidaan yhdistää kumpaan tahansa. Kun kaikki ruudut ovat tyhjiä, hintataso ei rajaa mallilistaa. Haun alla on valintalaatikko kummallekin hintatagille. Jos molemmissa on valittu tagi, malli näkyy, kun molemmat tagit täsmäävät. Vertailun yläreunan haku suodattaa tarjoajan nimellä, mallin nimellä ja mallitunnuksella. Syötehinta-otsikosta voi järjestää maksulliset mallit halvimmasta syötehinnasta alkaen. **Halvimmat ensin** näyttää ilmaiset reitit ensin ja järjestää muut pienimmän voimassa olevan syöte- ja vastaushinnan summan mukaan. Maksulliset mallit voi järjestää erikseen halvimman syöte- tai vastaushinnan mukaan. Tarjoaja näkyy ensimmäisessä sarakkeessa ja mallin ilmainen reitti sekä maksulliset hinnat rinnakkain. SQLite säilyttää hintojen muutokset. Vertailu näyttää suunnan edelliseen poikkeavaan hintaan nähden. Jos hinnoitteluehto muuttui, vertailu näyttää muutoksen ilman suuntaa. Jos mallilla on tallennettu hintamuutos, tarjoajan vieressä näkyy pieni hintahistoriapainike. Painikkeesta avaat kyseisen mallin suljettavaan hintahistoriaikkunaan havaintoajat, vanhat ja uudet syöte- ja vastaushinnat sekä hintojen muutokset nuolina ja prosentteina omissa sarakkeissaan. Lasku näkyy vihreänä ja nousu punaisena. Ilmaisten mallien taulukossa mallin nimi, mallitunnus ja käyttörajat ovat erillisissä sarakkeissa. Puuttuva käyttöraja tai tokenhinta näkyy viivana. OpenRouterin `:free`-reiteillä näytetään julkaistut pyyntörajat, kun ne löytyvät lähteestä. Vertailun lähdesarakkeet näyttävät kummankin reitin tarkistusajan omana linkkinään. Julkaistut rajat voivat poiketa tilin tai projektin aktiivisista rajoista. Maksullisten mallien taulukossa jokaisella mallilla on oma rivi. Mallin nimi, mallitunnus, syötehinta ja vastaushinta näkyvät omissa sarakkeissaan. Hinnat ovat dollareina miljoonaa tokenia kohti. Maksulliset- ja Vertailu-välilehtien hintasarakkeissa näkyvät vain voimassa olevat hinnat. Tulevat hinnat, voimaantulopäivät ja hinnoitteluehdot näkyvät erikseen. Kaikkien tarjoajien mallirivit pysyvät yhdellä rivillä Ilmaiset-, Maksulliset- ja Vertailu-välilehdillä. Leveää taulukkoa voi vierittää vaakasuunnassa. Mallivalinnan rivit näyttävät samasta välimuistista ilmaisen ja maksullisen reitin tai tuntemattoman hintatason. Googlen yhteinen hintataulukko jaetaan omaksi rivikseen kullekin mallitunnukselle. Välimuisti näkyy ensin, ja alareunan tilarivi sekä latausilmaisin näyttävät taustapäivityksen etenemisen. Epäonnistuneen haun jälkeen viimeisin onnistunut tulos jää näkyviin. Julkinen ilmaistaso ei vahvista käyttäjän tilikohtaista saatavuutta. Voit säätää sen leveyttä vetämällä jakajaa. Mallit näkyvät oikealla ja haku pysyy ylhäällä. Avatut sivut ja valinnat säilyvät välimuistissa myös valinta-avun ikkunan sulkemisen jälkeen niin kauan kuin GTK4:n pääikkuna on auki. Sivunvaihto käyttää valmiiksi laskettuja hakutuloksia ja suodattimia. Tulokset päivittyvät, kun haku, suodattimet, tagit tai hintatiedot muuttuvat. Merkitse mallit, joista haluat kysyä. Kunkin palvelun oma **Kysy tekoälyltä malleista** -painike kopioi kysymyksen valituista malleista ja avaa Geminin. Tyhjä valinta ottaa mukaan saman palvelun kaikki mallit. Liitä kysymys selaimessa ja lähetä se itse. Roolitagit merkitsevät mallin sopivuutta Plannerin, Coderin, Testerin, Reviewerin ja Securityn tehtäviin. Valinnat tallentuvat ikkunan **Tallenna** -painikkeella SQLite-tietokantaan `~/.config/forgepath/data/help.sql`. Toteutusajon roolit asetetaan palveluriveillä. Mallin **Muokkaa tageja** -painikkeesta voit valita sekä rooleja että lisätageja. Hyväksytyt roolit näkyvät mallirivillä pieninä tageina. Mallirivin **Kysy Geminiltä** kopioi kysymyksen mallin vahvuuksista ja avaa Geminin. Kysymys pyytää arvioimaan mallin kaikkia tarjolla olevia tageja ja rooleja vasten. Mallin omat merkinnät ovat mukana erikseen. Pääikkunan **Tallenna** kirjoittaa mallirivien valinnat, roolit ja lisätagit tietokantaan. Valinta-apu tallentaa tarjoajat, mallit ja tagit erillisiin SQLite-tauluihin. Mallit löytyvät myöhemmin mallitunnuksella, tagilla tai roolilla. Hintatuonnin ilmainen ja maksullinen taso tallentuvat automaattisesti, näkyvät mallirivillä muiden tagien vieressä sekä valittuina ja lukittuina Muokkaa tageja -ikkunassa. Ne löytyvät myös haulla. Projektissa valittujen tarjoajien mallit näkyvät malliruutujen ja tagimerkintöjen tilasta riippumatta. Tagien tunnisteet tallennetaan englanniksi ja nimet näytetään käyttöliittymän kielellä. Auditoinnin tageilla voi merkitä esimerkiksi tarkastuksen syvyyttä, nopeutta, laatua ja luokittelukykyä.

Pilvimallien valinta-apu näyttää tallennetut ominaisuustagit heti ja päivittää ne taustalla ensimmäisellä avauskerralla. OpenRouterin mallit päivittyvät sen omasta malliluettelosta ja muiden palvelujen vastaavat mallit Models.devistä. Esimerkiksi työkalukutsujen, rakenteisen vastauksen ja kuva- tai äänisyötteen tagit ilmestyvät malliriville, kun lähde ilmoittaa tuen. Tuodut tagit löytyvät haulla ja näkyvät valittuina ja lukittuina **Muokkaa tageja** -ikkunassa. Ne tallentuvat automaattisesti `help.sql`-tietokantaan lähteen ja tarkistusajan kanssa. Käyttäjän merkinnät tallennetaan edelleen **Tallenna**-painikkeella. Jos lähteen päivitys epäonnistuu, sen aiemmat tagit pysyvät näkyvissä. Onnistunutta katalogihakua käytetään SQLite-välimuistista 24 tuntia myös GTK4:n uudelleenkäynnistyksen jälkeen. Katalogiin lisätty malli lisätään mallikohtaiseen tagituontijonoon. Taustapäivitys käyttää ensin paikallista katalogivälimuistia ja kysyy puuttuvat tiedot mallikohtaisesta rajapinnasta, kun lähde tarjoaa sellaisen. Models.dev täydentyy tavallisessa katalogipäivityksessä, jos malli puuttuu paikallisesta katalogivälimuistista. Mallin lisääminen ei vanhenna muiden mallien tagitietoja. Tagihaku käyttää valmiiksi muunnettuja tagien näyttönimiä.

Google AI Studion oma mallilista täydentää näkyvien Google-mallien tagit esimerkiksi sisällön generoinnilla, upotuksilla ja päättelyllä. Haku käyttää palvelulle määritettyä avaimen ympäristömuuttujaa tai `GEMINI_API_KEY`- tai `GOOGLE_API_KEY`-muuttujaa. Hugging Face täydentää mallikorttien käyttötarkoitustageja julkisesta Inference Providers -mallilistasta enintään tuhannelle mallille. Täsmäytys perustuu Hugging Face -repositoriotunnukseen, jonka OpenRouter voi ilmoittaa erikseen. Tuonti päivittää valinta-avussa jo olevien mallien merkintöjä ja kirjoittaa lähteen sekä tarkistusajan samaan SQLite-tietokantaan.


**Mallit ja palvelut → Paikalliset**: avaa **Paikallinen moottori** -valikko, hae moottori valikon sisältä ja paina **Lisää**. Jokainen lisäys saa oman numeron, muokattavan palvelinosoitteen, käyttötavan ja roolin. Kaikilla paikallisilla palveluriveillä on myös **Malli**-kenttä. **Malli** on projektikohtainen valinta: tyhjä arvo käyttää palvelun oletusmallia (esimerkiksi paikallisen profiilin valittua mallia), ja täytetty arvo ohittaa sen vain tässä projektissa. Näin esimerkiksi kaksi eri Ollama-palvelinta voivat käyttää eri malleja. Tallenna projektiasetukset. Solmu-yhteys voidaan lisätä kaavioon.

Numeroitu paikallisyhteys tallentuu vain, kun käyttötapa on **Normaali** tai **Solmu**. **Ei käytössä** poistaa yhteyden projektin tallennetuista asetuksista.

Projektin palveluhaun **Vain käytössä** näyttää nykyisestä ryhmästä Normaali- ja Solmu-tilaan merkityt palvelut.

Toteutusajon Planner-ketju muodostuu projektissa **Normaali**-tilaan ja **Planner**-rooliin merkityistä palveluista. Aiemmin tallennettu ensisijainen ja varapalvelu säilyttävät etusijansa, jos ne ovat yhä käytössä Plannerina. Muut palvelut lisätään tunnistejärjestyksessä. Suunnitteluchat käyttää pääikkunan palvelu- ja mallivalintaa.

## Reitityksen tilatietokanta

Projektiasetusten **Reitityksen tilatietokanta** vaikuttaa GTK4:stä käynnistettyihin toteutusajoihin. **Python-asetuksen mukaan** käyttää Pythonin asetusta. **Käytä oletustietokantaa (auto)**, **Oma SQLite-tiedosto** ja **Pois käytöstä** ohittavat sen projektikohtaisesti ajon väliaikaisessa asetustiedostossa. Alkuperäistä Pythonin asetustiedostoa ei muokata.

## Prompt Guard -tarkistus

Avaa **Projektin asetukset → Turvallisuus → Prompt Guard -tarkistus**. Valitse **Käytössä** ja anna paikallisen Llama Prompt Guard 2 22M- tai 86M-mallin hakemisto. Suhteellinen polku alkaa projektin hakemistosta. Käytä Python-ympäristöä, jossa Forgepathin `prompt-guard`-lisäriippuvuudet on asennettu. [Pythonin käyttöohje](../../../../../../docs/fi/kaytto.md#valinnainen-kehoteinjektioiden-tarkistus)

**Pois käytöstä** ohittaa tarkistuksen tälle projektille käynnistetyissä GTK4-toteutusajoissa. **Python-asetuksen mukaan** perii ajon käyttämän asetustiedoston valinnan ja on oletus. Tallenna projektin asetukset. Valinnat vaikuttavat GTK4:stä käynnistettyihin toteutusajoihin ajon väliaikaisen asetustiedoston kautta.

Päälle/pois-valinta varmennettiin käynnissä olevassa GTK4-ikkunassa virtuaalinäytöllä. Kumpikin valinta säilyi tallennuksen jälkeen, kun asetukset suljettiin ja avattiin uudelleen. Samalla syötteellä 86M-luokitin antoi varoituksen Käytössä-tilassa. Pois käytöstä -tilassa varoitusta ei tullut. Kumpikin GTK4:stä käynnistetty toteutuskoeajo tuotti vastauksen paikallisella Ollaman `qwen2.5-coder:latest`-mallilla.

### Prompt Guard -mallien lataaminen

Avaa **Turvallisuus → Prompt Guard -tarkistus → Käytössä → Prompt Guard -mallit**. Ikkuna suosittelee 86M-mallia, kun vapaata RAM-muistia on vähintään 4 GiB ja käytettävissä on vähintään neljä CPU-säiettä. Muilla kokoonpanoilla se suosittelee kevyempää 22M-mallia. Tämä on varovainen arvio CPU:lla ajettavalle luokittimelle. Voit valita kumman tahansa mallin.

Avaa valitsemasi mallin sivu ja pyydä Hugging Face -käyttöoikeus. Kirjaudu terminaalissa komennolla `hf auth login`. GTK4 etsii `hf`:n määritetyn Forgepath-komennon vierestä tai `PATH`:sta. **Lataa malli** tallentaa tarvittavat tiedostot GTK4:n XDG-välimuistiin. **Valitse projektille** täyttää mallihakemiston, jonka jälkeen projektin asetukset tallennetaan **Tallenna**-painikkeella. [Hugging Face CLI:n käyttöohje](https://huggingface.co/docs/huggingface_hub/guides/cli)

### Verkkohakutulosten suodatus

Kun Prompt Guard on **Käytössä**, valitse **Verkkohakutulokset**-kentästä **Varoita (oletus)** tai **Suodata liputetut tulokset**. Suodatustilassa liputettu hakutulos jätetään pois generointimallin kontekstista ja ajo jatkuu. Käyttäjän omasta tehtävänannosta annetaan kummassakin tilassa vain varoitus. Valinta tallentuu projektikohtaisesti ja välitetään toteutusajolle asetuksena `[prompt_guard].web_mode`. **Python-asetuksen mukaan** perii myös verkkohakutulosten tilan Python-asetustiedostosta.

Molemmat valinnat varmennettiin GTK4-ikkunassa virtuaalinäytöllä. Tallennettu tila säilyi uudelleen avatuissa asetuksissa ja vaikutti Ollamalle lähetettyyn pyyntöön. Varoitustilassa molemmat testihakutulokset välitettiin. Suodatustilassa liputettu tulos jäi pois ja Ollama vastasi puhtaan tuloksen viitearvolla.

## Mallirajat

Avaa **Yleiset → Mallirajat** ja valitse mallille **Manuaalinen**, jos haluat asettaa sen syötebudjetin. Esimerkiksi syötebudjetti 4096 ja vastausvaraus 4000 tarvitsevat yhteensä 8096 tokenin konteksti-ikkunan. Ollama saa summan malliyrityksen `num_ctx`-arvona. Suodattimen tai sivun vaihto säilyttää muokkaukset auki olevassa ikkunassa. **Tallenna** tallentaa vastausvaraukset projektin TOML-tiedostoon hakemistossa `~/.config/forgepath/projects/`. GTK4 lukee varaukset samasta projektitiedostosta sekä ikkunaa avattaessa että Pythonin ajokohtaista asetustiedostoa muodostettaessa. Syötebudjetin ylikirjoitukset tallennetaan samaan projektitiedostoon myös AI-perusasetuksista. Automaattiset kentät jätetään pois projektitiedostosta. Kunkin mallin kehyksessä näkyvät **Vastausvaraus rooleittain** -kentät. Valitse haluamallesi roolille **Manuaalinen** ja anna positiivinen arvo tokeneina. Poista valinta, kun haluat palata roolin oletukseen. Jokainen numerokenttä lukee oman tarjoajansa, mallinsa ja roolinsa varauksen. Kun **Manuaalinen** on pois päältä, harmaassa kentässä näkyy aina 0. Jos ajo käyttää asetuksista periytyvää roolin vastausvarausta, se lisää varauksen automaattiseen syötebudjettiin myös ilman mallikohtaisia ohituksia. Tämä koskee myös varamalleja. Forgepath laskee toteutuneen budjetin malliyrityksen aikana ja näyttää sen Ajohistoriassa. Plannerin ja Coderin oletukset voi valita kohdassa **Ohjelman asetukset → AI-perusasetukset**. Tallenna mallikohtaiset muutokset Mallirajat-ikkunassa.

## Projektirakenne ja .gitignore

Avaa projektiasetusten **Rakenne**-osio napsauttamalla sen otsikkoa. Kansiorakenteen asetusten alla olevassa **.gitignore**-editorissa voi liittää useita rivejä kerralla. **Lisää** tallentaa uudet rivit heti ja näyttää ne rivittyvinä tunnisteina, ja tunnisteen X poistaa kyseisen rivin. **Tallenna .gitignore** kirjoittaa muutokset projektin tiedostoon. Jos tiedosto on muuttunut avaamisen jälkeen, avaa projektiasetukset uudelleen ennen tallennusta.

Valitse **Projektin asetukset → Rakenne → Profiili** ja tallenna projektin asetukset. `/rakenne` ja `/rakenne luo` käyttävät tallennettua profiilia. **Lisää oletukset** tallentaa valitun profiilin puuttuvat säännöt heti. Tunnisteista tehtävät poistot tallennetaan erikseen. Uusien projektien oletusprofiili on `python_modular`.

**Projektin asetukset → Rakenne → Luo kansiorakenne** luo valitun profiilin puuttuvat kansiot heti. Toiminto ei tarvitse tekoälyä tai chat-komentoa. Toiminto täydentää myös puuttuvat .gitignore-oletukset, kun editorissa ei ole keskeneräisiä muutoksia. `python_modular` luo myös `.github/`-hakemiston.

Rust- ja monorepoprofiilien `target/` ohittaa Cargo-käännöstuotokset myös alikansioissa. Lisää päivitetty sääntö olemassa olevaan projektiin painamalla **Lisää oletukset**.

Rakenne näyttää valitun profiilin kansiot tunnisteina. Tila päivittyy, kun vaihdat profiilia tai luot kansiot.

Rakenne-osiossa voi lisätä omia kansioita syöttämällä yhden suhteellisen polun per rivi ja painamalla **Lisää**. Kansiot luodaan projektiin ja niiden tunnisteet tallentuvat projektiasetuksiin.

GTK4 tallentaa luodut ja avatut projektit tiedostoon `~/.config/forgepath/projects/gtk4-projects.json`. XDG-asetushakemisto huomioidaan ja kansio luodaan tarvittaessa.

**Luo uusi projekti → Valitse projektin rakenne** tallentaa profiilin projektiasetuksiin ja luo profiilin puuttuvat kansiot. Jos **Luo .gitignore** on valittu, tiedostoon lisätään saman profiilin puuttuvat oletussäännöt.

Kaikkien rakenneprofiilien .gitignore-oletukset sisältävät `.env`-säännön. `.env.example`-tiedoston voi lisätä versionhallintaan. Lisää sääntö aiempaan projektiin valitsemalla **Rakenne → Lisää oletukset**.

## Asetustiedostot

- UI-asetukset (GTK4): `~/.config/forgepath/ui/gtk4/settings.toml`
- Projektin UI-asetukset (GTK4): `~/.config/forgepath/projects/<project-name>.toml` (esim. `My Repo.toml`)
- Router UI-draftit (GTK4): `~/.config/forgepath/ui/gtk4/routers/`
- Core-asetukset (read-only UI:lle): `~/.config/forgepath/config.toml`

**Normaali**-palvelut muodostavat Plannerin, Coderin, Reviewerin ja Testerin roolikohtaiset ketjut toteutusajoon. Jos roolille ei ole valittu normaalia palvelua, ajo käyttää Pythonin asetusta. Valittu Tester-palvelu ottaa käyttöön roolipohjaisen ajon. Tester-malli tulkitsee paikallisen testiajon tulosta, ja testikomento suoritetaan projektissa paikallisesti.

Pilvipalvelun osoite tulee Python-asetuksen samannimisestä tarjoajasta tai GTK4:n palvelumäärityksestä. Katalogista tuotuun osoitteeseen täytetään projektin tiliparametrit tarvittaessa. **Solmu**-palvelut näkyvät reitityskaavion valikossa.

## Reitityskaavion käyttö ajossa

Valitse palvelulle **Solmu** ja sille sopiva rooli, avaa päävalikosta reitityskaavio ja lisää palvelu. Vedä yhteys roolin lähtöportista ensimmäisen palvelun tuloporttiin ja jatka tarvittaessa seuraavaan saman roolin palveluun. Valitse **Tallenna reititys**. Planner, Coder, Reviewer ja Tester käyttävät tallennettuja ketjuja. Saman roolin normaalit palvelut lisätään ketjuun ennen kaaviosolmuja. Python-reititin soveltaa ajossa omia kiintiö- ja mallinvalintasääntöjään. Vapaaksi jätettyä solmua voi käyttää kaavion luonnostelussa.

## Käytössä olevat palvelut ja varapalvelut
Palvelurivin **Varapalvelu**-valintaruutu näyttää ja muuttaa varapalvelumerkinnän erikseen. Palvelu voi olla samalla **Solmu** ja **Varapalvelu**.

**Mallit ja palvelut → Käytössä** näyttää paikalliset ja pilvipalvelut kunkin roolin omassa kehyksessä. Palveluriviltä voi vaihtaa käyttötapaa. Avaa **Määritä pilvipalvelun varayhteys** ja hae roolin alta vapaa palvelu tai saman roolin Normaali-palvelu ja paina **Lisää varapalvelu**. Voit lisätä useita varapalveluita. Tallenna projektiasetukset, jolloin normaalit varapalvelut tulevat roolin ketjun loppuun lisäysjärjestyksessä. Solmu-tilaan valittu varapalvelu kytketään roolinsa kaavioon automaattisesti projektiasetuksia tallennettaessa. Kaavion solmut tulevat normaalien palveluiden jälkeen.

Kunkin roolin alla **Määritä paikallinen varapalveluyhteys** avaa lomakkeen Käytössä-näkymässä. Valitse paikallinen moottori, anna tarvittaessa palvelinosoite ja mallin nimi ja paina **Lisää paikallinen yhteys**. Malli on valinnainen; tyhjä arvo käyttää moottorin oletusmallia. Uusi numeroitu yhteys lisätään suoraan kyseisen roolin varapalveluksi. Tallenna lopuksi projektiasetukset.

### Projektiin liitetyt poolisolmut

**Mallit ja palvelut → Solmupooli (Nodes)** näyttää projektiin liitetyt solmut. Valitse solmulle yksittäinen rooli tai **Kaikki roolit** ja tallenna projektin asetukset. **Irrota projektista** poistaa liitoksen, kun tallennat projektin asetukset. Solmun määritys säilyy ajokonfiguraatiossa.

Valitse poolisolmulle **Ensisijainen** tai **Varapalvelu**. Ensisijaista solmua kokeillaan ennen roolin palveluketjua, varasolmua sen jälkeen. Jos esimerkiksi Groq on Plannerin normaali palvelu, valitse paikalliselle Planner-solmulle **Varapalvelu** ja tallenna projekti.

GTK4:n **Turvallisuus**-välilehdeltä voi valita Bubblewrapin, OCI-ajurin, Firejailin tai gVisorin (`runsc`). Firejail tarvitsee absoluuttisen polun luotettuun, repon ulkopuoliseen profiiliin. gVisor käyttää OCI-ajurin asetuksia ja edellyttää, että konttimoottoriin on rekisteröity `runsc`.
