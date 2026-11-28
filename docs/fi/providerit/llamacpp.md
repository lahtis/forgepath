# llama.cpp

← [Mallipalvelut](README.md)

Varmista, että `llama-server` on asennettu. Valitse chat-käyttöön koulutettu GGUF-malli ja käynnistä palvelin. Vaihda tiedostopolku oman mallisi polkuun. `--alias` tekee mallin tunnuksesta `local-model`. Portti `8081` jättää portin `8080` LocalAI:lle. [llama-serverin ohje](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md)

```bash
llama-server --model /polku/malliin.gguf --alias local-model --host 127.0.0.1 --port 8081
```

```toml
[providers.llamacpp]
base_url = "http://127.0.0.1:8081/v1"
model = "local-model"
api_key_env = ""
timeout = 120
tier = "local"
```

Jos annat palvelimelle toisen aliaksen, tarkista tunnus osoitteesta `http://127.0.0.1:8081/v1/models`. Jos palvelin vaatii avaimen, aseta `api_key_env` viittaamaan sen ympäristömuuttujaan. Lisää `llamacpp` rooliketjuun ja aja [yhteyden tarkistus](README.md#valitse-palvelu-ja-testaa-yhteys).
