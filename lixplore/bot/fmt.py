"""Telegram HTML for results, records and reports."""

import html
import re
from typing import Dict, List, Optional

from lixplore.alerts.render import SOURCE_LABELS

LIMIT = 4000  # under Telegram's 4096, leaving room for tags


_TAG = re.compile(r"</?(?:i|b|em|strong|sup|sub|u|sc|span|jats:[a-z-]+|mml:[a-z]+)\b[^>]*>", re.I)


def clean(value) -> str:
    """Drop markup that sources leave in titles and abstracts (<i>, <sup>, JATS tags)."""
    text = html.unescape(str(value if value is not None else ""))
    return re.sub(r"\s+", " ", _TAG.sub("", text)).strip() if _TAG.search(text) else text


def esc(value) -> str:
    return html.escape(str(value if value is not None else ""), quote=False)


def attr(value) -> str:
    """Escape for an HTML attribute (href)."""
    return html.escape(str(value or ""), quote=True)


def link(article: Dict) -> str:
    if article.get("url"):
        return str(article["url"])
    if article.get("doi"):
        return f"https://doi.org/{article['doi']}"
    return ""


def authors(article: Dict, limit: int = 3) -> str:
    names = article.get("authors") or []
    if isinstance(names, str):
        names = [a.strip() for a in names.split(",") if a.strip()]
    names = [str(n) for n in names if str(n or "").strip()]
    if not names:
        return ""
    return ", ".join(names[:limit]) + (" et al." if len(names) > limit else "")


def source_label(source: str) -> str:
    return SOURCE_LABELS.get(source, source or "")


def result_line(n: int, article: Dict, annotation: Optional[Dict] = None) -> str:
    title = esc(clean(article.get("title")) or "Untitled")
    url = link(article)
    line = f"<b>{n}.</b> " + (f'<a href="{html.escape(url)}">{title}</a>' if url else title)
    meta = " · ".join(x for x in (authors(article), str(article.get("journal") or ""),
                                  str(article.get("year") or ""), source_label(article.get("source", ""))) if x)
    if meta:
        line += f"\n    <i>{esc(meta)}</i>"
    marks = []
    if article.get("ai_score") is not None:
        marks.append(f"relevance {article['ai_score']}")
    if article.get("ai_screening"):
        marks.append(f"AI: {article['ai_screening']}")
    if annotation:
        if annotation.get("rating"):
            marks.append("★" * int(annotation["rating"]))
        if annotation.get("tags"):
            marks.append("#" + " #".join(str(t) for t in annotation["tags"][:4]))
    if marks:
        line += f"\n    {esc(' · '.join(marks))}"
    if article.get("ai_tldr"):
        line += f"\n    💡 {esc(article['ai_tldr'])}"
    return line


def split_text(text: str, size: int = 3000) -> List[str]:
    """Plain text in pieces of at most `size` characters, cut at line or sentence ends."""
    pieces, text = [], text.strip()
    while len(text) > size:
        cut = max(text.rfind("\n", 0, size), text.rfind(". ", 0, size) + 1)
        if cut <= size // 2:
            cut = text.rfind(" ", 0, size)
        if cut <= 0:
            cut = size
        pieces.append(text[:cut].strip())
        text = text[cut:].strip()
    if text:
        pieces.append(text)
    return pieces


def escaped_pieces(text: str) -> List[str]:
    """Escaped plain text as message-sized blocks (never cut inside a tag)."""
    return [esc(p) for p in split_text(text)]


def record(n: int, article: Dict) -> List[str]:
    """Every field, like `lixplore -N`, as message blocks."""
    lines = [f"<b>#{n} {esc(clean(article.get('title')) or 'Untitled')}</b>"]
    order = ["authors", "journal", "year", "doi", "url", "source", "pmid", "pmcid", "arxiv_id"]
    keys = order + sorted(k for k in article if k not in order and k not in ("title", "abstract"))
    for key in keys:
        value = article.get(key)
        if value in (None, "", []):
            continue
        if isinstance(value, list):
            value = ", ".join(str(v) for v in value)
        lines.append(f"<b>{esc(key)}:</b> {esc(value)}")
    blocks = ["\n".join(lines)]
    if article.get("abstract"):
        blocks += ["<b>Abstract:</b>"] + escaped_pieces(clean(article["abstract"]))
    return blocks


def abstract(n: int, article: Dict) -> List[str]:
    text = clean(article.get("abstract")).strip() or "No abstract available."
    url = link(article)
    head = f"<b>{n}. {esc(clean(article.get('title')) or 'Untitled')}</b>"
    if url:
        head += f'\n<a href="{html.escape(url)}">{esc(url)}</a>'
    return [head] + escaped_pieces(text)


def pre(text: str) -> List[str]:
    """Monospace blocks (charts, tables), split on line boundaries."""
    lines = text.strip("\n").splitlines()
    blocks, current = [], ""
    for line in lines:
        if len(current) + len(line) + 1 > LIMIT - 20:
            blocks.append(current)
            current = ""
        current += line + "\n"
    if current:
        blocks.append(current)
    return [f"<pre>{esc(b)}</pre>" for b in blocks]


def messages(blocks: List[str]) -> List[str]:
    """Join blocks into as few messages as fit. Telegram counts characters, not bytes.
    Blocks are kept whole; callers split long text with escaped_pieces() first."""
    out, current = [], ""
    for block in (b for b in blocks if b):
        if len(block) > LIMIT:  # should not happen; never cut HTML, so send it as is
            if current:
                out.append(current)
                current = ""
            out.append(block)
        elif current and len(current) + len(block) + 1 > LIMIT:
            out.append(current)
            current = block
        else:
            current = f"{current}\n{block}" if current else block
    if current:
        out.append(current)
    return out
