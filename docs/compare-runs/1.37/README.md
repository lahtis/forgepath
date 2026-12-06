# Vertailuajo 1.37

Smoke-ajon kaikki 13 tehtäväprosessia päättyivät koodilla `0`. Käynnistin merkitsi koko ajon epäonnistuneeksi, koska Bash ilmoitti viimeisen tehtävän jälkeen `t: komentoa ei löydy`. Ajon aikana muokattiin samaa ajoskriptiä. Virheriviä vastaavaa komentoa ei ole ajon aloitusversion eikä nykyversion skriptissä.

Raportti palautettiin ajamalla analyysi valmiista aineistosta. Eristetyssä kopiossa tehty pytest- ja Ruff-hyväksyntä läpäisi diffissä 7/7 ja editissä 6/6. Editin tehtävä 05 ohitettiin, koska siinä luodaan uusi tiedosto. [Raportti](results.md) · [Ajon metatiedot](metadata.txt) · [Ruffin lähtötilanne](ruff-baseline.json)

## Mallikutsujen virheet

- Tehtävässä 02 `ollama-2` / `gemma4:e4b` palautti viidesti tilan `finish_reason=length`, kolme kertaa diffissä ja kaksi kertaa editissä. Virhekutsujen syöte ja vastaus olivat yhteensä 4094–4096 tokenia. Ollaman käynnissä olevan mallin konteksti oli 4096 tokenia.
- Tehtävän 03 diffissä OpenRouterin `nvidia/nemotron-3-ultra-550b-a55b:free` palautti yhden HTTP 429 -vastauksen. Seuraava sopiva tarjoaja pystyi jatkamaan tehtävää.
- Trace ei kirjannut edit-JSONin skeemahylkäyksiä. Ajossa 1.35 niitä oli 48. [Vertailuajo 1.35](../1.35/README.md)

Seuraavaa ajoa varten Ollama 2:een luotiin `gemma4:e4b-ctx8192`, jonka malliasetus on `num_ctx = 8192`. Benchmarkin paikallisessa Forgepath-konfiguraatiossa `providers.ollama-2.model` osoittaa tähän malliversioon. Ajo 1.37 käytti alkuperäistä mallia.
