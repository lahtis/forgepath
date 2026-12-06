# Vertailuajo 1.35

Smoke-ajo 6.12.2026 läpäisi erillisen pytest- ja Ruff-hyväksynnän kaikissa ajetuissa tehtävissä. Diff läpäisi 7/7 ja edit 6/6. Editin uuden tiedoston tehtävä 05 ohitettiin suunnitellusti. [Raportti](results.md) · [Ajon metatiedot](metadata.txt) · [Ruffin lähtötilanne](ruff-baseline.json)

| Mittari | Diff | Edit |
|---|---:|---:|
| Semanttinen hyväksyntä | 7/7 | 6/6 |
| Mallikutsuja | 47 | 76 |
| Mallikutsujen yhteenlaskettu aika | noin 209,8 s | noin 549,0 s |
| Edit-JSONin skeemavirheet | 0 | 48 |

Kaikissa 13 ajolokissa näkyi varoitus puuttuvasta `code-review`-skillistä. Reviewer jatkoi peruspromptilla. Trace kirjasi 15 onnistunutta Reviewer-kutsua, koska editin tehtävät 02 ja 04 vaativat uuden katselmoinnin. Ajossa `1.34` sama puuttuva skill oli keskeyttänyt kaikki tehtäväajot. [Ajon 1.34 analyysi](../1.34/README.md)

## Missä skeemavirheet syntyivät

Jokaisessa kuudessa suorassa edit-ajossa ensimmäinen reitityskierros hylkäsi kahdeksan Coder-vastausta. Groq, OpenRouter, `ollama-2` ja `ollama` palauttivat kukin kaksi skeemavirhettä tehtävää kohden. Kaikki 48 vastausta saapuivat HTTP 200 -tilalla. Reitittimen ensimmäiset yritykset hylättiin 24 kertaa ja saman tarjoajan uusintayritykset 24 kertaa.

| Tarkistuksen syy | Määrä |
|---|---:|
| Ylätason `edits` puuttui | 34 |
| Muokkauksen `path` puuttui tai oli virheellinen | 9 |
| Muokkauksen `old_string` puuttui tai oli virheellinen | 5 |

Kunkin edit-tehtävän ensimmäinen kelvollinen vastaus tuli Groqilta heti, kun orkestroija lisäsi seuraavaan korjauskierrokseen `edits`-rakennetta koskevan ohjeen. Coderin edit-JSON-tarkistuksia hyväksyttiin lopulta kahdeksan, joista kaksi tuli Reviewerin palautteen jälkeen. Ajossa `1.34` oli 36 skeemavirhettä. Samat kolme tarjoajaa tuottivat tässäkin ajossa kukin 12 hylkäystä. Lisäys tuli `ollama-2`:n 12 hylkäyksestä, kun palvelin oli tällä kertaa käytettävissä.

Ajo päättyi ennen promptikorjausta `f102bf2`. Ajon aikainen suora edit-polku saattoi jättää skeeman sisältävän järjestelmäpromptin pois, ja tarjoajakohtainen korjauspyyntö kertoi hylkäyksestä yleisellä tasolla. Korjatussa polussa ensimmäinen edit-pyyntö ja diffistä edit-tilaan vaihtava pyyntö saavat saman skeeman. Korjauspyyntö sisältää tarkistuksen virhesyyn ja kelvollisen JSON-esimerkin. Seuraavassa saman sarjan ajossa kannattaa mitata erikseen ensimmäisten vastausten ja tarjoajakohtaisten uusintojen hylkäykset sekä semanttiset läpäisyt. [Promptikorjaus](../../../src/forgepath/core/prompts.py)

## Uusinta-ajo terminaalimonitorilla

Aja Forgepathin juuresta sama `smoke`-sarja terminaalimonitorilla.

```bash
./benchmarks/run-compare.sh --monitor
```

Näppäin `5` avaa **Errors**-välilehden, josta näet skeemavirheiden syyt ajon aikana.

## Muut reitityshavainnot

- Diffin auditissa oli 14 `empty_patch`- ja yhdeksän `apply_context_mismatch`-tapahtumaa. Tehtävä 02 siirtyi `apply_context_mismatch`-virheen jälkeen edit-tilaan, jossa vastaus läpäisi edit-skeeman ja ehdotus hyväksyntätestit.
- Trace kirjasi 43 cooldown-ohitusta Geminille ja 22 Sambanovalle. Ajon aikana ei kirjattu uusia cooldown-aloituksia. `ollama-2` vastasi edit-ajojen mallikutsuihin. Tämä ajo osoittaa palvelimen olleen käytettävissä kyseisissä kutsuissa. Kesken ajon palaavan palvelimen uudelleenkokeilu vaatii erillisen mittauksen.
