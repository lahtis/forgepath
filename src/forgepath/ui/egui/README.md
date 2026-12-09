# ForgePathin egui-policyeditori

Erillinen työpöytäprototyyppi GTK4:n Blueprint-editorin rinnalle. Molemmat avaavat
saman virhesääntö-TOMLin ja käyttävät ForgePathin Python-sääntömoottoria.
Prototyyppi ei käynnistä tarjoajapyyntöjä eikä ota luonnosta käyttöön.

Asenna ForgePath aktiiviseen Python-ympäristöön komennolla `python -m pip install -e .`.
Käynnistä editori repon juuresta.

```bash
cargo run --locked --manifest-path src/forgepath/ui/egui/Cargo.toml
```

Editorin käyttämä `forgepath`-komento haetaan PATHista. Aseta tarvittaessa
`FORGEPATH_BIN` osoittamaan tiettyyn ForgePath-ohjelmatiedostoon. Linuxissa
ikkuna tarvitsee Wayland- tai X11-istunnon ja OpenGL:n.

1. Käynnistyksessä aukeaa [vertailupohja](example-policy.toml). Voit avata saman
   tiedoston GTK4-editorissa tai ladata oman tiedoston **Policy file** -kentästä.
2. Valitse valmis testitapaus tai syötä HTTP-status, tarjoajatunnus, vastausrungon
   koodi ja viesti. **Simulate** näyttää sääntöosuman, luokituksen ja cooldownin.
   Graafi merkitsee osuman ja sen kohteen. **Reuse input** palauttaa syötteen istunnon historiasta. **Copy** kopioi yhden ajon ja **Copy history** koko
   istunnon historian uusimmasta vanhimpaan. Kopioon sisältyvät syöte ja tulos.
3. Muokkaa sääntöjä vasemman reunan TOML-luonnoksessa. **Refresh graph** päivittää
   näkymän ja **Export copy** validoi säännöt ForgePathilla ennen uuden tiedoston
   luomista. Syötä viennille polku, jota ei vielä ole olemassa.

Vertailupohjalla HTTP 405 ja tarjoajan `custom` koodi `5670` palauttavat
`METHOD_NOT_ALLOWED`. Tarjoaja `other` koodilla `5670` ja HTTP 418 käyttävät
fallbackia `UNKNOWN_ERROR`.

Graafissa voi siirtää solmuja ja tarkastella kytkentöjä. Säännöt ja niiden
järjestys muokataan TOMLissa. Simulaatiohistoria säilyy istunnon ajan. Live-ajoja
varten tarvitaan jäljitystapahtumat, joista näkyy osunut sääntö.
