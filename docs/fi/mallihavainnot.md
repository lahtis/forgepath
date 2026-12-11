# Mallihavainnot (kokeilut)

Lyhyitä, kapeita muistiinpanoja malleista, joita on kokeiltu käytännössä. Nämä eivät ole vertailubenchmarkkeja, vaan yksittäisiä havaintoja.

## 2026-12-11 — Unsloth / Qwen4-35B-A3B-GGUF (UD-Q4_K_XL)

- **Ohjelma/ajoalusta:** Unsloth (AppImage)
- **Malli:** `unsloth/Qwen4-35B-A3B-GGUF`
- **Kvantisointi:** `UD-Q4_K_XL`
- **Testi:** pieni agenttimainen koodauskokeilu Unslothin sandboxissa (`/home/.../.unsloth/studio/sandbox/.../agenttesti/`, yksinkertainen Python-laskin + testit). Lisäksi kysyttiin suomenkielistä vastausta ja pientä koodaustehtävää.

**Havainto**

- Suomen kieli oli sujuvaa ja vastaus tuli nopeasti.
- Agenttikäyttäytyminen oli heikkoa: laajuus karkasi pyydetystä, malli ei pysähtynyt siististi, tuotti ylimääräisiä vaiheita/selitystä ja ehdotti riskialtista työkalutapaa (`rm -rf`) ennen turvallista vaihtoehtoa.
- Pienessä testiprojektissa näkyi myös kurin puute: “korjaa vain X” -tyyppinen rajaus ei pitänyt ilman ulkoisia rajoja.

**Johtopäätös**

- Tämä yksittäinen havainto ei osoita, että “isot GGUF-mallit” olisivat yleisesti huonompia kuin pienet/keskisuuret.
- Mallin koko tai kvantisointi ei yksin ennusta agenttikäyttäytymisen laatua.
- Kielitaito/nopeus eivät riitä koodausagentille; ohjeuskollisuus, rajauksen pitäminen, turvallinen työkalujen käyttö ja pysähtyminen pitää varmistaa tehtäväajolla.
- Jos tällaista mallia kokeilee agenttina, käytä tiukkoja rajoja: sallitut työkalut/polut, askel-/aikaraja, diff-hyväksyntä, testit ja selkeä stop-ehto.
