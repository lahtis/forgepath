# Plannerin ja Coderin mallikohtainen kontekstibudjetti

Tila: ydin toteutettu (per-malliyrityksen budjetti + offline-hyväksymistesti). Auki: kartan muodostusajan rajaus.

## Toteutettu (nykytila)

- `_run_diff_task` rakentaa viestit uudelleen jokaiselle malliehdokkaalle `_BudgetedMessages`-kääreen kautta; router kutsuu builderia mallikohtaisella `input_limit`-arvolla (`context_budget=True`).
- Planner: `char_budget = max(1200, input_limit * 3)`, josta kartalle varataan `input_limit*3 - overhead` (overhead enintään 3 000 merkkiä).
- Coder: budjetti jaetaan kartan, repoaineiston, tiedostokontekstin ja korjauspalautteen kesken (kartta ~1/5, evidence ~1/6, loput tiedostoille); `max_chars_per_file`/`max_total_chars` johdetaan budjetista (20k/80k toimivat ylärajoina).
- `compact_repo_summary` priorisoi tehtävän avainsanoilla osuvat lohkot, rajaa kartan `max_chars`-arvoon ja jättää pois tiedostot, jotka ovat jo kokonaan mukana coder-kontekstissa.
- Konfiguroitavat rajat: `agent.planner_repo_map_chars` (12 000), `agent.coder_repo_map_chars` (6 000), `agent.max_context_files` (12), `agent.planner_response_tokens` / `coder_response_tokens` (`None` = automaattinen), `model_context_windows` / `gtk4_model_context_windows`. GTK4:ssä samat kentät. Konfiguroitu karttaraja on katto; toteutuva raja lasketaan mallin ikkunasta alaspäin.
- `token_estimation` käytössä: 15 % turvamarginaali, ei-ASCII/SUOMI-tiheyskorjaus, konservatiivinen oletus tuntemattomille malleille, kalibrointifixtuurit.
- `context_budget.fit_context` kutistaa valmiin viestin osio kerrallaan (`file_context` → `evidence` → `repo_map`) ja palauttaa `None`, jos pakollinen sisältö ei mahdu — ehdokas ohitetaan ennen kutsua.
- Pitkien tiedostojen katkaisu kohdistuu tehtävään osuviin symbolilohkoihin (`_truncate_with_focus`), ei vain tiedoston alkuun.

## Auki

- `build_repo_map` muodostaa yhä koko karttatekstin muistissa ennen kuin `compact_repo_summary` rajaa valmista `RepoMap.summary`-merkkijonoa. Promptin koko on hallinnassa, mutta kartan rakennuskustannus ei skaalaudu suurissa repoissa. Seuraava askel: rajaa kertymä jo muodostusvaiheessa (budjetti/katkaisu skannauksen aikana) ja pidä riippuvuusgraafi/valinta erillään tekstin kertymisestä.

## Verkoton hyväksymistesti (toteutettu)

- Suuri paikallinen Git-testirepo (600 täytetiedostoa) + polkujärjestyksen loppuun sijoitettu osuva tiedosto; olennainen symboli pitkän lähdetiedoston lopussa.
- Suuri simuloitu konteksti-ikkuna (128 000) ja pieni varamalli (4 096) Plannerille ja Coderille, verkkokutsut korvattu testivastauksilla. Ensisijainen epäonnistuu → fallback saa oman budjettinsa.
- Varmistettu: pieni malli saa pienemmän budjetoidun aineiston; tehtävä/olennaiset polut/symbolit/plan/sisältö säilyvät; `estimated_input_tokens + response_reserve <= model window` molemmille rooleille ja yrityksille; kartta pysyy budjetissa.
