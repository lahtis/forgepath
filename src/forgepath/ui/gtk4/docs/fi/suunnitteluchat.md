# Suunnitteluchat

Luo tai avaa projekti yläpalkin valikosta tai avaa viimeaikainen projekti sivupalkista. Ohjelman ja projektin asetukset löytyvät yläpalkin valikosta. Valitse sitten **Uusi keskustelu** tai avaa jokin projektin aiemmista keskusteluista. Ennen keskustelutunnisteita tallentuneet viestit löytyvät projektin **Aiempi keskustelu** -kohdasta. Vedä jakajaa muuttaaksesi sivupalkin leveyttä. Yläpalkin sivupalkkipainike näyttää tai piilottaa sen.

Suunnittelukentän vasemmassa alakulmassa oleva klemmaripainike (**Liitä tekstitiedosto**) tallentaa kopion valitsemasi UTF-8-tiedoston sisällöstä aktiiviseen keskusteluun. Liitteen enimmäiskoko on 256 KiB. Viestit ja liitteet tallentuvat paikalliseen `gtk4-chat.jsonl`-historiaan.

Suunnittelukentän alla **Valitse malli** avaa Ollaman asennettujen keskustelumallien listan. Hakukenttä suodattaa listaa nimen perusteella. Valittu malli näkyy valikon painikkeessa ja on merkitty listassa. Valinta tallennetaan UI-asetuksiin. Mallien listaus käyttää PATHista löytyvää `ollama`-komentoa ja sen normaalia palvelinasetusta.

## Gemini suunnitteluchatissa

Valitse Gemini-palveluprofiili ja keskustelumalli. Käytä OpenAI-yhteensopivana perusosoitteena `https://generativelanguage.googleapis.com/v1beta/openai/` ja API-avaimen ympäristömuuttujan nimenä `GEMINI_API_KEY`, jos käytät tarjoajapohjan oletusta. Avaimen arvo voi sisältää pisteitä. Suunnitteluchat lukee sen ensisijaisesti ympäristöstä ja tarvittaessa Forgepathin `~/.config/forgepath/.env`-tiedostosta. [Googlen OpenAI-yhteensopivuusohje](https://aistudio.google.com/docs/openai)

Pythonin toteutusajossa valitaan tarjoaja ja malli erikseen Planner- ja Coder-rooleille. Sama API-avaimen ympäristömuuttuja käy kummallekin roolille. [Tarjoaja- ja rooliasetukset](../../../../../../docs/fi/konfiguraatio.md#providerit-ja-roolit)

## Suunnitelman tallennus ja ajo

Avaa ohjelman valikosta **Suunnitteluchatin prompti**. Muokattu ja tallennettu prompti tulee käyttöön seuraavassa viestissä kaikissa projekteissa. **Palauta oletus** palauttaa oletustekstin editoriin, ja **Tallenna** ottaa sen käyttöön.

GTK4 etsii Forgepathin komentorivityökalun järjestyksessä `forgepath_bin` (GTK4:n settings.toml), PATH ja kehityskansion `.venv/bin/forgepath`.

Chatin **Kopioi keskustelu** kopioi näkymän viestit ja runnerin virheet leikepöydälle.

`/run <tehtävä>` käyttää antamaasi tehtävää. Voit kopioida suunnitelmasta tehtävään ne kohdat, jotka haluat antaa toteutusajolle.

Suunnitteluchatin oletusprompti pyytää toteutussuunnitelman lyhyenä Markdown-listana, jossa jokainen tehtävä alkaa merkinnällä `- [ ]`. Jos käytössä on oma prompti, uuden oletuksen voi ottaa käyttöön palauttamalla oletustekstin prompti-ikkunassa ja tallentamalla sen.

Chatin **Tallenna suunnitelma** -painike ja komento `/save plan` tallentavat viimeisimmän suunnitteluvastauksen uuteen `docs/plans/plan-N.md`-tiedostoon. Tarkistuslistaan poimitaan Markdown-tehtävärivit tai erikseen otsikoidun Markdown Task Checklist -osion numeroidut tehtävät. Tarkista tehtävät ennen toteutusajoa.

`/show plan-1.md` näyttää aktiivisen projektin `docs/plans/plan-1.md`-tiedoston chatissa.

`/run plan-1.md` lukee projektin `docs/plans/plan-1.md`-tiedoston Tasks-osion avoimet tehtävät ja suorittaa ne Forgepathilla yksi kerrallaan tiedoston järjestyksessä. Komento tekee muutoksia projektiin ja pysähtyy ensimmäiseen epäonnistuneeseen tehtävään. Jokainen onnistunut tehtävä merkitään tiedostoon `[x]` ennen seuraavan aloittamista. Aja sama komento uudelleen jatkaaksesi ensimmäisestä avoimesta tehtävästä. Jos suunnitelmaa muokataan ajon aikana, ajo pysähtyy, kun se yrittää tallentaa seuraavan merkinnän.

Chat näyttää käynnissä olevan tehtävän sekä valmiiden ja jäljellä olevien tehtävien määrät. Jäljellä oleviin lasketaan myös käynnissä oleva tehtävä, kunnes se valmistuu. Seuraava tehtävä käynnistyy automaattisesti, kun edellisen valmistuminen on tallennettu.

Suunnitelma-ajossa testitehtävä tunnistetaan tehtävän tekstistä (esimerkiksi `pytest`, `tests` tai `testaa`). Forgepath ajaa projektikansiossa `python -m pytest -q` käyttäen projektin `.venv/bin/python`-tulkkia tai `python3`:a. Jos testejä ei löydy, ne epäonnistuvat tai pytestiä ei voi ajaa, tehtävä jää auki ja ajo pysähtyy.

Komento `/pause` (tai `/tauko`) antaa nykyisen suunnitelmatehtävän ja sen tarkistusten valmistua. Onnistunut tehtävä merkitään `[x]`, ja ajo pysähtyy ennen seuraavaa. Jatka komennolla `/run`.

Komento `/cancel` pysäyttää käynnissä olevan Forgepath-prosessin myös sen jälkeen, kun prosessi on sulkenut stdoutin. Chat näyttää ajon päättymisen, peruutuksen tai prosessi- ja tulostevirheet.

### Suunnitelma-ajon jatkaminen

`/continue` (tai `/jatka`) valitsee aktiivisen projektin viimeksi ajetun suunnitelman ajohistoriasta. Se lukee tiedoston uudelleen kansiosta `docs/plans/`, ohittaa `[x]`-merkityt tehtävät ja jatkaa ensimmäisestä avoimesta tehtävästä. Komento toimii myös sovelluksen uudelleenkäynnistyksen jälkeen. Jos haluat valita toisen suunnitelman, käytä esimerkiksi komentoa `/run plan-1.md`.

Pelkkä `/run` jatkaa viimeksi ajettua suunnitelmaa. Jos projektissa ei vielä ole suunnitelma-ajoja ja tallennettuja suunnitelmia on yksi, komento käynnistää sen. Jos suunnitelmia on useita, katso nimet komennolla `/show plans` ja valitse tiedosto esimerkiksi komennolla `/run plan-1.md`.
