"""Rich TUI settings and helpers (no terminal needed)."""

import json

import pytest

pytest.importorskip("rich")

from lixplore.utils import enhanced_tui as tui  # noqa: E402


@pytest.fixture
def settings_file(tmp_path, monkeypatch):
    path = tmp_path / "rich_tui.json"
    monkeypatch.setattr(tui, "SETTINGS_FILE", str(path))
    return path


def test_settings_round_trip(settings_file):
    s = tui.TUISettings(theme="nord", page_size=15, columns=["year", "journal"], sources=["arxiv"])
    s.save()
    loaded = tui.TUISettings.load()
    assert (loaded.theme, loaded.page_size, loaded.columns, loaded.sources) == \
        ("nord", 15, ["year", "journal"], ["arxiv"])


def test_bad_settings_fall_back(settings_file):
    settings_file.write_text(json.dumps({
        "theme": "nope", "page_size": 999, "columns": ["title", "year"], "sources": ["google"],
        "max_results": "lots", "unknown": 1, "dedupe": "yes"}), encoding="utf-8")
    s = tui.TUISettings.load()
    d = tui.TUISettings()
    assert s.theme == d.theme and s.page_size == 100 and s.columns == ["year"]
    assert s.sources == d.sources and s.max_results == d.max_results and s.dedupe is True


def test_corrupt_settings_file(settings_file):
    settings_file.write_text("{not json", encoding="utf-8")
    assert tui.TUISettings.load() == tui.TUISettings()


@pytest.mark.parametrize("text,expected", [
    ("", ["pubmed"]),
    ("A", tui.SOURCES),
    ("px", ["pubmed", "arxiv"]),
    ("crossref, doaj", ["crossref", "doaj"]),
    ("nonsense,", ["pubmed"]),
])
def test_parse_sources(text, expected):
    assert tui._parse_sources(text, ["pubmed"]) == expected


def test_piped_keys(monkeypatch):
    import io
    monkeypatch.setattr("sys.stdin", io.StringIO("down\n\nq\n"))
    assert [tui.read_key(), tui.read_key(), tui.read_key()] == ["down", "enter", "q"]
    with pytest.raises(KeyboardInterrupt):
        tui.read_key()


def test_filter_and_targets(settings_file):
    t = tui.EnhancedTUI()
    t.current_results = [{"title": "Aspirin in stroke", "authors": ["Lee A"]},
                         {"title": "Gene therapy", "authors": ["Kim B"]}]
    t.filter_text = "kim"
    assert t._visible() == [1]
    assert t._targets() == [t.current_results[1]]
    t.selected_articles = {1}
    assert t._targets() == [t.current_results[0]]
