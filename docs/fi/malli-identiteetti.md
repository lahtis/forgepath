# Malli-identiteetti

ForgePath tallentaa mallin identiteettitiedot tilastoihin (`state_db`), jotta sama mallitunnus ei sekoita eri malliversioiden tuloksia.

## Kentät

| Kenttä | Merkitys |
|---|---|
| `requested_model` | Konfiguroitu/pyydetty malli |
| `response_model` | Palvelimen vastauksen `model`-kenttä (jos saatavilla) |
| `model_digest` | Mallin digest/hash (vain moottoreilla jotka palauttavat sen) |
| `system_fingerprint` | Palvelimen fingerprint (jos saatavilla) |
| `deployment_id` | Deployment/Azure-tyyppinen tunniste URL:sta (jos saatavilla) |
| `api_version` | API-versio URL:sta (jos saatavilla) |
| `provider_type` | Normalisoitu moottorityyppi |
| `source` | Mistä kentät havaittiin |

## Prioriteetti

Identiteettiavaimen prioriteetti:

1. `model_digest`
2. `system_fingerprint`
3. `response_model` + `deployment_id` + `api_version`
4. `response_model`

Jos identiteetti muuttuu, `model_stats`/`model_quality` eristetään/nollataan uudelle identiteetille (ei sekoiteta vanhaan).

## Paikalliset moottorit (`routers/local/`)

| Moottori | provider_type/profiili | response_model | system_fingerprint | digest | Huomio |
|---|---|---|---|---|---|
| Ollama | `ollama` | kyllä (OpenAI-yhteensopiva vastaus) | mahdollinen (jos palvelin palauttaa) | kyllä, best-effort `POST /api/show` | Digest haetaan vain Ollama-profiilille; cache/TTL. |
| LM Studio | `openai-compatible` (oletus) | kyllä | mahdollinen | ei oletusta | Käyttää OpenAI-yhteensopivaa `/v1`-rajapintaa. |
| llama.cpp | `openai-compatible` | kyllä | mahdollinen | ei oletusta | Ei erillistä digest-haun oletusta. |
| vLLM | `openai-compatible` | kyllä | mahdollinen | ei oletusta | OpenAI-yhteensopiva vastaus. |
| LocalAI | `openai-compatible` | kyllä | mahdollinen | ei oletusta | OpenAI-yhteensopiva vastaus. |
| Docker Model Runner | `openai-compatible` | kyllä | mahdollinen | ei oletusta | OpenAI-yhteensopiva vastaus. |
| GPT4All | `openai-compatible` | kyllä | mahdollinen | ei oletusta | OpenAI-yhteensopiva vastaus. |
| Hugging Face TGI | `openai-compatible` | kyllä | mahdollinen | ei oletusta | OpenAI-yhteensopiva vastaus. |
| Jan | `openai-compatible` | kyllä | mahdollinen | ei oletusta | OpenAI-yhteensopiva vastaus. |
| KoboldCpp | `openai-compatible` | kyllä | mahdollinen | ei oletusta | OpenAI-yhteensopiva vastaus. |
| Lemonade Server | `openai-compatible` | kyllä | mahdollinen | ei oletusta | OpenAI-yhteensopiva vastaus. |
| llamafile | `openai-compatible` | kyllä | mahdollinen | ei oletusta | OpenAI-yhteensopiva vastaus. |
| LMDeploy | `openai-compatible` | kyllä | mahdollinen | ei oletusta | OpenAI-yhteensopiva vastaus. |
| Microsoft Foundry Local | `openai-compatible` | kyllä | mahdollinen | ei oletusta | OpenAI-yhteensopiva vastaus. |
| mistral.rs | `openai-compatible` | kyllä | mahdollinen | ei oletusta | OpenAI-yhteensopiva vastaus. |
| MLX-LM | `openai-compatible` | kyllä | mahdollinen | ei oletusta | OpenAI-yhteensopiva vastaus. |
| OpenVINO Model Server | `openai-compatible` | kyllä | mahdollinen | ei oletusta | OpenAI-yhteensopiva vastaus. |
| SGLang | `openai-compatible` | kyllä | mahdollinen | ei oletusta | OpenAI-yhteensopiva vastaus. |
| TensorRT-LLM | `openai-compatible` | kyllä | mahdollinen | ei oletusta | OpenAI-yhteensopiva vastaus. |
| Text Generation WebUI | `openai-compatible` | kyllä | mahdollinen | ei oletusta | OpenAI-yhteensopiva vastaus. |
| NVIDIA Triton OpenAI frontend | `openai-compatible` | kyllä | mahdollinen | ei oletusta | OpenAI-yhteensopiva vastaus. |
| Xinference | `openai-compatible` | kyllä | mahdollinen | ei oletusta | OpenAI-yhteensopiva vastaus. |

**Tulkinta:** “kyllä” = kenttä käytetään jos palvelin palauttaa sen OpenAI-yhteensopivassa vastauksessa. “mahdollinen” = kenttä ei ole pakollinen; ForgePath ei arvaa puuttuvaa arvoa. Moottorikohtaiset digest/versiokentät lisätään vain kun lähde on varmistettu.

## Pilvimoottorit (nykyinen adapterituki)

| Tyyppi | provider_type | Kentät |
|---|---|---|
| OpenAI-yhteensopiva | `openai-compatible` | `response_model`, `system_fingerprint`, URL-meta |
| Azure OpenAI | `azure-openai` | `response_model`, `deployment_id` + `api_version` URL:sta tai provider-konfigista (`deployment_id`, `api_version`) |
| AWS Bedrock (profiili) | `bedrock` | `response_model`/`modelId` (jos havaitaan), URL-meta; inference profile -kenttä best-effort |
| Ollama | `ollama` | digest (`/api/show`) + response/fingerprint |

Katso myös [Virhekoodit ja reititys](./virhekoodit-ja-reititys.md#mallien-laatupisteet).
