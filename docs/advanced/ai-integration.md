# AI Review Assistant

Lixplore can use a language model to help with systematic and scoping reviews: turn a question into database queries, screen titles and abstracts, rank, summarise and answer questions from the results. **It is opt-in**: nothing is sent to any model unless you use an `--ai-*` option, and `--ai-dry-run` shows exactly what would be sent.

Every answer is a suggestion for you to check. Summaries and answers cite article numbers, and citations to articles that were not sent are removed.

## Choose a model

| Kind | Providers | Key |
|---|---|---|
| Local, nothing leaves your computer | Ollama, LM Studio, llama.cpp server, vLLM | none |
| Open models, hosted | OpenRouter, Groq, Together AI, Hugging Face | yes |
| Proprietary | Anthropic Claude, OpenAI, Google Gemini, Mistral, Cohere, Azure OpenAI | yes |

Anthropic uses the official SDK: install it with `pipx install "lixplore-cli[ai]"` (already included in the AUR package). The other providers need nothing extra.

## Set it up

```bash
lixplore --ai setup          # pick a provider and model, paste the key, send a test
lixplore --ai list           # all providers, which are configured, which is the default
lixplore --ai models ollama  # models a provider offers
lixplore --ai check          # configuration, keys shown masked (sk-...a1b2)
lixplore --ai test           # a short test request
lixplore --ai use groq       # change the default
lixplore --ai remove openai  # forget a provider and its key
```

Keys are looked up in this order:

1. environment variables or `.env`: `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `MISTRAL_API_KEY`, `COHERE_API_KEY`, `AZURE_OPENAI_API_KEY`, `OPENROUTER_API_KEY`, `GROQ_API_KEY`, `TOGETHER_API_KEY`, `HF_TOKEN`
2. the system keyring (when the `keyring` package is installed)
3. `~/.lixplore/ai.json`, readable only by you (mode 0600)

`LIXPLORE_AI_PROVIDER` and `LIXPLORE_AI_MODEL` choose the provider and model without `--ai use` (handy on GitHub Actions). Local servers use their usual addresses; change them with `OLLAMA_HOST`, `LMSTUDIO_BASE_URL`, `LLAMACPP_BASE_URL` or `VLLM_BASE_URL`.

## Use it

| Option | What it does |
|---|---|
| `--ai-query "question"` | writes a PICO breakdown and one Boolean query per selected source, in that source's syntax (PubMed MeSH and `[tiab]`, arXiv fields, ...); you confirm before it searches |
| `--ai-screen "criteria"` or `--ai-screen @file.txt` | include / exclude / unsure with a reason for each article; saved as annotations (`ai:include` ...) and as export columns |
| `-S included` / `excluded` / `unsure` | export only articles with that decision |
| `--ai-rank [question]` | re-orders by relevance (0–100) |
| `--ai-tldr` | one-sentence summary per article, also an export column |
| `--ai-summary [question]` | themes, agreement, conflicts and gaps, citing article numbers; saved to `exports/ai/` |
| `--ai-ask "question"` | answers from the fetched abstracts only, with citations; saved to `exports/ai/` |
| `--ai-provider NAME`, `--ai-model NAME` | another provider or model for this command |
| `--ai-dry-run` | prints what would be sent and sends nothing |
| `--ai-no-cache` | ask again instead of using a cached answer (answers are cached for 30 days) |

### From a question to screened evidence

```bash
lixplore -P -E --ai-query "does metformin reduce cancer risk in adults with type 2 diabetes?" \
  -m 100 -D --ai-screen @criteria.txt --ai-summary -S included -X xlsx
```

`criteria.txt` holds your inclusion and exclusion criteria in plain words, for example:

```
Include: adults with type 2 diabetes; metformin vs no metformin or other drugs; cancer incidence.
Exclude: animal or cell studies; type 1 diabetes; case reports.
```

### Other examples

```bash
lixplore -P -q "GLP-1 agonists pancreatitis" -m 40 --ai-tldr -X csv
lixplore -A -q "long covid fatigue" -m 60 -D --ai-rank "treatments that improve fatigue"
lixplore -P -q "aspirin primary prevention" -m 30 --ai-ask "what bleeding risk was reported?"
lixplore -P -q "statins" -m 20 --ai-summary --ai-provider ollama --ai-model llama3.1
lixplore -P -q "statins" -m 20 --ai-summary --ai-dry-run      # see the request, send nothing
```

## In the Telegram bot

The Telegram bot offers the same features as `/aiquery` (then `/run`), `/screen`, `/rank`, `/tldr`, `/summary` and `/ask`. See [Telegram bot](../guide/telegram-bot.md).

## Privacy and cost

- Only titles, abstracts and the metadata needed for the task are sent, and only to the provider you chose.
- Use a local model (Ollama, LM Studio, llama.cpp, vLLM) when nothing may leave your computer.
- Hosted providers charge per token. Each abstract is a few hundred tokens, so screening 100 articles sends tens of thousands; try `--ai-dry-run` and a small `-m` first.
- AI screening is an aid, not a second reviewer: check its decisions, especially "exclude".
