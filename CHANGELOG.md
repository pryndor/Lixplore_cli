# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.3.0] - 2026-12-19

### Added
- Opt-in AI help for literature reviews. Providers: Anthropic (official SDK, `[ai]` extra,
  default model `claude-opus-5-5`), OpenAI, Gemini, Mistral, Cohere, Azure OpenAI, OpenRouter,
  Groq, Together, Hugging Face, and local Ollama, LM Studio, llama.cpp and vLLM. Nothing is sent
  unless an AI option is used
- `lixplore --ai setup|list|models|check|test|use|remove` to configure providers. Keys come from
  environment variables or `.env`, the OS keyring (if `keyring` is installed) or
  `~/.lixplore/ai.json` (mode 0600) and are only shown masked
- `--ai-query`: review question to PICO and one query per source, confirmed before searching
- `--ai-screen`: include / exclude / unsure per title and abstract with a reason, saved as
  annotations and export columns; `-S included|excluded|unsure`
- `--ai-rank`, `--ai-tldr`, `--ai-summary` and `--ai-ask`; summaries and answers cite article
  numbers, drop citations to articles that were not sent, and are saved in `exports/ai/`
- `--ai-provider`, `--ai-model`, `--ai-dry-run` (print what would be sent) and `--ai-no-cache`
- Offline unit tests (`tests/`), run in CI
- Telegram bot (`lixplore --bot setup|check|run|once|service`, also `lixplore-bot`): slash
  commands for search (`/search` with the CLI's options plus `--since`, `/pubmed` ... `/all`,
  `/author`, `/doi`), paging and reading (`/more`, `/abstract`, `/show`, `/sort`, `/filter`,
  `/dedupe`, `/enrich`, `/stats`), output (`/export` with selection, fields, zip, templates and
  profiles; `/cite`; `/pdf`, `/getpdf`; `/zotero`), annotations (`/rate`, `/tag`, `/note`,
  `/mark`, `/priority`, `/library` ...), AI (`/aiquery` + `/run`, `/screen`, `/rank`, `/tldr`,
  `/summary`, `/ask`) and alerts (`/alerts`, `/subscribe`, `/unsubscribe`, `/digest`). Answers
  only the chats in `TELEGRAM_ALLOWED_CHAT_IDS` (default `TELEGRAM_CHAT_ID`)
- Lixplore Bot workflow: runs the bot on GitHub Actions every 15, 30 or 60 minutes
  (`LIXPLORE_BOT_ENABLED`, `LIXPLORE_BOT_POLL_MINUTES`), skipping runs with no messages, and
  keeps chats, annotations and `/subscribe` searches in the `lixplore-bot-state` branch
- Alerts include searches added with `/subscribe`
- `LIXPLORE_AI_PROVIDER` / `LIXPLORE_AI_MODEL` choose an AI provider without `--ai use`;
  `ZOTERO_API_KEY` / `ZOTERO_USER_ID` configure Zotero without `--configure-zotero`
- Rich TUI redesigned (used without Textual 4, or with `LIXPLORE_TUI=rich`): full-screen
  screens for Search, Results with a preview pane, Article, Library, Statistics, History, Settings
  and Help; filter, sort, multi-select, quick 1-5 ratings, open in browser, export to all 8
  formats, citations, free PDF links, re-run history. Settings screen with 7 themes, ASCII
  symbols, columns, page size, preview and search defaults, saved in `~/.lixplore/rich_tui.json`;
  honours `NO_COLOR`

- `lixplore-alerts(1)` and `lixplore-bot(1)` man pages; `--install-man` installs all three
- Debian package runs the offline tests while building and suggests `python3-anthropic`

### Changed
- Faster start: `lixplore --version` and `--help` no longer load the export, source and Excel
  modules (about 5x faster)
- Clickable terminal links only where the terminal supports them (not when output is redirected,
  not in the old Windows console)
- `requirements.txt` matches `pyproject.toml` (the unused `litstudy` was removed); the `dev`
  extra installs pytest, ruff, build and twine
- Documentation site: new home, installation, export, annotations and AI pages

### Fixed
- After a search, `--stat`, `--download-pdf`, `--add-to-zotero`, `--export-for-mendeley`, `-i`,
  `-R`, `--annotate` and history were skipped and "No results found." was printed (wrong
  indentation in the AI changes; never released)
- `--annotate`, `--show-annotation` and `--delete-annotation` on their own use the last search
- Ratings printed as empty stars
- Review windows (`-R`): no shell injection through article text; work on Windows (new console),
  macOS and more Linux terminals (kitty, alacritty, wezterm, foot); fall back to printing
- PDF downloads: check the file is a PDF, remove partial files, safe file names on Windows
  (reserved names such as `CON`), arXiv IDs from `/pdf/` links and old-style IDs; PDF links for a
  page are looked up in parallel
- UTF-8 output on Windows consoles and redirected output for `lixplore-alerts` and `lixplore-bot`
- Bot and webhook errors no longer include the request URL, which holds the token
- Rich TUI keys on Windows (arrow keys used to need Enter), Home/End/PgUp/PgDn everywhere, and
  non-ASCII letters typed in it
- Annotation search listed an article twice when both a note and a tag matched
- PubMed years from dates such as "Winter 2001-2002"; config files read as UTF-8 on Windows

## [1.2.4] - 2026-11-30

### Added
- `lixplore --update` checks PyPI for a new release and upgrades with the tool Lixplore was
  installed with (pip, pipx, Homebrew, AUR or .deb), after asking. `--update check` only reports
  (exit status 2 when an update is available); `--update yes` upgrades without asking. Source
  checkouts are never changed. Lixplore does not check for updates on its own
- `UNPAYWALL_EMAIL` sets the address sent to Unpaywall for open-access PDF lookups

### Changed
- arXiv: plain words in a query must all match (`neural networks` used to match either word);
  queries with fields or operators are sent unchanged. Requests are spaced 3 seconds apart, as
  arXiv asks, and HTTP 429/503 answers are retried
- The man page is rewritten for the current options: annotations, TUI, alerts, `--update`,
  `--install-man`, files, environment variables and exit status

### Fixed
- `lixplore --tui` crashed when an older Textual (below 4, as shipped by Debian and Ubuntu) was
  installed. It now falls back to the Rich TUI, and `--check-tui` reports the version as too old
- `-d FROM TO` was accepted but never applied; it now filters by publication year
- `--sort oldest`/`newest` put articles without a year first; they now go last
- `-N` printed the detailed view twice; `-a` printed "None" for a missing abstract
- `-D` crashed on articles without a DOI or abstract
- `-p` beyond the last page showed the wrong page number
- `--template` crashed on every use
- `--filter-annotations` on its own ended in "no source selected"; bad ratings no longer crash
- `--enrich pubmed`/`arxiv` copied abstract, DOI, authors and year from a different paper when
  the title search returned one; enrichment now requires a matching title
- Europe PMC results never had abstracts; Crossref abstracts contained raw XML tags
- Citations, BibTeX keys and `--sort author` swapped surname and given name for PubMed and
  Europe PMC authors ("John, S." instead of "Smith, J.")
- RIS and EndNote exports broke on titles or abstracts with line breaks; an EndNote record could
  split in two
- PDF downloads never used PubMed Central and never reached Unpaywall (it rejected the
  placeholder email). PMC PDFs now come from NCBI's open-access dataset, for PubMed and Europe
  PMC articles
- Custom APIs: author lists became text like `['A', 'B']`, nested `response_path` and
  `url[0].value`/`creators[*].creator` paths did not resolve
- DOAJ queries containing `?`, `*`, `~` or `#` failed or were cut short
- An interrupted save could corrupt the annotations file, which was then overwritten empty; saves
  are now atomic and an unreadable file is kept as a backup. Same for the alerts history
- The same paper with a differently cased DOI got separate annotations
- Overlapping alert queries listed the same paper twice in one digest
- Ctrl-C was swallowed during enrichment and PDF lookups
- `--refresh` is documented as having no effect (searches were never cached)

## [1.2.3] - 2026-09-27

### Added
- PubMed email and API key can be set in `~/.lixplore/config.json`, which also works for pip,
  AUR and Homebrew installs (before, only `PUBMED_EMAIL` / `PUBMED_API_KEY` did)

## [1.2.2] - 2026-09-27

### Changed
- Python 3.9 or newer is required (3.8 reached end of life in October 2024; source builds on it
  already failed). CI now tests 3.9 to 3.13

### Fixed
- Alerts `.env`: when a variable appears twice, the later line now wins (as in other `.env` tools).
  Before, a `LIXPLORE_QUERIES` line added below the `init` template's example was silently ignored
- Alerts `test` and `check` work before any search is set, so channels can be tested first
  (before, both stopped with "LIXPLORE_QUERIES is empty"). `run` and `dry-run` still require it
- PubMed: DOIs were missing for many older papers (the DOI was read only from `ELocationID`,
  not from the article ID list), which weakened deduplication, enrichment and PDF lookup
- PubMed: year was empty when the record only has a date range such as "2001 May 1-15"
- PubMed: when NCBI's search backend is temporarily down, requests are retried and a clear
  "temporarily unavailable" message is shown instead of the raw server error

## [1.2.1] - 2026-09-27

### Fixed
- Journal export templates (`--template`, `--list-templates`) were missing when the package was
  built straight from source, as the AUR and Homebrew packages do
- Exports were written inside the installed package (`site-packages/exports/`), which fails with a
  permission error for AUR and Homebrew installs. They now go to `exports/` in the current folder
- `--install-man` could not find the man page in pip, AUR and Homebrew installs

## [1.2.0] - 2026-09-27

### Added
- **New full-screen TUI** (`lixplore --tui`, and `-i` after a search), built on Textual
  - Research-cockpit layout: search bar with database chips, sidebar, results table and live preview
  - Results stream in per database; failed databases are reported
  - Instant rating with `1`–`5`, one-screen annotation form, full-screen reader, open in browser
  - Library view of annotated papers with filters and search; Alerts view; Stats charts
  - Filter-as-you-type, sort, multi-select and export in 8 formats
  - Mouse support, command palette, remembered theme, adapts to narrow terminals
  - `Esc` goes back from anywhere; views switch with `Ctrl+F/L/N/T` (F1–F4 also work where the terminal allows)
  - Falls back to the Rich TUI on Python 3.8 or without Textual
- `--check-tui` also reports Textual status
- Homebrew tap for macOS and Linux: `brew install pryndor/lixplore/lixplore-cli` (includes the TUI)

### Changed
- The `tui` / `all` extras now install Textual (Python 3.9+)

### Fixed
- Annotations on papers without a DOI were lost between sessions: their IDs used Python's
  per-process `hash()`. They now use a stable hash (older entries for such papers can't be matched)

## [1.1.0] - 2026-09-26

### Added
- **Paper alerts** - scheduled digests of newly published papers for your searches
  - Runs free on GitHub Actions: fork the repo, set `LIXPLORE_QUERIES` and a channel's secrets under
    Settings → Secrets and variables → Actions. No file edits needed
  - Also runs on your own computer: `lixplore --alerts init | check | test | dry-run | run | schedule`
    (or the `lixplore-alerts` command), configured with a `.env` file
  - 17 delivery channels: Email, Telegram, Discord, Slack, Microsoft Teams, Google Chat, Matrix, WeCom,
    Feishu, DingTalk, ntfy, Gotify, Pushover, PushPlus, ServerChan3, AstrBot and custom webhooks
  - Per search, each source's count of new papers with titles, plus a CSV/BibTeX/RIS attachment
  - Boolean queries (`AND`, `OR`, `NOT`, parentheses, quoted phrases) passed to each source
  - Only papers not sent before; history kept on a `lixplore-state` branch (GitHub) or `.lixplore-state/` (local)
  - Schedule by `LIXPLORE_SEND_DAYS` and `LIXPLORE_SEND_HOUR_UTC`
  - Guide: `docs/guide/alerts.md`
- Source modules accept an optional `since` date to fetch only recently added records
- `--check-tui` diagnoses Rich / TUI installation problems
- `--install-man` installs the `lixplore` man page
- Arch Linux `PKGBUILD` and Homebrew formula

### Changed
- TUI reworked; Rich detection centralised in `utils/rich_check.py`
- Rich moved to the optional `tui` / `all` extras
- arXiv requests use HTTPS

### Removed
- Unused `litstudy` dependency

### Fixed
- README no longer claims that running `lixplore` with no arguments opens the TUI

## [1.0.1] - 2026-01-04

### Fixed
- **TUI Mode Deduplication Error** - Fixed TypeError when using deduplication in TUI mode
  - Changed incorrect parameter names in `enhanced_tui.py`:
    - `threshold` → `title_threshold`
    - `keep` → `keep_preference`
    - `merge_data` → `merge_metadata`
  - TUI mode now properly calls `deduplicate_advanced()` with correct parameters
  - Resolves: "deduplicate_advanced() got an unexpected keyword argument 'threshold'"

### Changed
- Improved error handling and parameter validation in TUI search workflow

## [1.0.0] - 2025-12-28

### Added - Major Export Enhancement Update

**New Export Features:**
- **Citation Style Export** - Export formatted citations in APA, MLA, Chicago, IEEE styles (`-C`)
- **Batch Export** - Export to multiple formats simultaneously (`-X csv,ris,bibtex`)
- **Export Field Filtering** - Select specific fields to export (`--export-fields title authors year doi`)
- **Metadata Enrichment** - Enrich results using CrossRef, PubMed, arXiv APIs (`--enrich`)
- **DOI Resolution** - Automatically validate and find missing DOIs (integrated with enrichment)
- **Export Templates** - Use predefined templates for journals (`--template nature`)
- **Export Compression** - Auto-compress exports to ZIP (`--zip`)
- **Export Profiles** - Save and reuse export configurations (`--save-profile`, `--load-profile`)
- **Enhanced Deduplication** - Advanced strategies with metadata merging (`-D strict --dedup-merge`)

**New CLI Flags:**
- `-C, --citation STYLE` - Export as formatted citations (apa|mla|chicago|ieee)
- `-X FORMAT[,FORMAT...]` - Batch export to multiple formats (comma-separated)
- `--export-fields FIELD [FIELD ...]` - Select specific fields to export
- `--enrich [API ...]` - Enrich metadata (crossref|pubmed|arxiv|all)
- `--template NAME` - Use predefined export template (nature|science|ieee)
- `--zip` - Compress exported files to ZIP
- `--save-profile NAME` - Save current export settings as profile
- `--load-profile NAME` - Load saved export profile
- `--list-profiles` - List all saved profiles
- `--delete-profile NAME` - Delete saved profile
- `--list-templates` - List all available templates
- `-D [STRATEGY]` - Enhanced deduplication (auto|strict|loose|doi_only|title_only)
- `--dedup-threshold FLOAT` - Title similarity threshold (0.0-1.0, default: 0.85)
- `--dedup-keep STRATEGY` - Which duplicate to keep (first|most_complete|prefer_doi)
- `--dedup-merge` - Merge metadata from duplicates

**New Modules:**
- `lixplore/utils/citations.py` - Citation formatting engine
- `lixplore/utils/enrichment.py` - Metadata enrichment and DOI resolution
- `lixplore/utils/profiles.py` - Profile management
- `lixplore/utils/template_engine.py` - Template processing
- `lixplore/templates/` - Built-in templates (nature, science, ieee)

**New Export Features:**
- `exports/citations/` - Citation format exports folder
- `~/.lixplore/profiles.json` - User profiles storage
- `~/.lixplore/templates/` - User custom templates folder

### Changed
- `-D, --deduplicate` now accepts optional strategy parameter
- `-X, --export` now supports comma-separated format list for batch export
- Enhanced deduplication with configurable strategies and metadata merging
- Improved field filtering across all export formats

### Removed
- `-Z, --zotero` flag (replaced by RIS export which works with Zotero)
- Stub Zotero integration function (use `-X ris` instead)

### Fixed
- Deduplication now properly handles metadata completeness scoring
- Export field filtering now validates field names
- Better handling of missing metadata fields

### Added
- Multi-source search across 5 academic databases (PubMed, arXiv, Crossref, DOAJ, EuropePMC)
- Boolean operator support (AND, OR, NOT, parentheses)
- 8 export formats (CSV, Excel, JSON, BibTeX, RIS, EndNote XML, EndNote Tagged, XML)
- Smart selection patterns (odd, even, ranges, first:N, last:N, top:N)
- Sorting options (relevant, newest, oldest, journal, author)
- Review feature - view articles in separate terminal windows
- Deduplication across multiple sources
- Organized export folders by format type
- Date range filtering
- Author and DOI search
- Complete documentation (man page, help, examples, TLDR)
- Cross-platform support (Linux, macOS, Windows)

### Features
- `-P, --pubmed` - Search PubMed
- `-C, --crossref` - Search Crossref
- `-J, --doaj` - Search DOAJ
- `-E, --europepmc` - Search EuropePMC
- `-x, --arxiv` - Search arXiv
- `-A, --all` - Search all sources
- `-s, --sources` - Combined source selection
- `-q, --query` - Search query with Boolean operators
- `-au, --author` - Search by author
- `-DOI, --doi` - Search by DOI
- `-m, --max_results` - Maximum results (default: 10)
- `-d, --date` - Date range filter
- `-D, --deduplicate` - Remove duplicates
- `--sort` - Sort results (relevant, newest, oldest, journal, author)
- `-a, --abstract` - Show abstracts
- `-N, --number` - View details in console
- `-R, --review` - Review in separate terminal
- `-st, --stat` - Get statistics
- `-X, --export` - Export format
- `-o, --output` - Custom output filename
- `-S, --select` - Smart selection
- `-H, --history` - Show search history
- `--examples` - Show quick examples
- `-h, --help` - Show help message

### Documentation
- Comprehensive README with examples
- Professional Unix man page
- Quick examples (TLDR-style)
- Complete help system
- API documentation

### Package Distribution
- PyPI package support
- Cross-platform compatibility (Linux, macOS, Windows)
- Python 3.7+ support
- Modern packaging with pyproject.toml
- GitHub Actions for CI/CD
- Automated testing across platforms

## Planned Features

- Citation network visualization
- Bookmarking system
- Web interface
- Batch processing from file

---

For more details, see the [README](https://github.com/pryndor/Lixplore_cli#readme).
