"""Offline tests for lixplore.ai: a fake provider stands in for every AI service."""

import json
import os
import re
import stat

import pytest

from lixplore.ai import config, core, review
from lixplore.ai.core import Session, parse_json
from lixplore.ai.providers import AIError, Completion


class FakeProvider:
    name = "fake"
    model = "fake-model"
    label = "fake/fake-model"

    def __init__(self, reply):
        self.reply = reply  # function(prompt) -> text
        self.prompts = []

    def complete(self, system, prompt, max_tokens=16000, effort=None, want_json=False):
        self.prompts.append(prompt)
        return Completion(self.reply(prompt), input_tokens=10, output_tokens=5)


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr(config, "CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.setattr(config, "CONFIG_FILE", str(tmp_path / "cfg" / "ai.json"))
    monkeypatch.setattr(config, "_keyring", lambda: None)
    for info in config.PROVIDERS.values():
        if info.key_env:
            monkeypatch.delenv(info.key_env, raising=False)
    import lixplore.utils.annotations as ann
    monkeypatch.setattr(ann, "ANNOTATIONS_FILE", str(tmp_path / "annotations.json"))
    return tmp_path


def articles(n):
    return [{"title": f"Paper {i}", "abstract": f"Abstract {i}", "year": "2024",
             "doi": f"10.1/{i}", "authors": ["A B"]} for i in range(1, n + 1)]


def numbers_in(prompt):
    return [int(x) for x in re.findall(r"^\[(\d+)\]", prompt, re.M)]


def test_parse_json_tolerates_fences_and_text():
    assert parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json('Here you go: {"a": [1, 2]} thanks') == {"a": [1, 2]}
    assert parse_json("[1, 2]") == [1, 2]
    with pytest.raises(AIError):
        parse_json("no json here")


def test_clean_citations_drops_invented_numbers():
    text, dropped = review.clean_citations("A [1]. B [2, 9]. C [10]. D [3-4]. E [1-12].",
                                           {1, 2, 3, 4})
    assert text == "A [1]. B [2]. C. D [3-4]. E."
    assert dropped == 3


def test_screen_keeps_only_sent_numbers_and_fills_gaps():
    def reply(prompt):
        nums = numbers_in(prompt)
        out = [{"n": n, "decision": "include" if n % 2 else "EXCLUDE", "reason": f"r{n}",
                "criterion": "c"} for n in nums[:-1]]        # leave the last one unanswered
        out.append({"n": 999, "decision": "include", "reason": "invented"})
        out.append({"n": nums[0], "decision": "maybe"})      # bad label -> unsure
        return json.dumps({"decisions": out})

    arts = articles(17)  # two batches of 15 and 2
    provider = FakeProvider(reply)
    result = review.screen(Session(provider, use_cache=False), arts, "criteria")
    assert len(provider.prompts) == 2
    assert set(result) == set(range(1, 18))
    assert result[1]["decision"] == "unsure"          # overwritten by the bad label
    assert result[2]["decision"] == "exclude"
    assert result[15]["reason"] == "No answer from the model."
    assert 999 not in result


def test_apply_screening_saves_tags_and_selection(isolated_home):
    from lixplore.commands import parse_selection
    from lixplore.utils.annotations import AnnotationManager
    arts = articles(3)
    decisions = {1: {"decision": "include", "reason": "ok", "criterion": "c"},
                 2: {"decision": "exclude", "reason": "no", "criterion": ""},
                 3: {"decision": "unsure", "reason": "?", "criterion": ""}}
    review.apply_screening(arts, decisions, "fake/model")
    review.apply_screening(arts, {1: {"decision": "exclude", "reason": "again", "criterion": ""}},
                           "fake/model")
    ann = AnnotationManager().get_annotation_for_article(arts[0])
    assert ann["tags"] == ["ai:exclude"]               # the earlier ai: tag was replaced
    assert "again" in ann["comments"][-1]["text"]
    assert parse_selection(["excluded"], 3, arts) == [1, 2]
    assert parse_selection(["unsure"], 3, arts) == [3]


def test_build_queries_requires_every_source():
    good = {"pico": {"population": "adults"},
            "queries": {"pubmed": "a[tiab]", "arxiv": "abs:a", "extra": "x"}}
    plan = review.build_queries(Session(FakeProvider(lambda p: json.dumps(good))), "q?",
                                ["pubmed", "arxiv"])
    assert plan["queries"] == {"pubmed": "a[tiab]", "arxiv": "abs:a"}
    bad = {"queries": {"pubmed": "a"}}
    with pytest.raises(AIError):
        review.build_queries(Session(FakeProvider(lambda p: json.dumps(bad)), use_cache=False), "q?",
                             ["pubmed", "arxiv"])


def test_rank_orders_by_score_and_tldr_sets_field():
    arts = articles(3)
    scores = {1: 10, 2: 90, 3: "bad"}
    rank_reply = lambda p: json.dumps({"scores": [{"n": n, "score": scores[n]} for n in numbers_in(p)]})
    assert review.rank(Session(FakeProvider(rank_reply)), arts, "q") == [2, 1, 3]
    tldr_reply = lambda p: json.dumps({"tldrs": [{"n": n, "tldr": f"t{n}"} for n in numbers_in(p)]})
    assert review.tldr(Session(FakeProvider(tldr_reply)), arts) == 3
    assert arts[1]["ai_tldr"] == "t2"


def test_summary_uses_only_given_numbers():
    arts = articles(4)
    provider = FakeProvider(lambda p: "Finding [2] and [3] and [1].")
    text = review.evidence_summary(Session(provider), arts, "q", numbers=[2, 3])
    assert numbers_in(provider.prompts[0]) == [2, 3]
    assert text == "Finding [2] and [3] and."


def test_session_cache_and_dry_run(capsys):
    provider = FakeProvider(lambda p: "answer")
    session = Session(provider)
    assert session.ask("s", "p").text == "answer"
    assert session.ask("s", "p").cached
    assert len(provider.prompts) == 1 and session.calls == 1 and session.cached_calls == 1
    dry = Session(provider, dry_run=True)
    assert dry.ask("s", "secret prompt") is None
    assert "secret prompt" in capsys.readouterr().out
    assert len(provider.prompts) == 1


def test_keys_are_masked_and_stored_privately(monkeypatch):
    assert config.mask(None) == "not set"
    assert config.mask("sk-1234567890abcdef") == "sk-1...cdef"
    where = config.store_key("openai", "sk-secret-key-123456")
    assert where == config.CONFIG_FILE
    assert config.get_key("openai") == ("sk-secret-key-123456", config.CONFIG_FILE)
    if os.name == "posix":
        assert stat.S_IMODE(os.stat(config.CONFIG_FILE).st_mode) == 0o600
    monkeypatch.setenv("OPENAI_API_KEY", "sk-from-env-999999")
    assert config.get_key("openai")[0] == "sk-from-env-999999"   # environment wins
    assert config.remove_provider("openai")
    monkeypatch.delenv("OPENAI_API_KEY")
    assert config.get_key("openai") == (None, "")


def test_resolve_needs_a_model_for_providers_without_default(monkeypatch):
    from lixplore.ai.providers import make_provider, resolve
    with pytest.raises(AIError):
        resolve()                                   # nothing configured
    assert make_provider("anthropic").model == "claude-opus-5-5"
    with pytest.raises(AIError):
        make_provider("openai")                     # no default model
    config.set_default("ollama", "llama3")
    p = resolve()
    assert (p.name, p.model) == ("ollama", "llama3")
    assert resolve(model="other").model == "other"
