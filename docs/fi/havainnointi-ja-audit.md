# Havainnointi ja auditointi

← [Sisällysluettelo](./README.md)

## Sisältö

- [Yleiskuva](#yleiskuva)
- [JSON-eventit](#json-eventit)
- [Trace](#trace)
- [Trace-raportti](#trace-raportti)
- [Terminaalin tilanäkymä (monitori)](#terminaalin-tilanäkymä-monitori)
- [Audit-loki](#audit-loki)
- [Providers check/sync/stats](#providers-checksyncstats)
- [Kiintiöiden tallennus ja tarkastelu](#kiintiöiden-tallennus-ja-tarkastelu)

## Yleiskuva

Agentti tarjoaa kaksi erillistä havainnointikanavaa:

- **Trace**: kevyt ajonaikainen havainnointi (request/provider/node, latenssi, virheluokat, valintapolku, tokenit/TTFT best-effort).
- **Audit**: opt-in JSONL-loki työkalukutsuista ja git-haara/apply-toiminnoista.

Lisäksi `--json` tulostaa CLI-eventit JSON Lines -muodossa automaatiolle.

## JSON-eventit

CLI:n `--json` tuottaa eventtejä kuten `status`, `plan`, `patch`, `success`, `error`. Tämä on tarkoitettu automaatiolle ja integraatioille.

```bash
forgepath "Tehtäväkuvaus" --repo . --dry-run --json
```

Katso myös [Käyttö](./kaytto.md#json-tapahtumavirta).

## Trace

Trace tallentaa kevyitä JSONL-tapahtumia. Oletus: `stderr`. Ohjaus tiedostoon:

```bash
FORGEPATH_TRACE_FILE=/polku/trace.jsonl forgepath "..." --repo .
```

Trace voi sisältää mm.:

- request/provider/node-valinnan
- latenssin ja virheluokan/outcomen
- failover/cooldown/budjetti- ja valintapolkutapahtumat
- token-käytön (kun provider palauttaa sen)
- TTFT:n best-effort/proxy-arvona non-streaming-poluissa

Trace-tapahtumiin sovelletaan redaktiota salaisuusmaisille kentille ja salaisuuskuvioiden/credential-ympäristömuuttujien tekstiscrubbausta. Redaktio on best-effort-eikä korvaa salaisuuksien pitämistä pois lokeista/konfigista.

Jokaisella mallikutsurivillä on Unix-aikaleima `timestamp`, mallin ja tarjoajan tunnisteet, latenssi, lopputulos ja saatavilla oleva HTTP-status sekä token-käyttö. `rate_limits` sisältää normalisoidut kiintiöt sekä alkuperäiset kiintiöotsakkeet kentässä `raw_headers`. Puuttuvat tai tulkintakelvottomat arvot näkyvät muodossa `null`. Palautumisajat ovat Unix-aikaleimoja ja `retry_after` on viive sekunteina.

Kiintiöotsakkeet luetaan onnistuneista ja epäonnistuneista vastauksista. Jäsennin tunnistaa OpenAI-, Groq-, Anthropic- ja Mistral-otsakkeita. Mistralin erilliset kiintiöikkunat näkyvät `rate_limits.windows`-listassa. Tunnistamattomat kiintiöotsakkeet näkyvät alkuperäisarvoissa. [OpenAI](https://developers.openai.com/api/docs/guides/rate-limits) · [Groq](https://console.groq.com/docs/rate-limits) · [Anthropic](https://platform.claude.com/docs/en/api/rate-limits) · [Mistral](./providerit/mistral.md#kiintiöt-ja-kulutusrajat)

Ennakoiva reititys kirjaa kiintiöstä johtuvan mallin ohituksen tapahtumana `provider_rate_limit_skip` ja uusintaa edeltävän odotuksen tapahtumana `provider_rate_limit_wait`. [Ennakoiva reititys](./virhekoodit-ja-reititys.md#ennakoiva-reititys)

### Mallien pyyntö- ja vastaussisältö (debug)

Normaali trace ja audit eivät tallenna promptteja tai mallivastauksia. Testi- ja vianetsintäajoa varten sisällön voi tallentaa erilliseen JSONL-tiedostoon:

```bash
FORGEPATH_LLM_IO_FILE=./llm-io.jsonl forgepath "Tehtävä" --repo . --dry-run
```

Tiedosto sisältää providerille lähetetyt viestit ja siltä saadun vastauksen sekä roolin, mallin, providerin ja yrityksen. Tiedoston käyttöoikeudeksi asetetaan `0600`. Kirjaus ei sisällä HTTP-otsakkeita. Tunnettuja API-avaimia, credential-ympäristömuuttujien arvoja ja yleisiä token-muotoja peitetään automaattisesti. Redaktio ei voi tunnistaa kaikkia salaisuuksia tai luottamuksellisia arvoja; tarkista debug-tiedosto ja poista se testin jälkeen. Älä käytä toimintoa arkaluonteisissa repoissa.

## Trace-raportti

```bash
forgepath trace report <trace.jsonl>
forgepath trace report <trace.jsonl> --json
```

Raportti kokoaa:

- kutsut/pyynnöt
- latenssi- ja TTFT-tilastot
- mallikutsujen syöte-, tuloste- ja kokonaistokenit saatavilla olevista arvoista
- virheet ja varamalliin siirtymiset
- `selection_path`-, provider- ja node-jakaumat
- tarjoaja- ja solmukohtaiset `http_429`, `quota_errors`, `capacity_errors`, `rate_limit_429`, `cooldown_events`, `cooldown_skips` ja `rate_limit_skips`
- provider-escalations ja diff→edit-fallbackit (`total`, `by_reason`, `by_provider`)
- model auto-sync -signaalit (`model_sync_suggestions`: `total`, `by_provider`, `by_reason`)

`http_429` laskee toteutuneet HTTP 429 -vastaukset. `rate_limit_429` laskee virheluokan perusteella kutsu- ja rinnakkaisuusrajan virheet, ja `quota_errors` sisältää lisäksi budjetti- ja käyttökiintiövirheet. Vanhemmassa jäljityksessä ilman virheluokkaa laskenta käyttää HTTP-statusta tai virheen tunnistetta. `capacity_errors` laskee erikseen Mistralin tunnistetut kapasiteettivirheet. `rate_limit_skips` laskee kiintiön vuoksi ohitetut vaihtoehdot ennen kutsua ja `cooldown_skips` jäähyn vuoksi ohitetut vaihtoehdot. Nolla on kelvollinen mittaustulos.

## Terminaalin tilanäkymä (monitori)

Tässä dokumentaatiossa **terminaalimonitori** tarkoittaa Forgepathin terminaalin tilanäkymää (`forgepath monitor` = Textual-monitori, `forgepath status` = Rich-tilannekuva). Samaa monitoria käytetään myös pitkien ajojen ja benchmarkkien seuraamiseen trace-tiedoston perusteella.

Asenna valinnainen `terminal`-lisäryhmä projektin juuresta ja käytä samaa trace-tiedostoa ajossa ja näkymissä. Jos käytit jo `.[all]`-asennusta, aloita suoraan `export`-riviltä.

```bash
python -m pip install -e '.[terminal]'
export FORGEPATH_TRACE_FILE=/tmp/forgepath-trace.jsonl
forgepath "Kuvaile tehtävä" --repo . --dry-run
forgepath status
forgepath monitor /tmp/forgepath-trace.jsonl
```

Komentorivin polku ohittaa `FORGEPATH_TRACE_FILE`-arvon. `status` tulostaa tilannekuvan ja palauttaa koodin `2`, jos polku puuttuu tai tiedostoa ei voi lukea. `monitor` odottaa puuttuvaa tiedostoa ja tarkistaa muutokset sekunnin välein. Yleisnäkymä näyttää mittarikortit ja kuusi viimeisintä mallikutsua. Näppäimet `1`–`5` vaihtavat yleisnäkymän, tarjoajien, mallikutsujen, tapahtumien ja virheiden välillä. Välilyönti tai `p` jäädyttää tai jatkaa seurantaa, `r` päivittää heti myös jäädytettynä ja `q` sulkee näkymän.

Molemmat näkymät laskevat mittarit viimeisestä 512 KiB:sta samoilla säännöillä kuin `trace report`. Näkymä käyttää kokonaisia, rivinvaihtoon päättyviä JSONL-tietueita. Koko tiedoston kooste on saatavilla `trace report` -komennolla.

Yhteenvedossa ja tarjoajataulukossa näkyvät virheet, cooldown-tapahtumat ja cooldownin vuoksi ohitetut vaihtoehdot. Yleisnäkymä näyttää viimeisimmän cooldownin tarjoajan, mallin, UTC-päättymisajan ja jäljellä olevan ajan. **Events** näyttää lisäksi kunkin cooldownin alkamisajan. Monitori laskee päättymisajan lokin alkamisajasta ja kestosta. Laskuri muuttuu sekunnin välein myös hiljaisen lokin aikana. Kun aika loppuu, yleisnäkymä näyttää `Ready to retry`. Seuraava mallikutsu kertoo, vastaako palvelu normaalisti. Välilyönti jäädyttää myös laskurin ja `r` päivittää sen tämänhetkiseen aikaan.

Kokeile ilman mallipalvelinta ajamalla repon juuressa `bash demo.sh`. Noin viiden sekunnin kuluttua lokiin ilmestyvät HTTP 429 -virhe, 30 sekunnin cooldown, ohitus ja varamallin onnistuminen. **Model calls** näyttää virhekoodin ja HTTP-tilan.

**Errors** (`5`) näyttää viimeisimmät virheet ensin. Valitse rivi nähdäksesi virhekoodin ja traceen kirjatun syyn. Esimerkiksi edit-vastauksen skeemavirheessä näkyy mahdollinen puuttuva kenttä. Vastaustarkistuksen syy ja vastaavan mallikutsun tiedot näytetään samalla rivillä, kun lokissa on molemmat. Näkymä näyttää myös epäonnistuneen benchmark-tehtävän poistumiskoodin.

**Cooldowns** (`6`) näyttää tarjoajan ja mallin, käynnistymis- ja päättymisajan UTC-ajassa sekä sekunnin välein päivittyvän laskurin. Tila vaihtuu päättymishetkellä muotoon `Ready to retry`. Cooldownin käynnistys ja ohitukset ovat tilatapahtumia. Mahdollinen cooldownin laukaissut mallikutsun virhe näkyy Errors-välilehdellä.

Benchmarkin voi käynnistää suoraan monitoriin komennolla `./benchmarks/run-compare.sh --monitor`. Monitori seuraa koko vertailun live-lokia tehtävä- ja ajotilavaihdosten yli. [Benchmarkin monitorin käyttö](../../benchmarks/demo-compare/README.md#seuraa-benchmarkia-terminaalissa)

Tilarivi näyttää käynnissä olevan tarjoajan `/models`-tarkistuksen tai mallivastauspyynnön sekä odotusajan sekunteina. Mallikutsu lasketaan mittareihin, kun sen lopputulos kirjataan traceen.

## Audit-loki

Audit-loki on opt-in. Käyttöönotto:

```bash
forgepath "..." --audit-log ./agent-audit.jsonl
```

Tai konfigissa/ympäristössä:

```toml
[agent]
audit_log = "./agent-audit.jsonl"
```

```bash
export FORGEPATH_AUDIT_LOG=./agent-audit.jsonl
```

Audit-tapahtumia:

- `tool_call` – työkalukutsut
- `branch` – git-haaraoperaatiot
- `apply` – git apply/check -toiminnot
- `ruff_preprocess` – edit-ehdotuksen valinnainen Ruff-tuontikorjaus ja muotoilu. Tapahtuma kertoo asetukset ja tuloksen (`changed`, `unchanged` tai `error`).
- `config_model_sync` – datavetoisen mallikorvauksen apply/skip/error (provider/from/to/reason/evidence)

Tyypillisiä kenttiä: `request_id`, `tool`, `outcome`, `duration_ms`, `error_type`, redaktoitu `args_summary`, rajattu `details`.

Huomioita:

- `--confirm`-hylkäys kirjautuu `apply`-tapahtumana (`outcome="skipped"`).
- Audit on best-effort: kirjoitusvirhe ei kaada ajoa.
- Ei salaisuuksia, ei tiedostojen koko sisältöä, ei HTTP-bodyja, ei täyttä shell-tulostetta.

## Providers check/sync/stats

Providerien mallien tarkistus, synkronointi ja paikalliset laatutilastot tukevat operatiivista havainnointia:

```bash
forgepath providers check   [--repo PATH] [--config FILE] [--no-mark] [--suggest] [--task-class CLASS]
forgepath providers suggest [--repo PATH] [--config FILE] [--no-mark] [--task-class CLASS]
forgepath providers sync    [--repo PATH] [--config FILE] [--apply]
forgepath providers stats   [--repo PATH] [--config FILE] [--json] [--provider NAME] [--model NAME] [--task-class CLASS]
```

- `check`: vertaa konfiguroituja malleja providerin `/v1/models`-listaan, normalisoi ID:t, raportoi puuttuvat; voi merkitä `state_db`:hen.
- `check --suggest` / `suggest`: dataan perustuva korvausehdotus (saatavuus + `model_stats` + provider_health/quarantine). `--task-class` käyttää `model_stats_task_class`-evidenssiä. Ei config-kirjoitusta oletuksena; `--apply` sallittu vain `agent.auto_sync_models=apply` + datavetoiset 1:1-guardrailit + `.bak` + kommenttisäilyttävä TOML-patch + `config_model_sync` audit. `--json`/CI vaatii `--force-apply`.
- `sync`: dry-run oletuksena; `--apply` päivittää configin ja luo `.bak`-varmuuskopion. Kommentit voivat hävitä toml-uudelleenkirjoituksessa.
- `stats`: lukee opt-in `state_db.model_stats`-aggregaatiot (calls/successes/errors/error_rate/avg_latency_ms/failure_class_counts). `--task-class` lukee `model_stats_task_class`-aggregaatiot. Ei promptteja eikä sisältöä.

Task-luokan voi merkitä ajonaikaisesti `FORGEPATH_TASK_CLASS`-ympäristömuuttujalla (esim. `rename`, `refactor`); `compare-run.sh` asettaa sen automaattisesti benchmark-tehtäville.

Kun `docs/compare-runs/`-evidenssi päivittyy, päivitä tehtäväkohtainen mallimenestysyhteenveto ja pylväskaaviot: `python3 docs/compare-runs/update_model_success.py`. Yhteenveto perustuu compare-runien `results.md`-osion 6 (onnistuneet mallit) ja osion 7 (semanttinen tulos) korrelaatioon: se erottaa `ok/fail/skip`, jakaa paikalliset ja pilvimallit erikseen, eikä korvaa kontrolloitua A/B-vertailua.

## Kiintiöiden tallennus ja tarkastelu

Kun `agent.state_db` on käytössä, agentti tallentaa kaikkien konfiguroitujen tarjoajien uusimmat normalisoidut kiintiöhavainnot SQLite-tietokannan `quota_limits`-tauluun. Havainto sisältää tarjoajan ja mallin, kiintiön aikajakson ja soveltamisalan niiden ollessa tiedossa sekä rajan, jäljellä olevan määrän ja palautumisajan. API-havainnon lähde on `response_header`. Havainto säilyy tarkasteltavana ajon päätyttyä.

```bash
forgepath providers quotas --json
forgepath providers quotas --provider groq --model openai/gpt-oss-120b
forgepath providers quotas --import-limits ./limits.json
```

Tuo tunnetut rajat JSON-taulukkona. `scope_id` on paikallinen tunniste, jolla voi erottaa esimerkiksi saman tarjoajan eri organisaatiot ja projektit. `source` voi olla `console` tai `configuration`. `observed_at` on valinnainen Unix-aikaleima. Tuodun rajan jäljellä oleva määrä ja palautumisaika ovat tuntemattomia.

```json
[
  {
    "provider": "example",
    "model": "coding-model",
    "scope": "organization",
    "scope_id": "example-org",
    "source": "console",
    "limits": {"rpm": 30, "rpd": 1000, "tpm": 8000, "tpd": 200000}
  }
]
```

Tuonti hyväksyy myös `rps`-, `itpm`-, `otpm`- ja `tokens_month`-rajat. Trace näyttää kiinteän aikajakson kentässä `rate_limits.windows[].period_seconds`. Tokenien kalenterikuukausi tunnistetaan arvosta `dimension = "tokens_month"`, ja sen kesto sekunteina jää tyhjäksi. Groqin dokumentoidut pyyntöotsakkeet ovat päiväkohtaisia ja tokenotsakkeet minuuttikohtaisia. Reitityksen ajantasaiset havainnot kertyvät API-vastauksista saman ajon aikana. [Groqin kiintiöotsakkeet](https://console.groq.com/docs/rate-limits)

**Cooldowns**-näkymä (näppäin `6`) näyttää jaetun jäähyn ohitushetken odotusajan sekä SQLite-tietokannasta päivittyvän päättymisajan ja jäljellä olevan ajan. Käytä suunnitelman jatkamiseen kyseisen projektin jäljityslokia ja valitse projekti sekä suunnitelma:

```bash
forgepath monitor /tmp/forgepath-trace.jsonl --repo /polku/projektiin --plan plan-1.md
```

**Retry** aktivoituu, kun lokissa näkyvät jaetut jäähyt päättyvät. Painike ajaa `docs/plans/plan-1.md`-tiedoston avoimet tehtävät projektin Forgepath-asetuksilla. Onnistuneet tehtävät kuitataan tiedostoon. Testitehtävän kuittaus vaatii myös onnistuneen pytest-ajon. Virhe jättää tehtävän auki ja pysäyttää ajon.
