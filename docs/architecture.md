# coding-agent – Arkkitehtuuri

Tämä dokumentti kuvaa `coding-agent`-projektin nykyisen rakenteen, ajovirran, roolit ja laajennuspisteet.

## Yleiskuva

Agentti suorittaa koodausmuutoksia Git-repositoriossa käyttäen OpenAI-yhteensopivia malliendpointteja. Päävaiheet:

1. **Repo map / konteksti** – rakennetaan tiivis projektikartta ja valitaan relevantit tiedostot.
2. **Planner** – tuottaa suunnitelman ja tiedostoehdotukset.
3. **Coder** – tuottaa unified diff -muutoksen.
4. **Reviewer** *(valinnainen)* – arvioi diffiä ennen soveltamista.
5. **Git apply** – soveltaa diff, yrittää korjata epäonnistumisia, tai `--dry-run` tulostaa ehdotuksen.

## Pääkomponentit

- `cli/main.py` – komentorivi, argumentit, konfigin lataus, tapahtumien tulostus, poistumiskoodit, `--save-diff`.
- `core/config.py` – `config.toml`-lataus ja validointi (`providers`, `roles`, `agent`).
- `core/router.py` – roolikohtainen endpoint-ketju, fallback, API-avaimen tarkistus, cooldown ja virheiden kokoaminen.
- `core/providers/openai_compat.py` – OpenAI-yhteensopiva `/chat/completions`-kutsu ja transienttien virheiden retry/backoff.
- `core/context.py` – projektikartan muodostus (Python AST + kevyt yhteenveto muille), ignore/kokorajat, tiedostojen luku kontekstiin, avainsana/grep-pohjainen tiedostovalinta.
- `core/git_ops.py` – Git-operaatiot (tila, haara, agenttihaaran luonti, `git apply`, diff, rollback, grep).
- `core/engine.py` – orkestrointi ja tapahtumavirta (`AgentEvent`).

## Tapahtumavirta

`CodingAgentEngine.run_task(...)` tuottaa `AgentEvent`-olioita:

- `status` – etenemistiedot/lokit (repo map, haara, valitut tiedostot, apply/retry, review).
- `plan` – plannerin tuottama suunnitelma.
- `patch` – ehdotettu tai sovellettu diff (data-kentässä diff-teksti).
- `success` – tehtävä onnistui / dry-run valmis.
- `error` – virhe, joka pysäyttää ajon.

CLI tulkitsee tapahtumat käyttäjälle näkyviksi viesteiksi ja voi tallentaa viimeisimmän diffin (`--save-diff`).

## Roolit

Roolit määritellään `config.toml`:ssä ketjuina (`chain`), jotka viittaavat providereihin:

- **planner** (pakollinen): analysoi tehtävä ja projektikartan, palauttaa JSONin (`files_to_read`, `plan`).
- **coder** (pakollinen): tuottaa unified diff -muutoksen.
- **reviewer** (valinnainen): arvioi ehdotetun diffin. Vastaa `APPROVED: ...` tai `CHANGES: ...`; muutospyyntö voi johtaa yhteen korjausyritykseen ennen applya.

Router kokeilee roolin ketjun endpointteja järjestyksessä ja siirtyy seuraavaan virheen/cooldownin/puuttuvan avaimen tapauksessa.

## Git-työnkulku

- Ajon alussa raportoidaan työhakemiston tila ja nykyinen haara.
- Oletuksena muutoksia varten luodaan/vaihdetaaan agenttihaara (`agent/<timestamp>-<slug>`).
- `--dry-run`: ei luo haaraa eikä sovella muutoksia, mutta tuottaa diff-ehdotuksen.
- `--no-branch`: soveltaa muutokset nykyiseen haaraan.
- `git apply --recount --whitespace=nowarn` -patchille; epäonnistuessa coderille annetaan virhe + kontekstiote ja yritetään uudelleen (rajattu määrä).

## Konfiguraatio ja laajennuspisteet

- **Uudet providerit (OpenAI-yhteensopivat):** lisää `[providers.<nimi>]` (`base_url`, `model`, `api_key_env`, `timeout`) ja viittaa siihen rooliketjuissa. Sama HTTP-asiakas toimii yhteensopiville rajapinnoille.
- **Ei-yhteensopivat/erikoisproviderit:** toteuta oma kutsulogiikka `core/providers/`-alle ja sovita `ModelRouter`/provider-rajapinta tarvittaessa.
- **Kontekstistrategia:** laajenna `core/context.py` (parempi kielen tuki, heuristiikat, token-budjetointi, indeksit).
- **Työkalut/validointi:** lisää vaiheita engineen (testien ajo, lint, commit) tai uusia event-tyyppejä CLI:lle.
- **Roolit:** uusia rooleja voidaan lisätä konfigiin ja käyttää enginen laajennuksissa (reviewer toimii esimerkkinä valinnaisesta roolista).

## Tunnetut rajoitukset

- Syvä koodianalyysi vain Pythonille (AST); muut kielet kevyellä tasolla.
- Kontekstin ja diffien laatu riippuu valituista malleista ja rajauksista.
- Ei automaattista commitointia; käyttäjä tarkistaa ja committoi muutokset itse.