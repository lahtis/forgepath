# Virhesääntöparserin nykytila ja jatkotyöt

Alkuperäinen ehdotus on päivätty 15.12.2026. Tehtävien tilaa seurataan [backlogissa](../../../../BACKLOG.md#virhepolitiikka-data-first).

## Nykyinen toteutus

`provider_error_policy.py` käy `parse.body_code_fields`-polut läpi annetussa järjestyksessä. Se käyttää ensimmäistä löytyvää kelvollista arvoa. Arvo voi olla epätyhjä merkkijono tai kokonaisluku, joka muunnetaan merkkijonoksi. Jos poluista ei löydy kelvollista arvoa, parseri käyttää normalisoitua `provider_code`-arvoa.

Pistepolku voi sisältää sekä objektin avaimia että taulukon nollasta alkavia indeksejä. Objektissa numeerinen osa käsitellään avaimena. Esimerkiksi `error.code` lukee objektikentän ja `errors.0.code` lukee ensimmäisen taulukkoalkion `code`-kentän.

Sääntöjen käytettävissä olevat ehdot ovat `status`, `status_in`, `body_code_in`, `body_code` ja `text_contains`.

### Cloudflare Workers AI

```json
{"success": false, "errors": [{"code": 3036, "message": "..."}], "result": null}
```

[Cloudflaren oma pohja](cloudflare-error-rules.toml) lukee koodin ensin polusta `errors.0.code`. Tässä esimerkissä säännöt saavat `body_code`-arvoksi merkkijonon `"3036"`. Verkoton reititintesti kattaa kaikki 18 dokumentoitua Workers AI -virhekoodia tämän polun kautta ilman `provider_code`-varalähdettä. Backlogissa taulukkopolku on tehtävä ERR-PATH-1 ja virhekoodien kattavuus ERR-CF-5.

## Avoimet jatkotyöt

- **ERR-CODE-1** Arvioi toinen koodiehto, jos OpenRouterin sääntö tarvitsee yhtä aikaa virhetyypin (`error.metadata.error_type`) ja ylävirran koodin (`error.metadata.provider_code`). Geminin vaihtoehtoiset `error.status`- ja `error.code`-kentät voidaan lukea nykyisessä etusijajärjestyksessä.
- **ERR-HEADER-1** Arvioi xKiron `X-Error-Code`-otsake varalähteeksi, kun Anthropic-yhteensopivalle `/v1/messages`-reitille on käyttötarve ja virhevastauksesta on varmennettu testiaineisto.
- **ERR-TEXT-1** Arvioi redaktoitu ja rajattu diagnostiikka tilanteisiin, joissa Requestyn, Coheren tai OVHcloudin statusehto täyttyy ja `text_contains` jää osumatta.
- **ERR-FIXTURE-1** Varmenna Nousin, OVHcloudin ja Synapin virherungot aidoista redaktoiduista vastauksista. Päivitä kenttäpolut ja säännöt havaintojen perusteella.
