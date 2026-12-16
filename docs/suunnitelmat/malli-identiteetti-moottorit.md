# Malli-identiteetti paikallisissa ja pilvimoottoreissa

## Tavoite

Laajentaa GFI-B1:n mallin identiteettitunnistus kattamaan useammat paikalliset ja pilvimoottorit luotettavasti, ilman Ollama-oletuksia. Identiteettiä käytetään tilastojen eristämiseen/nollaukseen, kun sama mallitunnus osoittaa eri malliin tai palvelinversioon.

## Nykytila

- `response_model` ja `system_fingerprint` tallennetaan OpenAI-yhteensopivasta vastauksesta.
- `deployment_id` ja `api_version` poimitaan endpoint-URL:sta, kun ne ovat siinä.
- Ollamalle digest haetaan best-effortina `POST /api/show` -kutsulla (cache/TTL).
- `model_stats`/`model_quality` nollataan/eristetään identiteetin vaihtuessa.

Rajoitukset:
- Digest on vain Ollama-polussa.
- Ei moottorikohtaista adapteria `provider_type`/endpoint-profiilille.
- Azure/Bedrock/Ollama-kenttien todellinen muoto ei ole varmistettu live-vastauksilla.

## Laajennus

### 1. Identity-adapterirajapinta

Lisää kevyt adapteri:

```python
resolve_model_identity(ep, response, config) -> ModelIdentity
```

Kentät:
- `requested_model`
- `response_model`
- `model_digest`
- `system_fingerprint`
- `deployment_id`
- `api_version`
- `provider_type`
- `source` (mistä kenttä tuli)

Säännöt:
- älä arvaa; tallenna vain havaittu kenttä
- tyhjä arvo = tuntematon
- identiteetin prioriteetti: digest > fingerprint > response_model+deployment/api_version > response_model

### 2. Paikalliset moottorit (`routers/local/`)

Tarkista ja toteuta moottorikohtaisesti:

| Moottori | Todennäköinen lähde | Huomio |
|---|---|---|
| Ollama | `/api/show` digest | toteutettu best-effort |
| LM Studio | OpenAI-vastaus `model`, mahdollinen fingerprint | ei digest-oletusta |
| llama.cpp | OpenAI-vastaus `model` | digest vain jos server palauttaa |
| vLLM | OpenAI-vastaus `model`/`system_fingerprint` | varmista fingerprint |
| LocalAI | OpenAI-vastaus | varmista |
| text-generation-webui / koboldcpp / muut | OpenAI-yhteensopiva vastaus | vain havaitut kentät |

Toteutusjärjestys:
1. yleinen OpenAI-compatible adapteri (oletus kaikille)
2. Ollama-adapteri (nykyinen)
3. erilliset adapterit vain moottoreille, joilla on todellinen digest/versiokenttä

### 3. Pilvimoottorit

Varmista kentät:
- OpenAI: `model`, `system_fingerprint`
- Azure OpenAI: deployment URL + `api-version`, response `model`
- Bedrock: modelId/ARN/inference profile tunniste vastausmetadatasta
- muut: vain havaitut kentät

### 4. Testit

- Yksikkötestit: URL-parsinta (deployment/api-version), adapterin prioriteetti, reset/eristys.
- Fixture-testit: tallennetut esimerkkivastaukset per moottori (ei live-verkkoa).
- Regressio: olemassa oleva router/state_db/model_quality käytös.

## Hyväksyntäkriteerit

- Jokaiselle tuetulle moottorityypille on dokumentoitu identiteettilähde tai “ei saatavilla”.
- Identiteettiadapteri ei tee verkko-oletuksia muille kuin erikseen tuetuille paikallisille API:ille.
- Digest/fingerprint/reset toimii testatuilla fixtureillä.
- Dokumentaatio listaa tuen `routers/local/`-moottoreille.
