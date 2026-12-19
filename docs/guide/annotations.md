# Annotations

Rate, tag and take notes on papers. Annotations are saved in `~/.lixplore_annotations.json` and are found again whenever the same paper (same DOI, or same title) turns up in a later search, in any source.

## Annotate from the command line

Numbers refer to the **last search** (`lixplore -R` shows it again).

```bash
lixplore -P -q "aspirin primary prevention" -m 20      # search first
lixplore --annotate 3 --rating 5 --tags "methods,cite" --comment "Large RCT, good design"
lixplore --annotate 7 --read-status reading --priority high
lixplore --show-annotation 3
lixplore --delete-annotation 7
```

Or annotate in the same command as the search:

```bash
lixplore -P -q "aspirin" -m 20 --annotate 1 --rating 4
```

| Option | Values |
|---|---|
| `--rating` | 1 to 5 stars |
| `--tags` | comma-separated; added to existing tags |
| `--comment` | a note, stored with the date; several notes per paper |
| `--read-status` | `unread`, `reading`, `read` |
| `--priority` | `low`, `medium`, `high` |

## Find and review annotations

```bash
lixplore --list-annotations
lixplore --filter-annotations "min_rating=4,priority=high"
lixplore --filter-annotations "tag=methods,read_status=unread"
lixplore --search-annotations "randomised"            # titles, notes and tags
lixplore --annotation-stats
```

Filter keys: `min_rating`, `max_rating`, `read_status`, `priority`, `tag`.

## Export annotations

```bash
lixplore --export-annotations markdown     # or json, csv
```

The file (`lixplore_annotations_<date>.md`, `.json` or `.csv`) is saved in the current folder and lists each paper with its rating, tags, status, priority and notes. Markdown is easy to read and share; JSON is a full backup.

## Annotate in the TUI and the bot

- **TUI**: `1`–`5` rates the highlighted paper, `a` opens the full form (rating, tags, note, status, priority). The **Library** screen lists and filters your annotations.
- **Telegram bot**: `/rate 3 5`, `/tag 3 methods`, `/note 3 good design`, `/mark 3 read`, `/priority 3 high`, `/library`. On GitHub Actions the bot keeps its own annotation file in the `lixplore-bot-state` branch.
- **AI screening**: `--ai-screen` saves its decision as the tags `ai:include`, `ai:exclude` or `ai:unsure`, with the reason as a note.

## Moving and backing up

Copy `~/.lixplore_annotations.json` to the same place on another computer. If the file is ever damaged, Lixplore moves it aside (`.corrupt-<date>`) and starts a new one instead of losing it silently. The Telegram bot can use another file, set with `LIXPLORE_ANNOTATIONS_FILE`.
