# Suunnitelma: mallien auto-sync ja reititysehdotukset

**Tila:** suunnitelma (ei toteutettu).  
**Tausta:** `providers check/sync` havaitsee mallien saatavuuden ja voi päivittää konfigin eksplisiittisesti. `state_db.model_stats` kerää jo opt-in aggregaatteja (onnistuminen, virheet, latenssi, virheluokat) per provider+model. Seuraava askel on käyttää tätä dataa turvallisiin korvaus- ja reititysehdotuksiin, ei hiljaiseen automaattiseen mutaatioon.

## Tavoite

- Antaa käyttäjälle tietoon perustuva ehdotus, kun malli puuttuu, on quarantinessa tai pärjää huonosti.
- Pitää käyttäjä kontrollissa: oletus `off` tai `suggest`, ei hiljaista konfigikirjoitusta.
- Hyödyntää olemassa olevaa `model_stats`- ja benchmark/compare-dataa reitityksen laadun parantamiseen.
- **Data määrittää korvauskohteen:** älä vaihda mielivaltaiseen malliin. Jos saatavilla ei ole dataan perustuvaa, turvallista korvaajaa, älä tee korvausta vaan raportoi tilanne.

## Nykytila

- `forgepath providers check` tarkistaa providerin `/models`-listan ja raportoi puuttuvat/muuttuneet mallit.
- `forgepath providers sync --apply` päivittää configin varmuuskopiolla; `tomli-w`-uudelleenkirjoitus voi pudottaa kommentteja.
- `state_db.model_stats`: `calls, successes, errors, total_latency_ms, latency_count, last_error_code, last_failure_class, failure_class_counts`.
- Router/quarantine käsittelee pysyvät mallivirheet ja failoverin, mutta ei ehdota konfigikorjausta datan perusteella.

## Ehdotettu malli

### 1. Konfigi

```toml
[agent]
auto_sync_models = "off"  # off | suggest | apply
```

- `off`: ei ehdotuksia ajon aikana (vain manuaaliset komennot).
- `suggest`: näytä ehdotus + syy + komento; ei tiedostokirjoitusta.
- `apply`: salli automaattinen kirjoitus vain turvallisissa 1:1-tapauksissa ja kun käyttäjä on eksplisiittisesti ottanut asetuksen käyttöön.

### 2. Kaksi ehdotustyyppiä

| Tyyppi | Kysymys | Data | Oletus |
|---|---|---|---|
| Korvaus-ehdotus | Puuttuuko/vanheniko mallin ID? | `/models`, quarantine/NOT_FOUND, sama provider/perhe | vain 1:1 ehdotus |
| Reititysehdotus | Mikä malli ketjussa pärjää parhaiten? | `model_stats`, benchmark/compare, virheluokat, latenssi | suggest-only ensin |

### 3. 1:1-turvarajat (apply)

`apply` saa muuttaa vain silloin kun kaikki toteutuvat:

- sama provider, ei provider/base_url/api_key_env -muutosta;
- korvauskohde on valittu datan perusteella: saatavuus (`/models`), virhe-/quarantine-tila ja tarvittaessa `model_stats`/benchmark/task_class -signaalit;
- jos kelvollisia korvaajia on useita, valinta perustuu mitattuun dataan (vähimmäisotos + luottamusraja); jos data ei riitä valintaan, ei `apply`a vaan `suggest`/raportti;
- korvaus on samaa malliperhettä/selkeää ID-mappingia (ei heuristista “lähin nimi” -arvausta, ei mielivaltaista mallia);
- `.bak` ennen kirjoitusta;
- audit-event `config_model_sync` kentillä `provider`, `from`, `to`, `reason`, `applied`, `source`, `evidence`;
- ei kirjoitusta `--json`/CI-tilassa ilman erillistä pakotusta;
- kommenttien säilytys tavoite: älä käytä kokokokoonpanokirjoitusta jos turvallinen TOML-patch on mahdollinen.

Jos ehto ei täyty: palauta `suggest` ja selitä miksi. Ei korvausta ilman dataan perusteltua kohdetta.

## Ranking-signaalit (suggest)

| Signaali | Lähde | Huomio |
|---|---|---|
| Saatavuus | `/models`, cooldown/quarantine | ei-saatavilla oleva ei voi olla ensisijainen |
| Onnistumisaste | `successes/calls` | vaatii vähimmäisotoksen |
| Virheluokat | `failure_class_counts` | erottele infra/transient vs content-failure |
| Latenssi | `total_latency_ms/latency_count` | tiebreaker, ei pääkriteeri |
| Tuoreus | `updated_at` | vanha data painuu alas (decay) |
| Tehtävätyyppi | benchmark/task_class (uusi) | rename/refactor/json-edit erikseen |

## Guardrailit

- **Vähimmäisotos:** ei automaattista ranking-muutosta pienellä datalla; näytä “low confidence”.
- **Luottamus:** pieni otos = vain ehdotus, ei apply.
- **Ei hiljaisuutta:** jokainen ehdotus/muutos näkyy CLI:ssä ja auditissa.
- **Ei sisällön tallennusta:** aggregaatit vain, ei promptteja/diffejä/vastauksia.
- **Tehtävätyyppiharha:** älä yleistää yhtä benchmark-luokkaa kaikkiin tehtäviin.

## Toteutusvaiheet

- [x] **A. Suggest-only CLI:** `providers suggest`/`providers check --suggest` näyttää saatavuus + model_stats -perusteen; ei kirjoitusta. Toteutus: `cli/_providers.py`, `agent.auto_sync_models` config (`off|suggest|apply`, oletus `off`), testit `tests/test_providers_cli.py` ja `tests/test_config.py`.
- [x] **B. Task-class/benchmark-dimensio:** lisätty `model_stats_task_class`-rinnakkaistaulu StateDB:hen, `record_model_stat(..., task_class=...)` ja `FORGEPATH_TASK_CLASS` env fallback. `compare-run.sh` merkitsee luokan (rename/refactor/docstring/import/guardrail/new_file/small_edit). `providers suggest/check --task-class` ja `providers stats --task-class` käyttävät task-class-aggregaattia.
- [x] **C. Config opt-in (skeema):** `agent.auto_sync_models=off|suggest|apply`, validointi, docs. Varsinainen ajonaikainen `suggest/apply`-käyttäytyminen vielä vaiheessa E.
- [x] **D. Safe apply:** `providers suggest/check --apply` tekee dataan perustuvan 1:1-korvauksen vain kun `agent.auto_sync_models=apply`, malli on puuttuva/quarantined, ehdokas on high-confidence + best_evidence + family_match + riittävä otos + ei-ambigu, ja kohde on `/models`-listassa. Kirjoitus: `.bak`, kommenttisäilyttävä TOML-rivipatch, tomllib-validointi, audit `config_model_sync` (provider/from/to/reason/applied/source/evidence). Estetty `--json`/CI ilman `--force-apply`.
- [x] **E. Router-integraatio (signaalitaso):** kun `agent.auto_sync_models` on `suggest/apply` ja router havaitsee pysyvän mallivirheen (`PROVIDER_PERMANENT_MODEL`), se emittoi `model_sync_suggestion`-trace-eventin (provider/model/failure_class/suggested_model/evidence/hint). Ei config-kirjoitusta, ei ketjun uudelleenjärjestystä. `trace report` aggregoi ehdotukset.

## Riskit

- Kommenttien häviäminen config-uudelleenkirjoituksessa.
- Väärä 1:1-korvaus maksulliseen/eri käyttäytyvään malliin.
- Pieni tai vino otos johtaa huonoon rankingiin.
- Benchmark-datan vuotaminen ei ole ongelma (aggregaatit), mutta konfigimuutosten auditointi on pakollinen.
