# Virhesäännöt ja simulointi

Blueprintin **Simuloi** käyttää PATHissa olevaa `forgepath errors simulate` -komentoa. Käytä Forgepath-versiota, jossa komento on mukana. Syötä HTTP-status, palvelutunnus, virhekoodi tai virheviesti simuloitavan vastauksen mukaan. Tulos näyttää osuneen säännön, virhekoodin ja jäähypolitiikan. Säännön ehtoja voi muokata tarkastimen `when (TOML)` -kentässä.

GTK4-binääri sisältää yleisen OpenAI-yhteensopivan pohjan ja erillisen Cloudflare Workers AI -pohjan. Cloudflare-reititinprofiili valitsee Cloudflare-pohjan automaattisesti. **Import error TOML** lisää jaetun virhesääntöpohjan `~/.config/forgepath/error-rules/`-kirjastoon (tai vastaavaan XDG-asetushakemistoon). Valitse pohja listalta ja avaa se **Open Error Blueprint** -painikkeella. **Export error TOML** vie muokatun pohjan uuteen tiedostoon.

**Virheenkäsittely**-valikko listaa myös tiedostopohjat projektin `error-rules/`-hakemistosta, Forgepathin lähdepuun `src/forgepath/data/error-rules/`-hakemistosta ja jaetusta asetuskirjastosta. Valikossa näkyvät virhesääntöpohjiksi tunnistetut TOML-tiedostot. **Lataa vaihtoehdot** lukee listan uudelleen.

Kun palvelun virhepohja on TOML-tiedosto, **Avaa egui-editorissa** avaa kyseisen tiedoston suoraan. Painike on sekä **Palveluntarjoajat → Virheenkäsittely** -osiossa että projektin **Mallit ja palvelut** -välilehdellä niillä pilvi- ja paikallispalveluilla, joiden palvelupohja viittaa tiedostoon. Valitse ensin egui-editorin ohjelmatiedosto **Ohjelman asetuksissa**. Sisäänrakennetun virhepohjan voi korvata **Tuo virhe-TOML** -toiminnolla lisätyllä TOML-tiedostolla.

## Tarjoajapaketin raportti

Valitse reititinprofiilien editorin vientiosiosta **Avaa tarjoajapaketti…** ja valitse paikallinen `.fpp`-tiedosto. Raportti näyttää paketin päätiedoston ja muut tiedostot, validoinnin tuloksen, yksittäisten testien odotetut ja toteutuneet tulokset sekä parseriprofiilin viittaukset ja ratkaistut parseriasetukset. Testit ajetaan paikallisesti validoinnin onnistuttua. Toiminto käyttää Forgepathin `providers package-view` -komentoa.

Valitse raportista **Tuo säännöt Blueprint-editoriin**, muokkaa ehtoa ja hyväksy muutos. **Vie tarjoajapaketti…** kirjoittaa muokatun säännöstön uuteen `.fpp`-tiedostoon ja ajaa alkuperäiset testit. **Tuo säännöt Blueprint-editoriin** avaa paikallisen luonnoksen. Paketin asentaminen reitittimen käyttöön on erillinen paketinhallinnan toiminto. Viety säännöstö sisältää ratkaistut parseriasetukset ja perityt säännöt.

## Rinnakkainen policyeditori

[egui-prototyyppi](../../../egui/README.md) käynnistyy omana ikkunanaan. Voit avata
saman virhesääntöpohjan molemmissa editoreissa ja verrata simulaation reittejä.

## Yhteinen simulaatioarkisto

**Simuloi ja arkistoi** tallentaa nykyiset syötteet ja säännöstön simulaatiotuloksen yhteiseen arkistoon. **Päivitä arkisto** näyttää myös egui-editorin tallentamat ajot. Valitse ajo ja käytä **Toista arkistoitu ajo** tai **Vertaa nykyiseen**. Vertailu käyttää tallennettuja syötteitä molempiin säännöstöihin ja näyttää muuttuneet osumat sekä käytetyt säännöstöjen tarkistussummat.

Arkisto sijaitsee tiedostossa `$XDG_DATA_HOME/forgepath/simulation-archive.sqlite` (oletuksena `~/.local/share`). Tunnistettavat salaisuudet peitetään ennen tallennusta. Raportti merkitsee puhdistetut syötteet. Säännöstöä, jonka tarkka toisto edellyttäisi havaittujen salaisuuksien tallentamista, ei arkistoida.

**Aja reititysskenaario…** avaa paikallisen JSON-tiedoston ja näyttää virtuaaliajan yritykset, jäähyt ja uusinnat. [Skenaariomuoto ja esimerkki](../../../../../../docs/suunnitelmat/provider-package-and-blueprint-editor.md#reitityksen-virheketjut-virtuaaliajassa)

## Simulaatiohistoria

Error Blueprint tallentaa viimeiset 100 valmistunutta simulaatiota virhepohjaa kohti paikalliseen SQLite-tietokantaan (`$XDG_DATA_HOME/forgepath/ui/gtk4/error-simulations.sqlite`, oletuksena `~/.local/share`-hakemiston alla). Historia säilyy editorin sulkemisen ja uudelleenavauksen yli.

Valitse vanha ajo **Simulaatiohistoria**-valikosta. **Avaa tulos** näyttää aiemmin kirjatun säännön, virheluokan ja jäähypolitiikan. **Käytä syötettä** täyttää aiemman HTTP-statuksen, palvelutunnuksen, virhekoodin ja viestin. Aja täytetty syöte nykyisellä virhepohjalla painamalla **Simuloi**. Tunnistetut salaisuudet peitetään ennen syötteen tallennusta.
