# SGLang

← [Mallipalvelut](README.md)

Asenna SGLang ja käynnistä sen OpenAI-yhteensopiva palvelin chat-mallilla. Vaihda `MALLIN_TUNNUS` haluamaasi mallitunnukseen ja varmista, että malli palauttaa tavallisen chat-vastauksen. [SGLangin chat-rajapinta ja käynnistysesimerkit](https://docs.sglang.io/docs/basic_usage/openai_api_completions)

```bash
python3 -m sglang.launch_server --model MALLIN_TUNNUS --host 127.0.0.1 --port 30000
```

```toml
[providers.sglang]
base_url = "http://127.0.0.1:30000/v1"
model = "MALLIN_TUNNUS"
api_key_env = ""
timeout = 120
tier = "local"
```

Kopioi `model`-kenttään palvelimen ilmoittama tunnus osoitteesta `http://127.0.0.1:30000/v1/models`. Jos palvelin vaatii avaimen, aseta `api_key_env` viittaamaan avaimen ympäristömuuttujaan. Lisää `sglang` rooliketjuun ja aja [yhteyden tarkistus](README.md#valitse-palvelu-ja-testaa-yhteys).
