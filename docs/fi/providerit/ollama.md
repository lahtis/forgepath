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

## Agenttikäyttö ja konteksti

Diff/edit-agentissa kontekstin pitää olla riittävän suuri. Ollama voi käyttää pientä oletuskontekstia ja leikata yli menevän hiljaa pois; tämä näkyy helposti silmukkana, unohtuneina tiedostoina tai huonona edit-kohdistuksena.

- Aseta konteksti nimenomaisesti ennen ajoa, esimerkiksi `OLLAMA_CONTEXT_LENGTH=65536 ollama serve` tai vastaava ympäristömuuttuja/konfiguraatio käytössäsi olevassa Ollama-asetuksessa. Käytännön lähtökohta agentille on vähintään 64K.
- Pienet 7–8B-mallit voivat hoitaa yksittäisiä edittejä, mutta pitkässä tool-loopissa/workflowssa työkalukutsut ja monivaiheinen päättely hajoavat herkemmin.
- Turva-analyysiin pieni paikallinen malli ei ole luotettava (ks. [Turvallisuus](../turvallisuus.md#koodimuutosten-tietoturvakatselmus)).

**Käytännön mallihuomioita (2026, laitteistosta riippuen):** 24 Gt -luokalle usein järkevä oletus on Qwen3-Coder 30B -tyyppinen MoE-koodimalli; 64 Gt+ -koneella suurempi agenttimalli voi parantaa pitkän horisontin tehtävissä. Valitse malli oman RAM/VRAM-budjetin, kontekstin ja työkalukutsutuen mukaan ja validoi vertailuajolla ennen oletusvalintaa.

### 24 Gt GPU (esim. Quadro P6000 / Pascal)

Pascal-luokan 24 Gt -kortti on muistiltaan riittävä, mutta ilman tensor-ytimiä ja uusimpia inferenssioptimointeja. Käytännön seuraukset:

- **MoE voi olla parempi kuin dense.** MoE-malli (esim. Qwen3-Coder 30B-A3B, Q4_K_M ~19.5 Gt) aktivoi per token vain osan parametreista, mikä voi sopia paremmin muistikaista-/FP32-rajoitteiseen korttiin kuin saman kokoluokan dense-malli.
- **Konteksti on VRAM-budjettia.** Mallipainot + KV-cache jakavat saman 24 Gt:n. 256K kontekstia ei yleensä kannata tavoitella tältä kortilta; 32K on usein järkevä kompromissi agenttikäyttöön. Jos OOM tulee, laske kontekstia (esim. 16K) tai käytä pienempää kvantisointia.
- **Pidä promptit tiiviinä.** Diff/edit-agentissa vain tarvittavat tiedostot ja diffit kontekstiin, ei koko repoa.
- **Älä oleta Flash Attention / vLLM-tukea Pascalille.** Ollama/llama.cpp-tyylinen paikallinen ajo on yleensä suoraviivaisin polku; tarkista ajuri/CUDA-yhteensopivuus omassa ympäristössä.
- **Fallback:** jos 30B-luokka on liian hidas agenttilooppiin, kokeile pienempää koodimallia (esim. 14B Q5-luokka) ja vertaile edit-laatua vs. latenssi omalla tehtäväsarjalla.
