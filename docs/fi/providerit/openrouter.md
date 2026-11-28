# OpenRouter

← [Mallipalvelut](README.md)

Luo API-avain OpenRouterissa ja vie se ympäristömuuttujaan `OPENROUTER_API_KEY`. Kopioi koko mallitunnus, mukaan lukien mallin julkaisijan nimi ja mahdollinen `:free`-pääte. Maksuton variantti on oma mallitunnuksensa. Tarkista sen saatavuus, käyttöehdot ja kiintiöt ennen rooliketjuun lisäämistä. [OpenRouterin aloitusopas](https://openrouter.ai/docs/quickstart) · [Esimerkkimallin tiedot](https://openrouter.ai/nvidia/nemotron-3-ultra-550b-a55b:free)

```toml
[providers.openrouter]
base_url = "https://openrouter.ai/api/v1"
model = "nvidia/nemotron-3-ultra-550b-a55b:free"
api_key_env = "OPENROUTER_API_KEY"
timeout = 120
```

Lisää `openrouter` haluttuun rooliketjuun ja aja [yhteyden tarkistus](README.md#valitse-palvelu-ja-testaa-yhteys).
