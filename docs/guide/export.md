# Export

Add `-X FORMAT` to any search. Files are saved under `exports/<format>/` in the folder you run Lixplore from, with a timestamped name unless you give `-o`.

```bash
lixplore -P -q "aspirin" -m 50 -X csv
lixplore -A -q "long covid" -m 100 -D -X xlsx,bibtex,ris      # several formats at once
lixplore -P -q "metformin" -m 30 -X bibtex -o metformin.bib
```

## Formats

| `-X` | File | Folder | Use it for |
|---|---|---|---|
| `csv` | `.csv` | `exports/csv/` | spreadsheets, R, pandas |
| `xlsx` | `.xlsx` | `exports/excel/` | Excel, with formatted headers and column widths |
| `json` | `.json` | `exports/json/` | scripts and other tools |
| `bibtex` | `.bib` | `exports/bibtex/` | LaTeX, Overleaf, JabRef |
| `ris` | `.ris` | `exports/ris/` | Zotero, Mendeley, RefWorks, EndNote |
| `enw` | `.enw` | `exports/endnote_tagged/` | EndNote (recommended for EndNote) |
| `endnote` | `.xml` | `exports/endnote_xml/` | EndNote XML import |
| `xml` | `.xml` | `exports/xml/` | generic XML |

Fields exported: title, authors, abstract, journal, year, DOI, URL and source, plus AI columns (`AI screening`, `AI reason`, `AI criterion`, `AI TL;DR`) when the AI options were used.

## Choose what to export

| Option | Example | Exports |
|---|---|---|
| `-S` numbers | `-S 1 3 5` | articles 1, 3 and 5 |
| `-S` range | `-S 1-10` | articles 1 to 10 |
| `-S` keyword | `-S first:5`, `-S last:3`, `-S top:10`, `-S odd`, `-S even` | as named |
| `-S` AI decision | `-S included`, `-S excluded`, `-S unsure` | articles screened with `--ai-screen` |
| `--export-fields` | `--export-fields title authors year doi` | only these columns |
| `--zip` | `-X csv,ris --zip` | the files in one ZIP |

```bash
lixplore -P -q "statins" -m 40 -S 1-10 --export-fields title year doi -X csv
```

## Citations

`-c STYLE` writes formatted references to `exports/citations/` and prints them:

```bash
lixplore -P -q "metformin cancer" -m 10 -c apa       # apa, mla, chicago or ieee
```

## Journal templates and profiles

Templates set the fields, order and style a journal expects:

```bash
lixplore --list-templates
lixplore -P -q "gene therapy" -m 20 --template nature
```

Profiles save your own export settings to `~/.lixplore/profiles/`:

```bash
lixplore -P -q "x" -m 20 -X xlsx --export-fields title authors doi --save-profile short
lixplore -P -q "y" -m 20 --load-profile short
lixplore --list-profiles
lixplore --delete-profile short
```

See [Profiles & Templates](../advanced/profiles.md).

## Reference managers

| Manager | How |
|---|---|
| Zotero | `--add-to-zotero [--zotero-collection KEY]` after `--configure-zotero API_KEY USER_ID` (or `ZOTERO_API_KEY` and `ZOTERO_USER_ID`). See [Zotero](../advanced/zotero.md) |
| Mendeley | `--export-for-mendeley` writes a RIS file to import with File → Import |
| EndNote | `-X enw`, then File → Import |
| JabRef, Overleaf | `-X bibtex` |

## Export from the TUI and the bot

- **TUI**: select results (`space`), then press `e` and choose one or more formats.
- **Telegram bot**: `/export bibtex,ris first:10`, `/export xlsx zip`, `/cite apa 1-5`. The files arrive in the chat. See [Telegram bot](telegram-bot.md).
