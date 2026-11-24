# Havainnointi ja auditointi

← [Sisällysluettelo](./README.md)

## Sisältö

- [Yleiskuva](#yleiskuva)
- [JSON-eventit](#json-eventit)
- [Trace](#trace)
- [Trace-raportti](#trace-raportti)
- [Audit-loki](#audit-loki)
- [Providers check/sync/stats](#providers-checksyncstats)

## Yleiskuva

Agentti tarjoaa kaksi erillistä havainnointikanavaa:

- **Trace**: kevyt ajonaikainen havainnointi (request/provider/node, latenssi, virheluokat, valintapolku, tokenit/TTFT best-effort).
- **Audit**: opt-in JSONL-loki työkalukutsuista ja git-haara/apply-toiminnoista.

Lisäksi `--json` tulostaa CLI-eventit JSON Lines -muodossa automaatiolle.

## JSON-eventit

CLI:n `--json` tuottaa eventtejä kuten `status`, `plan`, `patch`, `success`, `error`. Tämä on tarkoitettu automaatiolle ja integraatioille.

```bash
coding-agent "Tehtäväkuvaus" --repo . --dry-run --json
```

Katso myös [Käyttö](./kaytto.md#json-tapahtumavirta).

## Trace

Trace tallentaa kevyitä JSONL-tapahtumia. Oletus: `stderr`. Ohjaus tiedostoon:

```bash
CODING_AGENT_TRACE_FILE=/polku/trace.jsonl coding-agent "..." --repo .
```

Trace voi sisältää mm.:

- request/provider/node-valinnan
- latenssin ja virheluokan/outcomen
- failover/cooldown/budjetti- ja valintapolkutapahtumat
- token-käytön (kun provider palauttaa sen)
- TTFT:n best-effort/proxy-arvona non-streaming-poluissa

Trace-tapahtumiin sovelletaan perus-redaktiota salaisuusmaisille kentille.

### Mallien pyyntö- ja vastaussisältö (debug)

Normaali trace ja audit eivät tallenna promptteja tai mallivastauksia. Testi- ja vianetsintäajoa varten sisällön voi tallentaa erilliseen JSONL-tiedostoon:

```bash
CODING_AGENT_LLM_IO_FILE=./llm-io.jsonl coding-agent "Tehtävä" --repo . --dry-run
```

Tiedosto sisältää providerille lähetetyt viestit ja siltä saadun vastauksen sekä roolin, mallin, providerin ja yrityksen. Tiedoston käyttöoikeudeksi asetetaan `0600`. Kirjaus ei sisällä HTTP-otsakkeita. Tunnettuja API-avaimia, credential-ympäristömuuttujien arvoja ja yleisiä token-muotoja peitetään automaattisesti. Redaktio ei voi tunnistaa kaikkia salaisuuksia tai luottamuksellisia arvoja; tarkista debug-tiedosto ja poista se testin jälkeen. Älä käytä toimintoa arkaluonteisissa repoissa.

## Trace-raportti

```bash
coding-agent trace report <trace.jsonl>
coding-agent trace report <trace.jsonl> --json
```

Raportti kokoaa:

- kutsut/pyynnöt
- latenssi- ja TTFT-tilastot
- tokenit
- virheet/failoverit/cooldown-skipit
- `selection_path`-, provider- ja node-jakaumat
- per-provider `429/rate_limit` ja `cooldown_events`
- provider-escalations ja diff→edit-fallbackit (`total`, `by_reason`, `by_provider`)

Tämä on hyödyllinen pooli vs. fallback -analyysiin, provider-ongelmien diagnosointiin ja Phase B -eskalaation vaikutuksen mittaamiseen.

## Audit-loki

Audit-loki on opt-in. Käyttöönotto:

```bash
coding-agent "..." --audit-log ./agent-audit.jsonl
```

Tai konfigissa/ympäristössä:

```toml
[agent]
audit_log = "./agent-audit.jsonl"
```

```bash
export CODING_AGENT_AUDIT_LOG=./agent-audit.jsonl
```

Audit-tapahtumia:

- `tool_call` – työkalukutsut
- `branch` – git-haaraoperaatiot
- `apply` – git apply/check -toiminnot

Tyypillisiä kenttiä: `request_id`, `tool`, `outcome`, `duration_ms`, `error_type`, redaktoitu `args_summary`, rajattu `details`.

Huomioita:

- `--confirm`-hylkäys kirjautuu `apply`-tapahtumana (`outcome="skipped"`).
- Audit on best-effort: kirjoitusvirhe ei kaada ajoa.
- Ei salaisuuksia, ei tiedostojen koko sisältöä, ei HTTP-bodyja, ei täyttä shell-tulostetta.

## Providers check/sync/stats

Providerien mallien tarkistus, synkronointi ja paikalliset laatutilastot tukevat operatiivista havainnointia:

```bash
coding-agent providers check [--repo PATH] [--config FILE] [--no-mark]
coding-agent providers sync  [--repo PATH] [--config FILE] [--apply]
coding-agent providers stats [--repo PATH] [--config FILE] [--json] [--provider NAME] [--model NAME]
```

- `check`: vertaa konfiguroituja malleja providerin `/v1/models`-listaan, normalisoi ID:t, raportoi puuttuvat; voi merkitä `state_db`:hen.
- `sync`: dry-run oletuksena; `--apply` päivittää configin ja luo `.bak`-varmuuskopion. Kommentit voivat hävitä toml-uudelleenkirjoituksessa.
- `stats`: lukee opt-in `state_db.model_stats`-aggregaatiot (calls/successes/errors/error_rate/avg_latency_ms/failure_class_counts). Ei promptteja eikä sisältöä.
