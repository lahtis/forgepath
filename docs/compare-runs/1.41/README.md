# Vertailuajo 1.41

Smoke-ajo valmistui **8 minuutissa ja 26 sekunnissa** metatietojen aloitusajasta trace-lokin viimeiseen `finished`-merkintään mitattuna. Pytest ja Ruff hyväksyivät **7/7 diffissä ja 5/6 editissä**. Tehtävän 05 edit oli suunniteltu ohitus. [Raportti](results.md) · [Metatiedot](metadata.txt) · [Ruffin lähtötilanne](ruff-baseline.json)

## Kattavuuskorjauksen vaikutus

Tehtävä 02 läpäisi tarkistukset molemmissa tiloissa. Suoran editin ja diffistä käynnistyneen edit-varapolun pakollinen kattavuuslista sisälsi kummassakin vain symbolin `farewell`. Ajossa 1.40 virheellinen `annotation`-vaatimus aiheutti suorassa editissä yhdeksän ja edit-varapolussa seitsemän `coverage_missing`-hylkäystä. Ajossa 1.41 kumpikaan polku ei kirjannut kattavuushylkäyksiä. Diff tarvitsi silti onnistuneen edit-fallbackin, koska alkuperäinen diff ei läpäissyt pakollisia tarkistuksia. [Vertailuajo 1.40](../1.40/README.md)

## Jäljelle jääneet virheet

Tehtävän 07 editissä ensimmäisen ehdotuksen kohdistusvirhe oli `old_string_not_found`. Korjausyritys ei tuottanut muutosta, joten tehtävä päättyi ennen semanttista tarkistusta. Raportin `skip` tarkoittaa tässä tapauksessa, että tarkistettavaa ehdotusta ei syntynyt. Tracessa oli lisäksi yksi `invalid_json`-hylkäys eikä yhtään `TRUNCATED`-virhettä.
