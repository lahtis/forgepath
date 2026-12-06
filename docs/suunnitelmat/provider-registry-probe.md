# Provider-registry ja probe (data-ohjattu)

Suunnitelma koneelliselle provider-registrylle ja opt-in probe-työkalulle. Tavoite: uuden OpenAI-yhteensopivan providerin lisääminen on pääosin data-muutos (JSON-entry), ei uusi `if provider == ...` -haara ytimessä.

[Palveluntarjoajakatalogin kartoitus](palveluntarjoajakatalogin-kartoitus.md) kokoaa ehdokkaat ja lähteet profiilien laatimiseen.

## Tavoite

- Yksi versionoitu builtin registry-JSON kuvaa providerit, endpointit, authin, capabilityt, Forgepath-tuen ja verifiointitilan.
- Geneerinen probe-engine käyttää `urllib`-pohjaisia safe HTTP -apureita (`safe_urlopen`, `safe_local_urlopen`, `read_limited_response`, `SafeHTTPError`).
- Uusi provider lisätään normaalisti registry-dataan; uusi koodi tarvitaan vain uudelle `kind`-parserille/handlerille.
- Probe on opt-in eikä vuoda salaisuuksia.

## Ei tavoitteita (v1)

- Ei automaattista chat-probea oletuksena.
- Ei automaattista kirjoitusta `~/.config/forgepath/limits/*.json` -kiintiötiedostoihin.
- Ei oletuspäätöksiä varmentamattomasta datasta (URL:t, rajat, ToS).
- Ei provider-kohtaisia if/elif-haaroja ytimessä.

## Nykytila

- `providers check/sync/suggest/stats/quality/quotas` ovat olemassa (`src/forgepath/cli/_providers.py`).
- `_fetch_models()` käyttää jo `safe_urlopen/safe_local_urlopen/read_limited_response`.
- `docs/fi/providerit/README.md` listaa tuetut providerit; `docs/fi/virhekoodit-ja-reititys.md` kuvaa virheluokat ja “Tarvoajakohtaiset rajatiedostot”.
- Limit-tiedostot (`limits/*.json`, `agent.rate_limits.use_provider_files`, `--limits-file`) ovat reitityksen/quota-politiikan dataa — eri asia kuin discovery/probe.

## Data-ohjattu periaate

> Uusi provider-ID = data. Uusi protokolla/kind = harvinainen koodilaajennus.

| Kerros | Vastuu | Muuttuu provider-lisäyksessä |
|---|---|---|
| Registry JSON | provider-meta, endpointit, auth, capabilities, status, verified | yleensä vain tämä |
| Schema-validointi | pakolliset kentät, enumit, URL/auth-säännöt | ei |
| Kind-handler | `openai_compatible`, `catalog_list`, ... | vain uusi kind |
| Probe-engine | orkestroi handlerit, normalisoi tulos, redaktio | ei |
| CLI/raportti | argumentit, JSON/text output | ei normaalisti |

## Registry-skeema (v1-luonnos)

```json
{
  "schema_version": 1,
  "providers": [
    {
      "id": "openrouter",
      "name": "OpenRouter",
      "forgepath_status": "supported",
      "verified": true,
      "kind": "openai_compatible",
      "docs": {
        "official": "https://openrouter.ai/docs",
        "forgepath": "docs/fi/providerit/openrouter.md",
        "rate_limits": "https://openrouter.ai/docs/limits"
      },
      "api": {
        "base_url": "https://openrouter.ai/api/v1",
        "models_path": "/models",
        "chat_path": "/chat/completions",
        "auth": {
          "type": "bearer_env",
          "env": "OPENROUTER_API_KEY"
        }
      },
      "capabilities": {
        "models_list": true,
        "chat_completions": true,
        "chat_probe": true,
        "limit_headers": true
      },
      "limits": {
        "forgepath_limit_file": false,
        "declared": {}
      },
      "notes": ""
    }
  ]
}
```

### Kenttäsäännöt (ehdotus)

- `schema_version`: int, pakollinen, v1=1.
- `id`: vakaa slug, `[a-z0-9][a-z0-9_-]*`.
- `forgepath_status`: `supported|compatible|experimental|planned|deprecated`.
- `verified`: bool; `true` vain kun docs/endpointit tarkistettu virallisesta lähteestä.
- `kind`: `openai_compatible|catalog_list|...` (rajattu enum, laajennettava).
- `api.auth.type`: `none|bearer_env|header_env`.
- `api.auth.env`: vaaditaan kun type != none.
- `limits.forgepath_limit_file`: bool; viittaa Forgepathin olemassa olevaan `limits/*.json` -mekanismiin, ei probe-raporttiin.
- `limits.declared`: vain varmistettua/selvästi lähteellistä metadataa; tuntematon = pois/`null`, ei arvauksia.

## Builtin data (v1-runkosuunta)

| Provider | status | kind | verified (alku) | Huomio |
|---|---|---|---:|---|
| Gemini | supported | openai_compatible | true | FI doc olemassa |
| Groq | supported | openai_compatible | true | FI doc olemassa |
| Cohere | supported | openai_compatible | true | FI doc olemassa |
| OpenRouter | supported | openai_compatible | true | FI doc olemassa |
| SambaNova | supported | openai_compatible | true | FI doc olemassa |
| Mistral | supported | openai_compatible | true | FI doc olemassa |
| Ollama | supported | openai_compatible/local | true | paikallinen, ei avainta |
| llama.cpp/LocalAI/vLLM/SGLang | supported/compatible | openai_compatible/local | true | paikallinen/ohjeellinen |
| OVHcloud AI Endpoints | experimental | openai_compatible | false | tarkista docs; catalog lähde erikseen |
| OVHcloud catalog | experimental | catalog_list | false | keyless catalog, lista-juuri |
| Kluster/Featherless/Parasail/Lambda/Scaleway/Friendli/Chutes/Avian/Tinfoil | experimental | openai_compatible | false | URL/auth/docs verifioitava ennen probea |

## Probe-engine (v1)

- **GET /models tai catalog:** `safe_urlopen` / `safe_local_urlopen` + `read_limited_response`; ei raakabodya raporttiin.
- **Chat probe:** vain `--chat-probe`; 1 token, `stream:false`, timeout; status `ok/auth_required/rate_limited/quota_exceeded/request_cancelled/unsupported/failed`.
- **Redaktio:** ei `Authorization`, ei env-arvoja, ei täysiä response headereita; vain allowlistatut limit-otsikot.
- **Virheet:** normalisoi `SafeHTTPError`/ErrorParser-luokkiin; raportoi `kind/status/code/message` (scrubbattu).

## CLI (v1)

```bash
forgepath providers probe --registry builtin --json --no-chat-probe
forgepath providers probe --provider ovhcloud --chat-probe --output report.json
```

Oletukset: ei chat-probea, ei DB-kirjoituksia, ei limit-file-kirjoituksia. `--json`/CI vaatii eksplisiittisen `--chat-probe` jos probe pyydetään.

## Ero limits-tiedostoihin

`docs/fi/virhekoodit-ja-reititys.md` määrittelee `limits/*.json` quota/reititystä varten. Registry/probe on discovery/metatieto. Probe-raportti ei ole limit-file, eikä se saa automaattisesti muuttaa reitityksen quota-politiikkaa.

## Vaiheet

1. **Skeema + builtin registry-data + validointi** (tämä suunnitelma + data-runkos).
2. **Doc-verifiointi** unverified-kandidaateille.
3. **Read-only models/catalog probe** (safe urllib, redaktio, raportti).
4. **Opt-in chat probe**.
5. **CLI + tests + docs + changelog/backlog**.

## Testit

- Schema-validointi: required fields, enumit, verified/status-säännöt.
- Data-smoke: builtin registry latautuu, ei duplikaatti-id:tä.
- Probe mockit: safe_urlopen/safe_local_urlopen, 401/429/499/5xx, ei salaisuuksia raportissa.
- CLI: oletus ei chat-probea, JSON-output, missing env skip.

## Avoimet päätökset

- Registry-sijainti: `src/forgepath/data/provider_registry.json` (paketoitu) + käyttäjän override-polku?
- Paikallisten providerien `kind`: oma `local_openai_compatible` vai `openai_compatible` + `local=true`?
- Limit-file -yhteys: viitataanko vain olemassa olevaan mekanismiin vai tulevaisuudessa generoidaanko draft?
