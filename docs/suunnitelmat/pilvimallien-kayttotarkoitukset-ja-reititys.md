# Pilvimallien käyttötarkoitukset, hintatasot ja projektikohtainen reititys

Tavoite on käyttää mallien tunnettua soveltuvuutta ja projektin omia vaatimuksia jo ennen mallikutsua. Forgepath valitsee tehtävälle sopivan mallin projektissa käytössä olevista tarjoajista. Sama valinta tehdään myös varamalleille, jotta ajo ei kuluta yrityksiä malleihin, joiden tiedetään olevan vääränlaisia tehtävään.

GTK4:n **Pilvimallien valinta-apu** toimii lähtökohtana. Sen SQLite-tietokanta `~/.config/forgepath/data/help.sql` sisältää tarjoajat, mallit ja mallikohtaiset tagit. Mallin tunniste on tarjoajan tunnuksen ja tarjoajan oman mallitunnuksen yhdistelmä. Projektin käytössä olevat tarjoajat, roolit ja varaketjut tulevat projektiasetuksista.

## ML-CATALOG-1 — Käyttötarkoitukset ja hintatasot

- Täsmennä käyttötarkoitustagit ja Forgepath-rooleihin sopivuus. Esimerkkejä ovat koodaus, arkkitehtuuri, testaus, turvallisuustarkastus ja luokittelu. Säilytä tagien englanninkieliset tunnisteet ja käännettävät näyttönimet.
- Tallenna mallin tarjoajakohtainen saatavuus. Mallilla voi olla ilmainen taso, maksullinen taso, molemmat tai tuntematon saatavuus. Ilmaistason olemassaolo ja sen saatavuus käyttäjän tilille ovat eri tietoja. Varsinaiset API-hinnat kuuluvat hintaseurantatehtävään ML-PRICE-4.
- Tallenna tiedon lähde ja tarkistuspäivä. Käyttäjän merkintä, tarjoajan dokumentaatio ja toteutuneen ajon havainto pitää voida tunnistaa erikseen. Tekoälyn arvio voidaan ottaa talteen käyttäjän vahvistamana merkintänä.
- Näytä valinta-avussa käyttötarkoitus, hintatasot ja tietojen lähde. Haku voi rajata käyttötarkoituksen ja hintatason perusteella. Säilytä vanhat tagit tietokannan päivityksessä ja käsittele puuttuvat hintatiedot tuntemattomina.

GTK4 lukee automaattiset ominaisuustagit taustalla [Models.dev-katalogista](https://models.dev/api.json) ja [OpenRouterin Models API:sta](https://openrouter.ai/docs/api/api-reference/models/get-models). OpenRouterin reitit täsmäävät sen omiin mallitunnuksiin, myös varianttien osalta. Google AI Studion tunniste täsmäytetään Models.devin `google`-tarjoajaan ja vertailussa sallitaan Googlen `models/`-etuliite. Muille tarjoajille käytetään vastaavaa tarjoaja–malli-avainta, jos se löytyy katalogista. Tuonti tallentaa ilmoitetut modaliteetit, työkalukutsut, rakenteisen vastauksen, päättelyn ja saatavilla olevat tiedot avoimista painoista. Käyttötarkoituksia ja roolisopivuutta koskevat arviot säilyvät käyttäjän merkintöinä. SQLite säilyttää automaattisen tagin lähteen ja tarkistusajan. Hinnoittelutagit tulevat hintatuonnista. Saman mallitunnuksen puuttuvat tagit voidaan täydentää toiselta tarjoajalta lähdemerkinnällä `same_model`. Täydennys perustuu suoraan merkittyihin tageihin ja säilyttää tarjoajakohtaiset hinta-, saatavuus- ja alkuperätiedot. Perusmalli sekä `:free`- ja `-free`-variantit täydentävät puuttuvat muut tagit ja roolit toisiltaan.

[Gemini API:n mallilista](https://aistudio.google.com/api-reference/models/list-models) täydentää Google AI Studion tagit avaimella saatavan malliluettelon ilmoittamien toimintojen perusteella. [Hugging Face Hub](https://huggingface.co/docs/huggingface_hub/package_reference/hf_api) täydentää käyttötarkoitukset julkisen Inference Providers -listan mallikorttien `pipeline_tag`-kentästä. Tuonti täsmäyttää mallin repositoriotunnuksella ja rajaa haun tuhanteen malliin. Molemmat lähteet tallennetaan nykyisille tarjoaja–malli-avaimille samaan SQLite-tietokantaan. Uuden mallin lisääminen jonottaa vain sen mallin tagit. Tuonti käyttää paikallisia katalogitietoja sekä lähteen mallikohtaista hakua, jos tiedot puuttuvat välimuistista. Katalogi- ja tagihaku käynnistetään Päivitä-painikkeesta. Avaus ja sivunvaihto käyttävät SQLiteen tallennettuja tietoja.

Hyväksyntä. Sama mallitunnus voi olla yhdellä tarjoajalla ilmainen ja toisella maksullinen. Yhdelle tarjoajan mallille voi merkitä molemmat tasot, ja vanhat merkinnät näkyvät edelleen.

## ML-PRICE-4 — Pilvimallien API-hintaseuranta

Ensimmäinen vaihe täyttää GTK4:n **Pilvipalveluiden hintaseuranta** -sivun mallien API-hinnoilla. Hinnat liitetään tarjoajan mallitunnukseen ja käyttöreittiin. Jos mallilla on ilmainen ja maksullinen reitti, tallenna ne kahtena hintatietueena. Säilytä hintatason lisäksi tieto mahdollisesta kiintiöstä ja siitä, edellyttääkö ilmaisen reitin käyttäminen tilikohtaista pääsyä.

- Tallenna syöte- ja vastaustokenien hinnat erikseen. Tallenna myös valuutta, hinnoitteluyksikkö, hintalähde ja tarkistuspäivä. Merkitse puuttuva hinta tuntemattomaksi. Maksuttomaksi merkitty reitti voi silti olla kiintiöity.
- Käytä mallin API-palveluntarjoajan hinnastoa, mallikatalogia tai muuta lähdettä, josta kyseisen reitin hinta käy ilmi. Näytä lähde ja tarkistuspäivä hinnan rinnalla. Roolireititys voi käyttää hintatasoa projektin rajauksessa. Euromääräinen hinta tai hintahistoria ei ole ensimmäisen reititysvaiheen edellytys.
- Jätä virtuaalikoneiden, GPU:iden, tallennuksen ja verkkoliikenteen hinnat myöhempään, erilliseen näkymään. Arvioitavia infrastruktuurilähteitä ovat AWS Price List Query ja Bulk API, Azure Retail Prices API ja Google Cloud Billing Pricing API. Kolmannen osapuolen ehdokkaita ovat `mofcloud/cloud-pricing` ja GPU Economy MCP. Tarkista lähteiden kattavuus, käyttöehdot ja todennusvaatimukset ennen infrastruktuurivaiheen toteutusta.

Hyväksyntä. Sama tarjoajan malli voi näkyä kahtena reittinä. Ilmaisella reitillä näkyy mahdollinen kiintiö, ja maksullisella reitillä näkyvät erilliset syöte- ja vastaushinnat. Hintatiedon puuttuminen näkyy tuntemattomana. Ensimmäisen vaiheen sivu näyttää mallien API-hintoja.

### Ensimmäiset hintalähteet

| Tarjoaja | Mallit ja API-hinnat | Ilmaiset reitit ja käyttörajat |
| --- | --- | --- |
| OpenRouter | `GET https://openrouter.ai/api/v1/models` tarjoaa koneellisesti luettavan mallikatalogin ja mallikohtaisen `pricing`-tiedon. Tarkista syöte- ja vastaushinnat sekä muut veloitettavat erät erikseen. [Models API](https://openrouter.ai/docs/api/api-reference/models/list-all-models-and-their-properties), [hinnoittelun UKK](https://openrouter.ai/docs/faq#how-do-i-get-billed-for-my-usage-on-openrouter) | Säilytä `:free`-variantin tunniste omana reittinään. Huomioi, että myös muilla malleilla voi olla nollahinta ja että tilin ehdot voivat erota `:free`-varianteista. [Ilmaiset mallit](https://openrouter.ai/collections/free-models/), [käyttörajat](https://openrouter.ai/docs/api_reference/limits) |
| Groq | Virallinen Supported Models -taulukko julkaisee mallikohtaiset syöte- ja vastaushinnat. `GET https://api.groq.com/openai/v1/models` varmistaa mallitunnukset API-avaimella. Hinnat otetaan taulukosta ja yhdistetään mallin tarkalla tunnuksella. [Supported Models](https://console.groq.com/docs/models), [Models API](https://console.groq.com/docs/api-reference#models-list) | Rate Limits -sivun **Free Plan Limits** kertoo ilmaistason mallikohtaiset perusrajat. **Developer Plan Limits** kertoo maksullisen tason rajat. Organisaation todelliset rajat voivat poiketa taulukosta. [Rate Limits](https://console.groq.com/docs/rate-limits), [Billing FAQs](https://console.groq.com/docs/billing-faqs) |
| Google AI Studio | Gemini Developer API:n hinnasto erittelee mallikohtaisesti **Free Tier**- ja **Paid Tier** -ehdot sekä syöte- ja vastaushinnat. `GET https://generativelanguage.googleapis.com/v1beta/models` tarjoaa mallitunnukset ja metatiedot. Käytä hinnastoa hintojen lähteenä. [Gemini API pricing](https://aistudio.google.com/docs/pricing), [Models API](https://aistudio.google.com/api-reference/models) | Ilmaisella tasolla saatavuus riippuu mallista. Projektin aktiiviset kiintiöt tarkistetaan AI Studiossa, ja laskutusohje kertoo tason ehdot. [Rate limits](https://aistudio.google.com/docs/rate-limits), [Billing](https://aistudio.google.com/docs/billing) |

GTK4 lukee OpenRouterin mallirajapintaa sekä Groqin ja Googlen julkisia hinnastoja niiden julkaisemilla mallitunnuksilla. OpenRouterin ilmaiskäytön rajat luetaan erillisestä rajoitustaulukosta, Groqin ilmaiskäytön rajat Rate Limits -sivun ilmaistason taulukosta. Tilin ja projektin aktiiviset rajat tarkistetaan tarjoajan omasta näkymästä. Vertailu linkittää lähteisiin ja näyttää reittien tarkistusajat.

## Katalogin tiedot ja poolin mieltymykset

| Tieto | Tallennus ja käyttö |
| --- | --- |
| Mallin kyvykkyys ja reitin hinta | Työkalutuki, kielituki, kontekstikoko ja hinnat tallennetaan erillisinä kenttinä palvelu–malli- tai reittitasolle. Tiedon mukana kulkevat lähde, havaintoaika ja tarvittaessa mittaustapa. Tuntematon on oma tilansa. |
| Mallin käyttötarkoitus | Koodaus-, arkkitehtuuri- ja muut käyttötarkoitustagit kuvaavat soveltuvuutta. Ne auttavat hakua ja ehdokkaiden järjestämistä. |
| Poolin reititysmieltymys | Solmun `tags` ja roolin `prefer_tags` säilyvät nykyisessä asetusrakenteessa. Ne järjestävät kelvollisia poolisolmuja. |

Nämä tiedot luetaan omista kentistään. Saman merkkijonon esiintyminen eri kentissä ei muodosta yhteyttä niiden välille. Reititin tarkistaa ensin pakolliset ehdot niiden omista tietolähteistä ja soveltaa mieltymyksiä jäljelle jääviin ehdokkaisiin. Esimerkiksi poolin `tools`-tagi ei osoita työkalutukea. Jos projekti vaatii vahvistetun työkalutuen, tuntematon tuki ei täytä ehtoa. Sama koskee varamalleja.

Ajohistoria näyttää pakollisen ehdon tuloksen ja lähteen sekä valintaan vaikuttaneen mieltymyksen erikseen. Hyväksyntätestissä mieluisa mutta työkalutueton solmu ohitetaan ja vahvistetusti työkalutaitoinen solmu kelpaa ilman mieltymystagia.

## ML-ROUTE-2 — Projektin asetuksiin perustuva reititys

ML-SWITCH-1 tallentaa valinta-avussa rastitetut mallit valitun projektin `provider_model_candidates`-tauluun. Toteuta-ajon tarjoajan `models`-lista rajautuu näihin malleihin, kun tarjoajalle on valittu ehdokkaita. Sama lista toimii myös projektin varareitillä. Katalogin tageihin perustuva automaattinen mallien järjestäminen kuuluu ML-ROUTE-2:een.

Kytke maksullisen reitin käyttöoikeus, projektin tokenmääräraha ja ilmaisen reitin laskuri [API-budjettisuunnitelman](projekti-ja-palvelukohtaiset-api-budjetit.md) mukaisesti.

- Lisää projektille valinta, käyttääkö reititys katalogitietoja. Projekti voi rajata käytössä olevat tarjoajat, roolit, vaaditut ominaisuudet ja sallitut hintatasot. Nykyinen rooliketju toimii lähtökohtana ja tasatilanteiden järjestyksenä.
- Rajaa ehdokkaat ensin projektin pakollisilla ehdoilla. Käytä sen jälkeen käyttötarkoitusta ja roolisopivuutta ehdokkaiden järjestämiseen. Vahvistettu yhteensopimattomuus sulkee mallin pois. Puuttuva soveltuvuustieto sallii mallin varavaihtoehtona. Tiukassa ilmaistilan rajauksessa tuntematon hintataso ei riitä.
- Rajaa sekä ensisijainen malli että varamallit samoilla pakollisilla ehdoilla. Jos yhdellä mallilla on molemmat hintatasot, tiukka rajaus edellyttää, että juuri ilmainen reitti voidaan valita. Kiintiöiden, jäähyjen ja kontekstibudjetin tarkistukset säilyvät ajossa.
- Kirjaa Ajohistoriaan valinnan, ohituksen ja varamalliin vaihdon syy. Jos hyväksyttävää mallia ei löydy, kerro, mikä projektin ehto esti valinnan.

Hyväksyntä. Projektin ilmaiseen Coder-reittiin valitaan koodaukseen sopiva, projektissa käytössä oleva ilmainen malli. Maksulliset ja vahvistetusti yhteensopimattomat mallit ohitetaan myös varaketjussa. Tuntemattomasta soveltuvuustiedosta voi jäädä varavaihtoehto, jos mallin tiedetään täyttävän pakolliset ehdot. Ominaisuuden ollessa pois käytöstä nykyinen reititys toimii ennallaan.

## ML-SHARE-3 — Jakaminen myöhemmin

Suunnittele erillinen vienti ja tuonti tarjoaja- ja mallitunnisteille, käyttötarkoituksille, hintatasoille ja tiedon lähteille. Jaettavaan aineistoon ei sisälly projektiasetuksia, tilikohtaisia rajoja tai tunnistetietoja. Käyttäjä näkee ja hyväksyy tuotavat muutokset ennen kuin ne yhdistetään paikalliseen tietokantaan. Jakaminen etenee vasta, kun mallikatalogin ja reitityksen tietotarpeet ovat vakiintuneet.
