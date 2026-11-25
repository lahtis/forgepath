# Tiedonhaku ja työkalupolitiikka

← [Sisällysluettelo](./README.md)

## Sisältö

- [Lähdeprioriteetti](#lähdeprioriteetti)
- [Semanttinen haku ja indeksi](#semanttinen-haku-ja-indeksi)
- [LSP ja staattinen analyysi](#lsp-ja-staattinen-analyysi)
- [Web/docs/registry -työkalut](#webdocsregistry--työkalut)
- [Tool-loopin budjetointi ja havainnot](#tool-loopin-budjetointi-ja-havainnot)

## Lähdeprioriteetti

Agentin tiedonhakupolitiikka suosii paikallista ja luotettavaa evidenssiä:

1. **Repo-tiedostot ja paikallinen konteksti** (`read_file`, `grep`, `semantic_search`, symbolit)
2. **Git-historia** (`git_log`, `git_blame`, repo-evidence)
3. **Versiotarkka dokumentaatio** (`fetch_docs`)
4. **Pakettirekisterit** (`package_info`: PyPI/npm/crates.io)
5. **Web-haku** (`web_search`) vain viimeisenä keinona, opt-in ja rajoitettu

Tavoite: välttää arvailua ja pitää muutokset repo-kontekstin mukaisina.

## Semanttinen haku ja indeksi

`semantic_search` tukee:

- **vector**: paikallinen SQLite-indeksi + hashing-embeddingit (offline)
- **lexical/AST-fallback**: käytetään kun indeksiä ei ole tai vector-haku ei sovi

Indeksin rakennus:

- tool-loopissa: `semantic_index_build`
- oletuspolku: `.coding_agent_index.sqlite3`
- ohitus: `CODING_AGENT_INDEX_PATH`

## LSP ja staattinen analyysi

Valinnaiset/best-effort työkalut:

- **Tree-sitter**: chunkkaus indeksoinnissa kun saatavilla.
- **LSP** (`CODING_AGENT_LSP_COMMAND`): `lsp_workspace_symbols`, `definition`, `references`, `hover`, `diagnostics`, `code_actions`, `rename`, sekä repo-rajattu `lsp_apply_workspace_edit` (mutaatiotyökalu, estetty dry-runissa).
- **Validointi/analyysihavainnot**: `python_validate`, `run_tests`, `run_linter`, `run_typecheck`, `run_tsc`, `run_eslint`.

Nämä ovat ympäristöriippuvaisia havaintoja, eivät itsessään todistetta oikeellisuudesta.

## Web/docs/registry -työkalut

- `package_info`: paketin olemassaolo, versiot, riippuvuudet rekistereistä.
- `fetch_docs`: versiotietoista dokumentaatiota/linkkejä (freshness/source-priority).
- `web_search`: opt-in (`CODING_AGENT_SEARCH_API_URL`), tiukat policy-rajaukset, last-resort. Ei repo-lokaalien salaisuuksien/polkujen hakuun ulkoisesti.

## Tool-loopin budjetointi ja havainnot

Tool-loop on kokeellinen opt-in (`--tool-loop` / `agent.tool_loop`).

- Työkaluspeceissä on reititysmetatieto: `priority_group`, `source_type`, `use_when`.
- Tulokset tiivistetään/trunkoidaan token-arvion ja vaiheen perusteella.
- Tulosmeta sisältää mm. `reliability`, `confidence`, `stale_risk`, varoitukset.
- Tool-loop seuraa ristiriitoja/vanhentumisriskejä ja ylläpitää relevance-priorisoitua scratchpad-muistia pitkissä sessioissa.

Oletusmuutospolku on edelleen diff-workflow; `--orchestrate` tarjoaa roolipohjaisen diff-orkestroinnin opt-inina.
