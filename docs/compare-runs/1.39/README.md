# Vertailuajo 1.39

Smoke-ajo valmistui 7.12.2026 noin ajassa **7 min 40 s**. Pytest ja Ruff hyväksyivät **7/7 diffissä ja 6/6 editissä**. Diffin tehtävät 02 ja 03 läpäisivät edit-fallbackilla. Editin uuden tiedoston tehtävä 05 ohitettiin suunnitellusti. [Raportti](results.md) · [Metatiedot](metadata.txt) · [Ruffin lähtötilanne](ruff-baseline.json)

## Kesto

| Mittari | 1.38 | 1.39 |
|---|---:|---:|
| Kokonaiskesto analyysin valmistumiseen | 4 min 8 s | 7 min 40 s |
| Viimeisen tehtävälokin kirjoitukseen | 3 min 57 s | 7 min 29 s |
| Mallikutsuja | 64 | 83 |
| Mallikutsujen viiveet yhteensä | 194,5 s | 400,9 s |
| Ollama 2:n kutsuja | 25 | 50 |
| Ollama 2:n viiveet yhteensä | 142,5 s | 318,1 s |

Kulunut aika on metatietojen aloitusajan (00.40.06) ja trace-lokin viimeisen `finished`-merkinnän kirjoitusajan (00.47.46,1) erotus. Tehtäväajan päätepiste on viimeisen edit-lokin kirjoitusaika (00.47.35,3). Monitorin sulkemisaika ei sisälly mittaukseen.

Lisäaikaa kertyi 3 min 32 s. Mallikutsujen yhteenlaskettu viive kasvoi 206,5 s, josta Ollama 2:n osuus oli 175,6 s. Suoran editin viive kasvoi erityisesti tehtävissä 04 (4,6 → 44,5 s), 06 (9,0 → 59,9 s) ja 07 (6,5 → 48,0 s). Diffin tehtävässä 03 kutsujen määrä kasvoi kolmesta kuuteentoista ja viive 15,0 sekunnista 64,0 sekuntiin. Groq palautti siinä yhden HTTP 429 -vastauksen. Lokissa kirjattiin lisäksi 40 Groqin kiintiöohitusta koko ajon aikana, kun ajossa 1.38 niitä ei ollut. [Vertailuajo 1.38](../1.38/README.md)

## Ollama 2:n konteksti

Kaikki 50 `gemma4:e4b`-kutsua onnistuivat. Trace ei kirjannut yhtään skeemahylkäystä tai `TRUNCATED`-virhettä. Kahdessa onnistuneessa edit-kutsussa syöte ja vastaus olivat yhteensä yli vanhan 4096 tokenin rajan. Tehtävässä 04 määrä oli 4401 ja tehtävässä 06 se oli 5219. Ajossa 1.37 kaikki viisi katkaisua osuivat 4094–4096 tokeniin. Tämä tukee kontekstirajan noston vaikutusta katkaisuihin. Ajon 1.39 reititys ja tehtävien korjauskierrokset poikkesivat ajosta 1.38, joten kokonaiskestojen erosta ei voi eristää kontekstiasetuksen vaikutusta. [Vertailuajo 1.37](../1.37/README.md)
