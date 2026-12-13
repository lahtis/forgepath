# Virhesäännöt ja simulointi

Blueprintin **Simuloi** käyttää PATHissa olevaa `forgepath errors simulate` -komentoa. Käytä Forgepath-versiota, jossa komento on mukana. Syötä HTTP-status, palvelutunnus, virhekoodi tai virheviesti simuloitavan vastauksen mukaan. Tulos näyttää osuneen säännön, virhekoodin ja jäähypolitiikan. Säännön ehtoja voi muokata tarkastimen `when (TOML)` -kentässä.

Sisäänrakennettu virhepohja on GTK4-binäärissä. **Import error TOML** lisää jaetun virhesääntöpohjan `~/.config/forgepath/error-rules/`-kirjastoon (tai vastaavaan XDG-asetushakemistoon). Valitse pohja listalta ja avaa se **Open Error Blueprint** -painikkeella. **Export error TOML** vie muokatun pohjan uuteen tiedostoon.

## Rinnakkainen policyeditori

[egui-prototyyppi](../../../egui/README.md) käynnistyy omana ikkunanaan. Voit avata
saman virhesääntöpohjan molemmissa editoreissa ja verrata simulaation reittejä.
