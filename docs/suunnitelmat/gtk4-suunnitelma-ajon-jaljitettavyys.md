# Suunnitelma-ajon jäljitettävyys GTK4:ssä

**Tila:** Ajohistorian perustoteutus ja GTK4:n ajohistoriaikkuna käytössä. Ajohistoria näyttää tallennetut malliyritykset järjestyksessä sekä varalle vaihdon ja ohituksen syyt, kun ne on kirjattu.

Kun käyttäjä ajaa `/run plan-2.md`, saman tehtävän alle pitää voida avata toteutunut mallivalinta, hyväksytty diffi ja siihen liittyvä tarkistus. Jos ajo pysähtyy, chat näyttää tehtävän ja konkreettisen syyn.

GTK4 näyttää jo tehtävän nimen ja edistymisen. Pythonin tapahtumavirta kertoo ajon vaiheista ja jäljitys sisältää toteutuneet mallikutsut. GTK4:n pytest-tarkistus ajetaan erikseen ennen testitehtävän kuittaamista. Ensimmäinen vaihe yhdistää nämä tiedot.

## 1. Yhdistä tehtävä, diffi ja tarkistus

- Anna yhdelle `/run`-komennolle ajotunniste ja jokaiselle käynnistetylle tehtävälle oma tunniste. Tallenna suunnitelman polku, tehtävän järjestys ja teksti sekä linkit Python-prosessin jäljitystunnisteisiin. Uusi `/run` saa oman ajotunnisteensa ja lukee avoimet tehtävät suunnitelmasta.
- Käytä Pythonin rakenteista tapahtumavirtaa diffien ja mallikutsujen lähteenä. Tehtävän tietue erottaa ehdotetun, hylätyn ja käyttöön otetun diffin. Säilytä myös tyhjä diffi ja sen tila. Kytke tarkistus siihen versioon tai työpuun tilaan, jota se todella tarkisti.
- Kirjaa tarkistuksesta komento, paluukoodi ja tuloste tai viite siihen. Erottele onnistuminen, testivirhe, kerättyjen testien puuttuminen, käynnistysvirhe sekä tarkistus, jota tehtävä ei edellytä. Ensimmäinen toteutus käyttää nykyistä pytest-tarkistusta.
- Kirjaa tapahtumat sitä mukaa kuin ne valmistuvat paikalliseen GTK4:n ajohistoriaan. Ensimmäisessä versiossa riittää rakenteinen tapahtumaloki ja viitteet diffiin sekä tarkistustulokseen. Kun vaadittu tarkistus onnistuu, tallenna tulos ennen `[x]`-kuittausta. Jos kuittaus epäonnistuu, näytä että muutos saatettiin jo ottaa käyttöön ja tehtävä jäi auki.
- Tallenna käyttäjälle tarpeellinen näyttö ja käsittele diffiä sekä testitulostetta projektidatana. Käytä olemassa olevaa redaktiota avainten ja tunnistetietojen suojaamiseen. Näytä aiempien ajojen puuttuvat kentät tuntemattomina.

Ajohistoria tallentuu paikallisesti hakemistoon `~/.cache/forgepath/ui/gtk4/plan-runs/` (XDG-välimuisti). Yksi JSONL-tiedosto vastaa yhtä ajoa ja tehtävänumero yhdistää tapahtumat sen sisällä. Ensimmäinen toteutus tallentaa CLI:n lähettämän diff-tapahtuman ja pytestin tuloksen tehtävälle. Hylättyjen diffiehdotusten tallennus jää jatkotyöksi.

## 2. Näytä mallivalinta ja pysähtymisen syy chatissa

- Näytä tehtävän nimi ja edistymislaskurit kuten nykyisessä suunnitelma-ajossa. Lisää ajonaikainen rooli, tarjoaja ja malli heti kun Python-reititin on valinnut mallin kutsua varten. Jos kutsu vaihtuu varalle, näytä uusi malli ja vaihdon syy. Mallivalinta luetaan reitittimen tapahtumasta.
- Näytä tarkistusvaihe omalla tekstillään, esimerkiksi **Ajetaan pytest**. Anna avata tehtävän diffi ja testituloste samasta ajokohdasta. Pidä yhteenveto luettavana myös ilman värikoodeja.
- Näytä lopputila selkeänä syynä, esimerkiksi **Tehtävä 2 jäi auki. Pytest ei löytänyt testejä.** Muita syitä ovat diffi ei soveltunut, palveluvirhe, kuittauksen tallennus epäonnistui ja käyttäjä keskeytti ajon.
- Siirry seuraavaan tehtävään vasta kun nykyisen tehtävän tulos ja kuittaus on tallennettu. Jätä epäonnistunut tehtävä auki ja näytä jatkokomento. Jos diffi ehdittiin ottaa käyttöön ennen pysähdystä, kerro se ennen uutta ajoa.

## Hyväksymiskriteerit

- Kahden tehtävän paikallisessa koeajossa kummankin tehtävän mallikutsut, diffi ja tarkistus löytyvät oikean ajo- ja tehtävätunnisteen alta.
- Testaa tyhjä testitiedosto ja epäonnistuva testi. Kummassakin tapauksessa chat näyttää oikean syyn, tehtävä jää auki ja seuraava tehtävä odottaa. Onnistuneessa tapauksessa tarkistustulos tallentuu ja seuraava tehtävä alkaa.
- Simuloitu palveluvirhe näyttää alkuperäisen mallin ja toteutuneen varamallin oikeassa järjestyksessä. Harjoitusajo voidaan tehdä ilman pilvipyyntöjä.
- Keskeytetyn ajon tiedot voi avata myöhemmin. Uusi `/run` ohittaa kuitatut tehtävät ja epäonnistunut yritys löytyy alkuperäisen ajon historiasta.

## Paikalliset referenssit

- [Moose](/home/lahtis/koodi/repo2/ai/moose/src/providers/stream.rs) antaa vertailukohdan mallipalvelun tapahtumille Rust-käyttöliittymässä.
- [ICM Architect](/home/lahtis/koodi/repo2/ai/icm-architect/SKILL.md) kuvaa, miten työvaiheen syötteet, tulokset ja tarkistus tehdään näkyviksi. Sama ajatus ohjaa hyväksymiskriteereitä.
- [Barycenter](/home/lahtis/koodi/repo2/ai/barycenter/README.md) erottaa alkuperäisen lähteen yhteenvedosta. Forgepathin chatin yhteenvedosta avataan alkuperäinen diffi tai testituloste.
