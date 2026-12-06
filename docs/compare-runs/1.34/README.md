# Vertailuajo 1.34

Ajo 6.12.2026 käytti seitsemän tehtävän `smoke`-sarjaa. Kaikki 13 ajettua tehtäväajoa päättyivät koodiin `4`, kun Reviewer ei löytänyt `code-review`-skillin `SKILL.md`-tiedostoa `skills.directory`-hakemistosta. Tester ehti ajaa pytestin ja Ruffin jokaiselle ehdotukselle. Erillinen semanttinen hyväksyntätarkistus jäi kaikissa ajoissa ohitettuun tilaan. [Raportti](results.md) · [Ajon metatiedot](metadata.txt)

| Mittari | Diff | Edit |
|---|---:|---:|
| Ajettuja tehtäviä | 7 | 6 |
| Testerin pytest läpäisty | 7 | 6 |
| Testerin Ruff läpäisty | 6 | 5 |
| Hyväksytty dry-run tai erillinen semanttinen läpäisy | 0 | 0 |
| Mallikutsuja | 29 | 57 |
| Mallikutsujen yhteenlaskettu aika | noin 74,0 s | noin 467,2 s |

Editissä uuden tiedoston tehtävä 05 ohitettiin suunnitellusti. Ajossa käytettiin Ruffin `baseline-delta-v1`-käytäntöä, ja lähtöversion `I001` on tallennettu erikseen. Ajon metadata ilmoittaa Forgepathin versioksi `unknown`. [Ruffin lähtötilanne](ruff-baseline.json)

## Havaitut ongelmat

- **Reviewer.** Puuttuva `code-review`-skill näkyi kunkin tehtävän ajolokissa heti `Reviewer is evaluating` -vaiheen jälkeen. Diffin tehtävässä 02 ja editin tehtävässä 04 Tester ilmoitti lisäksi Ruff-virheen. Diff→edit-fallback ei käynnistynyt yhdessäkään tehtävässä.
- **Diff-ehdotukset.** Auditissa oli 13 `empty_patch`-tapahtumaa ja yksi `apply_context_mismatch`. Diffin tehtävässä 05 ei ollut `apply_check`-virheitä, ja se eteni Testerin läpi ennen Reviewer-virhettä.
- **Edit-vastaukset.** Coderin 43 edit-JSON-tarkistuksesta 36 hylättiin skeemavirheenä ja 7 hyväksyttiin. Hylkäyksistä 25 koski puuttuvaa ylätason `edits`-kenttää, kahdeksan puuttuvaa tai virheellistä `path`-kenttää ja kolme puuttuvaa tai virheellistä `old_string`-kenttää. Virheitä tuli Groqilla, OpenRouterilla ja Ollamalla. Editin tehtävässä 04 audit kirjasi myös yhden `coverage_missing`-tapahtuman. Kaikki kuusi edit-ajoa etenivät korjausyritysten jälkeen Testeriin.
- **Tarjoajien saatavuus.** Trace kirjasi Geminille HTTP 503 -virheen, Sambanovalle HTTP 402 -kiintiövirheen ja `ollama-2`:lle `LOCAL_CONNECTION_FAILED`-yhteysvirheen. Reititin asetti kaikille kolmelle 7 200 sekunnin jäähyn. Niitä ohitettiin vastaavasti 24, 7 ja 5 kertaa. `ollama-2` meni jäähylle klo 19.55.26 Suomen aikaa, ja myöhemmissä tehtävissä sitä ohitettiin ilman uutta yhteysyritystä. Paikallinen lyhyt uudelleenkokeilu lisättiin ajon jälkeen commitissa `bab971b`.

## Seuraavan vertailun edellytys

Varmista ennen uusinta-ajoa, että Reviewerille määritetty `code-review`-skill löytyy benchmarkin käyttämästä `skills.directory`-hakemistosta. Varmennus kannattaa tehdä ennen mallikutsuja, sillä tässä ajossa puute havaittiin vasta Reviewer-vaiheessa. Uusinta-ajolla voidaan arvioida semanttinen tulos ja samalla mitata, miten lyhyt paikallinen uudelleenkokeilu vaikuttaa kesken ajon palaavaan palvelimeen. Ajon `1.34` mallikutsujen onnistumiskirjaukset kuvaavat kutsujen onnistumista. Mallien tehtäväkohtainen semanttinen tulos jäi avoimeksi.
