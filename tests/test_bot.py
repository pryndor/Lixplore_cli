"""Offline tests for lixplore.bot: a fake Telegram API and fake sources, no network."""

import json
import os
import sys
import types

import pytest

from lixplore.bot import handlers, runner
from lixplore.bot.config import BotConfig
from lixplore.bot.state import Store


class FakeTelegram:
    def __init__(self, updates=None):
        self.sent = []      # (chat_id, text)
        self.files = []     # (chat_id, path, caption, content)
        self.updates = list(updates or [])
        self.offsets = []

    def send_message(self, chat_id, text, html=True, reply_to=None, thread_id=None):
        assert len(text) <= 4096
        self.sent.append((chat_id, text))

    def send_document(self, chat_id, path, caption="", thread_id=None):
        with open(path, "rb") as f:
            self.files.append((chat_id, os.path.basename(path), caption, f.read()))

    def send_typing(self, chat_id, thread_id=None):
        pass

    def get_updates(self, offset=None, timeout=0, limit=None):
        self.offsets.append(offset)
        pending = [u for u in self.updates if offset is None or u["update_id"] >= offset]
        self.updates = pending
        return pending[:limit] if limit else pending

    def text(self):
        return "\n".join(t for _, t in self.sent)


def article(n, source="pubmed", year=2020, doi=None, title=None, abstract="Some abstract."):
    return {"title": title or f"Paper number {n} about aspirin", "authors": [f"Author{n} A", "Other B"],
            "year": str(year), "journal": f"Journal {n % 3}", "abstract": abstract,
            "doi": doi if doi is not None else f"10.1000/{source}.{n}", "url": f"https://example.org/{source}/{n}",
            "source": source}


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    import lixplore.utils.annotations as ann
    import lixplore.dispatcher as dispatcher
    monkeypatch.setattr(ann, "ANNOTATIONS_FILE", str(tmp_path / "annotations.json"))
    monkeypatch.setattr(dispatcher, "HISTORY_FILE", str(tmp_path / "history.json"))
    for var in ("LIXPLORE_QUERIES", "LIXPLORE_BOT_STATE_DIR", "GITHUB_ACTIONS"):
        monkeypatch.delenv(var, raising=False)
    calls = []

    def fake_source(name):
        mod = types.ModuleType(f"lixplore.sources.{name}")

        def search(query, max_results=10, since=None):
            calls.append((name, query, max_results, since))
            if "boom" in query and name == "arxiv":
                raise RuntimeError("arXiv is down")
            return [article(i, name, year=2015 + i) for i in range(1, max_results + 1)]
        mod.search = search
        mod.last_total = None
        return mod

    for name in handlers.ALL_SOURCES:
        monkeypatch.setitem(sys.modules, f"lixplore.sources.{name}", fake_source(name))
    return calls


def make(chat=42, **cfg):
    api = FakeTelegram()
    config = BotConfig(token="t", allowed={str(chat)}, **cfg)
    store = Store(config.state_dir)
    return api, config, store


def say(api, cfg, store, text, chat=42):
    msg = {"message_id": 1, "chat": {"id": chat}, "from": {"id": 7}, "text": text}
    handlers.dispatch(handlers.Context(api, cfg, store, msg), text)
    return api.text()


# ---------------------------------------------------------------- parsing

def test_split_command():
    assert handlers.split_command("/search@LixBot cancer AND x") == ("search", "cancer AND x")
    assert handlers.split_command("plain words") == ("search", "plain words")
    assert handlers.split_command("/HELP") == ("help", "")
    assert handlers.split_command("/note\n3 text") == ("note", "3 text")


def test_phone_punctuation_is_undone():
    assert handlers.tokens("“gene therapy” —since 30d") == ["gene therapy", "--since", "30d"]


def test_sources_and_since():
    assert handlers.parse_sources_text("PX") == ["pubmed", "arxiv"]
    assert handlers.parse_sources_text("A") == handlers.ALL_SOURCES
    assert handlers.parse_sources_text("pubmed, europepmc") == ["pubmed", "europepmc"]
    with pytest.raises(handlers.UserError):
        handlers.parse_sources_text("scopus")
    from datetime import date, timedelta
    assert handlers.parse_since("30d") == date.today() - timedelta(days=30)
    assert handlers.parse_since("2024") == date(2024, 1, 1)


def test_optional_cli_arguments_do_not_eat_query_words():
    assert handlers.normalise_search_tokens(["-D", "cancer"]) == ["--dedupe=auto", "cancer"]
    assert handlers.normalise_search_tokens(["-D", "strict", "x"]) == ["--dedupe=strict", "x"]
    assert handlers.normalise_search_tokens(["--enrich", "crossref", "x"]) == ["--enrich=crossref", "x"]


# ---------------------------------------------------------------- search

def test_search_default_sources_dedupe_and_paging(isolated):
    api, cfg, store = make(page_size=5)
    out = say(api, cfg, store, "/search aspirin -m 3")
    assert {c[0] for c in isolated} == {"pubmed", "europepmc", "arxiv"}
    assert "9 results" in out and "<b>1.</b>" in out and "/more" in out
    say(api, cfg, store, "/more")
    assert "<b>6.</b>" in api.sent[-1][1] and "Page 2/2" in api.sent[-1][1]
    assert json.load(open(os.path.join(cfg.state_dir, "sessions", "42.json")))["query"] == "aspirin"


def test_cli_style_options(isolated):
    api, cfg, store = make()
    say(api, cfg, store, '/search -s PE -m 4 --since 2024 --sort newest "heart failure"')
    assert [(c[0], c[1], c[2]) for c in isolated] == [("pubmed", "heart failure", 4), ("europepmc", "heart failure", 4)]
    assert str(isolated[0][3]) == "2024-01-01"
    years = [r["year"] for r in store.session(42)["results"]]
    assert years == sorted(years, reverse=True)


def test_source_shortcut_author_and_doi(isolated):
    api, cfg, store = make()
    say(api, cfg, store, "/arxiv graphs -m 2")
    assert [c[0] for c in isolated] == ["arxiv"]
    isolated.clear()
    say(api, cfg, store, "/author Smith J -s PE -m 1")
    assert [c[1] for c in isolated] == ["Smith J[Author]", 'AUTH:"Smith J"']
    isolated.clear()
    say(api, cfg, store, "/doi 10.1/abc -P")
    assert isolated[0][1] == "10.1/abc"


def test_failing_source_is_reported_not_fatal(isolated):
    api, cfg, store = make()
    out = say(api, cfg, store, "/search boom -m 2")
    assert "arXiv is down" in out and "4 results" in out


def test_bad_options_give_a_short_error():
    api, cfg, store = make()
    assert "⚠️" in say(api, cfg, store, "/search x -m 5000")
    assert "⚠️" in say(api, cfg, store, "/search x --sort sideways")
    assert "No results yet" in say(api, cfg, store, "/export csv")
    assert "Unknown command" in say(api, cfg, store, "/frobnicate")


# ---------------------------------------------------------------- results and output

def test_abstract_show_sort_filter_stats():
    api, cfg, store = make()
    say(api, cfg, store, "/pubmed aspirin -m 6")
    assert "Some abstract." in say(api, cfg, store, "/abstract 2")
    assert "<b>doi:</b>" in say(api, cfg, store, "/show 1")
    assert "No result 99" in say(api, cfg, store, "/show 99")
    say(api, cfg, store, "/filter 2018 2019")
    assert [r["year"] for r in store.session(42)["results"]] == ["2018", "2019"]
    assert "<pre>" in say(api, cfg, store, "/stats")


def test_export_formats_selection_and_fields():
    api, cfg, store = make()
    say(api, cfg, store, "/pubmed aspirin -m 6")
    say(api, cfg, store, "/export csv,ris first:2 --fields title,doi")
    names = [f[1] for f in api.files]
    assert any(n.endswith(".csv") for n in names) and any(n.endswith(".ris") for n in names)
    csv = next(f[3] for f in api.files if f[1].endswith(".csv")).decode()
    assert csv.count("Paper number") == 2 and "abstract" not in csv.splitlines()[0].lower()
    say(api, cfg, store, "/export bibtex --zip")
    assert api.files[-1][1].endswith(".zip")
    assert "Unknown format" in say(api, cfg, store, "/export docx")


def test_cite_text_and_file():
    api, cfg, store = make()
    say(api, cfg, store, "/pubmed aspirin -m 3")
    out = say(api, cfg, store, "/cite mla 1-2")
    assert "<b>MLA</b>" in out and "[2]" in out and "[3]" not in out.split("<b>MLA</b>")[-1]
    say(api, cfg, store, "/cite ieee --file")
    assert api.files[-1][1].startswith("citations_ieee")


def test_annotations_round_trip():
    api, cfg, store = make()
    say(api, cfg, store, "/pubmed aspirin -m 3")
    say(api, cfg, store, "/rate 2 5")
    say(api, cfg, store, "/tag 2 methods,#cite")
    say(api, cfg, store, "/note 2 key paper")
    say(api, cfg, store, "/mark 2 read")
    out = say(api, cfg, store, "/annotation 2")
    assert "★★★★★" in out and "methods" in out and "key paper" in out and "read" in out
    assert "Paper number 2" in say(api, cfg, store, "/library min_rating=4,tag=cite")
    assert "Paper number 2" in say(api, cfg, store, "/libsearch key paper")
    say(api, cfg, store, "/libexport csv")
    assert api.files[-1][1] == "lixplore_annotations.csv"
    assert "Rating must be 1-5" in say(api, cfg, store, "/rate 1 9")
    say(api, cfg, store, "/unannotate 2")
    assert "No annotation" in say(api, cfg, store, "/annotation 2")


# ---------------------------------------------------------------- AI

class FakeProvider:
    name, model, label = "fake", "m", "fake/m"

    def complete(self, system, prompt, max_tokens=16000, effort=None, want_json=False):
        from lixplore.ai.providers import Completion
        if "Screen these articles" in prompt:
            return Completion(json.dumps({"decisions": [
                {"n": 1, "decision": "include", "reason": "RCT in adults", "criterion": "design"},
                {"n": 2, "decision": "exclude", "reason": "animal study", "criterion": "population"},
                {"n": 3, "decision": "unsure", "reason": "no abstract", "criterion": ""}]}))
        if "Build the search" in prompt:
            return Completion(json.dumps({"pico": {"population": "adults"},
                                          "queries": {"pubmed": "aspirin[tiab]", "arxiv": "abs:aspirin"},
                                          "notes": "broad"}))
        return Completion("Aspirin helps [1] but not [9].")


@pytest.fixture
def fake_ai(monkeypatch, tmp_path):
    import lixplore.ai.core as core
    monkeypatch.setattr(core, "CACHE_DIR", str(tmp_path / "aicache"))
    monkeypatch.setattr(handlers, "_ai_session", lambda: core.Session(FakeProvider()))


def test_ai_query_then_run(fake_ai, isolated):
    api, cfg, store = make()
    out = say(api, cfg, store, "/aiquery does aspirin prevent stroke? -s PX")
    assert "aspirin[tiab]" in out and "/run" in out
    say(api, cfg, store, "/run -m 2")
    assert [(c[0], c[1]) for c in isolated] == [("pubmed", "aspirin[tiab]"), ("arxiv", "abs:aspirin")]


def test_ai_screen_then_export_included(fake_ai):
    api, cfg, store = make()
    say(api, cfg, store, "/pubmed aspirin -m 3")
    out = say(api, cfg, store, "/screen Include RCTs")
    assert "include 1 · unsure 1 · exclude 1" in out and "animal study" in out
    say(api, cfg, store, "/export csv included")
    assert api.files[-1][3].decode().count("Paper number") == 1


def test_ai_ask_drops_invented_citations(fake_ai):
    api, cfg, store = make()
    say(api, cfg, store, "/pubmed aspirin -m 3")
    out = say(api, cfg, store, "/ask does it help?")
    assert "[1]" in out and "[9]" not in out
    assert api.files[-1][1].startswith("answer_")


# ---------------------------------------------------------------- alerts

def test_subscribe_feeds_alerts(monkeypatch):
    api, cfg, store = make()
    monkeypatch.setenv("LIXPLORE_BOT_STATE_DIR", cfg.state_dir)
    monkeypatch.setenv("LIXPLORE_QUERIES", "GLP-1 | semaglutide")
    say(api, cfg, store, "/subscribe CRISPR | base editing | PX")
    from lixplore.alerts.config import load_config
    alerts = load_config().alerts
    assert [(a.name, a.sources) for a in alerts] == [("GLP-1", ["pubmed", "europepmc", "arxiv"]),
                                                    ("CRISPR", ["pubmed", "arxiv"])]
    assert "added here" in say(api, cfg, store, "/alerts")
    assert "Removed" in say(api, cfg, store, "/unsubscribe crispr")
    assert len(load_config().alerts) == 1


def test_alerts_run_with_only_bot_searches(monkeypatch):
    api, cfg, store = make()
    monkeypatch.setenv("LIXPLORE_BOT_STATE_DIR", cfg.state_dir)
    from lixplore.alerts.config import ConfigError, load_config
    with pytest.raises(ConfigError):
        load_config()
    say(api, cfg, store, "/subscribe base editing")
    assert [a.query for a in load_config().alerts] == ["base editing"]


# ---------------------------------------------------------------- runner and access

def update(uid, text, chat=42):
    return {"update_id": uid, "message": {"message_id": uid, "chat": {"id": chat}, "from": {"id": chat}, "text": text}}


def test_strangers_are_ignored_and_messages_confirmed():
    api, cfg, store = make()
    api.updates = [update(10, "/help", chat=999), update(11, "/help")]
    bot = runner.Bot(cfg, api)
    assert bot.poll(0) == 2
    assert [c for c, _ in api.sent] == [42]
    assert bot.offset == 12 and 11 in api.offsets  # each confirmed before it was answered


def test_unconfigured_bot_only_tells_the_chat_id():
    api = FakeTelegram([update(1, "/search x", chat=5), update(2, "/myid", chat=5)])
    bot = runner.Bot(BotConfig(token="t"), api)
    bot.poll(0)
    assert len(api.sent) == 1 and "TELEGRAM_ALLOWED_CHAT_IDS" in api.sent[0][1]


def test_once_drains_and_exits():
    api, cfg, store = make()
    api.updates = [update(1, "/status"), update(2, "/myid")]
    assert runner.cmd_once(runner.Bot(cfg, api)) == 0
    assert len(api.sent) == 2 and api.offsets[-1] == 3


def test_menu_names_are_valid_telegram_commands():
    import re
    for name, desc in handlers.menu():
        assert re.fullmatch(r"[a-z0-9_]{1,32}", name) and 3 <= len(desc) <= 256
    assert len(handlers.menu()) <= 100


def test_plain_text_searches_only_in_private_chats(isolated):
    api, cfg, store = make()
    msg = {"message_id": 1, "chat": {"id": 42, "type": "group"}, "from": {"id": 7}, "text": "hello all"}
    handlers.dispatch(handlers.Context(api, cfg, store, msg), "hello all")
    assert not api.sent and not isolated
