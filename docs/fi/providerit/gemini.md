# Google Gemini

← [Mallipalvelut](README.md)

Luo Gemini API -avain Google AI Studiossa ja vie se ympäristömuuttujaan `GEMINI_API_KEY`. Agentti käyttää Gemini API:n OpenAI-yhteensopivaa reittiä. Valitse chat-mallin tunnus Googlen malliluettelosta tai `providers check --no-mark` -komennon mallilistasta. Mallilistauksen vertailussa `models/`-etuliite on valinnainen. Aseta `model`-kenttään Googlen chat-esimerkin mukainen tunnus. [API-avaimet](https://aistudio.google.com/apikey) · [OpenAI-yhteensopivuus](https://aistudio.google.com/docs/openai) · [Mallit](https://aistudio.google.com/docs/models)

```toml
[providers.gemini]
base_url = "https://generativelanguage.googleapis.com/v1beta/openai"
model = "gemini-4-hydrogen"
api_key_env = "GEMINI_API_KEY"
timeout = 120
```

Lisää `gemini` haluttuun rooliketjuun ja aja [yhteyden tarkistus](README.md#valitse-palvelu-ja-testaa-yhteys).
