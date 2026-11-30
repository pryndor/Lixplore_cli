"""AI help for literature reviews: question -> search queries, and title/abstract screening.

Every AI decision is a suggestion: it is shown with its reason, stored as an annotation the
reviewer can change, and refers only to articles that were actually fetched.
"""

from typing import Dict, List, Optional

from .core import AI_NOTE, Session
from .providers import AIError

SOURCE_SYNTAX = {
    "pubmed": "PubMed: Boolean operators in capitals, field tags such as [tiab], [ti], [mh] (MeSH), "
              "[pt]; quote phrases; group with parentheses.",
    "europepmc": "Europe PMC: AND/OR/NOT in capitals, fields such as TITLE:, ABSTRACT:, "
                 "KW:, quoted phrases, parentheses.",
    "arxiv": "arXiv API: fields ti:, abs:, all:, au:, joined with AND/OR/ANDNOT; quote phrases.",
    "crossref": "Crossref: free-text keywords only (no Boolean operators or fields); 3-8 key terms.",
    "doaj": "DOAJ (Elasticsearch query string): AND/OR/NOT in capitals, quoted phrases, "
            "parentheses; no field tags.",
}

QUERY_SYSTEM = (
    "You are an information specialist who builds literature searches for systematic and "
    "scoping reviews. You answer with one JSON object and nothing else."
)

SCREEN_SYSTEM = (
    "You screen titles and abstracts for a literature review. Judge each article only from "
    "the text given and the reviewer's criteria. When the abstract does not give enough "
    "information to decide, answer unsure rather than guessing. You answer with one JSON "
    "object and nothing else."
)

DECISIONS = ("include", "exclude", "unsure")
SCREEN_BATCH = 15  # articles per request


def build_queries(session: Session, question: str, sources: List[str]) -> Optional[Dict]:
    """Turn a review question into PICO elements and one query per source."""
    syntax = "\n".join(f"- {SOURCE_SYNTAX[s]}" for s in sources if s in SOURCE_SYNTAX)
    prompt = (
        "Build the search for this review question.\n\n"
        f"Question: {question}\n\n"
        "First identify the PICO elements (population, intervention or exposure, comparison, "
        "outcome); use \"\" for an element the question does not state. Then write one search "
        "query for each source below, following that source's syntax. Combine synonyms of a "
        "concept with OR and different concepts with AND. Aim for sensitivity: do not add "
        "concepts the question does not ask for.\n\n"
        f"Sources:\n{syntax}\n\n"
        "Answer with JSON of this shape:\n"
        '{"pico": {"population": "", "intervention": "", "comparison": "", "outcome": ""}, '
        '"queries": {"<source>": "<query>"}, "notes": "<one sentence on choices made>"}\n'
        f"Use exactly these source keys: {', '.join(sources)}."
    )
    data = session.ask_json(QUERY_SYSTEM, prompt, max_tokens=4000)
    if data is None:
        return None
    if not isinstance(data, dict) or not isinstance(data.get("queries"), dict):
        raise AIError("The model's answer had no queries. Try again or use another model.")
    queries = {s: str(q).strip() for s, q in data["queries"].items()
               if s in sources and str(q).strip()}
    missing = [s for s in sources if s not in queries]
    if missing:
        raise AIError(f"The model gave no query for: {', '.join(missing)}")
    pico = data.get("pico") if isinstance(data.get("pico"), dict) else {}
    return {"pico": pico, "queries": queries, "notes": str(data.get("notes") or "")}


def print_queries(plan: Dict) -> None:
    pico = plan.get("pico") or {}
    if any(pico.values()):
        print("\nPICO")
        for key in ("population", "intervention", "comparison", "outcome"):
            print(f"  {key.capitalize():<13}: {pico.get(key) or '-'}")
    print("\nQueries")
    for source, query in plan["queries"].items():
        print(f"  {source:<10} {query}")
    if plan.get("notes"):
        print(f"\nNote: {plan['notes']}")
    print(f"({AI_NOTE})")


def _article_block(n: int, article: Dict) -> str:
    authors = article.get("authors") or []
    if isinstance(authors, list):
        authors = ", ".join(authors[:3]) + (" et al." if len(authors) > 3 else "")
    abstract = (article.get("abstract") or "").strip() or "(no abstract available)"
    return (f"[{n}] Title: {article.get('title') or '(no title)'}\n"
            f"Year: {article.get('year') or '?'} | Journal: {article.get('journal') or '?'} | "
            f"Authors: {authors or '?'}\n"
            f"Abstract: {abstract}")


def screen(session: Session, articles: List[Dict], criteria: str) -> Optional[Dict[int, Dict]]:
    """Label each article include / exclude / unsure. Returns {1-based number: decision dict}."""
    results: Dict[int, Dict] = {}
    invented = 0
    numbers = list(range(1, len(articles) + 1))
    batches = [numbers[i:i + SCREEN_BATCH] for i in range(0, len(numbers), SCREEN_BATCH)]
    for b, batch in enumerate(batches, 1):
        if len(batches) > 1 and not session.dry_run:
            print(f"  Screening articles {batch[0]}-{batch[-1]} of {len(articles)} ({b}/{len(batches)})...")
        blocks = "\n\n".join(_article_block(n, articles[n - 1]) for n in batch)
        prompt = (
            "Screen these articles against the review criteria.\n\n"
            f"Criteria:\n{criteria}\n\n"
            f"Articles:\n{blocks}\n\n"
            "For every article number above, decide include, exclude or unsure, give a short "
            "reason (one sentence, from the title/abstract), and name the criterion that decided "
            "it. Answer with JSON of this shape:\n"
            '{"decisions": [{"n": 1, "decision": "include", "reason": "...", "criterion": "..."}]}'
        )
        data = session.ask_json(SCREEN_SYSTEM, prompt, max_tokens=8000)
        if data is None:  # dry run: show only the first batch's prompt
            if len(batches) > 1:
                print(f"(and {len(batches) - 1} more request(s) like this one)")
            return None
        items = data.get("decisions") if isinstance(data, dict) else data
        if not isinstance(items, list):
            raise AIError("The model's screening answer had no decisions list.")
        wanted = set(batch)
        for item in items:
            if not isinstance(item, dict):
                continue
            try:
                n = int(item.get("n"))
            except (TypeError, ValueError):
                invented += 1
                continue
            if n not in wanted:
                invented += 1  # a number that was not in this batch: never trust it
                continue
            decision = str(item.get("decision", "")).strip().lower()
            if decision not in DECISIONS:
                decision = "unsure"
            results[n] = {"decision": decision,
                          "reason": str(item.get("reason") or "").strip(),
                          "criterion": str(item.get("criterion") or "").strip()}
        for n in batch:
            results.setdefault(n, {"decision": "unsure", "reason": "No answer from the model.",
                                   "criterion": ""})
    if invented:
        print(f"  Ignored {invented} answer(s) about articles that were not in the list.")
    return results


def apply_screening(articles: List[Dict], decisions: Dict[int, Dict], label: str,
                    save_annotations: bool = True) -> None:
    """Copy decisions onto the articles (for -S and export) and into annotations."""
    manager = None
    if save_annotations:
        from lixplore.utils.annotations import AnnotationManager
        manager = AnnotationManager()
    for n, d in decisions.items():
        article = articles[n - 1]
        article["ai_screening"] = d["decision"]
        article["ai_reason"] = d["reason"]
        article["ai_criterion"] = d["criterion"]
        if manager:
            existing = manager.get_annotation_for_article(article) or {}
            tags = [t for t in existing.get("tags", []) if not t.startswith("ai:")]
            manager.set_tags(article, tags + [f"ai:{d['decision']}"])
            note = f"AI screening ({label}): {d['decision']} - {d['reason']}"
            if d["criterion"]:
                note += f" [{d['criterion']}]"
            manager.annotate(article, comment=note)


def print_screening(articles: List[Dict], decisions: Dict[int, Dict]) -> None:
    counts = {k: 0 for k in DECISIONS}
    for d in decisions.values():
        counts[d["decision"]] += 1
    print(f"\nAI screening: {counts['include']} include, {counts['exclude']} exclude, "
          f"{counts['unsure']} unsure")
    for n in sorted(decisions):
        d = decisions[n]
        title = (articles[n - 1].get("title") or "")[:70]
        print(f"  [{n:>3}] {d['decision'].upper():<7} {title}")
        if d["reason"]:
            print(f"        {d['reason']}" + (f" [{d['criterion']}]" if d["criterion"] else ""))
    print(f"Saved as annotations (tags ai:include / ai:exclude / ai:unsure); change any with "
          f"--annotate N --tags. Export one group with -S included|excluded|unsure.\n({AI_NOTE})")


# ----- Phase 3: TL;DR, evidence summary, questions, ranking -------------------------------

SUMMARY_SYSTEM = (
    "You write evidence summaries for literature reviews. Use only the articles given; never "
    "add facts, studies or numbers that are not in them. Cite articles by their number in "
    "square brackets, e.g. [3] or [2, 5]."
)
ASK_SYSTEM = (
    "You answer questions using only the article titles and abstracts given. Cite the "
    "articles you rely on by number in square brackets, e.g. [4]. If the abstracts do not "
    "answer the question, say so plainly instead of answering from general knowledge."
)
RANK_SYSTEM = (
    "You rate how relevant articles are to a literature review question, from the title and "
    "abstract only. You answer with one JSON object and nothing else."
)
TLDR_SYSTEM = (
    "You write one-sentence plain-language summaries (TL;DR) of research articles from their "
    "title and abstract only. You answer with one JSON object and nothing else."
)
LIST_BATCH = 20


def _numbered(articles: List[Dict], numbers: List[int]) -> str:
    return "\n\n".join(_article_block(n, articles[n - 1]) for n in numbers)


def clean_citations(text: str, valid: set) -> (str, int):
    """Drop [n] citations to articles that were not given. Returns (text, how many dropped)."""
    import re
    dropped = 0

    def fix(match):
        nonlocal dropped
        kept = []
        for part in re.split(r"\s*,\s*", match.group(1)):
            bounds = [int(x) for x in re.split(r"\s*[-–]\s*", part) if x.isdigit()]
            if bounds and all(b in valid for b in bounds):
                kept.append(part)
            else:
                dropped += 1
        return f"[{', '.join(kept)}]" if kept else ""

    text = re.sub(r"\[(\d+(?:\s*[-–]\s*\d+)?(?:\s*,\s*\d+(?:\s*[-–]\s*\d+)?)*)\]", fix, text)
    if dropped:  # close the gap a removed citation left
        text = re.sub(r"(?<=\S) {2,}(?=\S)", " ", text)
        text = re.sub(r"(?<=\S) +([.,;:])", r"\1", text)
    return text, dropped


def _per_article_json(session: Session, system: str, articles: List[Dict], task: str,
                      shape: str, key: str) -> Optional[Dict[int, Dict]]:
    """Ask about articles in batches; returns {number: item} for numbers that were sent."""
    out: Dict[int, Dict] = {}
    numbers = list(range(1, len(articles) + 1))
    batches = [numbers[i:i + LIST_BATCH] for i in range(0, len(numbers), LIST_BATCH)]
    for batch in batches:
        prompt = (f"{task}\n\nArticles:\n{_numbered(articles, batch)}\n\n"
                  f"Answer for every article number above with JSON of this shape:\n{shape}")
        data = session.ask_json(system, prompt, max_tokens=8000)
        if data is None:
            if len(batches) > 1:
                print(f"(and {len(batches) - 1} more request(s) like this one)")
            return None
        items = data.get(key) if isinstance(data, dict) else data
        if not isinstance(items, list):
            raise AIError(f"The model's answer had no '{key}' list.")
        for item in items:
            try:
                n = int(item.get("n"))
            except (AttributeError, TypeError, ValueError):
                continue
            if n in batch:
                out[n] = item
    return out


def tldr(session: Session, articles: List[Dict]) -> Optional[int]:
    """One-line summary per article, stored as article['ai_tldr']. Returns how many were written."""
    items = _per_article_json(
        session, TLDR_SYSTEM, articles,
        "Write a one-sentence TL;DR (at most 30 words) for each article: what was studied, how, "
        "and the main finding. Write \"not enough information\" when there is no abstract.",
        '{"tldrs": [{"n": 1, "tldr": "..."}]}', "tldrs")
    if items is None:
        return None
    for n, item in items.items():
        text = str(item.get("tldr") or "").strip()
        if text:
            articles[n - 1]["ai_tldr"] = text
    return sum(1 for a in articles if a.get("ai_tldr"))


def print_tldrs(articles: List[Dict]) -> None:
    print("\nAI TL;DR")
    for n, a in enumerate(articles, 1):
        if a.get("ai_tldr"):
            print(f"  [{n:>3}] {a['ai_tldr']}")
    print(f"({AI_NOTE})")


def rank(session: Session, articles: List[Dict], question: str) -> Optional[List[int]]:
    """Score relevance 0-100 and return the article numbers best first (unscored last)."""
    items = _per_article_json(
        session, RANK_SYSTEM, articles,
        f"Review question: {question}\n\nRate each article's relevance to the question from 0 "
        "(unrelated) to 100 (directly answers it), with a few words on why.",
        '{"scores": [{"n": 1, "score": 80, "why": "..."}]}', "scores")
    if items is None:
        return None
    scores = {}
    for n, item in items.items():
        try:
            scores[n] = max(0, min(100, int(float(item.get("score")))))
        except (TypeError, ValueError):
            continue
        articles[n - 1]["ai_score"] = scores[n]
        articles[n - 1]["ai_why"] = str(item.get("why") or "").strip()
    return sorted(range(1, len(articles) + 1), key=lambda n: (-scores.get(n, -1), n))


def _write_report(kind: str, question: str, body: str, label: str, articles: List[Dict],
                  cited_only: bool = True) -> str:
    """Save a Markdown report with the answer and the numbered article list it cites."""
    import os
    import re
    from datetime import datetime
    from lixplore.utils.export import DEFAULT_EXPORT_DIR
    folder = os.path.join(DEFAULT_EXPORT_DIR, "ai")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"{kind}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md")
    cited = set()
    for group in re.findall(r"\[([\d,\s\-–]+)\]", body):
        for part in re.split(r"\s*,\s*", group):
            bounds = [int(x) for x in re.split(r"\s*[-–]\s*", part) if x.strip().isdigit()]
            if len(bounds) == 2:
                cited.update(range(bounds[0], bounds[1] + 1))
            else:
                cited.update(bounds)
    lines = [f"# {kind.capitalize()}", ""]
    if question:
        lines += [f"**Question:** {question}", ""]
    lines += [body.strip(), "", "## Articles", ""]
    for n, a in enumerate(articles, 1):
        if cited_only and n not in cited:
            continue
        ref = a.get("doi") and f"https://doi.org/{a['doi']}" or a.get("url") or ""
        lines.append(f"[{n}] {a.get('title') or '(no title)'} ({a.get('year') or 'n.d.'}). "
                     f"{a.get('journal') or ''} {ref}".rstrip())
    lines += ["", f"_{AI_NOTE} Model: {label}._", ""]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return path


def _free_text(session: Session, system: str, task: str, articles: List[Dict],
               numbers: Optional[List[int]] = None) -> Optional[str]:
    numbers = numbers or list(range(1, len(articles) + 1))
    prompt = f"{task}\n\nArticles:\n{_numbered(articles, numbers)}"
    result = session.ask(system, prompt, max_tokens=16000)
    if result is None:
        return None
    text, dropped = clean_citations(result.text, set(numbers))
    if dropped:
        print(f"  Removed {dropped} citation(s) to articles that were not in the list.")
    return text.strip()


def evidence_summary(session: Session, articles: List[Dict], question: str,
                     numbers: Optional[List[int]] = None) -> Optional[str]:
    focus = f"Review question: {question}\n\n" if question else ""
    task = (f"{focus}Write an evidence summary of these articles in Markdown with these "
            "sections: Main themes; Where the studies agree; Conflicts or mixed results; "
            "Gaps and limitations. Cite every statement with article numbers. Keep it under "
            "500 words.")
    return _free_text(session, SUMMARY_SYSTEM, task, articles, numbers)


def ask(session: Session, articles: List[Dict], question: str) -> Optional[str]:
    task = (f"Question: {question}\n\nAnswer in a short paragraph or a few bullet points, "
            "citing article numbers. If the abstracts do not answer it, say which information "
            "is missing.")
    return _free_text(session, ASK_SYSTEM, task, articles)


def show_report(kind: str, question: str, text: str, label: str, articles: List[Dict]) -> None:
    print(f"\n===== AI {kind} =====")
    print(text)
    path = _write_report(kind, question, text, label, articles)
    print(f"({AI_NOTE})\nSaved to: {path}")
