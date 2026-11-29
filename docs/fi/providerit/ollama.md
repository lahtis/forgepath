# Ollama

← [Mallipalvelut](README.md)

Asenna Ollama ja käynnistä `ollama serve`, jos palvelu ei ole jo käynnissä. Lataa esimerkkimalli ja tarkista paikalliset mallit seuraavilla komennoilla. Valitse koneesi muistille sopiva chat-malli ja kopioi tunnus tageineen. [Ollaman asennus](https://ollama.com/download) · [Qwen2.5-Coder-mallin tagit](https://ollama.com/library/qwen2.5-coder) · [OpenAI-yhteensopivuus](https://docs.ollama.com/api/openai-compatibility)

```bash
ollama pull qwen2.5-coder:14b
ollama list
```

```toml
[providers.ollama]
base_url = "http://127.0.0.1:11434/v1"
model = "qwen2.5-coder:14b"
api_key_env = ""
timeout = 300
```

Paikallisen Ollaman kanssa `api_key_env` voi olla tyhjä. Repon esimerkki käyttää nimeä `ollama` ja `forgepath config init` nimeä `ollama-local`. Käytä rooliketjuissa samaa nimeä kuin asetustiedostossa ja aja [yhteyden tarkistus](README.md#valitse-palvelu-ja-testaa-yhteys).

Forgepath asettaa Ollamalle jäähyn vain, jos yhteyttä paikalliseen tai sallittuun LAN-osoitteeseen ei saada muodostettua. Esimerkiksi yhteyden hylkäys tai yhteydenmuodostuksen aikakatkaisu voi johtaa jäähyyn. HTTP-virhevastaus ja yhteyden muodostamisen jälkeinen vastausaikakatkaisu käsitellään ilman Ollama-jäähyä. Voit listata kaksi Ollama-tarjoajaa samassa rooliketjussa, esimerkiksi `chain = ["ollama-local", "ollama-lan"]`. Lisää LAN-instanssin IP-osoite [LAN-sallintalistaan](../konfiguraatio.md#lan-inferenssipalvelimet). Ollama tunnistetaan tarjoajan nimestä, URL:n `ollama`-nimiosasta tai oletusportista `11434`. Jos käytät mielivaltaista nimeä ja muuta porttia, lisää tarjoajan nimeen `ollama` tai aseta solmulle `provider_type = "ollama"`. Käytössä oleva kiintiöreititys noudattaa edelleen palvelimen ilmoittamia käyttörajoja. Diff- ja edit-orkestrointi voi vaihtaa tarjoajaa saman ajon sisällä toistuvien sisältövirheiden vuoksi.

Repon asetuksissa ja `config init` -komennon luomassa asetuksessa Ollaman pyyntöaikaraja on 300 sekuntia. Jos käytät ennestään omaa konfiguraatiota, aseta siinä paikallisen tarjoajan kohdalle `timeout = 300`. Samaa tarjoajakohtaista asetusta voi käyttää muiden paikallisten mallipalvelinten kanssa.
