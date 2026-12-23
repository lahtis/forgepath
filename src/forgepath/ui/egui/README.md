# Forgepath Blueprint Editor and Simulation (egui)

Erillinen työpöytäprototyyppi GTK4:n Blueprint-editorin rinnalle. Molemmat avaavat
saman virhesääntö-TOMLin ja käyttävät ForgePathin Python-sääntömoottoria.
Prototyyppi ei käynnistä tarjoajapyyntöjä eikä ota luonnosta käyttöön.

## Vaatimukset

- Python 3.11+ ja aktiivinen virtuaaliympäristö
- [Rust](https://rustup.rs/) ja Cargo
- ForgePath asennettuna samaan ympäristöön (`forgepath`-komento PATHissa)
- Linux: Wayland- tai X11-istunto ja OpenGL
- Tiedostonvalitsin: XDG-portaali tai `zenity`

## Tarjoajapaketit ja sääntöpohjat

Avaa **Packages → Open provider package…** ja valitse paikallinen `.fpp`-tiedosto. Raportti näyttää paketin tiedostot, validoinnin, testikohtaiset tulokset ja parseriprofiilin. Validointi ja testaus käyttävät `forgepath providers package-view` -komentoa. **Run again** lukee saman tiedoston uudelleen.

Valitse raportista **Import rules…** ja vahvista avaaminen editoriin. Muokkaa sääntöä graafissa tai Policy TOML -välilehdellä. Palaa **Packages**-välilehdelle ja valitse **Export edited package…**. Vienti säilyttää alkuperäiset regressiotapaukset, sisällyttää ratkaistun säännöstön parseriasetuksineen ja näyttää testitulokset. Paketin tuonti editoriin avaa luonnoksen. Reitittimen käyttämä paketti asennetaan erikseen.

**Rule templates** käyttää ForgePathin jaettua `error-rule-templates.json`-luetteloa. Valitse pohja ja paina **Add** tai vedä pohja graafiin. Editorin lomake näyttää kyseisen pohjan ehdot ja säilyttää tavallisen Policy TOML -muokkauksen.

## Yhteinen simulaatioarkisto

Syötä simulaation tiedot ja valitse **Archive → Simulate and archive**. Välilehdellä näkyvät myös GTK4 Blueprintin tallentamat ajot. **Replay** käyttää tallennettua säännöstöä. **Compare with current** ajaa samat tallennetut tapahtumat nykyisellä säännöstöllä ja näyttää muuttuneet osumat, luokitukset ja jäähyt. Arkistointi tapahtuu vain käyttäjän painaessa tallennuspainiketta.

**Run routing scenario…** avaa paikallisen JSON-skenaarion ja näyttää rooliketjun yritykset, jäähyt ja uusinnat virtuaaliajassa. [Skenaariomuoto ja esimerkki](../../../../docs/suunnitelmat/provider-package-and-blueprint-editor.md#reitityksen-virheketjut-virtuaaliajassa)

## Asennus ja käynnistys

Asenna ForgePath repon juuresta ja käynnistä editori:

```bash
python -m pip install -e .
cargo run --locked --manifest-path src/forgepath/ui/egui/Cargo.toml
```

Editorin käyttämä `forgepath`-komento haetaan PATHista. Aseta tarvittaessa
`FORGEPATH_BIN` osoittamaan tiettyyn ForgePath-ohjelmatiedostoon.

Tietyn virhesääntötiedoston voi avata suoraan käynnistyksessä komennolla
`forgepath-policy-egui -- "polku/virhesäännöt.toml"`. GTK4:n **Avaa egui-editorissa** käyttää samaa käynnistystapaa.

1. Käynnistyksessä aukeaa [vertailupohja](example-policy.toml). Voit avata saman
   tiedoston GTK4-editorissa tai avata oman TOML-pohjan **Policy file…**
   -painikkeen tiedostonvalitsimesta. Voit myös kirjoittaa polun ja painaa **Load**.
2. Avaa vasemman paneelin **Test cases** -välilehti. **Use input** täyttää
   simulaattorin kentät. Voit myös kirjoittaa HTTP-statuksen, tarjoajatunnuksen,
   vastausrungon koodin ja viestin käsin. **Simulate** näyttää sääntöosuman, luokituksen ja cooldownin.
   HTTP 2xx näkyy onnistumisena, kun virhekoodi ja virheviesti ovat tyhjiä.
   Graafi merkitsee osuman ja sen kohteen. **Reuse input** palauttaa syötteen istunnon historiasta. **Copy** kopioi yhden ajon ja **Copy history** koko
   istunnon historian uusimmasta vanhimpaan. Kopioon sisältyvät syöte ja tulos.
3. Muokkaa sääntöjä vasemman reunan TOML-luonnoksessa. Editorissa on
   TOML-värikoodaus, tekstin maalaus hiirellä ja oikean painikkeen valikko
   (Cut/Copy/Paste/Select all). **Refresh graph** päivittää
   näkymän ja **Export copy** validoi säännöt ForgePathilla ennen uuden tiedoston
   luomista. Syötä viennille polku, jota ei vielä ole olemassa. **Save policy**
   validoi ja tallentaa luonnoksen takaisin avattuun tiedostoon. Käytä ensin
   laatikon **Add rule**- tai **Apply**-painiketta, jotta muutos tulee luonnokseen.

Vertailupohjalla HTTP 405 palauttaa `METHOD_NOT_ALLOWED` ja HTTP 418
käyttää fallbackia `UNKNOWN_ERROR`.

[Testitapausten luettelo](test-cases.toml) näyttää odotetun luokituksen
kunkin ryhmän vertailupohjalle. Dokumentaatio- ja benchmark-tapauksia varten voit
avata [OpenAI-yhteensopivan virhepohjan](../../data/error-rules/openai-compatible.toml)
Policy TOML -välilehdeltä. Simulaatio arvioi aina editorin nykyistä luonnosta.

Dokumentaatioskenaariot perustuvat [virhereititysohjeeseen](../../../../docs/fi/virhekoodit-ja-reititys.md).
Benchmark-syötteissä käytetään raporteissa näkyviä tarjoajia ja HTTP-statuksia.
Groqin 429 on ajosta [1.48](../../../../docs/compare-runs/1.48/results.md#9-provider-vaihdot-429rate_limit-ja-cooldown-trace),
OpenRouterin 429 ja Geminin 503 ajosta [1.28](../../../../docs/compare-runs/1.28/results.md#9-provider-vaihdot-429rate_limit-ja-cooldown-trace).
Odotettu virheluokka tulee vertailupohjasta. Simulaatio ei käynnistä varamallia.

Valmiissa OpenAI-yhteensopivassa virhepohjassa on kokeiltavia sääntöjä
useille laatikkotyypeille. Esimerkiksi `invalid-request-400`
näyttää yksittäisen HTTP-statuksen, `service-unavailable-5xx` statusjoukon,
`endpoint-unavailable-text` viestikatkelman ja `daily-limit-429`
HTTP-statuksella rajatun tarjoajakoodijoukon. Yksittäistä tarjoajakoodia
voi kokeilla lisäämällä oman Provider error code -laatikon.

Editorin testit voi ajaa repon juuresta samalla lukitulla Cargo-kokoonpanolla, jota CI käyttää.

```bash
cargo test --locked --manifest-path src/forgepath/ui/egui/Cargo.toml
```

## Kuuden sääntöpohjan testipolicy

Avaa [template-test-policy.toml](template-test-policy.toml) **Policy file…**
-painikkeella. Siinä on yksi muokattava sääntölaatikko kutakin sääntöpohjaa varten.
Valitse Network-laatikosta **On → Simulation → Single input** ja paina
**Test cases → Template examples → Run all 6 tests**. Pallo näyttää kunkin
reitin ennen seuraavaa tapausta, ja laatikot pysyvät paikoillaan. Voit säätää
animaation nopeutta Network-laatikon **Speed**-säätimellä. Lopuksi näet,
montako tulosta vastasi odotettua, ja kaikki ajot löytyvät simulaatiohistoriasta.
**Test cases** näyttää ajossa olevan testin nimen. Tapausten vieressä näkyy
**Passed**, **Failed** tai **Simulation error**, ja tulokset jäävät näkyviin ajon jälkeen.
**Failed**-tapauksen alla **Expected** näyttää odotetun tuloksen ja **Actual** saadun tuloksen.
Yksittäisen tapauksen voit ajaa painamalla **Use input** ja sitten **Simulate**.
Jos haluat säilyttää alkuperäisen testipohjan vertailua varten, tee ensin
**Export copy** ja avaa kopio. Testipohjan policy-tauluissa on simulaation
jäähymerkinnät.

## Tyhjä policy

**Policy TOML → New policy** avaa tyhjän luonnoksen ja graafin. Lisää ensin
**Rule templates** -välilehdeltä **Network**, sitten haluamasi sääntölaatikot.
Välilehden himmennetty vihje ehdottaa ensimmäistä sääntöä.
Testaa **Simulation**-tilassa ja tallenna **Export copy** -toiminnolla.

Käynnistyksen oletuslaatikot tulevat editorin [vertailupohjasta](example-policy.toml).
Sääntöpohjat muodostavat ehdot graafissa valituista arvoista. Jos valitulta
luokitukselta puuttuu policy, editori kopioi sen [virhepohjasta](../../data/error-rules/openai-compatible.toml).

## Uuden säännön lisääminen graafissa

**Rule templates** avaa muokattavan policygraafin myös benchmark-toiston aikana.

Hiiren rulla zoomaa graafia.

1. Avaa **Rule templates** ja vedä graafiin **HTTP status**, **Provider error code**
   tai molemmat ehdot sisältävä pohja. **Add** avaa saman laatikon graafin keskelle.
2. Täytä ehdot suoraan laatikossa. Tavallisille HTTP-virheille on valmiit valinnat.
   Tarjoajatunnus on valinnainen ja tarjoajan oma virhekoodi syötetään käsin.
   Valitse luokitus tai vedä laatikon ulostulosta johto olemassa olevaan luokituslaatikkoon.
3. Valitse **Priority**-kentästä, minkä säännön edelle uusi sääntö lisätään.
   Oletus on listan loppu. Simulaatiossa ensimmäinen täsmäävä sääntö voittaa.
4. **Add rule** kirjoittaa säännön nykyiseen TOML-luonnokseen ja jättää
   lomakkeen näkyviin. **Apply** päivittää saman säännön. Jos luokituksen
   policy puuttuu, editori kopioi sen OpenAI-yhteensopivasta vertailupohjasta.
   Kokeile sääntöä **Simulate**-painikkeella ja vie halutessasi TOML-kopio.

**Message contains** täsmää viestikatkelmaan ja **Provider code set** yhteen
useista tarjoajan virhekoodeista (yksi per rivi). Molemmissa voi rajata ehdon
myös HTTP-statuksella. **HTTP status set** hyväksyy pilkuilla erotetut
HTTP-virhestatukset, esimerkiksi `500, 502, 503`.

Olemassa olevat säännöt avautuvat suoraan muokattavina lomakkeina Single input
-graafissa. Valmiiden pohjien ehdot näkyvät omissa kentissään. Muiden sääntöjen
ehtoja voi muokata samassa laatikossa TOML-muodossa. **Apply** validoi muutoksen ForgePathilla ja päivittää luonnoksen. Poista
sääntölaatikko sen **Delete**-painikkeella, valitsemalla otsikko ja painamalla
Delete-näppäintä tai valitsemalla oikean painikkeen valikosta **Delete node**. Samoin voi poistaa **Fallback**-laatikon ja käyttämättömän luokituksen.
Poisto päivittyy TOML-luonnokseen. Fallback tulee käyttöön vain silloin, kun
yksikään sääntö ei osu. **Add rule** ottaa uuden laatikon ehdot mukaan simulaatioon.
Simulaatiohistoria säilyy istunnon ajan.

Laatikot kohdistuvat ruudukkoon, kun päästät irti raahauksesta. Editorin
tallentama `policy.toml.layout.json` säilyttää laatikoiden paikat policy-tiedoston vieressä. **Export copy** tallentaa myös asettelun
uuden kopion viereen. **Save policy** tallentaa sen avatun tiedoston viereen.
Lomakkeet ja niiden arvot luodaan avatusta TOMLista.
Avoimen valintalistan selaaminen hiiren rullalla ei zoomaa graafia.

## Esimerkkisolmut

**Rule templates** -välilehden alaosassa on solmuesimerkit, jotka näyttävät
listan rakentamisen ja datan siirron johdon yli:

- **List builder**: tekstikenttä ja **Add** lisäävät rivejä. Jokaisella rivillä on
  valintaruutu ja **Delete** virheen korjaamiseen.
- **Checked items**: näyttää vain valitut rivit listasta, joka on kytketty sen
  **In**-porttiin **List builder** -solmun **Out**-portista.

## Policy-luokitukset

Luokitukset näkyvät yhtenä **Policy classifications** -taulukkona. Jokaisella
rivillä on oma In-portti, johon säännön tai fallbackin johto kytkeytyy, sekä
laskuri. Laskuri kasvaa, kun simulaation pallura saapuu riville tai kun
live-tilassa havaitaan uusi samaan virhekoodiin osuva tapahtuma. Laskurit ovat
istuntokohtaisia.

## Network-solmu

Valkoinen portti vastaanottaa ja vihreä lähettää. Uusi sääntöluonnos saa
sisääntulon Network-solmusta. Network on oletuksena päällä **Simulation**-tilassa.
**On/Off** kytkee lähteen päälle tai pois, ja **None** jättää lähteen ilman syötettä.
**Delete** poistaa lähteen asettelusta. Palauta se **Rule templates** -välilehden
**Network**-pohjalla. Lähde kytkeytyy takaisin sääntöihin ja fallbackiin.

**Simulation** näyttää simuloidun tapauksen reitin graafissa. **Speed** hidastaa
tai nopeuttaa animaatiota, ja **Replay path** toistaa viimeisimmän reitin.
Pallura kulkee toteutunutta reittiä pitkin: vihreä tarkoittaa onnistumista,
keltainen cooldowniin johtavaa osumaa ja punainen virhettä ilman cooldownia.

**Live** lukee ForgePathin jo kirjoittaman JSONL-jäljen uusimman kokonaisen
tarjoajatapahtuman noin kerran sekunnissa. Anna tiedoston polku solmun kentässä
tai käynnistä sekä ForgePath että editori samalla `FORGEPATH_TRACE_FILE`-arvolla.
Solmu näyttää onnistuneen kutsun tai virheen metatiedot sekä lokin ilmoittaman
sääntöosuman, jos se on saatavilla.

## Benchmark-toisto

Valitse Network-laatikon **Simulation → Benchmark replay**. Editorin oletus on
ajon 1.48 Diff-tehtävän 02 paikallinen raakaloki. Jos loki on toisessa
hakemistossa, syötä sen polku ja paina **Load**. Raakaloki on gitignored ja
saatavilla ajon paikallisista artefakteista.

**Step** näyttää seuraavan tarjoajatapahtuman. **Play / Pause** ohjaa
automaattista toistoa, **Reset** palaa alkuun ja **Speed** säätää sekä toistoa
että pallon etenemistä. Toisto käyttää tiedoston tapahtumajärjestystä ja
tiivistää pitkät tauot. Lyhyet välit antavat pallolle aikaa kulkea reitti.
Tarjoajavastaukset, jäähyn aloitukset ja tarjoajaohitukset näkyvät omassa
graafissaan. Kaikki lokista löytyvät tapahtuma- ja tuloslaatikot näkyvät
samaan aikaan, ja pallo vaihtaa reittiä tapahtuman mukaan. Pallo päätyy vihreäksi onnistumisessa, keltaiseksi jäähyssä ja
punaiseksi virheessä tai kutsurajan aiheuttamassa ohituksessa.
**Single input** palaa muokattavaan policygraafiin.

## Tarjoajaprofiilit

**Providers** näyttää ForgePathin ratkaisemasta ajokonfiguraatiosta tarjoajat,
mallit, käytössä olevat rooliketjut, API-tilan ja erikseen asetetun virhepolitiikan.
Myös konfiguroidut solmupoolin solmut näkyvät. Tyhjä **Config path** käyttää
oletuksena globaalia XDG-konfiguraatiota (tavallisesti `~/.config/forgepath/config.toml`).
Jos globaalia tiedostoa ei ole, käytetään ForgePathin normaalia hakujärjestystä. Voit valita toisen
konfiguraation kirjoittamalla polun ja painamalla **Refresh**.

**Use provider ID** siirtää tunnuksen simulaattoriin. Simulaatio arvioi
editorissa auki olevan TOML-luonnoksen. **Providers** ei tee API-kutsuja.
Samat tiedot saa komentoriviltä komennolla `forgepath errors profiles --prefer-global`.
