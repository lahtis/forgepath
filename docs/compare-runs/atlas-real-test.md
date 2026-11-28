# Atlas-vertailu, mallireititys ja GPU-mittaus

Vertailu ajettiin 26.11.2026. Coding-agent käytti nykyistä malliketjua ja jaettua tilatietokantaa asetuksella `state_db = "auto"`. Raportin lähteinä ovat ajojen `results.md`-raportit, tiedostovalintaa näyttävät ajolokit, mallikutsujen tracet sekä edit-yritysten audit-tapahtumat.

## Vertailun tulokset

| Testi | Ilman Atlasia | Atlasin kanssa | Muutos tiedostokontekstissa |
|---|---|---|---|
| `demo-compare`, diff | 6/6 `pytest_ok` | 5/6 `pytest_ok` | Samat kaksi tiedostoa kaikissa ajoissa |
| `demo-compare`, edit | 5/5 `pytest_ok` | 4/5 `pytest_ok` | Samat kaksi tiedostoa kaikissa ajoissa |
| `real-test`, diff | 4 patch-tarkistusvirhettä | 3 patch-tarkistusvirhettä | Molemmat kutsujat olivat jo baselinen kontekstissa |
| `real-test`, edit | 2 `old_string_not_found` -virhettä | 2 `coverage_missing`-virhettä | Atlas lisäsi molemmat puuttuvat kutsujat |

`demo-compare` vahvisti integraation toimivuuden. Kaikki 11 ajoparia lukivat samat kaksi tiedostoa samassa järjestyksessä. Onnistuneiden mallikutsujen tarjoaja-, malli- ja roolijakauma erosi yhdeksässä ajoparissa. Tästä ajosta ei voi päätellä Atlasin vaikutusta patchien laatuun.

`real-test` rakensi commitoidun `context.py`:n ympärille väliaikaisen Python-paketin, kaksi kutsujaa ja pytest-testit. Tehtävänä oli nimetä `select_files_for_task` uudelleen nimeksi `select_context_files`. Edit-baseline luki vain `selection/context.py`:n ja `test_workflows.py`:n. Atlas toi lisäksi mukaan `selection/diff_workflow.py`:n, `selection/edit_workflow.py`:n ja `selection/atlas.py`:n. Ensimmäiset kaksi olivat tehtävän kannalta oleelliset kutsujat.

Kaikki neljä `real-test`-muutosehdotusta pysähtyivät ennen pytestiä. Kumpikin pohjatesti läpäisi ennen malliajoja. Erillinen hyväksyntätesti hylkäsi alkuperäisen koodin ja läpäisi käsin tehdyllä nimeämisellä. Kokeilu osoitti tiedostovalinnan parantuneen edit-ajossa. Nimeämistehtävä jäi mallilta kesken.

## Edit-ajon kaksi virhettä

1. Ollaman `qwen2.5-coder:14b` palautti kahdesti JSONia ilman pakollista `edits`-avainta. Trace kirjasi ensimmäisen `SCHEMA_ERROR`-tapahtuman uudelleenyritykseksi ja toisen `failover`-tapahtumaksi.
2. Seuraavat edit-vastaukset läpäisivät muototarkistuksen. Kattavuussuunnitelma vaati kuitenkin muutoksia testeihin `test_diff_keeps_planner_first_and_fills_the_budget` ja `test_edit_preserves_its_single_file_budget`. Testit käyttivät kutsujien ennallaan säilyviä rajapintoja, joten niiden muuttaminen oli tarpeetonta. Agentti hylkäsi editit kahdesti syyllä `coverage_missing`.

Uudessa nimeämiskokeessa kannattaa täsmentää tehtävänanto koskemaan suoria viittauksia vanhaan nimeen. Nykyiset käyttäytymistestit ajetaan, ja niiden väittämät säilytetään. Näin voidaan tutkia erikseen, johtuiko liian laaja kattavuussuunnitelma tehtävän sanamuodosta vai kattavuustarkistuksen toiminnasta.

## Mitkä mallit todella vastasivat

Vanha raportti luetteli kaikki tracessa esiintyneet mallinimet. Näihin kuuluivat myös cooldownin vuoksi ohitetut mallit. Päivitetyn raportin onnistuneiden mallien sarake perustuu onnistuneiksi merkittyihin mallikutsuihin. Mallikohtainen taulukko näyttää lisäksi ohitukset, uudelleenyritykset ja epäonnistumiset sekä HTTP-tilan tai virhekoodin, jos tieto on saatavilla.

`real-test`-vertailun molemmissa Atlas-ajoissa **kaikki onnistuneet mallivastaukset tulivat Ollamalta**. Atlas-editissä Ollama vastasi onnistuneesti neljä kertaa. Gemini, Groq, OpenRouter ja SambaNova ohitettiin kukin kuudesti cooldownin vuoksi. Ilman Atlasia tehdyssä diff-ajossa Groq antoi kaksi onnistunutta vastausta, yhden plannerille ja yhden coderille. Tämän jälkeen onnistuneet vastaukset tulivat Ollamalta.

`state_db = "auto"` säilyttää tarjoajien tilan ajojen välillä. Jäähyt voivat vaikuttaa siihen, mitä malleja myöhempi ajo tavoittaa. Vertailutuloksia tulkitaan siksi yhdessä mallikohtaisten trace-tietojen kanssa.

## GPU-mittaus

Käyttäjän terminaalissa `nvidia-smi` tunnisti **NVIDIA Quadro P6000:n** ja ajuriversion `580.178.04`. Näytteen GPU-käyttöaste oli **0 %**, ja laitteella oli käytössä **755 MiB / 24 576 MiB** muistia. Prosessilistassa näkyi työpöytäsovelluksia. Kyseessä oli yksittäinen näyte, joten siitä ei voi päätellä vertailuajon GPU-kuormaa. Codexin ajoympäristössä `nvidia-smi` löytyi, mutta yhteys ajuriin ei onnistunut.

Vertailuskripti tallentaa uusissa ajoissa `nvidia-smi`:llä paikallisten NVIDIA-GPU:iden käyttöasteen noin sekunnin välein. `results.md` näyttää GPU-kohtaisen **keskiarvon, huipun ja näytemäärän**. Raakanäytteet ja mittausvirheet tallentuvat ajon `gpu/`-hakemistoon. Käyttöaste kuvaa koko GPU:n kuormaa, johon voivat vaikuttaa myös muut prosessit. Ollaman onnistuneet kutsut näkyvät erikseen tracessa.

Aiemmista vertailuajoista ei ole GPU-näytteitä. Raportointi varmennettiin simuloiduilla näytteillä. Seuraava omasta terminaalista käynnistetty `real-test-tool/run-compare.sh` kerää varsinaisen mittaussarjan.
