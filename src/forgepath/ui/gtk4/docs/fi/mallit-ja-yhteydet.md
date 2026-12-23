# Mallit ja palveluyhteydet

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

**Saatavilla**-osio käyttää moottorikohtaista katalogilähdettä ja välimuistia. Ollamalle katalogi haetaan `https://ollama.com/api/tags`-osoitteesta ja tallennetaan tiedostoon `~/.cache/forgepath/ui/gtk4/ollama-models.toml`. Jos välimuistia ei ole, Forgepath luo sen mukana toimitetusta oletuskatalogista. Paikallisille GGUF/HF-työnkuluille (esim. llama.cpp/LocalAI-profiilit) katalogi haetaan Hugging Facen mallilistasta (GGUF-suodatus) ja välimuistitetaan tiedostoon `~/.cache/forgepath/ui/gtk4/huggingface-gguf-models.toml`. **Päivitä** hakee valitun moottorin katalogin uudelleen, päivittää välimuistin ja näyttää asennetut mallit. Jos verkkohaku epäonnistuu, näytetään välimuistissa oleva katalogi. Jo asennetut mallit suodatetaan pois tunnuksen tai manifestitunnisteen perusteella.

Lataus/tuonti käyttää samaa yhteistä edistymisrajapintaa (fraction/ladatut tavut/kokotavut/tila) ja samaa GTK4-etenemispalkkia. Ollama käyttää `ollama pull` -latausta (prosentti ja koko, kun saatavilla). Hugging Face -tiedostolataus tukee suoraa tiedostoviitettä (`owner/repo::tiedosto.gguf` tai suora URL) ja käyttää curl-latausta paikalliseen Forgepath-välimuistiin. LocalAI tukee tuontia `POST /models/import-uri` -rajapinnan kautta (`owner/repo` tai URI). vLLM/SGLang eivät käytä Ollama-tyyppistä kesken ajon katalogilatausta; niille mallin valinta tapahtuu palvelimen käynnistys-/malliasetuksella.

Ollaman **Lisää malli** lataa mallin tunnuksen perusteella käytössä olevalle Ollama-palvelimelle. Ikkuna näyttää latauksen tilarivin alla etenemispalkin, jossa näkyy prosentti ja koko (X / Y), kun Ollama ilmoittaa ne, tai muu vaihe kuten tarkistus tai kirjoitus. Latauskomennon voi keskeyttää. Asennetun mallin rivin kolmen pisteen valikon **Poista malli** avaa vahvistuksen ennen poistoa palvelimelta. Lataus ja poisto käyttävät PATHista löytyvää Ollama-komentoa.

## Paikalliset ja mukautetut palvelut

Katalogi lukee myös paikalliset pohjat `routers/local/`-alikansiosta.

Paikallisen moottorin valitsin täydentää sisäänrakennettuja vaihtoehtoja paikallisilla katalogipohjilla.

Mukautetun palvelun valikko näyttää tarkistetut pilvipalvelut katalogista ja omista määrityksistä. Oma määritys ratkaisee tarkistustilan samalla tunnisteella. **Mukautettu** avaa käsin täytettävän määrityksen.

Lisää toinen Ollama-yhteys paikallisen moottorin asetuksista omalla nimellä ja osoitteella. Lisäyhteydet näkyvät projektin Paikalliset-listassa erikseen, ja jokaiselle voi valita oman mallin, roolin ja käyttötavan. Mallikentän voi täyttää myös Käytössä-näkymän paikallisen varayhteyden lomakkeessa; tyhjä arvo käyttää moottorin oletusmallia.
