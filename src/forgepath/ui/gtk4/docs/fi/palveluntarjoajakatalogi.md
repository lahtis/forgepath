# Pilvipalveluntarjoajien katalogi

Valitse valikosta **Palveluntarjoajat**, niin **Pilvipalveluntarjoajat** avautuu. Valitse palveluntarjoaja vasemman reunan hausta tai luo uusi. **Yhteys ja palveluntarjoaja** sekä **Mallit** ovat aluksi auki. Tilitasot ja käyttörajat, tarkistustiedot, TOML/kaavio, vienti sekä virheenkäsittely avautuvat omista otsikoistaan. Osioita voi avata ja sulkea myös näppäimistöllä.

Tarkistus- ja tallennuspainikkeet sekä tulosviesti pysyvät lomakkeen vierittämisen ulkopuolella. Tallennus luo käyttäjän oman palveluntarjoajamäärityksen nykyiseen GTK4:n `routers/`-hakemistoon. TOML-tekstimuokkauksessa siirrä ensin lomake TOML:ään ja tekstimuokkauksen jälkeen TOML takaisin lomakkeeseen ennen tarkistusta ja tallennusta.

Tilitasojen käyttörajakenttien työkaluvihjeet selittävät lyhenteet: RPM = pyyntöjä minuutissa, RPD = pyyntöjä päivässä, TPM = tokeneita minuutissa ja TPD = tokeneita päivässä. Vie osoitin kentän päälle nähdäksesi vihjeen; sama kuvaus on saatavilla ruudunlukijalle. Kenttiin syötetään pelkkä numero.

**Tarkistuksen tila** on pudotusvalikko: Luonnos (`draft`), Tarkistettu (`checked`), Vain dokumentaatio (`documentation_only`) ja Tarkistettu tilikohtaisilla rajoilla (`verified_with_account_limits`). Valinta kirjaa käyttäjän ilmoittaman tarkistustilan; se ei suorita yhteystestiä. Olemassa olevan määrityksen muu tai määrittämätön tila säilyy, kunnes valitset uuden tilan.

Listan yläpuolella **Katalogi** avaa yhden katalogikansion: asetuksissa valitun kansion tai oletuksena projektin `routers/`-kansion (jos projektissa ei ole sitä, haetaan sovelluksen katalogikansio). **Omat palvelut** näyttää vain `~/.config/forgepath/ui/gtk4/routers/`-kansion. XDG-asetushakemisto huomioidaan. Katalogi listaa katalogikansion palvelut. Kumpikin näkymä avaa tiedostot omasta kansiostaan. Valittu kansio näkyy valintojen alla. Lähteen vaihtaminen säilyttää lomakkeen keskeneräiset muutokset; muokattavan määrityksen polku näkyy lomakkeen alussa. **Tallenna** tallentaa valitun näkymän kansioon. Katalogin **Vie omiin palveluihin** tekee kopion lomakkeesta ja estää olemassa olevan oman tiedoston ylikirjoituksen.

Palveluntarjoajan **Tunniste** (`provider.id`) on pakollinen tekninen tunniste, esimerkiksi `groq`; pelkkä **Nimi** ei korvaa sitä. **Oletustaso (valinnainen)** (`provider.tier`) voi jäädä tyhjäksi myös silloin, kun määrityksessä on useita tilitasoja (`tier0`, `tier1`). Tämä kenttä ei ole tilitasorivin tunniste.

Virheenkäsittelyn valitsimen oletus on **OpenAI-compatible (built-in)**. **Mistral (built-in)** on erikseen valittava palvelukohtainen vaihtoehto. Listan päivittäminen säilyttää nykyisen valinnan, jos se on edelleen saatavilla.

**API-avaimen ympäristömuuttuja** -kentän **Ehdota nimeä** täyttää kenttään palveluntarjoajan tunnisteesta muodostetun nimen, esimerkiksi `nvidia` → `NVIDIA_API_KEY`. Jos tunniste puuttuu, käytetään nimeä. Ehdotus korvaa kentän nykyisen tekstin vain painiketta painettaessa ja sitä voi muokata. Painike ei luo API-avainta eikä aseta ympäristömuuttujaa.

Kun valitset tarkistuksen tilaksi **Tarkistettu** tai **Tarkistettu tilikohtaisilla rajoilla**, **Tarkistuspäivä** päivittyy koneen paikalliseksi päivämääräksi muodossa `YYYY-MM-DD`. Päivää voi korjata käsin. Tallennetun määrityksen avaaminen tai TOML:n siirtäminen lomakkeeseen säilyttää tallennetun päivän. Muiden tilojen valinta ei tyhjennä aiempaa tarkistuspäivää.

**Oletustaso (valinnainen)** on palvelun yleinen luokitus. Valikossa ovat **Ei oletustasoa**, **Ilmainen**, **Kokeilu**, **Maksullinen**, **Käytön mukaan** (`pay_as_you_go`), **Ilmainen + käytön mukaan** (`free_and_pay_as_you_go`) ja **Paikallinen**. Palvelukohtaiset tilitasot ja rajat määritellään alla olevilla riveillä. Olemassa oleva oma oletustason arvo näkyy valikossa ja säilyy valittuna.

Palvelukatalogin yhteysosiossa voi tallentaa erilliset OpenAI-yhteensopivan ja natiivin API:n osoitteet sekä tunnistautumisohjeen. Tilitason **Alueet ja lisärajat** -osiossa voi kirjata tilin saatavuuden, palvelualueet, datan käsittelyalueet, samanaikaiset pyynnöt sekä päivittäisen Neuron-kiintiön ja UTC-nollausajan. Mallikohtaiset samanaikaisuusrajat syötetään riveittäin muodossa `malli = määrä`. Tiedot tallentuvat katalogin TOML-määritykseen.

Palvelukatalogin **Yhteys ja palveluntarjoaja** -osiossa voi muokata palveluntarjoajan maata ja aluetta. Kentät lukevat ja tallentavat olemassa olevat TOML-avaimet `provider.country` ja `provider.region`. Kenttäotsikot seuraavat käyttöliittymän kieltä, ja arvot säilyvät kirjoitetussa muodossa.

**Muokkaa oletuslistoja…** avaa ikkunan, jossa voi muokata tilitasojen oletustasoja, maita ja alueita (lisääminen, muokkaus, poisto). Tallenna kirjoittaa tiedot projektin data-hakemistoon (`src/forgepath/ui/gtk4/data/catalog_defaults.json`), ja sama tiedosto luetaan käyttöliittymän käynnistyksessä.

Jos oma palvelumääritys on muuttunut lomakkeen avaamisen jälkeen tai sitä ei ole avattu, tallennus estetään. Avaa oma määritys uudelleen ennen tallennusta.

Maa- ja aluevalikoissa on haku. Avatun määrityksen arvo näkyy valikon ensimmäisenä. Maiden vaihtoehdot ovat suomeksi tai englanniksi käyttöliittymän kielen mukaan. Alueiden valinnat tallentuvat samoilla tunnisteilla molemmilla kielillä. Valikoissa on katalogissa käytettyjä maita ja alueita sekä määrityksen nykyinen arvo.

**Tunnistautumistapa** tallentaa katalogiin Bearer-tokenin, API-avaimen otsakkeen tai valinnan ilman tunnistautumista. Aiempi mukautettu määritys näkyy omana vaihtoehtonaan. **Tunnistautumisohje** on erillinen tekstikenttä. Katalogivalinta kuvaa palvelun vaatimuksen, ja ajon tuki riippuu valitusta sovittimesta.

Mallilistan URL:n vieressä **Nouda** lukee HTTPS-mallilistan OpenAI-yhteensopivassa muodossa ja yhdistää mallit lomakkeeseen riveittäin. Tallenna määritys erikseen.

**Mallit → Salli mallinvaihto** lukee ja tallentaa määrityksen `provider.model_switching`-arvon Katalogissa ja Omissa palveluissa. Python-ajon varamallit määritellään reititysasetuksissa.

Virheenkäsittelypohjan valinta tallentuu palvelun TOML-tiedoston viimeiseen `[template_selection]`-osioon `error_template`-viitteeksi. Testikonfiguraation valmistelu esivalitsee tallennetun pohjan. Olemassa olevat `errors`-määritykset säilyvät.

Pilvipalveluntarjoajat-ikkunassa on tavalliset pienennys-, suurennus- ja sulkemispainikkeet. Ikkuna muistaa suljettaessa koon ja suurennustilan seuraavaa avaamista varten.

Anthropicin `https://api.anthropic.com/v1/models` voidaan noutaa, kun API-avain löytyy prosessin ympäristöstä tai Forgepathin käyttäjäkohtaisesta `.env`-tiedostosta. Haku lähettää avaimen ja `anthropic-version`-otsakkeen tähän osoitteeseen. Muille OpenAI-yhteensopiville mallilistoille **Nouda** tukee Bearer-, X-API-Key- ja api_key-tunnistautumista. Aseta katalogissa tunnistautumistapa ja avaimen ympäristömuuttujan nimi. Avain lähetetään vain, jos mallilistan HTTPS-palvelin ja portti vastaavat jotakin määritettyä API-osoitetta. Ilman tunnistautumistapaa haku on julkinen. Nouda kokeilee ensin julkista hakua muille kuin Anthropicin omalle päätepisteelle.

**Nouda** tarkistaa avaimen ensin prosessin ympäristöstä ja sitten tiedostosta `~/.config/forgepath/.env` (XDG-asetushakemisto huomioiden). Tiedosto luetaan noudon yhteydessä.

## Erillinen mallilistan osoite

**Mallilistan URL** (`provider.models_addr`) on itsenäinen osoite. OVHcloudissa tähän voi käyttää `https://catalog.endpoints.ai.ovh.net/rest/v1/models_v2` ja inferenssin perusosoitteeksi `https://oai.endpoints.kepler.ai.cloud.ovh.net/v1`. **Nouda** lukee katalogin mallitunnisteet joko JSON-listasta tai OpenAI-tyylisestä `data`-listasta. Julkinen mallihaku ei tarvitse API-avainta.

**Ohjelman asetukset → Palvelukatalogin kansio** vaihtaa pilvipalvelulomakkeen TOML-kansion. Tyhjä kenttä käyttää oletuksena `routers/`-hakemiston hakua. GTK4:n käyttäjäkohtainen `routers/`-kansio täydentää katalogia. Samalla palvelutunnuksella ensisijainen kansio voittaa. Suhteellinen polku tulkitaan GTK4:n `settings.toml`-tiedoston hakemistosta. Muutos tulee voimaan, kun avaat pilvipalvelulomakkeen uudelleen.

### Pohjien tuonti ja käyttöönotto

Pilvipalveluntarjoajat-ikkunan **Tuo palveluntarjoaja (TOML)** lisää jaetun palveluntarjoajan määrityksen käyttäjän kirjastoon. **Vie palveluntarjoaja (TOML)** vie TOML-näkymän sisällön jaettavaksi. Jos muokkaat lomaketta, siirrä muutokset ensin TOML-näkymään.

**Prepare test configuration** hyväksyy version 1 palvelupohjan, jonka `[research]`-tilana on `checked` tai `verified_with_account_limits`. Anna tarvittaessa konkreettinen API-osoite ja avaimen ympäristömuuttujan nimi, valitse mallit ja anna olemassa olevat roolit. **Use all listed models** kopioi pohjan mallilistan järjestyksessä. Voit valita myös virhesääntöpohjan.

Valitse **Account tier** tilisi mukaan. Tilikohtaiseksi tarkastetulle pohjalle (`verified_with_account_limits`) valinta on pakollinen. Tuonti käyttää kyseisen tason yleisiä `limits`-arvoja ja korvaa ne mallille annetuilta osin `model_limits`-arvoilla. Esikatselussa näkyy tuotu kiintiödata. Ajossa pyyntökiintiöt tulevat nykyisestä kiintiökatalogista.

**Preview** näyttää uudet tarjoajamerkinnät ja rooliketjujen muutokset. **Write test configuration** luo validoidun `config.router-test-*.toml`-kopion lähtöasetuksen viereen, jotta suhteelliset polut säilyvät. Avaa kopio `forgepath config validate --config POLKU` -komennolla tai valitse se testiajoon `--config POLKU` -valinnalla. Virhepohjan valinta tallentuu kopion `[router_templates]`-tauluun. Kun haluat käyttää pohjaa ajossa, lisää pohjan tunnus kyseisen tarjoajan `error_policy`-kenttään testikopiossa.
