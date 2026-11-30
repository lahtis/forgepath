# Cohere

← [Mallipalvelut](README.md)

Luo API-avain Cohere-dashboardissa ja vie se ympäristömuuttujaan `COHERE_API_KEY`. Cohere tarjoaa OpenAI-yhteensopivan Chat Completions -rajapinnan, jota ForgePath käyttää tämän määrityksen kanssa. Tarkista käytettävän mallin saatavuus, kiintiöt ja hinnoittelu Cohere-tililtäsi ennen rooliketjuun lisäämistä. [Cohere API keys](https://dashboard.cohere.com/api-keys) · [Cohere compatibility API](https://docs.cohere.com/docs/compatibility-api) · [Cohere rate limits](https://docs.cohere.com/docs/rate-limits)

```toml
[providers.cohere]
base_url = "https://api.cohere.ai/compatibility/v1"
model = "command-a-03-2025" # vaihda tilisi/mallisi mukaiseksi tunnisteeksi
api_key_env = "COHERE_API_KEY"
timeout = 120
```

Lisää `cohere` haluttuun rooliketjuun ja aja [yhteyden tarkistus](README.md#valitse-palvelu-ja-testaa-yhteys).

## Virheet

ForgePath normalisoi Cohere-virheet yhteiseen virheluokitukseen. Tunnettuja tapauksia: HTTP `402`/billing-viestit → `QUOTA_EXCEEDED`, HTTP `429`/trial- tai minuuttirajaviestit → `RATE_LIMIT_EXCEEDED`, HTTP `499`/request cancelled → `REQUEST_CANCELLED` (tilapäinen, retryable), ja 400 `too many tokens` -viestit → `REQUEST_TOO_LONG`. Trial- ja production-avaimilla on eri rajoitteet; katso ajantasaiset rajat Cohere-dokumentaatiosta. [Virhekoodit ja reititys](../virhekoodit-ja-reititys.md)
