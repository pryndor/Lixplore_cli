"""
The bot's slash commands. Each one reuses the same code as the CLI: sources,
deduplication, sorting, export, citations, annotations, PDFs, Zotero, AI and alerts.

A handler gets a Context and the text after the command. Commands that work on
"the results" use the chat's last search, kept in the chat's session.
"""

import argparse
import importlib
import os
import re
import shlex
import tempfile
import time
import traceback
from datetime import date, timedelta
from typing import Callable, Dict, List, Optional, Tuple

from . import fmt
from .config import MAX_RESULTS_CAP, BotConfig
from .state import Store
from .telegram import MESSAGE_LIMIT, Telegram, TelegramError

ALL_SOURCES = ["pubmed", "crossref", "doaj", "europepmc", "arxiv"]
SOURCE_CODES = {"P": "pubmed", "C": "crossref", "J": "doaj", "E": "europepmc", "X": "arxiv"}
SOURCE_NAMES = {**{s: s for s in ALL_SOURCES}, "epmc": "europepmc", "europe": "europepmc"}
EXPORT_FORMATS = ["csv", "xlsx", "json", "bibtex", "ris", "enw", "endnote", "xml"]
EXPORT_EXT = {"csv": "csv", "xlsx": "xlsx", "json": "json", "bibtex": "bib", "ris": "ris",
              "enw": "enw", "endnote": "xml", "xml": "xml"}
CITATION_STYLES = ["apa", "mla", "chicago", "ieee"]
SORT_ORDERS = ["relevant", "newest", "oldest", "journal", "author"]
DEDUP_STRATEGIES = ["auto", "strict", "loose", "doi_only", "title_only"]
ENRICH_APIS = ["crossref", "pubmed", "arxiv", "all"]
MAX_PDFS = 5            # per command: each is a download plus an upload
MAX_ENRICH = 50         # enrichment makes several requests per article


class UserError(Exception):
    """A mistake in the command: shown to the user as is."""


# ---------------------------------------------------------------- context

class Context:
    def __init__(self, bot: Telegram, cfg: BotConfig, store: Store, message: Dict):
        self.bot = bot
        self.cfg = cfg
        self.store = store
        self.message = message
        self.chat_id = message["chat"]["id"]
        self.user_id = (message.get("from") or {}).get("id")
        self.thread_id = message.get("message_thread_id") if message.get("is_topic_message") else None
        self._session: Optional[Dict] = None

    @property
    def session(self) -> Dict:
        if self._session is None:
            self._session = self.store.session(self.chat_id)
        return self._session

    def save(self) -> None:
        if self._session is not None:
            self.store.save_session(self.chat_id, self._session)

    def typing(self) -> None:
        self.bot.send_typing(self.chat_id, self.thread_id)

    def reply(self, *blocks: str) -> None:
        """Send HTML blocks, joined into as few messages as fit."""
        for text in fmt.messages(list(blocks)):
            if len(text) > MESSAGE_LIMIT:
                # Never expected; strip the markup and split rather than fail
                plain = re.sub(r"<[^>]+>", "", text)
                for piece in fmt.split_text(plain):
                    self.bot.send_message(self.chat_id, piece, html=False, thread_id=self.thread_id)
                continue
            self.bot.send_message(self.chat_id, text, thread_id=self.thread_id)

    def send_file(self, path: str, caption: str = "") -> None:
        self.bot.send_document(self.chat_id, path, caption, thread_id=self.thread_id)

    # -------------------------------------------------- the chat's last results

    @property
    def results(self) -> List[Dict]:
        results = self.session.get("results") or []
        if not results:
            raise UserError("No results yet. Search first, e.g. /search aspirin stroke")
        return results

    def pick(self, numbers: List[int]) -> List[Tuple[int, Dict]]:
        results = self.results
        bad = [n for n in numbers if not 1 <= n <= len(results)]
        if bad:
            raise UserError(f"No result {', '.join(map(str, bad))}: the last search has {len(results)}.")
        return [(n, results[n - 1]) for n in numbers]


# ---------------------------------------------------------------- parsing helpers

def tokens(text: str) -> List[str]:
    """Split like a shell. Phones turn quotes into curly ones and -- into a dash: undo that."""
    text = (text.replace("“", '"').replace("”", '"').replace("„", '"')
                .replace("‘", "'").replace("’", "'"))
    text = re.sub(r"(^|\s)[—–]", r"\1--", text)
    try:
        return shlex.split(text)
    except ValueError:
        raise UserError("Unbalanced quotes in the command.")


def numbers_arg(words: List[str], what: str = "a result number") -> List[int]:
    out = []
    for w in words:
        for part in w.split(","):
            part = part.strip()
            if not part:
                continue
            m = re.fullmatch(r"(\d+)-(\d+)", part)
            if m:
                a, b = int(m.group(1)), int(m.group(2))
                out.extend(range(min(a, b), max(a, b) + 1))
            elif part.isdigit():
                out.append(int(part))
            else:
                raise UserError(f"'{part}' is not {what}.")
    if not out:
        raise UserError(f"Give {what}, e.g. 3 or 1-5.")
    return out


def selection(ctx: Context, words: List[str]) -> List[Tuple[int, Dict]]:
    """Same selection syntax as -S: 1 3 5, 1-10, odd, even, first:N, last:N, included..."""
    results = ctx.results
    if not words or words == ["all"]:
        return list(enumerate(results, 1))
    from lixplore.commands import parse_selection
    words = [p for w in words for p in w.split(",") if p]
    if any(w.lower() in ("included", "excluded", "unsure") for w in words) and \
            not any(r.get("ai_screening") for r in results):
        raise UserError("'included', 'excluded' and 'unsure' need /screen first.")
    chosen = parse_selection(words, len(results), results)
    if not chosen:
        raise UserError("That selection matches no results.")
    return [(n, results[n - 1]) for n in chosen]


def parse_since(value: str) -> date:
    """30d, 2w, 6m, 1y or a date (YYYY-MM-DD / YYYY)."""
    value = value.strip().lower()
    m = re.fullmatch(r"(\d+)\s*([dwmy])", value)
    if m:
        n, unit = int(m.group(1)), m.group(2)
        days = n * {"d": 1, "w": 7, "m": 30, "y": 365}[unit]
        return date.today() - timedelta(days=days)
    m = re.fullmatch(r"(\d{4})(?:-(\d{1,2})(?:-(\d{1,2}))?)?", value)
    if m:
        return date(int(m.group(1)), int(m.group(2) or 1), int(m.group(3) or 1))
    raise UserError(f"--since takes 30d, 2w, 6m, 1y or a date, not '{value}'.")


def parse_sources_text(text: str) -> List[str]:
    """'PX', 'A', or 'pubmed,arxiv'."""
    text = text.strip()
    if text.upper() == "A" or text.lower() == "all":
        return list(ALL_SOURCES)
    if re.fullmatch(r"[PCJEXpcjex]+", text) and "," not in text and text.lower() not in SOURCE_NAMES:
        return list(dict.fromkeys(SOURCE_CODES[c] for c in text.upper()))
    out = []
    for part in re.split(r"[,\s]+", text.lower()):
        if not part:
            continue
        if part not in SOURCE_NAMES:
            raise UserError(f"Unknown source '{part}'. Use pubmed, europepmc, arxiv, crossref, "
                            "doaj, or letter codes like PEX.")
        out.append(SOURCE_NAMES[part])
    return list(dict.fromkeys(out))


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise UserError(message)


def search_parser() -> _Parser:
    p = _Parser(prog="/search", add_help=False)
    p.add_argument("words", nargs="*")
    p.add_argument("-q", "--query")
    p.add_argument("-s", "--sources")
    for flag, src in (("-P", "pubmed"), ("-C", "crossref"), ("-J", "doaj"), ("-E", "europepmc"), ("-x", "arxiv")):
        p.add_argument(flag, dest="src_flags", action="append_const", const=src)
    p.add_argument("-A", "--all", action="store_true")
    p.add_argument("-au", "--author")
    p.add_argument("-DOI", "--doi")
    p.add_argument("--api", dest="custom_api")
    p.add_argument("-m", "--max", "--max_results", dest="max_results", type=int)
    p.add_argument("-d", "--date", nargs=2, metavar=("FROM", "TO"))
    p.add_argument("--since")
    p.add_argument("--dedupe", choices=DEDUP_STRATEGIES)
    p.add_argument("--no-dedupe", action="store_true")
    p.add_argument("--dedup-threshold", type=float, default=0.85)
    p.add_argument("--dedup-keep", choices=["first", "most_complete", "prefer_doi"], default="most_complete")
    p.add_argument("--dedup-merge", action="store_true")
    p.add_argument("--sort", choices=SORT_ORDERS)
    p.add_argument("--enrich", dest="enrich")
    return p


def normalise_search_tokens(words: List[str]) -> List[str]:
    """CLI options whose argument is optional (-D [STRATEGY], --enrich [API...]) become
    explicit, so they cannot swallow a query word."""
    out, i = [], 0
    while i < len(words):
        w = words[i]
        nxt = words[i + 1] if i + 1 < len(words) else ""
        if w in ("-D", "--deduplicate"):
            if nxt in DEDUP_STRATEGIES:
                out.append(f"--dedupe={nxt}")
                i += 2
            else:
                out.append("--dedupe=auto")
                i += 1
            continue
        if w == "--enrich":
            apis = []
            i += 1
            while i < len(words) and words[i] in ENRICH_APIS:
                apis.append(words[i])
                i += 1
            out.append("--enrich=" + (",".join(apis) or "all"))
            continue
        out.append(w)
        i += 1
    return out


# ---------------------------------------------------------------- search

def _source_query(source: str, query: str, author: Optional[str]) -> str:
    if not author:
        return query
    if source == "pubmed":
        return f"{author}[Author]"
    if source == "europepmc":
        return f'AUTH:"{author}"'
    if source == "arxiv":
        return f'au:"{author}"'
    return author


def run_search(ctx: Context, text: str, forced_sources: Optional[List[str]] = None,
               mode: str = "query", plan: Optional[Dict] = None) -> None:
    from lixplore import dispatcher
    args = search_parser().parse_intermixed_args(normalise_search_tokens(tokens(text)))

    query = args.query or " ".join(args.words)
    author = args.author
    doi = args.doi
    if mode == "author":
        author, query = author or query, ""
    elif mode == "doi":
        doi, query = doi or query, ""
    if doi:
        query = doi.strip()
    per_source = (plan or {}).get("queries") or {}
    if not (query or author or per_source):
        raise UserError("What should I search for? e.g. /search semaglutide AND obesity")

    if forced_sources:
        sources = forced_sources
    elif args.all:
        sources = list(ALL_SOURCES)
    elif args.sources:
        sources = parse_sources_text(args.sources)
    elif args.src_flags:
        sources = list(dict.fromkeys(args.src_flags))
    elif per_source:
        sources = [s for s in per_source if s in ALL_SOURCES]
    else:
        sources = list(ctx.cfg.sources)
    if args.custom_api and not (forced_sources or args.all or args.sources or args.src_flags):
        sources = []  # --api alone searches only the custom API

    limit = args.max_results or ctx.cfg.max_results
    if not 1 <= limit <= MAX_RESULTS_CAP:
        raise UserError(f"-m must be between 1 and {MAX_RESULTS_CAP}.")
    since = parse_since(args.since) if args.since else None

    ctx.typing()
    results: List[Dict] = []
    counts: Dict[str, int] = {}
    failures: List[str] = []
    for source in sources:
        q = per_source.get(source) or _source_query(source, query, author)
        try:
            module = importlib.import_module(f"lixplore.sources.{source}")
            found = module.search(q, limit, since=since)
        except Exception as e:  # one failing source must not lose the others
            failures.append(f"{fmt.source_label(source)}: {e}")
            continue
        counts[source] = len(found)
        results.extend(found)
    if args.custom_api:
        from lixplore.utils import custom_apis
        try:
            found = custom_apis.call_custom_api(args.custom_api, per_source.get("crossref") or query or author, limit)
            counts[args.custom_api] = len(found)
            results.extend(found)
        except Exception as e:
            failures.append(f"{args.custom_api}: {e}")

    notes = []
    fetched = len(results)
    strategy = args.dedupe or ("auto" if ctx.cfg.dedupe and len(counts) > 1 else None)
    if strategy and not args.no_dedupe and len(results) > 1:
        results = dispatcher.deduplicate_advanced(results, strategy=strategy,
                                                  title_threshold=args.dedup_threshold,
                                                  keep_preference=args.dedup_keep,
                                                  merge_metadata=args.dedup_merge)
        if len(results) < fetched:
            notes.append(f"{fetched - len(results)} duplicate(s) removed")
    if args.date:
        before = len(results)
        results = dispatcher.filter_by_date(results, args.date)
        notes.append(f"{before - len(results)} outside {args.date[0]}–{args.date[1]} removed")
    if args.enrich:
        notes.append(_enrich(results, args.enrich.split(",")))
    if args.sort and args.sort != "relevant":
        from lixplore.commands import sort_results
        results = sort_results(results, args.sort)

    label = query if not author else f"author: {author}"
    if per_source and not query:
        label = (plan or {}).get("question") or "AI query"
    ctx._session = {"query": label, "sources": sources + ([args.custom_api] if args.custom_api else []),
                    "results": results, "page": 1, "counts": counts, "time": int(time.time())}
    ctx.save()
    try:
        dispatcher.save_to_history(label, ctx._session["sources"], len(results))
    except Exception:
        pass

    head = f"🔎 <b>{fmt.esc(label)}</b> — {len(results)} result{'s' if len(results) != 1 else ''}"
    if counts:
        head += "\n<i>" + fmt.esc(", ".join(f"{fmt.source_label(s)} {n}" for s, n in counts.items())) + "</i>"
    if since:
        head += f"\n<i>published since {since}</i>"
    if notes:
        head += "\n<i>" + fmt.esc("; ".join(n for n in notes if n)) + "</i>"
    blocks = [head]
    if failures:
        blocks.append("⚠️ " + fmt.esc("; ".join(failures)))
    if not results:
        ctx.reply(*blocks, "Nothing found. Try other words, more sources (-s A) or a longer window.")
        return
    ctx.reply(*blocks, *page_blocks(ctx, 1))


def page_blocks(ctx: Context, page: int) -> List[str]:
    results = ctx.results
    size = ctx.cfg.page_size
    pages = max(1, (len(results) + size - 1) // size)
    page = max(1, min(page, pages))
    ctx.session["page"] = page
    ctx.save()
    from lixplore.utils.annotations import AnnotationManager
    manager = AnnotationManager()
    start = (page - 1) * size
    blocks = []
    for n, article in enumerate(results[start:start + size], start + 1):
        blocks.append(fmt.result_line(n, article, manager.get_annotation_for_article(article)))
    footer = f"<i>Page {page}/{pages}.</i> "
    footer += ("/more · " if page < pages else "") + "/abstract N · /show N · /export csv · /cite apa · /help"
    blocks.append(footer)
    return blocks


def _enrich(results: List[Dict], apis: List[str]) -> str:
    from lixplore.utils.enrichment import enrich_results
    if len(results) > MAX_ENRICH:
        head = enrich_results(results[:MAX_ENRICH], apis, show_progress=False)
        results[:MAX_ENRICH] = head
        return f"metadata filled for the first {MAX_ENRICH} (enrichment is slow)"
    results[:] = enrich_results(results, apis, show_progress=False)
    return "metadata filled from " + ", ".join(apis)


# ---------------------------------------------------------------- command handlers

def cmd_search(ctx, text):
    run_search(ctx, text)


def _source_cmd(source):
    def handler(ctx, text):
        run_search(ctx, text, forced_sources=list(ALL_SOURCES) if source == "all" else [source])
    return handler


def cmd_author(ctx, text):
    run_search(ctx, text, mode="author")


def cmd_doi(ctx, text):
    run_search(ctx, text, mode="doi")


def cmd_more(ctx, text):
    ctx.reply(*page_blocks(ctx, int(ctx.session.get("page") or 1) + 1))


def cmd_prev(ctx, text):
    ctx.reply(*page_blocks(ctx, int(ctx.session.get("page") or 1) - 1))


def cmd_page(ctx, text):
    ctx.reply(*page_blocks(ctx, numbers_arg(tokens(text), "a page number")[0]))


def cmd_results(ctx, text):
    ctx.reply(*page_blocks(ctx, int(ctx.session.get("page") or 1)))


def cmd_abstract(ctx, text):
    words = tokens(text)
    if words:
        picked = ctx.pick(numbers_arg(words))
    else:  # the page on screen
        size = ctx.cfg.page_size
        start = (int(ctx.session.get("page") or 1) - 1) * size
        picked = list(enumerate(ctx.results[start:start + size], start + 1))
    blocks = []
    for n, a in picked:
        blocks += fmt.abstract(n, a)
    ctx.reply(*blocks)


def cmd_show(ctx, text):
    blocks = []
    for n, a in ctx.pick(numbers_arg(tokens(text))):
        blocks += fmt.record(n, a)
    ctx.reply(*blocks)


def cmd_sort(ctx, text):
    order = (text.strip().lower() or "newest")
    if order not in SORT_ORDERS:
        raise UserError(f"Sort by one of: {', '.join(SORT_ORDERS)}.")
    from lixplore.commands import sort_results
    ctx.session["results"] = sort_results(ctx.results, order)
    ctx.reply(f"Sorted by {order}.", *page_blocks(ctx, 1))


def cmd_filter(ctx, text):
    words = tokens(text)
    if len(words) == 1:
        words = words * 2  # one year: that year only
    if len(words) != 2:
        raise UserError("Give a date range: /filter 2020 2024 or /filter 2020-01-01 2024-12-31")
    from lixplore import dispatcher
    before = len(ctx.results)
    ctx.session["results"] = dispatcher.filter_by_date(ctx.results, words)
    removed = before - len(ctx.session["results"])
    if not ctx.session["results"]:
        ctx.save()
        ctx.reply(f"All {before} results were outside {words[0]}–{words[1]}. Search again.")
        return
    ctx.reply(f"{removed} result(s) outside {fmt.esc(words[0])}–{fmt.esc(words[1])} removed.", *page_blocks(ctx, 1))


def cmd_dedupe(ctx, text):
    strategy = text.strip().lower() or "auto"
    if strategy not in DEDUP_STRATEGIES:
        raise UserError(f"Strategy: {', '.join(DEDUP_STRATEGIES)}.")
    from lixplore import dispatcher
    before = len(ctx.results)
    ctx.session["results"] = dispatcher.deduplicate_advanced(ctx.results, strategy=strategy)
    ctx.reply(f"{before - len(ctx.session['results'])} duplicate(s) removed ({strategy}).", *page_blocks(ctx, 1))


def cmd_enrich(ctx, text):
    apis = [w.lower() for w in tokens(text)] or ["all"]
    bad = [a for a in apis if a not in ENRICH_APIS]
    if bad:
        raise UserError(f"Enrich from: {', '.join(ENRICH_APIS)}.")
    ctx.typing()
    note = _enrich(ctx.results, apis)
    ctx.reply(fmt.esc(note[0].upper() + note[1:]) + ".", *page_blocks(ctx, int(ctx.session.get("page") or 1)))


def cmd_stats(ctx, text):
    words = tokens(text)
    top = numbers_arg(words, "a number")[0] if words else 10
    from lixplore.utils.statistics import generate_statistics_report
    ctx.reply(*fmt.pre(generate_statistics_report(ctx.results, top_n=top)))


def _export_settings(words: List[str]) -> Tuple[List[str], argparse.Namespace]:
    p = _Parser(prog="/export", add_help=False)
    p.add_argument("formats")
    p.add_argument("select", nargs="*")
    p.add_argument("--fields")
    p.add_argument("--zip", action="store_true")
    p.add_argument("--template")
    p.add_argument("--profile")
    return words, p.parse_intermixed_args(words)


def _apply_template_profile(opts) -> None:
    """--template / --profile fill in what the command left out, as in the CLI."""
    from types import SimpleNamespace
    ns = SimpleNamespace(export=opts.formats, export_fields=opts.fields.split(",") if opts.fields else None,
                         citations=None, sort="relevant", deduplicate=None, enrich=None, zip=opts.zip,
                         dedup_threshold=0.85, dedup_keep="most_complete", dedup_merge=False)
    if opts.template:
        from lixplore.utils import template_engine
        template = template_engine.load_template(opts.template)
        if not template:
            raise UserError(f"No template '{opts.template}'. See /templates.")
        template_engine.apply_template_to_args(ns, template)
    if opts.profile:
        from lixplore.utils import profiles
        profile = profiles.load_profile(opts.profile)
        if not profile:
            raise UserError(f"No profile '{opts.profile}'. See /profiles.")
        profiles.apply_profile_to_args(ns, profile)
    opts.formats = ns.export
    opts.fields = ns.export_fields
    opts.zip = bool(ns.zip)
    opts.citations = ns.citations
    opts.sort = ns.sort


def cmd_export(ctx, text):
    words = tokens(text)
    if not words:
        raise UserError("Give a format: /export csv (also xlsx, json, bibtex, ris, enw, endnote, xml; "
                        "several with commas), then optionally a selection like first:10.")
    if words[0].startswith("--"):
        words.insert(0, "")  # /export --profile mine
    _, opts = _export_settings(words)
    _apply_template_profile(opts)
    if not opts.formats:
        raise UserError("Give a format, or a template/profile that sets one.")
    formats = [f.strip().lower() for f in opts.formats.split(",") if f.strip()]
    bad = [f for f in formats if f not in EXPORT_FORMATS]
    if bad:
        raise UserError(f"Unknown format {', '.join(bad)}. Formats: {', '.join(EXPORT_FORMATS)}.")
    articles = [a for _, a in selection(ctx, opts.select)]
    if opts.sort and opts.sort != "relevant":
        from lixplore.commands import sort_results
        articles = sort_results(articles, opts.sort)
    from lixplore.utils.export import compress_export, export_results, export_to_citations
    ctx.typing()
    with tempfile.TemporaryDirectory(prefix="lixplore-bot-") as folder:
        stamp = time.strftime("%Y%m%d_%H%M%S")
        paths = []
        for f in formats:
            path = export_results(articles, f, os.path.join(folder, f"lixplore_{stamp}.{EXPORT_EXT[f]}"), opts.fields)
            if path:
                paths.append(compress_export(path) if opts.zip else path)
        if opts.citations:
            path = export_to_citations(articles, opts.citations, os.path.join(folder, f"citations_{opts.citations}_{stamp}.txt"))
            if path:
                paths.append(path)
        for path in paths:
            ctx.send_file(path, f"{len(articles)} article(s) · {fmt.esc(ctx.session.get('query') or '')}")
        if not paths:
            ctx.reply("Nothing was exported.")


def cmd_cite(ctx, text):
    words = tokens(text)
    style = words[0].lower() if words and words[0].lower() in CITATION_STYLES else "apa"
    if words and words[0].lower() in CITATION_STYLES:
        words = words[1:]
    as_file = "--file" in words
    words = [w for w in words if w != "--file"]
    picked = selection(ctx, words)
    from lixplore.utils.citations import format_citations
    citations = format_citations([a for _, a in picked], style)
    if as_file or len(citations) > 30:
        with tempfile.TemporaryDirectory(prefix="lixplore-bot-") as folder:
            path = os.path.join(folder, f"citations_{style}_{time.strftime('%Y%m%d_%H%M%S')}.txt")
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n\n".join(citations) + "\n")
            ctx.send_file(path, f"{len(citations)} {style.upper()} citation(s)")
        return
    # The formatters mark italics with *asterisks*; Telegram shows <i>
    italic = lambda c: re.sub(r"\*([^*]+)\*", r"<i>\1</i>", fmt.esc(c))
    ctx.reply(f"<b>{style.upper()}</b>", *[f"[{n}] {italic(c)}" for (n, _), c in zip(picked, citations)])


def cmd_pdf(ctx, text):
    from lixplore.utils.pdf_downloader import get_pdf_link
    ctx.typing()
    blocks = []
    for n, a in ctx.pick(numbers_arg(tokens(text))):
        url = get_pdf_link(a)
        title = fmt.esc((a.get("title") or "Untitled")[:120])
        blocks.append(f'{n}. <a href="{fmt.attr(url)}">Free PDF</a> — {title}' if url
                      else f"{n}. No free PDF found — {title}")
    ctx.reply(*blocks)


def cmd_getpdf(ctx, text):
    numbers = numbers_arg(tokens(text))
    if len(numbers) > MAX_PDFS:
        raise UserError(f"At most {MAX_PDFS} PDFs per command.")
    from lixplore.utils.pdf_downloader import download_article_pdf
    for n, a in ctx.pick(numbers):
        ctx.typing()
        # Open-access routes only (PMC, arXiv, Unpaywall); never Sci-Hub from the bot
        ok, result = download_article_pdf(a, use_scihub=False)
        if ok and os.path.isfile(result):
            try:
                ctx.send_file(result, f"{n}. {fmt.esc((a.get('title') or '')[:200])}")
            except TelegramError as e:
                ctx.reply(f"{n}. {fmt.esc(e)}")
        else:
            ctx.reply(f"{n}. No free PDF could be downloaded ({fmt.esc(result)}).")


def cmd_zotero(ctx, text):
    words = tokens(text)
    collection = None
    if "--collection" in words:
        i = words.index("--collection")
        if i + 1 >= len(words):
            raise UserError("--collection needs a key; see /collections.")
        collection = words[i + 1]
        words = words[:i] + words[i + 2:]
    from lixplore.utils.reference_managers import add_to_zotero, load_config
    if not load_config().get("zotero"):
        raise UserError("Zotero is not set up. Run lixplore --configure-zotero KEY USER_ID, "
                        "or set ZOTERO_API_KEY and ZOTERO_USER_ID.")
    picked = selection(ctx, words)
    ctx.typing()
    result = add_to_zotero([a for _, a in picked], collection)
    msg = f"Zotero: {result.get('success', 0)} added, {result.get('failed', 0)} failed."
    if result.get("error"):
        msg += f"\n{fmt.esc(result['error'])}"
    ctx.reply(msg)


def cmd_collections(ctx, text):
    from lixplore.utils.reference_managers import load_config, show_zotero_collections
    if not load_config().get("zotero"):
        raise UserError("Zotero is not set up (lixplore --configure-zotero, or ZOTERO_API_KEY and ZOTERO_USER_ID).")
    cols = show_zotero_collections() or []
    if not cols:
        ctx.reply("No collections found.")
        return
    ctx.reply("<b>Zotero collections</b>", *[f"<code>{fmt.esc(c.get('key'))}</code> {fmt.esc((c.get('data') or {}).get('name') or c.get('name'))}"
                for c in cols])


# ---------------------------------------------------------------- annotations

def _annotate(ctx, text: str, field: str) -> None:
    words = tokens(text)
    if len(words) < 2:
        raise UserError({
            "rating": "Usage: /rate N 1-5", "tags": "Usage: /tag N tag1,tag2",
            "comment": "Usage: /note N your note", "read_status": "Usage: /mark N unread|reading|read",
            "priority": "Usage: /priority N low|medium|high"}[field])
    numbers = numbers_arg([words[0]])
    value = " ".join(words[1:])
    kwargs = {}
    if field == "rating":
        if value not in ("1", "2", "3", "4", "5"):
            raise UserError("Rating must be 1-5.")
        kwargs["rating"] = int(value)
    elif field == "tags":
        kwargs["tags"] = [t.strip().lstrip("#") for t in re.split(r"[,\s]+", value) if t.strip()]
    elif field == "comment":
        kwargs["comment"] = value
    elif field == "read_status":
        if value.lower() not in ("unread", "reading", "read"):
            raise UserError("Status: unread, reading or read.")
        kwargs["read_status"] = value.lower()
    elif field == "priority":
        if value.lower() not in ("low", "medium", "high"):
            raise UserError("Priority: low, medium or high.")
        kwargs["priority"] = value.lower()
    from lixplore.utils.annotations import AnnotationManager
    manager = AnnotationManager()
    for n, a in ctx.pick(numbers):
        manager.annotate(a, **kwargs)
    ctx.reply(f"Saved for result {', '.join(map(str, numbers))}.")


def cmd_rate(ctx, text):
    _annotate(ctx, text, "rating")


def cmd_tag(ctx, text):
    _annotate(ctx, text, "tags")


def cmd_note(ctx, text):
    _annotate(ctx, text, "comment")


def cmd_mark(ctx, text):
    _annotate(ctx, text, "read_status")


def cmd_priority(ctx, text):
    _annotate(ctx, text, "priority")


def _annotation_text(annotation: Dict) -> str:
    lines = []
    if annotation.get("rating"):
        lines.append(f"Rating: {'★' * int(annotation['rating'])} ({annotation['rating']}/5)")
    lines.append(f"Status: {annotation.get('read_status', 'unread')} · Priority: {annotation.get('priority', 'medium')}")
    if annotation.get("tags"):
        lines.append("Tags: " + ", ".join(annotation["tags"]))
    for c in annotation.get("comments", []):
        when = str(c.get("timestamp", ""))[:10]
        lines.append(f"• {c.get('text', '')}" + (f" ({when})" if when else ""))
    return fmt.esc("\n".join(lines))


def cmd_annotation(ctx, text):
    from lixplore.utils.annotations import AnnotationManager
    manager = AnnotationManager()
    blocks = []
    for n, a in ctx.pick(numbers_arg(tokens(text))):
        ann = manager.get_annotation_for_article(a)
        title = fmt.esc((a.get("title") or "")[:150])
        blocks.append(f"<b>{n}. {title}</b>\n" + (_annotation_text(ann) if ann else "No annotation."))
    ctx.reply(*blocks)


def cmd_unannotate(ctx, text):
    from lixplore.utils.annotations import AnnotationManager
    manager = AnnotationManager()
    done = []
    for n, a in ctx.pick(numbers_arg(tokens(text))):
        if manager.remove_annotation(manager._get_article_id(a)):
            done.append(str(n))
    ctx.reply(f"Deleted the annotation of {', '.join(done)}." if done else "Nothing to delete.")


def _library_blocks(items: List[Dict], title: str) -> List[str]:
    if not items:
        return [f"{title}: nothing found."]
    blocks = [f"<b>{title} ({len(items)})</b>"]
    for i, item in enumerate(items[:50], 1):
        ann = item.get("annotation", item)
        info = ann.get("article_info", {})
        url = info.get("url") or (f"https://doi.org/{info['doi']}" if info.get("doi") else "")
        t = fmt.esc(info.get("title") or "No title")
        line = f"{i}. " + (f'<a href="{fmt.attr(url)}">{t}</a>' if url else t)
        bits = []
        if ann.get("rating"):
            bits.append("★" * int(ann["rating"]))
        bits.append(ann.get("read_status", "unread"))
        if ann.get("priority") and ann.get("priority") != "medium":
            bits.append(f"{ann['priority']} priority")
        if ann.get("tags"):
            bits.append("#" + " #".join(ann["tags"][:5]))
        line += f"\n    <i>{fmt.esc(' · '.join(bits))}</i>"
        blocks.append(line)
    if len(items) > 50:
        blocks.append(f"<i>…and {len(items) - 50} more. Use /libexport for all.</i>")
    return blocks


def cmd_library(ctx, text):
    """/library min_rating=4,priority=high,tag=methods (same keys as --filter-annotations)."""
    from lixplore.utils.annotations import AnnotationManager
    filters = {}
    for item in re.split(r"[,\s]+", text.strip()):
        if not item:
            continue
        if "=" not in item:
            raise UserError("Filters look like key=value: min_rating, max_rating, read_status, priority, tag.")
        key, value = (x.strip() for x in item.split("=", 1))
        if key in ("min_rating", "max_rating"):
            if not value.isdigit():
                raise UserError(f"{key} must be 1-5.")
            filters[key] = int(value)
        elif key in ("read_status", "priority"):
            filters[key] = value
        elif key == "tag":
            filters["tags"] = [value]
        else:
            raise UserError(f"Unknown filter '{key}'. Keys: min_rating, max_rating, read_status, priority, tag.")
    ctx.reply(*_library_blocks(AnnotationManager().list_all(filters or None), "Library"))


def cmd_libsearch(ctx, text):
    if not text.strip():
        raise UserError("Usage: /libsearch words in titles, notes or tags")
    from lixplore.utils.annotations import AnnotationManager
    ctx.reply(*_library_blocks(AnnotationManager().search_annotations(text.strip()), "Matches"))


def cmd_libexport(ctx, text):
    kind = (text.strip().lower() or "markdown")
    kind = {"md": "markdown"}.get(kind, kind)
    if kind not in ("markdown", "json", "csv"):
        raise UserError("Format: markdown, json or csv.")
    from lixplore.utils.annotations import AnnotationManager
    ext = "md" if kind == "markdown" else kind
    with tempfile.TemporaryDirectory(prefix="lixplore-bot-") as folder:
        path = AnnotationManager().export_annotations(kind, os.path.join(folder, f"lixplore_annotations.{ext}"))
        if path and os.path.isfile(path):
            ctx.send_file(path, "Your annotations")
        else:
            ctx.reply("No annotations to export.")


def cmd_libstats(ctx, text):
    from lixplore.utils.annotations import AnnotationManager
    s = AnnotationManager().get_statistics()
    lines = [f"Annotated papers: {s.get('total', 0)}"]
    for key, label in (("by_rating", "Ratings"), ("by_status", "Status"), ("by_priority", "Priority")):
        if s.get(key):
            lines.append(f"{label}: " + ", ".join(f"{k}: {v}" for k, v in s[key].items()))
    lines.append(f"Notes: {s.get('total_comments', 0)} · Tags used: {s.get('total_tags', 0)}")
    if s.get("unique_tags"):
        lines.append("Tags: " + ", ".join(s["unique_tags"][:30]))
    ctx.reply(fmt.esc("\n".join(lines)))


# ---------------------------------------------------------------- AI

def _ai_session():
    from lixplore.ai.core import Session
    from lixplore.ai.providers import resolve
    return Session(resolve())


def _ai_error(e: Exception) -> UserError:
    return UserError(f"AI: {e}")


def cmd_ai(ctx, text):
    from lixplore.ai import config as ai_config
    from lixplore.ai.providers import AIError
    try:
        provider = _ai_session().provider
    except AIError as e:
        ctx.reply(fmt.esc(f"AI is not set up: {e}"))
        return
    key, where = ai_config.get_key(provider.name)
    ctx.reply(fmt.esc(f"AI provider: {provider.label}\nKey: {ai_config.mask(key)} ({where})\n"
                      "Commands: /aiquery /screen /rank /tldr /summary /ask"))


def cmd_aiquery(ctx, text):
    from lixplore.ai.providers import AIError
    from lixplore.ai.review import build_queries
    words = tokens(text)
    sources = list(ctx.cfg.sources)
    if "-s" in words:
        i = words.index("-s")
        if i + 1 >= len(words):
            raise UserError("-s needs source codes, e.g. -s PE")
        sources = parse_sources_text(words[i + 1])
        words = words[:i] + words[i + 2:]
    question = " ".join(words).strip()
    if not question:
        raise UserError("Usage: /aiquery your review question [-s PE]")
    ctx.typing()
    try:
        plan = build_queries(_ai_session(), question, sources)
    except AIError as e:
        raise _ai_error(e)
    plan["question"] = question
    ctx.session["plan"] = plan
    ctx.save()
    blocks = [f"<b>Review question:</b> {fmt.esc(question)}"]
    pico = plan.get("pico") or {}
    if any(pico.values()):
        blocks.append("<b>PICO</b>\n" + fmt.esc("\n".join(f"{k}: {v}" for k, v in pico.items() if v)))
    for source, q in plan["queries"].items():
        blocks.append(f"<b>{fmt.esc(fmt.source_label(source))}</b>\n<code>{fmt.esc(q)}</code>")
    if plan.get("notes"):
        blocks.append(f"<i>{fmt.esc(plan['notes'])}</i>")
    blocks.append("Send /run to search with these queries (add -m 50 for more), or copy one into /search to edit it.")
    ctx.reply(*blocks)


def cmd_run(ctx, text):
    plan = ctx.session.get("plan")
    if not plan:
        raise UserError("No AI query plan. Start with /aiquery your review question.")
    run_search(ctx, text, plan=plan)


def cmd_screen(ctx, text):
    criteria = text.strip()
    if not criteria:
        raise UserError("Usage: /screen Include: adults, RCTs. Exclude: animal studies, reviews.")
    from lixplore.ai.providers import AIError
    from lixplore.ai.review import apply_screening, screen
    results = ctx.results
    ctx.typing()
    try:
        session = _ai_session()
        decisions = screen(session, results, criteria)
    except AIError as e:
        raise _ai_error(e)
    apply_screening(results, decisions, session.provider.label)
    ctx.save()
    groups = {"include": [], "unsure": [], "exclude": []}
    for n in sorted(decisions):
        groups.setdefault(decisions[n]["decision"], []).append(n)
    blocks = ["<b>AI screening</b> " + fmt.esc(f"({session.provider.label})") + "\n" +
              fmt.esc(f"include {len(groups['include'])} · unsure {len(groups['unsure'])} · "
                      f"exclude {len(groups['exclude'])}")]
    for decision in ("include", "unsure", "exclude"):
        for n in groups[decision]:
            d = decisions[n]
            title = (results[n - 1].get("title") or "")[:100]
            blocks.append(f"<b>{n}. {decision}</b> {fmt.esc(title)}\n    <i>{fmt.esc(d['reason'])}</i>")
    blocks.append("<i>AI-generated: check before use. Saved as annotations (tags ai:include …). "
                  "Next: /export xlsx included · /summary</i>")
    ctx.reply(*blocks)


def cmd_rank(ctx, text):
    from lixplore.ai.providers import AIError
    from lixplore.ai.review import rank
    question = text.strip() or (ctx.session.get("plan") or {}).get("question") or ctx.session.get("query")
    results = ctx.results
    ctx.typing()
    try:
        order = rank(_ai_session(), results, question)
    except AIError as e:
        raise _ai_error(e)
    ctx.session["results"] = [results[n - 1] for n in order]
    ctx.reply(f"Ranked by relevance to: <i>{fmt.esc(question)}</i>", *page_blocks(ctx, 1))


def cmd_tldr(ctx, text):
    from lixplore.ai.providers import AIError
    from lixplore.ai.review import tldr
    words = tokens(text)
    if words:
        picked = selection(ctx, words)
    else:  # the page on screen: TL;DRs for hundreds of results are rarely wanted
        size = ctx.cfg.page_size
        start = (int(ctx.session.get("page") or 1) - 1) * size
        picked = list(enumerate(ctx.results[start:start + size], start + 1))
    ctx.typing()
    articles = [a for _, a in picked]
    try:
        tldr(_ai_session(), articles)
    except AIError as e:
        raise _ai_error(e)
    ctx.save()
    blocks = [f"<b>{n}.</b> {fmt.esc(a.get('ai_tldr') or '—')}" for n, a in picked]
    ctx.reply("<b>AI TL;DR</b>", *blocks, "<i>AI-generated: check before use.</i>")


def _report(ctx, kind: str, question: str) -> None:
    from lixplore.ai.providers import AIError
    from lixplore.ai.review import _write_report, ask, evidence_summary
    results = ctx.results
    numbers = None
    if kind == "summary" and any(r.get("ai_screening") for r in results):
        numbers = [i for i, r in enumerate(results, 1) if r.get("ai_screening") in ("include", "unsure")]
        if not numbers:
            raise UserError("No article was screened in; nothing to summarise.")
    ctx.typing()
    try:
        session = _ai_session()
        body = (evidence_summary(session, results, question, numbers) if kind == "summary"
                else ask(session, results, question))
    except AIError as e:
        raise _ai_error(e)
    head = f"<b>AI {kind}</b>" + (f" — <i>{fmt.esc(question)}</i>" if question else "")
    ctx.reply(head, *fmt.escaped_pieces(body or "No answer."),
              "<i>AI-generated: check against the articles. Numbers refer to /results.</i>")
    try:  # the Markdown report with the cited articles, as in exports/ai/
        path = _write_report(kind, question, body or "", session.provider.label, results)
        ctx.send_file(path, f"AI {kind} with the cited articles")
    except Exception:
        pass


def cmd_summary(ctx, text):
    _report(ctx, "summary", text.strip())


def cmd_ask(ctx, text):
    if not text.strip():
        raise UserError("Usage: /ask your question about the results")
    _report(ctx, "answer", text.strip())


# ---------------------------------------------------------------- alerts

def _alerts_config():
    from lixplore.alerts.config import ConfigError, load_config
    try:
        return load_config(require_queries=False)
    except ConfigError as e:
        raise UserError(f"Alerts configuration: {e}")


def cmd_alerts(ctx, text):
    cfg = _alerts_config()
    subs = {s["name"].lower() for s in ctx.store.subscriptions()}
    if not cfg.alerts:
        ctx.reply("No alert searches yet. Add one: /subscribe GLP-1 | semaglutide AND obesity | PE")
        return
    blocks = [f"<b>Alert searches ({len(cfg.alerts)})</b>"]
    for a in cfg.alerts:
        origin = " (added here)" if a.name.lower() in subs else ""
        name = "" if a.name == a.query else f"<b>{fmt.esc(a.name)}</b>: "
        blocks.append(f"• {name}{fmt.esc(a.query)} <i>[{fmt.esc(', '.join(a.sources))}]{origin}</i>")
    blocks.append("<i>/subscribe adds, /unsubscribe NAME removes one added here, /digest previews.</i>")
    ctx.reply(*blocks)


def cmd_subscribe(ctx, text):
    parts = [p.strip() for p in text.split("|")]
    if not parts[0]:
        raise UserError("Usage: /subscribe name | query | sources  (or just /subscribe query)")
    if len(parts) == 1:
        name = query = parts[0]
        sources = []
    elif len(parts) in (2, 3):
        name, query = parts[0], parts[1]
        sources = parse_sources_text(parts[2]) if len(parts) == 3 and parts[2] else []
    else:
        raise UserError("Too many '|'. Use: name | query | sources")
    if not query:
        raise UserError("The query is empty.")
    new = ctx.store.add_subscription(name, query, sources)
    where = ("the next scheduled digest" if os.environ.get("GITHUB_ACTIONS")
             else "the next `lixplore --alerts run`")
    ctx.reply(f"{'Added' if new else 'Updated'} alert <b>{fmt.esc(name)}</b>: {fmt.esc(query)}"
              + (f" [{fmt.esc(', '.join(sources))}]" if sources else "")
              + f"\nNew papers arrive with {fmt.esc(where)}.")


def cmd_unsubscribe(ctx, text):
    name = text.strip()
    if not name:
        raise UserError("Usage: /unsubscribe NAME (see /alerts)")
    removed = ctx.store.remove_subscription(name)
    if removed:
        ctx.reply(f"Removed alert <b>{fmt.esc(removed['name'])}</b>.")
    else:
        ctx.reply("No alert with that name was added from the bot. Searches in LIXPLORE_QUERIES "
                  "are changed where they are set (.env or the GitHub variable).")


def cmd_digest(ctx, text):
    """Preview: papers new since the last digest. Sends nothing elsewhere and records nothing."""
    from lixplore.alerts import render
    from lixplore.alerts.runner import fetch
    from lixplore.alerts.state import SeenState
    cfg = _alerts_config()
    if not cfg.alerts:
        raise UserError("No alert searches. Add one with /subscribe.")
    words = tokens(text)
    if words:
        cfg.lookback_days = max(1, min(365, numbers_arg(words, "a number of days")[0]))
    ctx.typing()
    results, failures, all_new = fetch(cfg, SeenState(cfg.state_file))
    for text_part in render.messages(results, failures, "html", 4000):
        ctx.bot.send_message(ctx.chat_id, text_part, thread_id=ctx.thread_id)
    if all_new:
        ctx._session = {"query": "alert digest preview", "sources": [], "results": all_new, "page": 1,
                        "time": int(time.time())}
        ctx.save()
        ctx.reply(f"<i>Preview of the last {cfg.lookback_days} day(s); nothing was recorded. "
                  "These papers are now your results: /export, /cite and /abstract work on them.</i>")


# ---------------------------------------------------------------- misc

def cmd_history(ctx, text):
    import json
    from lixplore.dispatcher import HISTORY_FILE
    try:
        with open(HISTORY_FILE, encoding="utf-8") as f:
            history = json.load(f)
    except (OSError, ValueError):
        history = []
    if not history:
        ctx.reply("No searches yet.")
        return
    blocks = ["<b>Recent searches</b>"]
    for h in history[:15]:
        when = str(h.get("timestamp", ""))[:16].replace("T", " ")
        blocks.append(f"• {fmt.esc(h.get('query'))} <i>({fmt.esc(', '.join(h.get('sources') or []))}; "
                      f"{h.get('result_count', 0)} results; {when})</i>")
    ctx.reply(*blocks)


def cmd_templates(ctx, text):
    from lixplore.utils import profiles, template_engine
    t = template_engine.list_templates() or []
    p = profiles.list_profiles() or []
    ctx.reply("<b>Templates</b> (/export bibtex --template NAME)\n" + fmt.esc(", ".join(t) or "none"),
              "<b>Profiles</b> (/export --profile NAME)\n" + fmt.esc(", ".join(p) or "none"))


def cmd_apis(ctx, text):
    from lixplore.utils import custom_apis
    names = custom_apis.list_custom_apis() or []
    ctx.reply("<b>Custom APIs</b> (/search --api NAME query)\n" + fmt.esc(", ".join(names) or "none configured"))


def cmd_status(ctx, text):
    from lixplore import __version__
    lines = [f"Lixplore {__version__}",
             f"Default sources: {', '.join(ctx.cfg.sources)}",
             f"Results per source: {ctx.cfg.max_results} (max {MAX_RESULTS_CAP} with -m)",
             f"Deduplicate across sources: {'yes' if ctx.cfg.dedupe else 'no'}",
             f"Running on: {'GitHub Actions' if os.environ.get('GITHUB_ACTIONS') else 'this computer'}"]
    try:
        lines.append(f"Alert searches: {len(_alerts_config().alerts)}")
    except UserError:
        pass
    try:
        lines.append(f"AI: {_ai_session().provider.label}")
    except Exception:
        lines.append("AI: not set up")
    if ctx.session.get("results"):
        lines.append(f"Last search: {ctx.session.get('query')} ({len(ctx.session['results'])} results)")
    ctx.reply(fmt.esc("\n".join(lines)))


def cmd_myid(ctx, text):
    ctx.reply(f"Chat ID: <code>{ctx.chat_id}</code>\nYour user ID: <code>{ctx.user_id}</code>")


HELP = """<b>Lixplore bot</b> — search papers from Telegram.

<b>Search</b>
/search QUERY [options] — default sources
/pubmed /europepmc /arxiv /crossref /doaj /all QUERY
/author NAME · /doi DOI
Options as in the CLI: <code>-s PEX</code> sources, <code>-m 20</code> per source, <code>--since 30d</code>, <code>-d 2020 2024</code>, <code>-D [strategy]</code>, <code>--no-dedupe</code>, <code>--sort newest</code>, <code>--enrich</code>, <code>--api NAME</code>, <code>-au NAME</code>
Boolean: <code>(cancer OR tumor) AND "gene therapy" NOT mice</code>

<b>Results</b>
/more /prev /page N /results
/abstract [N…] · /show N — all fields
/sort newest|oldest|journal|author|relevant
/filter 2020 2024 · /dedupe [strategy] · /enrich
/stats [top] — trends, journals, authors

<b>Output</b>
/export csv,ris [selection] [--fields title,doi] [--zip] [--template nature] [--profile NAME]
/cite apa|mla|chicago|ieee [selection] [--file]
/pdf N… — free PDF links · /getpdf N… — send the PDFs
/zotero [selection] [--collection KEY] · /collections
Selection: <code>1 3 5</code>, <code>1-10</code>, <code>first:10</code>, <code>last:5</code>, <code>odd</code>, <code>even</code>, <code>included</code>

<b>Annotations</b>
/rate N 1-5 · /tag N a,b · /note N text
/mark N unread|reading|read · /priority N low|medium|high
/annotation N · /unannotate N
/library [min_rating=4,tag=x] · /libsearch TEXT · /libexport md|json|csv · /libstats

<b>AI</b> (when set up with lixplore --ai)
/aiquery QUESTION [-s PE] then /run · /screen CRITERIA · /rank [question]
/tldr [selection] · /summary [question] · /ask QUESTION · /ai

<b>Alerts</b>
/alerts · /subscribe name | query | sources · /unsubscribe NAME · /digest [days]

<b>Other</b>
/history · /templates · /apis · /status · /myid · /help"""


def cmd_help(ctx, text):
    ctx.reply(HELP)


def cmd_start(ctx, text):
    ctx.reply("Hi! Send /search followed by what you are looking for, e.g.\n"
              "<code>/search semaglutide AND obesity -m 20 --since 1y</code>\n\nAll commands: /help")


# name -> (handler, menu description or None to keep it out of the menu)
COMMANDS: Dict[str, Tuple[Callable, Optional[str]]] = {
    "search": (cmd_search, "Search the default sources"),
    "pubmed": (_source_cmd("pubmed"), "Search PubMed"),
    "europepmc": (_source_cmd("europepmc"), "Search Europe PMC"),
    "arxiv": (_source_cmd("arxiv"), "Search arXiv"),
    "crossref": (_source_cmd("crossref"), "Search Crossref"),
    "doaj": (_source_cmd("doaj"), "Search DOAJ"),
    "all": (_source_cmd("all"), "Search all five sources"),
    "author": (cmd_author, "Search by author"),
    "doi": (cmd_doi, "Look up a DOI"),
    "more": (cmd_more, "Next page of results"),
    "prev": (cmd_prev, None),
    "page": (cmd_page, None),
    "results": (cmd_results, None),
    "abstract": (cmd_abstract, "Abstracts: /abstract 3"),
    "show": (cmd_show, "All fields of a result"),
    "sort": (cmd_sort, "Sort: newest, oldest, journal, author"),
    "filter": (cmd_filter, "Keep a year range"),
    "dedupe": (cmd_dedupe, None),
    "enrich": (cmd_enrich, None),
    "stats": (cmd_stats, "Statistics of the results"),
    "export": (cmd_export, "Export: /export csv first:10"),
    "cite": (cmd_cite, "Citations: /cite apa"),
    "pdf": (cmd_pdf, "Free PDF links"),
    "getpdf": (cmd_getpdf, "Send free PDFs as files"),
    "zotero": (cmd_zotero, "Add results to Zotero"),
    "collections": (cmd_collections, None),
    "rate": (cmd_rate, "Rate: /rate 3 5"),
    "tag": (cmd_tag, "Tag: /tag 3 methods,cite"),
    "note": (cmd_note, "Note: /note 3 text"),
    "mark": (cmd_mark, None),
    "priority": (cmd_priority, None),
    "annotation": (cmd_annotation, None),
    "unannotate": (cmd_unannotate, None),
    "library": (cmd_library, "Your annotated papers"),
    "libsearch": (cmd_libsearch, None),
    "libexport": (cmd_libexport, None),
    "libstats": (cmd_libstats, None),
    "aiquery": (cmd_aiquery, "AI: review question to queries"),
    "run": (cmd_run, None),
    "screen": (cmd_screen, "AI: screen against criteria"),
    "rank": (cmd_rank, None),
    "tldr": (cmd_tldr, "AI: one-line summaries"),
    "summary": (cmd_summary, "AI: evidence summary"),
    "ask": (cmd_ask, "AI: ask the abstracts"),
    "ai": (cmd_ai, None),
    "alerts": (cmd_alerts, "Alert searches"),
    "subscribe": (cmd_subscribe, "Add an alert search"),
    "unsubscribe": (cmd_unsubscribe, None),
    "digest": (cmd_digest, "Preview new papers"),
    "history": (cmd_history, "Recent searches"),
    "templates": (cmd_templates, None),
    "apis": (cmd_apis, None),
    "status": (cmd_status, "Bot settings"),
    "myid": (cmd_myid, None),
    "help": (cmd_help, "All commands"),
    "start": (cmd_start, None),
}


def menu() -> List[Tuple[str, str]]:
    return [(name, desc) for name, (_, desc) in COMMANDS.items() if desc]


def split_command(text: str) -> Tuple[Optional[str], str]:
    """'/search@MyBot cancer' -> ('search', 'cancer'). Plain text counts as /search."""
    text = (text or "").strip()
    if not text:
        return None, ""
    if not text.startswith("/"):
        return "search", text
    head, _, rest = text.partition(" ")
    if "\n" in head:
        head, _, more = head.partition("\n")
        rest = more + (" " + rest if rest else "")
    name = head[1:].split("@", 1)[0].lower()
    return name, rest.strip()


def dispatch(ctx: Context, text: str) -> None:
    name, rest = split_command(text)
    if name is None:
        return
    if not text.lstrip().startswith("/") and ctx.message.get("chat", {}).get("type", "private") != "private":
        return  # in groups only commands count, or every message would start a search
    if name not in COMMANDS:
        ctx.reply(f"Unknown command /{fmt.esc(name)}. See /help.")
        return
    handler = COMMANDS[name][0]
    try:
        handler(ctx, rest)
    except UserError as e:
        ctx.reply("⚠️ " + fmt.esc(str(e)))
    except TelegramError:
        raise
    except Exception as e:  # a bug must not stop the bot answering others
        traceback.print_exc()
        ctx.reply("⚠️ " + fmt.esc(f"Something went wrong: {type(e).__name__}: {e}"))
