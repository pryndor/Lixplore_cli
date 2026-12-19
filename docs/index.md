# Lixplore

**Search PubMed, Europe PMC, arXiv, Crossref and DOAJ from one command, then filter, annotate, cite and export the results. Get new papers by email or Telegram, ask a Telegram bot for papers from your phone, and let an AI model of your choice help with screening.**

```bash
pipx install lixplore-cli
lixplore -A -q "semaglutide AND obesity" -m 20 -D -X bibtex
```

---

## What it does

| | |
|---|---|
| **Search five sources at once** | PubMed, Europe PMC, arXiv, Crossref and DOAJ, with Boolean queries (`AND`, `OR`, `NOT`, quotes, brackets), author and DOI search, date limits and duplicate removal across sources. [Search](guide/search-sources.md) |
| **Filter and sort** | Year ranges, newest/oldest/journal/author order, metadata enrichment from Crossref, PubMed and arXiv. [Filtering](guide/filtering.md) |
| **Export everywhere** | CSV, Excel, JSON, BibTeX, RIS, EndNote tagged and XML, generic XML; APA, MLA, Chicago and IEEE citations; Zotero and Mendeley; journal templates and saved profiles. [Export](guide/export.md) |
| **Annotate** | Ratings, tags, notes, read status and priority, kept across searches and exportable. [Annotations](guide/annotations.md) |
| **Read in the terminal** | A full-screen TUI (Textual), or a lighter Rich TUI with themes and settings. [Interactive modes](guide/interactive.md) |
| **Free PDFs** | Open-access PDFs from PubMed Central, arXiv and Unpaywall. [PDFs](guide/pdf.md) |
| **Paper alerts** | New papers for your saved searches by email, Telegram, Discord, Slack, Teams, ntfy and more, run free by GitHub Actions or by your computer. [Alerts](guide/alerts.md) |
| **Telegram bot** | Send `/search ...` from your phone and get results, abstracts, exports and PDFs back in the chat. [Telegram bot](guide/telegram-bot.md) |
| **AI review help (opt-in)** | Turn a question into queries, screen titles and abstracts with reasons, rank, summarise and ask questions, with a local or hosted model. [AI](advanced/ai-integration.md) |

Nothing is sent anywhere except the searches you run, and to an AI provider only when you use an `--ai-*` option.

---

## Install

| System | Command |
|---|---|
| Any (recommended) | `pipx install lixplore-cli` |
| macOS / Linux with Homebrew | `brew install pryndor/lixplore/lixplore-cli` |
| Arch Linux (AUR) | `yay -S lixplore-cli` |
| Debian / Ubuntu | download `lixplore-cli_*_all.deb` from the [latest release](https://github.com/pryndor/Lixplore_cli/releases/latest), then `sudo apt install ./lixplore-cli_*_all.deb` |
| Windows | `py -m pip install --user pipx`, `py -m pipx install lixplore-cli` |

Details, extras (`[tui]`, `[ai]`) and troubleshooting: [Installation](getting-started/installation.md).

---

## Ten commands to start

```bash
lixplore -P -q "cancer immunotherapy" -m 10              # PubMed
lixplore -s PEX -q "CRISPR AND delivery" -m 20 -D         # three sources, duplicates removed
lixplore -P -q "aspirin" -d 2020 2025 --sort newest -a   # year range, newest first, abstracts
lixplore -P -au "Smith J" -m 10                          # by author
lixplore -A -q "long covid" -m 50 -D -X xlsx,bibtex      # export two formats
lixplore -P -q "metformin" -m 20 -c apa                  # APA citations
lixplore --annotate 3 --rating 5 --tags methods          # annotate result 3 of the last search
lixplore --tui                                           # full-screen interface
lixplore --alerts init                                   # set up paper alerts
lixplore --bot setup                                     # set up the Telegram bot
```

`man lixplore` (or `lixplore --help`) lists every option. On a pip or pipx install, run `lixplore --install-man` once to install the man pages.

---

## Where files go

| Path | What |
|---|---|
| `./exports/<format>/` | exports, citations, AI answers (`exports/ai/`) |
| `~/.lixplore_annotations.json` | annotations |
| `~/.lixplore_history.json` | search history |
| `~/.lixplore/config.json` | PubMed email and API key |
| `~/.lixplore/rich_tui.json` | Rich TUI settings |
| `~/.lixplore_cache/` | cache, pruned after 7 days |

Source code, issues and releases: [github.com/pryndor/Lixplore_cli](https://github.com/pryndor/Lixplore_cli).
