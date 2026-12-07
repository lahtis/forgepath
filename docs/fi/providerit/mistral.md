# Mistral AI

← [Mallipalvelut](README.md)

Mistralia voi käyttää omassa konfiguraatiossa yhteisellä Chat Completions -sovittimella. Agentti tunnistaa Mistralin virhealakoodeja ja kiintiöikkunoita. Ennakoiva reititys otetaan käyttöön asetuksella `[agent.rate_limits].enabled = true`. [Ennakoiva reititys](../virhekoodit-ja-reititys.md#ennakoiva-reititys) · [Toteutussuunnitelma ja testauksen tila](../../suunnitelmat/mistral-provider.md)

## Studio-avain ja malli

1. Tarkista organisaatiosi API-käyttöoikeus ja laskutus Admin Panelissa. Mistralin käyttörajaohjeen mukaan Free mode sisältää Studio- ja Vibe-kokeilukäyttöä. Developer API:n käyttöön Free modesta tarvitaan laskutuksen aktivointi ja pay-as-you-go. [Käyttö ja rajat](https://docs.mistral.ai/admin/billing-usage/usage-limits/)
2. Luo **Studio**-tyyppinen API-avain oikeaan työtilaan ja valitse sen voimassaoloaika. Tavallinen mallipyyntö ei edellytä yksityisten connectorien käyttöoikeutta. Tallenna avain luontihetkellä ja vie se ympäristömuuttujaan `MISTRAL_API_KEY`. Agentti lähettää avaimen Bearer-tunnisteena. [API-avaimet](https://docs.mistral.ai/admin/identity-access/api-keys)
3. Kopioi alla oleva osio ja lisää `mistral` haluttuun rooliketjuun. Tarkista oman työtilasi käytettävissä olevat mallit reitiltä `GET /v1/models` tai komennolla `providers check --no-mark`. Esimerkissä käytetään Mistral Small 4:ää. `devstral-latest` kuuluu poistuneeseen Devstral 2 -malliin. [Yhteyden tarkistus](README.md#valitse-palvelu-ja-testaa-yhteys) · [Mistral Small 4](https://docs.mistral.ai/models/mistral-small-4-0-26-03) · [Mallien elinkaari](https://docs.mistral.ai/models)

```toml
[providers.mistral]
base_url = "https://api.mistral.ai/v1"
api_key_env = "MISTRAL_API_KEY"
model = "mistral-small-2603"
timeout = 120
tier = "paid"
```

Agentin mallikutsu käyttää reittiä `POST /v1/chat/completions`. Tarkista valitun mallin konteksti-ikkuna mallikortista ja huomioi sekä syöte että vastaus. Liian pitkä pyyntö voi palauttaa HTTP `400` ja Mistralin koodin `3059`. [Chat-rajapinta](https://docs.mistral.ai/api/endpoint/chat) · [Konteksti-ikkunat](https://docs.mistral.ai/resources/known-limitations) · [Virhesanasto](https://docs.mistral.ai/resources/error-glossary)

## Kiintiöt ja kulutusrajat

Tarkista oman organisaatiosi mallikohtaiset arvot kohdasta **Admin Panel → API → Limits**. Rajat koskevat organisaatiota ja voivat kattaa pyynnöt sekunnissa tai minuutissa, tokenit minuutissa tai kuukaudessa sekä samanaikaiset pyynnöt. Organisaation ja työtilan kulutusrajat voivat rajoittaa käyttöä erikseen. [Käyttö ja rajat](https://docs.mistral.ai/admin/billing-usage/usage-limits/) · [Virhesanasto](https://docs.mistral.ai/resources/error-glossary)

Pay-as-you-go avaa Tier 1:n. Ohjekeskuksen mukaan Tier 2, 3 ja 4 perustuvat yli 20, 100 ja 500 euron tai dollarin kumulatiiviseen laskutukseen. Yli 2 000 euron tai dollarin laskutuksella suurempia rajoja voi pyytää tuelta. Ennakkoon ostetut krediitit vaikuttavat saldoon ja toteutunut laskutus käyttötasoon. [Mistralin ohjekeskus](https://help.mistral.ai/en/articles/698531-why-am-i-hitting-api-rate-limits-and-how-do-i-increase-them)

Tarkista kiintiövirheessä `Retry-After` sekä `x-ratelimit-limit-*`- ja `x-ratelimit-remaining-*`-otsakkeet. Esimerkiksi `x-ratelimit-limit-req-minute: 0` kertoo, ettei kyseisellä mallilla ole pyyntövaraa. Mistralin ohje mainitsee myös yleisen `X-RateLimit-Remaining`-otsakkeen. Onnistuneiden vastausten tarkka otsakevalikoima odottaa live-tarkistusta. [Virhesanasto](https://docs.mistral.ai/resources/error-glossary) · [Tunnetut rajoitukset](https://docs.mistral.ai/resources/known-limitations)

Agentti säilyttää pyyntöjen sekunti- ja minuutti-ikkunat sekä tokenien minuutti- ja kuukausi-ikkunat erillisinä, kun vastaus nimeää kyseisen ikkunan. Yleinen `X-RateLimit-Remaining` näkyy raakamuodossa. Kiintiön palautumisaika jää tuntemattomaksi, jos palvelu ei ilmoita sitä. Lyhyen kiintiön uusinta käyttää `Retry-After`-arvoa ja noudattaa ajon odotus- ja uusintabudjettia. Nollakiintiö ja loppuun käytetty kuukausikiintiö ohjaavat varapalveluun. [Kiintiöiden tallennus ja tarkastelu](../havainnointi-ja-audit.md#kiintiöiden-tallennus-ja-tarkastelu)

Voit tarkistaa oman työtilasi otsakkeet yhdellä lyhyellä, mahdollisesti maksullisella pyynnöllä. Käytä mallitunnusta, jonka työtilasi mallilista palauttaa. Komento tulostaa HTTP-statuksen ja kiintiöotsakkeet.

```bash
curl -sS -D - -o /dev/null https://api.mistral.ai/v1/chat/completions \
  -H "Authorization: Bearer $MISTRAL_API_KEY" \
  -H "Content-Type: application/json" \
  --data '{"model":"mistral-small-2603","messages":[{"role":"user","content":"Reply with OK."}],"max_tokens":16,"stream":false}' |
  rg -i '^(HTTP/|x-ratelimit-|retry-after:)'
```

Projektin valinnainen live-testi tarkistaa mallilistan, chat-vastauksen ja käyttöluvut. Se tulostaa havaitut kiintiöikkunat ja otsakkeiden nimet. Aja komento repon juuressa, kun `MISTRAL_API_KEY` on viety ympäristöön ja mallin käyttöoikeus tarkistettu.

```bash
FORGEPATH_MISTRAL_MODEL=mistral-small-2603 \
  PYTHONPATH=src python3 -m pytest -q -s tests/test_mistral_provider.py -k live
```

## Virheiden vianmääritys

| HTTP-status ja Mistralin koodi | Toimi näin |
| --- | --- |
| `400` tai `422` | Tarkista pyyntö, mallitunnus ja virheen `detail`. Koodi `1500` liittyy mallitunnukseen ja `3059` kontekstipituuteen. |
| `401` tai `403` | Tarkista Studio-avain, voimassaolo, työtila ja käyttöoikeus. |
| `402`, esimerkiksi `2300`, `2301`, `2302`, `2303`, `2308` tai `2314` | Tarkista kulutusraja, laskutus ja krediitit. Koodi `2314` kertoo, että tilin API-käyttöä ei ole otettu käyttöön. |
| `429 / 1300` | Tarkista kiintiöikkuna. Lyhyen rajan kohdalla odota palvelun ilmoittama aika. Kuukausiraja tai nollakiintiö vaatii kiintiön palautumisen tai asetusmuutoksen. |
| `429` tai `503`, koodi `3505` tai `3801` | Palvelimen kapasiteettiongelma. Kokeile myöhemmin tai valitse toinen malli. |
| Muu `500`, `502`, `503` tai `504` | Tarkista palvelun tila. Tilapäisessä häiriössä kokeile viiveen jälkeen. |

Jäljitys näyttää Mistralin alakoodin kentässä `meta.provider_code`. `forgepath trace report` näyttää kapasiteetti- ja kiintiövirheet erillisinä myös silloin, kun ne palauttavat saman HTTP-statuksen. [Mistralin virhesanasto](https://docs.mistral.ai/resources/error-glossary) · [Palvelun tila](https://status.mistral.ai/) · [Agentin reititys](../virhekoodit-ja-reititys.md)

Reititin säilyttää tunnetun kapasiteettivirheen sekä otsakkeista vahvistetun nolla- tai kuukausikiintiöeston luokituksen myös tarjoajalle valitun virhepohjan kanssa. Workflows-API käyttää omia `WF_XXXX`-koodejaan. Mistralin parseri säilyttää esimerkiksi `WF_1100`:n palvelun koodina ja luokittelee vastauksen HTTP 404:n perusteella. Workflows-päätepisteiden kutsuminen vaatii oman sovittimen. [Workflows-virhekoodit](https://docs.mistral.ai/studio/workflows/managing-workflows-in-production/error-codes)
