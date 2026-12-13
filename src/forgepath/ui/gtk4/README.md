# Forgepath GTK4 UI (opt-in, Linux, Rust)

Erillinen GTK4/Libadwaita-käyttöliittymä Forgepathille. UI on asiakas: ydin/CLI pysyy vakiona.

## Tila

- **Vaihe 1:** domain-logiikka (komennot, tilakone, eventit), runner-adapteri, recent-projects ja append-only chat-loki testattavissa ilman GTK-riippuvuuksia.
- **Vaihe 2 (koodi kytketty, GUI-käännös vaatii GTK4-dev):** sidebar avaa projektin/viimeaikaiset, composer lähettää chatin, `/run` käynnistää `forgepath --json --dry-run` runnerin taustasäikeessä, JSONL-eventit streamataan chat-näkymään, viestit lokitetaan append-only JSONL:ään. GTK4-ikkuna on `gui`-feature:n takana.

Komento `/cancel` pysäyttää käynnissä olevan Forgepath-prosessin myös sen jälkeen, kun prosessi on sulkenut stdoutin. Chat näyttää ajon päättymisen, peruutuksen tai prosessi- ja tulostevirheet.

## Suunnitteluchat

Luo tai avaa projekti yläpalkin valikosta tai avaa viimeaikainen projekti sivupalkista. Ohjelman ja projektin asetukset löytyvät yläpalkin valikosta. Valitse sitten **Uusi keskustelu** tai avaa jokin projektin aiemmista keskusteluista. Ennen keskustelutunnisteita tallentuneet viestit löytyvät projektin **Aiempi keskustelu** -kohdasta. Vedä jakajaa muuttaaksesi sivupalkin leveyttä. Yläpalkin sivupalkkipainike näyttää tai piilottaa sen.

Suunnittelukentän vasemmassa alakulmassa oleva klemmaripainike (**Liitä tekstitiedosto**) tallentaa kopion valitsemasi UTF-8-tiedoston sisällöstä aktiiviseen keskusteluun. Liitteen enimmäiskoko on 256 KiB. Viestit ja liitteet tallentuvat paikalliseen `gtk4-chat.jsonl`-historiaan. Chat ja `/plan` palauttavat tässä vaiheessa vakiovastaukset.

Suunnittelukentän alla **Valitse malli** avaa Ollaman asennettujen keskustelumallien listan. Hakukenttä suodattaa listaa nimen perusteella. Valittu malli näkyy valikon painikkeessa ja on merkitty listassa. Valinta tallennetaan UI-asetuksiin. Mallien listaus käyttää PATHista löytyvää `ollama`-komentoa ja sen normaalia palvelinasetusta.

Sivupalkin alareunasta avautuva **Palvelut**-valikko näyttää paikallisen Ollaman ja tallennetut pilvipalvelut. Pyöreä valitsin vaihtaa aktiivisen palvelun ja sen mallit. Kynä avaa kyseisen palvelun asetukset ja roskakori poistaa palvelun valikosta. Ollaman asennus ja mallit säilyvät koneella.

Paikalliselle Ollamalle voi asettaa oman nimen ja palvelinosoitteen. Tyhjä osoite käyttää Ollaman normaalia `OLLAMA_HOST`-asetusta. **Ready** tarkoittaa, että Ollaman mallilista vastasi. Forgepath käyttää `ollama list` -komentoa tai paikallista HTTP-rajapintaa, jos komentoa ei ole käytettävissä.

**+ Lisää palvelu** avaa kolme vaihtoehtoa.

- **Aseta se minulle** ja **Yhdistä olemassa olevaan** avaavat paikallisen moottorin valinnan. Vaihtoehdot ovat Ollama, vLLM, SGLang, LocalAI ja llama.cpp. Oletusosoite luetaan palveluntarjoajan määrityksestä. Ollamalle aiemmin määritetty palvelinosoite tai `OLLAMA_HOST` on etusijalla.
- Forgepath kokeilee vain tämän koneen osoitteita. Ollamalle käytetään sen omaa mallilistaa ja muille moottoreille OpenAI-yhteensopivaa mallilistaa. **Tarkista yhteys** tarkistaa muokatun osoitteen. **Käytä olemassa olevaa palvelinta** tallentaa toimivan yhteyden ja näyttää mallit valitsimessa. Yhteys käyttää `curl`-komentoa ja `local_probe_timeout_seconds`-asetusta. Tunnistautumista vaativat palvelimet näkyvät erikseen.
- Jos palvelin ei vastaa, valitun moottorin asennusohjeen voi avata samasta ikkunasta. Automaattinen asennus ja keskustelun lähetys paikallisille moottoreille ovat vielä työn alla.
- **Pilvipalvelu** avaa mukautetun yhteyslomakkeen. Valinta täydentää palvelun oletukset saatavilla olevasta `routers/*.toml`-pohjasta. API-avaimesta tallennetaan env-tiedoston ja muuttujan nimi tai avainnipun merkinnän nimi.
- **Tallenna ja yhdistä** tallentaa profiilin paikallisiin GTK4-asetuksiin. Kun OpenRouterin automaattinen mallihaku on valittuna, GTK4 hakee julkisen mallilistan `curl`-komennolla. Osoite, aikaraja ja mahdollinen `models_max_bytes`-raja luetaan palveluntarjoajan määrityksestä. Automaattisen mallinhaun alla voi valita ensisijaisen mallin ja lisätä varamalleja käyttöjärjestyksessä. Valitse jokaiselle riville eri malli. Muuta käyttöjärjestystä vetämällä rivejä niiden vasemman reunan kahvasta. Aiemmin tallennettu yksittäinen varamalli näkyy listan ensimmäisenä. Valitsimet sisältävät myös käsin lisätyt mallit ja näyttävät hakuhäiriössä TOML-pohjan mallit. Mallivalinnat ja onnistuneen haun mallilista tallentuvat profiiliin. Onnistunut tallennus sulkee lomakkeen. Hakuhäiriön jälkeen profiili tallentuu ja lomake jää auki. Pilvipalvelun käyttö suunnitteluchatissa, varamalliin siirtyminen ja jakamisluvan tarkistus ovat työn alla.

## Mallit

**Yläpalkin valikko → Mallit** näyttää aktiivisen palvelun mallit. Hakukenttä suodattaa mallinimellä, **Päivitä** lukee paikallisen mallilistan uudelleen ja **Käytä** vaihtaa chatin mallivalinnan. Pilvipalveluille näkyvät profiiliin tallennetut mallit.

**Asennetut** näyttää mallin koko tunnuksen, käyttötarkoituksen ja koon. Napsauta **Asennetut**-otsikkoriviä taittaaksesi tai avataksesi listan. Otsikon nuoli näyttää listan tilan. Kummankin mallilistan **>>**-painike avaa **Versiot ja GPU** -ikkunan, joka näyttää katalogin pienemmät ja suuremmat versiot samasta malliperheestä, Ollaman ilmoittaman suoritinjaon sekä paikallisten NVIDIA-korttien ajuriversiot ja käytetyn sekä kokonais-VRAMin.

**Saatavilla**-osio käyttää moottorikohtaista katalogilähdettä ja välimuistia. Ollamalle katalogi haetaan `https://ollama.com/api/tags`-osoitteesta ja tallennetaan tiedostoon `~/.cache/forgepath/ollama-models.toml`. Jos välimuistia ei ole, Forgepath luo sen mukana toimitetusta oletuskatalogista. Paikallisille GGUF/HF-työnkuluille (esim. llama.cpp/LocalAI-profiilit) katalogi haetaan Hugging Facen mallilistasta (GGUF-suodatus) ja välimuistitetaan tiedostoon `~/.cache/forgepath/huggingface-gguf-models.toml`. **Päivitä** hakee valitun moottorin katalogin uudelleen, päivittää välimuistin ja näyttää asennetut mallit. Jos verkkohaku epäonnistuu, näytetään välimuistissa oleva katalogi. Jo asennetut mallit suodatetaan pois tunnuksen tai manifestitunnisteen perusteella.

Lataus/tuonti käyttää samaa yhteistä edistymisrajapintaa (fraction/ladatut tavut/kokotavut/tila) ja samaa GTK4-etenemispalkkia. Ollama käyttää `ollama pull` -latausta (prosentti ja koko, kun saatavilla). Hugging Face -tiedostolataus tukee suoraa tiedostoviitettä (`owner/repo::tiedosto.gguf` tai suora URL) ja käyttää curl-latausta paikalliseen Forgepath-välimuistiin. LocalAI tukee tuontia `POST /models/import-uri` -rajapinnan kautta (`owner/repo` tai URI). vLLM/SGLang eivät käytä Ollama-tyyppistä kesken ajon katalogilatausta; niille mallin valinta tapahtuu palvelimen käynnistys-/malliasetuksella.

Ollaman **Lisää malli** lataa mallin tunnuksen perusteella käytössä olevalle Ollama-palvelimelle. Ikkuna näyttää latauksen tilarivin alla etenemispalkin, jossa näkyy prosentti ja koko (X / Y), kun Ollama ilmoittaa ne, tai muu vaihe kuten tarkistus tai kirjoitus. Latauskomennon voi keskeyttää. Asennetun mallin rivin kolmen pisteen valikon **Poista malli** avaa vahvistuksen ennen poistoa palvelimelta. Lataus ja poisto käyttävät PATHista löytyvää Ollama-komentoa.

## Asetukset

- UI-asetukset (GTK4): `~/.config/forgepath/ui/gtk4/settings.toml`
- Projektin UI-asetukset (GTK4): `~/.config/forgepath/projects/<project-name>.toml` (esim. `My Repo.toml`)
- Router UI-draftit (GTK4): `~/.config/forgepath/ui/gtk4/routers/`
- Core-asetukset (read-only UI:lle): `~/.config/forgepath/config.toml`

**Ohjelman asetukset → Palvelukatalogin kansio** vaihtaa pilvipalvelulomakkeen TOML-kansion. Tyhjä kenttä käyttää oletuksena `routers/`-hakemiston hakua. GTK4:n käyttäjäkohtainen `routers/`-kansio täydentää katalogia. Samalla palvelutunnuksella ensisijainen kansio voittaa. Suhteellinen polku tulkitaan GTK4:n `settings.toml`-tiedoston hakemistosta. Muutos tulee voimaan, kun avaat pilvipalvelulomakkeen uudelleen.

### Pohjien tuonti ja käyttöönotto

Pilvipalveluntarjoajat-ikkunan **Tuo palveluntarjoaja (TOML)** lisää jaetun palveluntarjoajan määrityksen käyttäjän kirjastoon. **Vie palveluntarjoaja (TOML)** vie TOML-näkymän sisällön jaettavaksi. Jos muokkaat lomaketta, siirrä muutokset ensin TOML-näkymään.

**Prepare test configuration** hyväksyy version 1 palvelupohjan, jonka `[research]`-tilana on `checked` tai `verified_with_account_limits`. Anna tarvittaessa konkreettinen API-osoite ja avaimen ympäristömuuttujan nimi, valitse mallit ja anna olemassa olevat roolit. **Use all listed models** kopioi pohjan mallilistan järjestyksessä. Voit valita myös virhesääntöpohjan.

Valitse **Account tier** tilisi mukaan. Tilikohtaiseksi tarkastetulle pohjalle (`verified_with_account_limits`) valinta on pakollinen. Tuonti käyttää kyseisen tason yleisiä `limits`-arvoja ja korvaa ne mallille annetuilta osin `model_limits`-arvoilla. Esikatselussa näkyy tuotu kiintiödata. Ajossa pyyntökiintiöt tulevat nykyisestä kiintiökatalogista.

**Preview** näyttää uudet tarjoajamerkinnät ja rooliketjujen muutokset. **Write test configuration** luo validoidun `config.router-test-*.toml`-kopion lähtöasetuksen viereen, jotta suhteelliset polut säilyvät. Avaa kopio `forgepath config validate --config POLKU` -komennolla tai valitse se testiajoon `--config POLKU` -valinnalla. Virhepohjan valinta tallentuu kopion `[router_templates]`-tauluun. Kun haluat käyttää pohjaa ajossa, lisää pohjan tunnus kyseisen tarjoajan `error_policy`-kenttään testikopiossa.

### Virhesääntöjen simulointi

Blueprintin **Simuloi** käyttää PATHissa olevaa `forgepath errors simulate` -komentoa. Käytä Forgepath-versiota, jossa komento on mukana. Syötä HTTP-status, palvelutunnus, virhekoodi tai virheviesti simuloitavan vastauksen mukaan. Tulos näyttää osuneen säännön, virhekoodin ja jäähypolitiikan. Säännön ehtoja voi muokata tarkastimen `when (TOML)` -kentässä.

Sisäänrakennettu virhepohja on GTK4-binäärissä. **Import error TOML** lisää jaetun virhesääntöpohjan `~/.config/forgepath/error-rules/`-kirjastoon (tai vastaavaan XDG-asetushakemistoon). Valitse pohja listalta ja avaa se **Open Error Blueprint** -painikkeella. **Export error TOML** vie muokatun pohjan uuteen tiedostoon.

## Rakenne

```text
src/forgepath/ui/gtk4/
  Cargo.toml
  README.md
  src/
    main.rs
    app.rs              # GUI bootstrap (feature = gui)
    domain/
      commands.rs       # /plan /run /merge + suomi-aliakset
      events.rs         # Forgepath --json event + chat message
      task.rs           # persisted task state machine
    ui/
      sidebar.rs        # settings / new-open project / recent projects
      chat_view.rs      # event/chat stream
      composer.rs       # bottom text input + send
    services/
      projects.rs       # recent projects (XDG state JSON)
      runner.rs         # forgepath CLI --json subprocess adapter
      state_store.rs    # append-only chat JSONL + basic redaction
```

## Kehitys

```bash
cd src/forgepath/ui/gtk4

# Domain/services -testit (ei vaadi GTK4-dev-paketteja)
cargo test

# GUI (vaatii gtk4/libadwaita dev -paketit)
cargo run --features gui
```

## Periaatteet

- Opt-in Linux desktop UI.
- Ei duplikoi agenttilogiikkaa.
- Käyttää Forgepathin sopimuksia: CLI, `--json` JSONL, trace/audit, config.
- Chat-loki on source of truth; vektori-indeksi johdetaan myöhemmin.

## Rinnakkainen policyeditori

[egui-prototyyppi](../egui/README.md) käynnistyy omana ikkunanaan. Voit avata
saman virhesääntöpohjan molemmissa editoreissa ja verrata simulaation reittejä.

### Palveluntarjoajien määritysten muokkaus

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

Jos oma palvelumääritys on muuttunut lomakkeen avaamisen jälkeen tai sitä ei ole avattu, tallennus estetään. Avaa oma määritys uudelleen ennen tallennusta.

Maa- ja aluevalikoissa on haku. Avatun määrityksen arvo näkyy valikon ensimmäisenä. Maiden vaihtoehdot ovat suomeksi tai englanniksi käyttöliittymän kielen mukaan. Alueiden valinnat tallentuvat samoilla tunnisteilla molemmilla kielillä. Valikoissa on katalogissa käytettyjä maita ja alueita sekä määrityksen nykyinen arvo.

**Tunnistautumistapa** tallentaa katalogiin Bearer-tokenin, API-avaimen otsakkeen tai valinnan ilman tunnistautumista. Aiempi mukautettu määritys näkyy omana vaihtoehtonaan. **Tunnistautumisohje** on erillinen tekstikenttä. Katalogivalinta kuvaa palvelun vaatimuksen, ja ajon tuki riippuu valitusta sovittimesta.

Mallilistan URL:n vieressä **Nouda** lukee HTTPS-mallilistan OpenAI-yhteensopivassa muodossa ja yhdistää mallit lomakkeeseen riveittäin. Tallenna määritys erikseen.

**Mallit → Salli mallinvaihto** lukee ja tallentaa määrityksen `provider.model_switching`-arvon Katalogissa ja Omissa palveluissa. Python-ajon varamallit määritellään reititysasetuksissa.

Virheenkäsittelypohjan valinta tallentuu palvelun TOML-tiedoston viimeiseen `[template_selection]`-osioon `error_template`-viitteeksi. Testikonfiguraation valmistelu esivalitsee tallennetun pohjan. Olemassa olevat `errors`-määritykset säilyvät.

Pilvipalveluntarjoajat-ikkunassa on tavalliset pienennys-, suurennus- ja sulkemispainikkeet. Ikkuna muistaa suljettaessa koon ja suurennustilan seuraavaa avaamista varten.

Anthropicin `https://api.anthropic.com/v1/models` voidaan noutaa, kun API-avain löytyy prosessin ympäristöstä tai Forgepathin käyttäjäkohtaisesta `.env`-tiedostosta. Haku lähettää avaimen ja `anthropic-version`-otsakkeen tähän osoitteeseen. Muille OpenAI-yhteensopiville mallilistoille **Nouda** tukee Bearer-, X-API-Key- ja api_key-tunnistautumista. Aseta katalogissa tunnistautumistapa ja avaimen ympäristömuuttujan nimi. Avain lähetetään vain, jos mallilistan HTTPS-palvelin ja portti vastaavat jotakin määritettyä API-osoitetta. Ilman tunnistautumistapaa haku on julkinen. Nouda kokeilee ensin julkista hakua muille kuin Anthropicin omalle päätepisteelle.

**Nouda** tarkistaa avaimen ensin prosessin ympäristöstä ja sitten tiedostosta `~/.config/forgepath/.env` (XDG-asetushakemisto huomioiden). Tiedosto luetaan noudon yhteydessä.

Avaa **Projektiasetukset → Pilvipalveluiden osoiteparametrit**, valitse palvelu haettavasta valikosta ja paina **Lisää palvelu**. Suodattimia ovat Ilmainen, Maksullinen, Kokeilu, Käytön mukaan ja Ilmainen + käytön mukaan. Valikko lukee katalogin ja omat palvelut. Samalla tunnisteella oma määritys määrää nimen ja tilitasot. Osoitekentät yhdistetään molemmista määrityksistä. Näkyviin tulevat vain osoitemallien käyttämät kentät. Arvot ovat valinnaisia projektia tallennettaessa ja kenttien vihjeet kertovat, mistä arvot löytyvät. **Nouda** täyttää aktiivisen projektin arvoilla paikkamerkit `{resource_name}`, `{resource-name}`, `{account_id}`, `{accountid}`, `{account-id}`, `{workspace_id}`, `{workspaceid}`, `{workspace-id}` ja `{region}`. Katalogiin tallentuu osoitemalli.

Avaa **Projektin asetukset → Mallit ja palvelut**. Haun yläpuolelta voit valita **Paikalliset** tai **Pilvipalvelut**. Lista lukee Katalogin ja Omat palvelut ja näyttää vain tarkistetut tai tilikohtaisilla rajoilla tarkistetut määritykset. Oma määritys ratkaisee tarkistustilan, jos tunniste on sama. Paikallinen taso tai alue merkitsee palvelun paikalliseksi. Valitse palvelulle **Ei käytössä**, **Normaali** tai **Solmu** ja tallenna. Valinnat tallentuvat projektin GTK4-asetuksiin. Valitse palvelulle myös rooli. Planner-palvelut valitaan projektin toteutusasetuksiin. Solmu-palvelut voi lisätä reitityskaavioon sen palveluvalikosta. Kaavion ajo ja muiden suorien roolien Python-ajokytkentä ovat jatkotöitä.

Avaa projektiasetusten **Rakenne**-osio napsauttamalla sen otsikkoa. Kansiorakenteen asetusten alla olevassa **.gitignore**-editorissa voi liittää useita rivejä kerralla. **Lisää** tallentaa uudet rivit heti ja näyttää ne rivittyvinä tunnisteina, ja tunnisteen X poistaa kyseisen rivin. **Tallenna .gitignore** kirjoittaa muutokset projektin tiedostoon. Jos tiedosto on muuttunut avaamisen jälkeen, avaa projektiasetukset uudelleen ennen tallennusta.

Valitse **Projektin asetukset → Rakenne → Profiili** ja tallenna projektin asetukset. `/rakenne` ja `/rakenne luo` käyttävät tallennettua profiilia. **Lisää oletukset** tallentaa valitun profiilin puuttuvat säännöt heti. Tunnisteista tehtävät poistot tallennetaan erikseen. Uusien projektien oletusprofiili on `python_modular`.

**Projektin asetukset → Rakenne → Luo kansiorakenne** luo valitun profiilin puuttuvat kansiot heti. Toiminto ei tarvitse tekoälyä tai chat-komentoa. Toiminto täydentää myös puuttuvat .gitignore-oletukset, kun editorissa ei ole keskeneräisiä muutoksia. `python_modular` luo myös `.github/`-hakemiston.

Rust- ja monorepoprofiilien `target/` ohittaa Cargo-käännöstuotokset myös alikansioissa. Lisää päivitetty sääntö olemassa olevaan projektiin painamalla **Lisää oletukset**.

Rakenne näyttää valitun profiilin kansiot tunnisteina. Tila päivittyy, kun vaihdat profiilia tai luot kansiot.

Rakenne-osiossa voi lisätä omia kansioita syöttämällä yhden suhteellisen polun per rivi ja painamalla **Lisää**. Kansiot luodaan projektiin ja niiden tunnisteet tallentuvat projektiasetuksiin.

GTK4 tallentaa luodut ja avatut projektit tiedostoon `~/.config/forgepath/projects/gtk4-projects.json`. XDG-asetushakemisto huomioidaan ja kansio luodaan tarvittaessa.

**Luo uusi projekti → Valitse projektin rakenne** tallentaa profiilin projektiasetuksiin ja luo profiilin puuttuvat kansiot. Jos **Luo .gitignore** on valittu, tiedostoon lisätään saman profiilin puuttuvat oletussäännöt.

Kaikkien rakenneprofiilien .gitignore-oletukset sisältävät `.env`-säännön. `.env.example`-tiedoston voi lisätä versionhallintaan. Lisää sääntö aiempaan projektiin valitsemalla **Rakenne → Lisää oletukset**.

Projektiasetusten **Mallit ja palvelut** -välilehdellä rooli valitaan palveluriviltä. Suunnitteluchat käyttää pääikkunassa valitun palvelun mallia.

Katalogi lukee myös paikalliset pohjat `routers/local/`-alikansiosta.

Paikallisen moottorin valitsin täydentää sisäänrakennettuja vaihtoehtoja paikallisilla katalogipohjilla.

Mukautetun palvelun valikko näyttää tarkistetut pilvipalvelut katalogista ja omista määrityksistä. Oma määritys ratkaisee tarkistustilan samalla tunnisteella. **Mukautettu** avaa käsin täytettävän määrityksen.

Lisää toinen Ollama-yhteys paikallisen moottorin asetuksista omalla nimellä ja osoitteella. Lisäyhteydet näkyvät projektin Paikalliset-listassa erikseen ja niille voi valita oman roolin ja käyttötavan.

**Mallit ja palvelut → Paikalliset**: valitse moottori ja paina **Lisää**. Jokainen lisäys saa oman numeron, muokattavan palvelinosoitteen, käyttötavan ja roolin. Tallenna projektiasetukset. Solmu-yhteys voidaan lisätä kaavioon.

Numeroitu paikallisyhteys tallentuu vain, kun käyttötapa on **Normaali** tai **Solmu**. **Ei käytössä** poistaa yhteyden projektin tallennetuista asetuksista.

Projektin palveluhaun **Vain valitut** näyttää nykyisestä ryhmästä Normaali- ja Solmu-tilaan merkityt palvelut.

Projektiasetuksissa voi tallentaa **Plannerin ensisijaisen palvelun** ja **Plannerin varapalvelun** toteutusajoa varten. GTK4:n `/run` käyttää niitä tässä järjestyksessä tilapäisen ajokonfiguraation kautta. Suunnitteluchat käyttää pääikkunan palvelu- ja mallivalintaa. Valitse pääikkunassa Ollama ja sille paikallinen malli.

Avaa ohjelman valikosta **Suunnitteluchatin prompti**. Muokattu ja tallennettu prompti tulee käyttöön seuraavassa viestissä kaikissa projekteissa. **Palauta oletus** palauttaa oletustekstin editoriin, ja **Tallenna** ottaa sen käyttöön.

GTK4 etsii Forgepathin komentorivityökalun järjestyksessä `forgepath_bin` (GTK4:n settings.toml), PATH ja kehityskansion `.venv/bin/forgepath`.

Chatin **Kopioi keskustelu** kopioi näkymän viestit ja runnerin virheet leikepöydälle.

`/run <tehtävä>` käyttää antamaasi tehtävää. Voit kopioida suunnitelmasta tehtävään ne kohdat, jotka haluat antaa toteutusajolle.

Suunnitteluchatin oletusprompti pyytää toteutussuunnitelman lyhyenä Markdown-listana, jossa jokainen tehtävä alkaa merkinnällä `- [ ]`. Jos käytössä on oma prompti, uuden oletuksen voi ottaa käyttöön palauttamalla oletustekstin prompti-ikkunassa ja tallentamalla sen.

Chatin **Tallenna suunnitelma** -painike ja komento `/save plan` tallentavat viimeisimmän suunnitteluvastauksen uuteen `docs/plans/plan-N.md`-tiedostoon. Tarkistuslistaan poimitaan Markdown-tehtävärivit tai erikseen otsikoidun Markdown Task Checklist -osion numeroidut tehtävät. Tarkista tehtävät ennen toteutusajoa.

`/show plan-2.md` näyttää aktiivisen projektin `docs/plans/plan-2.md`-tiedoston chatissa.

`/run plan-2.md` lukee projektin `docs/plans/plan-2.md`-tiedoston Tasks-osion avoimet tehtävät ja suorittaa ne Forgepathilla yksi kerrallaan tiedoston järjestyksessä. Komento tekee muutoksia projektiin ja pysähtyy ensimmäiseen epäonnistuneeseen tehtävään. Jokainen onnistunut tehtävä merkitään tiedostoon `[x]` ennen seuraavan aloittamista. Aja sama komento uudelleen jatkaaksesi ensimmäisestä avoimesta tehtävästä. Jos suunnitelmaa muokataan ajon aikana, ajo pysähtyy, kun se yrittää tallentaa seuraavan merkinnän.

Chat näyttää käynnissä olevan tehtävän sekä valmiiden ja jäljellä olevien tehtävien määrät. Jäljellä oleviin lasketaan myös käynnissä oleva tehtävä, kunnes se valmistuu. Seuraava tehtävä käynnistyy automaattisesti, kun edellisen valmistuminen on tallennettu.

Suunnitelma-ajossa testitehtävä tunnistetaan tehtävän tekstistä (esimerkiksi `pytest`, `tests` tai `testaa`). Forgepath ajaa projektikansiossa `python -m pytest -q` käyttäen projektin `.venv/bin/python`-tulkkia tai `python3`:a. Jos testejä ei löydy, ne epäonnistuvat tai pytestiä ei voi ajaa, tehtävä jää auki ja ajo pysähtyy.

**Ajohistoria** avaa valitun projektin ajot päävalikosta. Laajenna ajo nähdäksesi tehtävän, malliyritykset järjestyksessä (rooli, tarjoaja, malli ja tulos) sekä tehtävän lopputilan. **Avaa diffi** ja **Avaa testitulos** avaavat tallennetut tiedot omiin ikkunoihinsa. Ajon aikana **Päivitä** lukee uudet tapahtumat. Vanhemmista ajoista mallitieto voi puuttua.

Jaetun kiintiön ohitusrivi säilyttää ohitushetken odotusajan. Uusissa ajoissa sen alla näkyy tallennettu päättymisaika paikallisessa aikavyöhykkeessä ja päivittyvä laskuri. Uusien SQLite-tapahtumien laskuri lukee poolin uusimman päättymisajan myös ikkunan ollessa auki. Jos tietokantatieto puuttuu, laskuri käyttää viimeksi saatua päättymisaikaa.

Kun jaettu jäähy päättyy, Ajohistoria näyttää, että mallia voi kokeilla uudelleen. SQLiteen kytketty laskuri seuraa samaa poolia myös jäähyn päätyttyä, joten uusi jäähy näkyy samassa ikkunassa.

Jaettuun jäähyyn pysähtyneen suunnitelma-ajon kohdalla **Kokeile uudelleen** aktivoituu jäähyn päätyttyä. Painike avaa chatin ja jatkaa suunnitelmaa ensimmäisestä avoimesta tehtävästä samalla tavalla kuin `/run plan-2.md`. Uusi jäähy poistaa painikkeen käytöstä.

CI ajaa Ajohistorian offline-ikkunatestin Xvfb-virtuaalinäytöllä jokaisella pushilla ja pull requestissa. Testin voi ajaa myös paikallisesti repon juuresta. Testi käyttää tilapäistä projektia ja paikallista CLI-testiohjelmaa.

```bash
GDK_BACKEND=x11 GTK_A11Y=none xvfb-run -a cargo test --offline --manifest-path src/forgepath/ui/gtk4/Cargo.toml --features gui retry_history_runs_open_task_end_to_end -- --ignored
```

**Mallilistan URL** (`provider.models_addr`) on itsenäinen osoite. OVHcloudissa tähän voi käyttää `https://catalog.endpoints.ai.ovh.net/rest/v1/models_v2` ja inferenssin perusosoitteeksi `https://oai.endpoints.kepler.ai.cloud.ovh.net/v1`. **Nouda** lukee katalogin mallitunnisteet joko JSON-listasta tai OpenAI-tyylisestä `data`-listasta. Julkinen mallihaku ei tarvitse API-avainta.

Projektiasetusten **Reitityksen tilatietokanta** vaikuttaa GTK4:stä käynnistettyihin toteutusajoihin. **Python-asetuksen mukaan** käyttää Pythonin asetusta. **Käytä oletustietokantaa (auto)**, **Oma SQLite-tiedosto** ja **Pois käytöstä** ohittavat sen projektikohtaisesti ajon väliaikaisessa asetustiedostossa. Alkuperäistä Pythonin asetustiedostoa ei muokata.
