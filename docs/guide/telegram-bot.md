# Telegram Bot

Search, read, export, cite, annotate and screen papers from a Telegram chat. You type a slash command, the bot runs the same code as the `lixplore` command and answers in the chat, with files for exports and PDFs.

```
/search semaglutide AND obesity -m 20 --since 1y
/abstract 3
/export bibtex first:10
/cite apa 1-5
/rate 3 5
```

The bot can run in two places:

| | On your computer | On GitHub Actions |
|---|---|---|
| Command | `lixplore --bot run` | the **Lixplore Bot** workflow in your fork |
| Replies | within seconds | every 15, 30 or 60 minutes |
| Needs | a computer that stays on | nothing; free on public repositories |
| Annotations and history | shared with the `lixplore` command | kept in the `lixplore-bot-state` branch |

It uses the same Telegram bot as [Paper Alerts](alerts.md): digests arrive in the chat, and you reply with commands in the same chat.

## Setup

### 1. Create the bot

1. In Telegram, open [@BotFather](https://t.me/BotFather) and send `/newbot`.
2. Choose a name and a username ending in `bot`. BotFather replies with a **token** like `123456:ABC-...`. Keep it secret: anyone with the token controls the bot.

### 2. Choose who may use it

**Anyone can find a bot by its username and message it. The bot only answers the chats you list.** A stranger's message is ignored, so nobody else can use up your API quota or Actions minutes.

You need your chat ID. Start the bot once (next steps) and send it `/myid`: until a chat is allowed, the bot answers only that command, with your ID. Put the number in `TELEGRAM_ALLOWED_CHAT_IDS`. Several IDs are separated by commas; a group's ID starts with `-100`.

If you already set `TELEGRAM_CHAT_ID` for alerts, the bot allows that chat by default.

### 3a. Run it on your computer

```bash
pip install -U lixplore-cli          # "lixplore-cli[ai]" for Anthropic models
lixplore --alerts init               # creates .env (if you have none yet)
```

In `.env`, set:

```
TELEGRAM_BOT_TOKEN=123456:ABC-...
TELEGRAM_ALLOWED_CHAT_IDS=123456789
```

Then:

```bash
lixplore --bot setup     # checks the token, registers the / menu, sends a hello
lixplore --bot run       # answers until you press Ctrl+C
lixplore --bot service   # prints a systemd unit, @reboot cron line or Windows task to start it automatically
```

Run the commands from the folder that holds `.env`. `lixplore-bot` is the same as `lixplore --bot`.

### 3b. Run it on GitHub Actions

1. Fork [the repository](https://github.com/pryndor/Lixplore_cli) and enable workflows in the **Actions** tab.
2. In **Settings → Secrets and variables → Actions**, add:
    - Secret `TELEGRAM_BOT_TOKEN`
    - Variable `TELEGRAM_ALLOWED_CHAT_IDS` (or the secret `TELEGRAM_CHAT_ID`)
    - Variable `LIXPLORE_BOT_ENABLED` = `true`
3. Run **Actions → Lixplore Bot → Run workflow → setup**. It registers the command menu and sends a hello.

Every 15 minutes (see `LIXPLORE_BOT_POLL_MINUTES`) the workflow checks for messages. When there are none, it stops after a few seconds without installing anything. When there are, it answers all of them and saves the chats' last results, annotations and `/subscribe` searches to the `lixplore-bot-state` branch.

!!! warning "Actions minutes on private repositories"
    GitHub bills every run as at least one minute. Checking every 15 minutes is about 2,900 runs a month: free on a **public** repository, but more than the 2,000 free minutes of a private one. On a private repository set `LIXPLORE_BOT_POLL_MINUTES` to `60` (about 720 minutes a month), and remember that alerts use about as much again.

!!! tip "Faster replies on Actions"
    Set `LIXPLORE_BOT_LISTEN_MINUTES` (for example `14` with a 15-minute interval) and each run keeps answering for that long, so replies are almost instant. Each run then bills about that many minutes, so only use this on a public repository.

Don't run the bot on your computer and on Actions at the same time: Telegram lets only one copy read the messages.

## Commands

Send `/help` in the chat for this list. Typing text without a command searches for it.

### Search

| Command | Like the CLI |
|---|---|
| `/search QUERY [options]` | `lixplore -s ... -q QUERY` with the default sources |
| `/pubmed` `/europepmc` `/arxiv` `/crossref` `/doaj` `/all` `QUERY` | `-P` `-E` `-x` `-C` `-J` `-A` |
| `/author NAME` | `-au NAME` (PubMed `[Author]`, Europe PMC `AUTH:`, arXiv `au:`) |
| `/doi DOI` | `-DOI DOI` |

Options, as in the CLI:

| Option | Meaning |
|---|---|
| `-s PEX`, `-s pubmed,arxiv`, `-P -E -x -C -J -A` | sources |
| `-m 20` | results per source (default `LIXPLORE_BOT_MAX_RESULTS`, at most 100) |
| `--since 30d` / `2w` / `6m` / `1y` / `2024-01-01` | only papers published since then (searched at the source) |
| `-d 2020 2024` | keep a year range |
| `-D [auto\|strict\|loose\|doi_only\|title_only]`, `--dedup-threshold`, `--dedup-keep`, `--dedup-merge`, `--no-dedupe` | duplicates (removed automatically across sources) |
| `--sort newest\|oldest\|journal\|author\|relevant` | order |
| `--enrich [crossref pubmed arxiv]` | fill missing metadata (first 50 results) |
| `--api NAME` | a [custom API](../advanced/custom-apis.md) |

Boolean queries work as on the command line: `(cancer OR tumor) AND "gene therapy" NOT mice`. Phones that change quotes into curly quotes or `--` into a dash are handled.

### Results

| Command | |
|---|---|
| `/more` `/prev` `/page N` `/results` | pages of the last search |
| `/abstract [N…]` | abstracts (the shown page when no number) — like `-a` |
| `/show N…` | every field — like `-N` |
| `/sort ORDER` | re-sort |
| `/filter 2020 2024` | keep a year range — like `-d` |
| `/dedupe [strategy]` · `/enrich [apis]` | as `-D` and `--enrich` |
| `/stats [N]` | publication trends, top journals, authors, sources — like `--stat` |

### Output

| Command | |
|---|---|
| `/export csv,ris [selection] [--fields title,doi] [--zip] [--template nature] [--profile NAME]` | files: csv, xlsx, json, bibtex, ris, enw, endnote, xml — like `-X`, `-S`, `--export-fields`, `--zip`, `--template`, `--load-profile` |
| `/cite apa\|mla\|chicago\|ieee [selection] [--file]` | citations in the chat (a file for more than 30) — like `-c` |
| `/pdf N…` | links to free PDFs — like `--show-pdf-links` |
| `/getpdf N…` | the PDFs as files (PubMed Central, arXiv, Unpaywall; at most 5) — like `--download-pdf` |
| `/zotero [selection] [--collection KEY]` · `/collections` | like `--add-to-zotero` |
| `/templates` · `/apis` · `/history` | templates and profiles, custom APIs, recent searches |

A selection is the same as `-S`: `1 3 5`, `1-10`, `first:10`, `last:5`, `odd`, `even`, and after `/screen`: `included`, `excluded`, `unsure`.

The bot never uses Sci-Hub.

### Annotations

| Command | |
|---|---|
| `/rate N 1-5` · `/tag N a,b` · `/note N text` | |
| `/mark N unread\|reading\|read` · `/priority N low\|medium\|high` | |
| `/annotation N` · `/unannotate N` | show or delete |
| `/library [min_rating=4,tag=x,...]` | like `--list-annotations` / `--filter-annotations` |
| `/libsearch TEXT` · `/libexport md\|json\|csv` · `/libstats` | like `--search-annotations`, `--export-annotations`, `--annotation-stats` |

On your computer, annotations are the same as the CLI's and the TUI's (`~/.lixplore_annotations.json`).

### AI

Needs an AI provider: `lixplore --ai setup` on your computer, or on Actions a key secret such as `ANTHROPIC_API_KEY` (plus `LIXPLORE_AI_PROVIDER` / `LIXPLORE_AI_MODEL` to choose among several). See [AI Integration](../advanced/ai-integration.md).

| Command | Like the CLI |
|---|---|
| `/aiquery QUESTION [-s PE]`, then `/run [-m 50]` | `--ai-query`: shows PICO and one query per source; `/run` searches with them |
| `/screen CRITERIA` | `--ai-screen`: include / exclude / unsure with reasons, saved as annotations |
| `/rank [question]` | `--ai-rank` |
| `/tldr [selection]` | `--ai-tldr` (the shown page when no selection) |
| `/summary [question]` | `--ai-summary` (only screened-in articles after `/screen`), with the Markdown report as a file |
| `/ask QUESTION` | `--ai-ask` |
| `/ai` | provider and masked key |

Every AI answer is a suggestion to check against the articles.

### Alerts

| Command | |
|---|---|
| `/alerts` | the alert searches: `LIXPLORE_QUERIES` plus those added here |
| `/subscribe name \| query \| sources` | add an alert search (or `/subscribe query`) |
| `/unsubscribe NAME` | remove one added here |
| `/digest [days]` | preview the papers the next digest would send; records nothing |

Searches added with `/subscribe` are kept in `subscriptions.json` in the bot's state folder; `lixplore --alerts` and the Lixplore Alerts workflow include them. Searches in `LIXPLORE_QUERIES` are changed where they are set.

### Other

`/status` (settings), `/myid` (chat and user ID), `/help`.

## Settings

All optional except the token. Locally in `.env` or the environment; on GitHub as Variables (or Secrets).

| Name | Default | |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | — | from @BotFather (Secret) |
| `TELEGRAM_ALLOWED_CHAT_IDS` | `TELEGRAM_CHAT_ID` | chat or user IDs allowed to use the bot |
| `LIXPLORE_BOT_SOURCES` | `LIXPLORE_SOURCES`, else `pubmed,europepmc,arxiv` | sources of `/search` |
| `LIXPLORE_BOT_MAX_RESULTS` | `10` | results per source (`-m` up to 100) |
| `LIXPLORE_BOT_PAGE_SIZE` | `10` | results per message page (max 25) |
| `LIXPLORE_BOT_DEDUPE` | `true` | remove duplicates across sources |
| `LIXPLORE_BOT_STATE_DIR` | `.lixplore-state/bot` | chats' last results and `/subscribe` searches |
| `LIXPLORE_ANNOTATIONS_FILE`, `LIXPLORE_HISTORY_FILE` | the CLI's files | move annotations and history (the workflow keeps them in the state branch) |
| `LIXPLORE_AI_PROVIDER`, `LIXPLORE_AI_MODEL` | saved AI default | AI provider and model |
| `ZOTERO_API_KEY`, `ZOTERO_USER_ID`, `ZOTERO_LIBRARY_TYPE` | saved Zotero setup | for `/zotero` |
| `LIXPLORE_BOT_ENABLED` | — | GitHub only: `true` turns the workflow on |
| `LIXPLORE_BOT_POLL_MINUTES` | `15` | GitHub only: `15`, `30` or `60` |
| `LIXPLORE_BOT_LISTEN_MINUTES` | `0` | keep answering this long per run (`lixplore --bot once`), max 50 |

`lixplore --bot check` shows the settings and tests the token.

## Troubleshooting

**The bot does not answer.** Run `lixplore --bot check`. Is your chat in the allowed list? Send `/myid`. On GitHub, is `LIXPLORE_BOT_ENABLED` set to `true`, and are workflows enabled in the Actions tab? Look at the latest **Lixplore Bot** run.

**"Another copy of this bot is polling (409)".** The bot runs in two places at once. Stop one.

**"A webhook is set for this bot".** Another program set a webhook. `lixplore --bot setup` removes it.

**A long job.** Screening hundreds of abstracts or enriching many results takes minutes. The bot answers other messages afterwards. A message is never answered twice: if a run stops while working on it, send it again.
