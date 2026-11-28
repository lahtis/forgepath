# LocalAI

← [Mallipalvelut](README.md)

Käynnistä LocalAI ja asenna palvelimeen chat-malli esimerkiksi LocalAI:n malligalleriasta. Kopioi asennetun mallin tunnus osoitteesta `http://127.0.0.1:8080/v1/models` kenttään `model`. Jos palvelin käyttää `LOCALAI_API_KEY`-avainta, vie sama avain agentin ympäristöön ja aseta `api_key_env = "LOCALAI_API_KEY"`. [LocalAI:n ohje mallien nimiin ja tunnistautumiseen](https://localai.io/docs/features/coding-agents/index.print.html)

```toml
[providers.localai]
base_url = "http://127.0.0.1:8080/v1"
model = "local-model"
api_key_env = ""
timeout = 120
tier = "local"
```

Lisää `localai` rooliketjuun ja aja [yhteyden tarkistus](README.md#valitse-palvelu-ja-testaa-yhteys). Jos malli löytyy mutta chat-pyyntö epäonnistuu, tarkista palvelimelta mallin taustamoottori ja chat-mallipohja. [LocalAI:n vianmääritys](https://localai.io/docs/features/coding-agents/index.print.html#troubleshooting)
