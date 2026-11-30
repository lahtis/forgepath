# Suunnitelma: provider-kohtaiset request-parametrit ja virheluokittelun fallback

**Tila:** A/C/D toteutettu; B:n content-failure-escalation/fallback oli aiemmin toteutettu.  
**Tausta:** Venice.ai ja muut OpenAI-yhteensopivat providerit voivat tarvita vendor-kohtaisia request-parametreja (esim. Venicen system promptin ohitus) tai poiketa virhekoodikäytännöissä. Lisäksi koodausagentissa content-virheet (rikki diff/JSON) pitäisi erottaa provider/verkko-virheistä ja eskaloida chainissa hallitusti.

## Tarkistetut tiedostot

- `src/forgepath/core/errors/codes.py` – vakaat, provider-riippumattomat virhekoodit (`RATE_LIMIT_EXCEEDED`, `QUOTA_EXCEEDED`, `NOT_FOUND`, `INVALID_REQUEST`, `TIMEOUT`, `SERVICE_UNAVAILABLE`, ...).
- `src/forgepath/core/errors/models.py` – `NormalizedError(code, provider, message, temporary, retryable, http_status, provider_code, details)`.
- `src/forgepath/core/errors/__init__.py` – vie `ErrorParser`, `NormalizedError`, `OPENAI_COMPATIBLE`, `PROVIDER_CONFIGS`.
- `src/forgepath/core/errors/parser.py` – deklaratiivinen parseri: `failure_conditions`, `code_paths`, `message_paths`, `error_codes`; normalisoi HTTP/payload/exception -> `NormalizedError`; luokittelee `temporary/retryable`.
- `src/forgepath/core/errors/providers.py` – provider-mäppäykset (`LOCAL`, `OPENAI_COMPATIBLE`, aliakset `ollama/openrouter/generic`). Sisältää HTTP-statukset ja provider-koodit kuten `model_not_found`, `rate_limit_exceeded`, `context_length_exceeded`.
- `src/forgepath/core/providers/openai_compat.py` – rakentaa payloadin vain kentillä `model,messages,temperature,stream`; ei `extra_body`/vendor-parametreja.
- `src/forgepath/core/config.py` – `ProviderConfig` ei sisällä `extra_body`/`extra_headers`/provider-optioita.
- `src/forgepath/core/router.py` – käyttää `ErrorParser`ia, cooldown/quarantine-logiikkaa ja chain-failoveria; content-muotovirheiden eskalaatiopolitiikka ei ole vielä yhtenäinen “3 invalid diffiä -> vaihda malli”.

## Havainnot / gapit

1. **Vendor-parametrit puuttuvat.** Esim. Venice voi lisätä oman system promptin; diff/JSON-tehtävissä tämä voi vaatia vendor-parametrin (dokumentoitu Venicen API:ssa). Nykyinen `openai_compat` ei voi lähettää niitä.
2. **Config ei tunne provider-optioita.** `ProviderConfig`/`ProviderEndpoint` eivät kanna `extra_body`/`extra_headers`-kenttiä.
3. **Virheluokittelu on hyvä pohja, mutta ei riitä content-failure-eskalaatioon.** `NormalizedError.temporary/retryable` auttaa verkko/quota/auth-luokittelussa, mutta “rikki diff / invalid JSON / apply_check_failed 3 kertaa” on eri akseli: ei pitkä quarantine, mutta vaihto seuraavaan malliin rajatusti.
4. **Simple TOML dump -rajoite.** Nykyinen `_dump_simple_toml` tukee rajattua rakennetta; sisäkkäinen `extra_body`-taulu vaatii huolellisen toteutuksen tai rajatun tuen.

## Nykyinen virreitys (errors -> router)

**Normalisointi (core/errors):**
- `ErrorParser.parse(...)` tuottaa `NormalizedError`: `code`, `http_status`, `provider_code`, `temporary`, `retryable`, `details`.
- `providers.py` (`OPENAI_COMPATIBLE`) mapaa HTTP-statukset ja provider-koodit yleisiin koodeihin (esim. `model_not_found -> NOT_FOUND`, `rate_limit_exceeded -> RATE_LIMIT_EXCEEDED`, `context_length_exceeded -> REQUEST_TOO_LONG`).

**Routerin cooldown/politiikka (`router._compute_cooldown`):** käyttää `NormalizedError.temporary/retryable` ensisijaisena signaalina, eksplisiittisillä overrideilla:

| Tulos / signaali | Esimerkkejä | Nykyinen käytös |
|---|---|---|
| Permanent model/config | 404, `NOT_FOUND`, `MODEL_NOT_FOUND`, `INVALID_REQUEST*` | 24h quarantine **per (provider, model)** |
| Auth/config | 401/403, `AUTH_FAILED`, `ACCESS_DENIED` | `cooldown=0` (ei pitkä blokki, ei hot-spin) |
| Bad request/content shape | 400 | `cooldown=0` |
| Rate limit | 429, `RATE_LIMIT_EXCEEDED` | lyhyt/bounded backoff, eksponentiaalinen taso |
| Transient/verkko/palvelu | timeout, 5xx, `temporary/retryable`-tyyppiset virheet | eksponentiaalinen backoff + jitter, max cap |

**Jäljellä olevat gapit:** content-failuret (invalid diff, apply_check_failed, invalid edit JSON) eivät tule `ErrorParser`ista vaan orkestroinnin/validoinnin tuloksina — niille tarvitaan erillinen mutta yhteensopiva fallback-policy. Lisäksi pysyvästi kuolleelle mallille pitäisi pystyä valitsemaan automaattisesti toinen toimiva malli samalta providerilta (`/v1/models`/sync), koska quarantine on jo per `(provider, model)`.

## Tavoitemappaus (yhtenäinen)

| Failure class | Lähde | Cooldown/quarantine | Fallback |
|---|---|---:|---|
| Provider transient | ErrorParser/NormalizedError (`temporary/retryable`, 429/5xx/timeout) | eksponentiaalinen backoff | seuraava provider heti/RetryPolicy mukaan |
| Permanent config/model | ErrorParser (`NOT_FOUND`, `MODEL_NOT_FOUND`, `INVALID_REQUEST*`, 404) | 24h quarantine **per (provider, model)** | seuraava provider; sama provider voi jäädä muille malleille. Myöhemmin: automaattinen mallivaihto/sync (`providers check/sync`, `/v1/models`). |
| Auth/env | 401/403, auth-koodit | ei pitkää cooldownia | seuraava provider / selkeä konfigivirhe |
| Request/content shape (provider hylkää) | 400, `INVALID_REQUEST`, `context_length_exceeded` | yleensä ei pitkää cooldownia | korjaa prompt/request; tarvittaessa fallback |
| Content/format (malli tuotti huonoa outputtia) | output_guard, diff parse, `git apply --check`, edit JSON/anchor | **ei quarantinea** | retry samalla mallilla rajatusti, sitten `fallback_reason=invalid_diff/invalid_edit` ja seuraava provider puhtaalla kontekstilla |

## Ehdotettu pieni toteutus

### Vaihe A — Provider request options (pieni, turvallinen)

- Lisää `ProviderConfig`:iin `extra_body: dict[str, Any] = field(default_factory=dict)` (ja myöhemmin tarvittaessa `extra_headers`).
- Välitä kenttä `ProviderEndpoint`iin ja `router`in endpoint-rakennukseen.
- `openai_compat.post_chat_completion_result`: yhdistä `payload = {**base_payload, **safe_extra_body}` mutta **älä salli** ylikirjoittaa kriittisiä kenttiä (`model`, `messages`, `stream`). Salli vain rajattu whitelist/blacklist; lokita/auditissa vain avainten nimet, ei arvoja.
- Config: parse/validate `extra_body` dictiksi; to_dict sisällyttää sen kun ei tyhjä. Simple TOML writer: tue ainakin yksi taso skalaariarvoille / dokumentoi rajoite; vaihtoehtoisesti käytä `tomli-w`:tä jos saatavilla.

**Esimerkki (Venice):**

```toml
[providers.venice]
base_url = "https://api.venice.ai/api/v1"
model = "qwen3-coder-480b-a35b-instruct-turbo"
api_key_env = "VENICE_API_KEY"
timeout = 120

[providers.venice.extra_body.venice_parameters]
include_venice_system_prompt = false
```

> Huom: tarkista Venicen ajantasainen parametrin nimi/dokumentaatio ennen käyttöä.

### Vaihe B — Fallback-virheluokittelu

- **Provider-unhealthy/transient**: käytä `NormalizedError.temporary/retryable` + nykyistä cooldown/quarantine-logiikkaa.
- **Permanent model/config**: 404/NOT_FOUND/MODEL_NOT_FOUND/INVALID_REQUEST -> quarantine per `(provider, model)` (nykyinen suunta ok). Sama provider voi palvella muilla malleilla; myöhemmin automaattinen mallivaihto/sync.
- **Content/format failure**: `output_guard`/parse/JSON/schema/`patch_check_failed`/`apply_failed`/edit-anchor-fail. Ei pitkää quarantinea; retry samalla mallilla rajatusti, sitten eskalaatio seuraavaan chain-provideriin.
- Lisää roolikohtainen asetus, esim. `max_diff_attempts_per_provider = 3` (default 3). 3. epäonnistunut diff/apply-check -> `fallback_reason="invalid_diff"`, puhdas konteksti seuraavalle.

### Vaihe C — Observability

- Trace/audit: `fallback_reason`, `failure_class`, `provider`, `attempt`, `escalated_to`, `outcome`.
- `trace report`: aggregoi content-failure eskalaatiot ja “selvisi N. yrityksellä”.
- Mallikohtainen tilasto (opt-in, paikallinen SQLite `state_db` / trace-aggregointi): onnistumiset, invalid diff/JSON, apply_check pass/fail, fallback-osuus, latenssi, kustannusarvio. Tallenna vain aggregaatit (provider, model, role, laskurit, aikaleimat, virheluokat) — ei promptteja, diffejä, salaisuuksia tai raakasisältöä. Anna käyttäjän nähdä “mikä malli selviää parhaiten tässä repossa/roolissa”.

## Testisuunnitelma

- Config: `extra_body` parse/to_dict/roundtrip; kielletyt avaimet (`model/messages/stream`) hylätään tai sivuutetaan turvallisesti.
- openai_compat: payload merge, ei ylikirjoita kriittisiä kenttiä, vendor-parametri näkyy mockatun HTTP-pyynnön bodyssa.
- Router: content-failure ei aiheuta pitkää quarantinea; 429/5xx aiheuttaa cooldownin; NOT_FOUND quarantine.
- Orchestrator: 3 invalid diffiä samalla providerilla -> eskalaatio seuraavaan; seuraava saa puhtaan kontekstin.
- Error parser: lisää tarvittaessa Venice/Pollinations-spesifiset koodimäppäykset vain jos havaitaan oikeita provider-koodeja.

## Riskit / rajaukset

- `extra_body` voi rikkoa pyyntöjä jos provider ei tue kenttää; pidä opt-in ja dokumentoi.
- Simple TOML dump ei välttämättä tue syvää nested-rakennetta täydellisesti; testaa roundtrip ja harkitse `tomli-w`-polkua.
- Content-failure-eskalaatio voi piilottaa prompttiongelman; vaadi trace-syy ja budjettiraja.
- Älä kirjaa `extra_body`-arvoja audit/traceen (voi sisältää arkaluontoisia vendor-asetuksia).