# Vertailuajo 1.38

Smoke-ajo valmistui 7.12.2026 noin ajassa **4 min 8 s**. Kesto on metatietojen aloitusajan (00.30.07) ja trace-lokin viimeisen `finished`-merkinnän kirjoitusajan (00.34.14,6) erotus. [Raportti](results.md) · [Metatiedot](metadata.txt) · [Ruffin lähtötilanne](ruff-baseline.json)

Pytest ja Ruff hyväksyivät **7/7 diffissä ja 6/6 editissä**. Tehtävä 02 läpäisi diffistä edit-fallbackilla. Editin uuden tiedoston tehtävä 05 ohitettiin suunnitellusti.

64 mallikutsun yhteenlaskettu viive oli 194,5 s. Ollama 2:n `gemma4:e4b` onnistui kaikissa 25 kutsussaan. Trace ei sisältänyt yhtään skeemahylkäystä tai `TRUNCATED`-virhettä. Ollama 2:n suurin kirjattu syötteen ja vastauksen tokenmäärä oli 3483. OpenRouter palautti yhden HTTP 429 -vastauksen tehtävän 02 editissä, ja tehtävä läpäisi lopulta tarkistukset. [Uusinta-ajo 1.39](../1.39/README.md)
