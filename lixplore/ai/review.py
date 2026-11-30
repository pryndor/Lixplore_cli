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
