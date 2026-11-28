# vLLM

← [Mallipalvelut](README.md)

Asenna vLLM laitteistollesi sopivalla tavalla. Käynnistä `vllm serve` chat-mallilla, jolle vLLM löytää chat-mallipohjan. Vaihda komennon `MALLIN_TUNNUS` haluamaasi mallitunnukseen. [vLLM:n asennus- ja palvelinohje](https://docs.vllm.ai/en/latest/serving/online_serving/openai_compatible_server/)

```bash
vllm serve MALLIN_TUNNUS --host 127.0.0.1 --port 8000
```

```toml
[providers.vllm]
base_url = "http://127.0.0.1:8000/v1"
model = "MALLIN_TUNNUS"
api_key_env = ""
timeout = 120
tier = "local"
```

Kopioi `model`-kenttään palvelimen ilmoittama tunnus osoitteesta `http://127.0.0.1:8000/v1/models`. Jos käynnistit palvelimen `--api-key`-asetuksella, vie avain agentin ympäristöön ja viittaa siihen `api_key_env`-kentässä. Lisää `vllm` rooliketjuun ja aja [yhteyden tarkistus](README.md#valitse-palvelu-ja-testaa-yhteys).
