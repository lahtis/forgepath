# SambaCloud (SambaNova)

← [Mallipalvelut](README.md)

Luo API-avain SambaCloudin hallintapaneelissa ja vie se ympäristömuuttujaan `SAMBANOVA_API_KEY`. Kopioi mallitunnus palvelun mallivalikosta kirjainkokoineen. Jos käytössäsi on oma SambaCloud-solmu, tarkista sen API-osoite Playgroundin koodiesimerkistä ja käytä perusosoitetta, joka päättyy `/v1`. [SambaCloudin hallintapaneeli](https://cloud.sambanova.ai/dashboard) · [SambaNovan ohje API-osoitteen ja mallin tarkistamiseen](https://docs.sambanova.ai/docs/en/integrations/vscode)

```toml
[providers.sambanova]
base_url = "https://api.sambanova.ai/v1"
model = "MiniMax-M3.1-Flash"
api_key_env = "SAMBANOVA_API_KEY"
timeout = 120
```

Lisää `sambanova` haluttuun rooliketjuun ja aja [yhteyden tarkistus](README.md#valitse-palvelu-ja-testaa-yhteys).
