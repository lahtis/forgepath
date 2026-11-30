# Mallipalvelut

← [Suomenkielinen dokumentaatio](../README.md)

Palvelukohtaiset ohjeet kattavat repon [`config.toml`-tiedoston](../../../config.toml), `config init` -komennon luoman Ollama-asetuksen ja [paikallisten inferenssipalvelinten esimerkit](../../examples/inference-servers.toml). Mistralin ohjeessa on erillinen määritysesimerkki ja valinnainen palvelintesti.

| Palvelu | Nimi rooliketjussa | API-avaimen ympäristömuuttuja |
| --- | --- | --- |
| [Google Gemini](gemini.md) | `gemini` | `GEMINI_API_KEY` |
| [GroqCloud](groq.md) | `groq` | `GROQ_API_KEY` |
| [Cohere](cohere.md) | `cohere` | `COHERE_API_KEY` |
| [OpenRouter](openrouter.md) | `openrouter` | `OPENROUTER_API_KEY` |
| [SambaCloud (SambaNova)](sambanova.md) | `sambanova` | `SAMBANOVA_API_KEY` |
| [Mistral AI](mistral.md) | `mistral` | `MISTRAL_API_KEY` |
| [Ollama](ollama.md) | `ollama` tai `ollama-local` | Paikallisesti tyhjä |
| [llama.cpp](llamacpp.md) | `llamacpp` | Palvelimen asetusten mukaan |
| [LocalAI](localai.md) | `localai` | Palvelimen asetusten mukaan |
| [vLLM](vllm.md) | `vllm` | Palvelimen asetusten mukaan |
| [SGLang](sglang.md) | `sglang` | Palvelimen asetusten mukaan |

## Valitse palvelu ja testaa yhteys

1. Kopioi valitsemasi palvelun `[providers.*]`-esimerkki omaan tiedostoon, esimerkiksi `provider.toml`. Aseta `model` vastaamaan oman tilisi tai palvelimesi mallitunnusta. Jos palvelu vaatii avaimen, vie avain taulukon mukaiseen ympäristömuuttujaan ennen komentojen ajamista. `api_key_env` sisältää muuttujan nimen. [Ympäristömuuttujat ja .env](../konfiguraatio.md#hot-reload-ja-env)
2. Lisää molemmat roolit alla olevan esimerkin mukaan. Korvaa `ollama` kopioimasi `[providers.*]`-osion nimellä. Yhdellä palvelulla ketjussa näet, onnistuuko ajo juuri sillä palvelulla. Kun käytät useita palveluja, lisää jokaiselle oma osio ja luettele nimet halutussa fallback-järjestyksessä. [Reititys ja kiintiöt](../virhekoodit-ja-reititys.md)

   ```toml
   [roles.planner]
   chain = ["ollama"]

   [roles.coder]
   chain = ["ollama"]
   ```

3. Aja komennot testirepon juuressa. Ensimmäinen tarkistaa TOML-asetukset. Toinen hakee palvelun mallilistan ja tarkistaa mallin löytymisen. `--no-mark` estää puuttuvan mallin merkitsemisen tilatietokantaan. Kolmas tekee mallipyynnöt ja näyttää ehdotetun muutoksen. Pilvipalvelu voi veloittaa näistä mallipyynnöistä myös `--dry-run`-ajossa.

   ```bash
   forgepath config validate --config ./provider.toml
   forgepath providers check --config ./provider.toml --no-mark
   forgepath "Ehdota pientä selvennystä README-tiedoston aloitukseen." --config ./provider.toml --dry-run
   ```

`providers check` käy läpi asetustiedoston kaikki tarjoajat. Mallin löytyminen listalta kertoo, että palvelu ilmoittaa tunnuksen. Varsinainen ajo tarkistaa samalla, että chat-pyyntö toimii ja että malli tuottaa agentin käyttöön sopivan vastauksen. Aja pilvipalvelun kokeilu repossa, jonka kontekstia voit lähettää palvelulle. [Mitä agentti lähettää mallille](../turvallisuus.md)

llama.cpp:lle, LocalAI:lle, vLLM:lle ja SGLangille on lisäksi valinnainen palvelintesti, joka pyytää lyhyen chat-vastauksen. [Yhteensopivuuden tarkistus](../konfiguraatio.md#yhteensopivuuden-tarkistus)

## Muut OpenAI-yhteensopivat palvelut

Sama sovitin toimii myös omalla `[providers.<nimi>]`-määrityksellä, kun palvelu hyväksyy OpenAI Chat Completions -muotoiset viestit (`system` ja `user`), `temperature`-parametrin ja `stream: false` -pyynnön. Agentti tekee POST-pyynnön osoitteeseen `<base_url>/chat/completions` ja lukee tekstin kentästä `choices[0].message.content`. Mallilistan tarkistus käyttää erillistä `GET <base_url>/models` -pyyntöä.

Aseta `base_url` API:n perusosoitteeksi, esimerkiksi `https://palvelin.example/v1`. Julkinen osoite edellyttää HTTPS:ää. Paikalliseen palveluun käy `http://127.0.0.1:<portti>/v1`. Jos palvelin on toisella lähiverkon koneella, lisää sen IP-osoite asetukseen `[agent].lan_allowlist`. [LAN-inferenssipalvelimet](../konfiguraatio.md#lan-inferenssipalvelimet)

Jos malli löytyy, mutta chat-pyyntö antaa `400`-virheen, tarkista virheviestistä, hyväksyykö malli agentin lähettämät viestiroolit ja kentät. Jos mallilista puuttuu palvelusta, kokeile chat-yhteyttä suoraan `--dry-run`-ajolla. [Virhekoodit ja reititys](../virhekoodit-ja-reititys.md)
