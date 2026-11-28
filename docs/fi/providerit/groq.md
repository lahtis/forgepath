# GroqCloud

← [Mallipalvelut](README.md)

Luo API-avain Groq Consolessa ja vie se ympäristömuuttujaan `GROQ_API_KEY`. Kopioi chat-mallin koko tunnus mallilistalta. Säilytä mahdollinen nimiavaruus, esimerkiksi `openai/`. [GroqCloudin aloitusopas](https://console.groq.com/docs/quickstart) · [Mallit](https://console.groq.com/docs/models) · [Kiintiöt](https://console.groq.com/docs/rate-limits)

```toml
[providers.groq]
base_url = "https://api.groq.com/openai/v1"
model = "openai/gpt-oss-120b"
api_key_env = "GROQ_API_KEY"
timeout = 120
```

Lisää `groq` haluttuun rooliketjuun ja aja [yhteyden tarkistus](README.md#valitse-palvelu-ja-testaa-yhteys).
