# Ehdotus: virhesääntöparserin laajennus

Päivätty 15.12.2026. Liittyy Routers-kansion `*-error-rules.toml`-luonnoksiin,
jotka on tehty forgepathin `openai-compatible`-pohjasta listan 17 palvelulle.
Tuomas tekee laajennuksen myöhemmin ja ilmoittaa, kun se on valmis.

> Nykytila. Kohdan 1 taulukkopolku `errors.0.code` on toteutettu ja käytössä Cloudflare-pohjassa. Muut kohdat kuvaavat alkuperäistä ehdotusta.

## Tausta

Nykyinen parseri (`provider_error_policy.py`) lukee virhekoodin
`parse.body_code_fields`-poluista, jotka ovat pelkkiä pistepolkuja
objektikenttiin (esim. `error.code`). Arvo kelpaa merkkijonona tai
kokonaislukuna, joka muutetaan merkkijonoksi. Sääntöjen ehdot ovat
`status`, `status_in`, `body_code_in`, `body_code` ja `text_contains`.

Suurin osa palveluista toimii tällä sellaisenaan. Alla kohdat, joissa
nykyinen malli ei riitä tai on kömpelö.

## 1. Taulukkopolku virhekoodille (Cloudflare) — tärkein

Cloudflare Workers AI palauttaa virheet muodossa:

```json
{"success": false, "errors": [{"code": 3036, "message": "..."}], "result": null}
```

Koodi on polussa `errors[0].code`, jota pistepolku ei tavoita.
`cloudflare-error-rules.toml` olettaa nyt, että numeerinen koodi saadaan
`body_code`-arvona muuta kautta (provider_code-varalähde).

Ehdotus: salli `body_code_fields`-poluissa taulukkoindeksi, esim.
`errors.0.code` tai `errors[0].code`. Toteutus `_read_fields`-funktioon:
jos polun osa on numero ja nykyinen arvo on lista, indeksoi sillä;
jos arvo on dict, käytä osaa avaimena kuten nyt.

Vaihtoehto: erillinen kenttä `body_code_list_field = "errors"`, josta
luetaan ensimmäisen alkion `code`. Indeksipolku on yleisempi ja pienempi muutos.

## 2. Useampi koodilähde samanaikaisesti (OpenRouter, Gemini)

OpenRouterilla tarkka syy on `error.metadata.error_type`-kentässä ja
ylävirran koodi `error.metadata.provider_code`-kentässä. Gemini tukee
kahta muotoa (`error.status` ENUM ja `error.code` snake_case).

Nykyinen malli lukee ensimmäisen osuvan kentän, mikä riittää näille,
koska säännöt on kirjoitettu sen mukaan. Jos myöhemmin halutaan mätsätä
sekä error_type että provider_code samassa säännössä, tarvittaisiin
toinen ehto, esim. `provider_code_in`. Ei välttämätön nyt.

## 3. Otsakekoodi (xKiro)

xKiro palauttaa koodin myös `X-Error-Code`-otsakkeessa, ja
Anthropic-yhteensopivalla `/v1/messages`-reitillä runko on ilman
`code`-kenttää. Jos forgepath käyttää Anthropic-reittejä, parseri voisi
tukea `parse.body_code_header = "X-Error-Code"` varalähteenä rungon jälkeen.
OpenAI-reiteillä runko riittää.

## 4. Viestitekstisäännöt ovat hauraita (Requesty, Cohere, OVHcloud)

Requestylla ja Cohereella ei ole koodikenttää, joten säännöt nojaavat
`text_contains`-ehtoon ja statukseen. Tämä toimii, mutta viestitekstin
muutos rikkoo säännön hiljaa. Ehdotus: lokita tai raportoi, kun
`text_contains`-sääntö ei osu mutta status on sama kuin säännössä —
auttaa huomaamaan muuttuneet viestit. Ei vaadi TOML-muutosta.

## 5. Varmistamattomat muodot

Nous, OVHcloud ja Synap eivät dokumentoi virherunkoa. Niiden TOML:t
nojaavat statuksiin. Kun ensimmäiset oikeat virhevastaukset saadaan,
kenttäpolut kannattaa tarkistaa ja säännöt päivittää. Ei parserimuutosta.

## Yhteenveto

- Välttämätön: taulukkopolku `errors.0.code` (kohta 1), muuten Cloudflaren
  säännöt eivät osu ilman varalähdettä.
- Mukava lisä: otsakekoodi (kohta 3), jos Anthropic-reittejä käytetään.
- Loput ovat seurantaa ja tarkennuksia, eivät estä käyttöönottoa.
