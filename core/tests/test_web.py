"""Unit tests for web search and page reading (network faked)."""

import ipaddress
import sys
import types

import httpx
import pytest
from vega import web
from vega.router import needs_tools
from vega.tools import Toolbox


class FakeDDGS:
    """Stands in for ddgs.DDGS: per-backend canned results or errors."""

    text_by_backend: dict = {}
    news_rows: list | Exception = []
    calls: list = []

    def __init__(self, timeout=None):
        pass

    def text(self, query, max_results, backend):
        FakeDDGS.calls.append(backend)
        result = self.text_by_backend.get(backend, Exception("No results found."))
        if isinstance(result, Exception):
            raise result
        return result

    def news(self, query, max_results):
        FakeDDGS.calls.append("news")
        if isinstance(self.news_rows, Exception):
            raise self.news_rows
        return self.news_rows


@pytest.fixture
def fake_ddgs(monkeypatch):
    FakeDDGS.text_by_backend, FakeDDGS.news_rows, FakeDDGS.calls = {}, [], []
    monkeypatch.setitem(sys.modules, "ddgs", types.SimpleNamespace(DDGS=FakeDDGS))
    return FakeDDGS


def test_search_falls_through_failing_engines_and_skips_redirect_links(fake_ddgs):
    fake_ddgs.text_by_backend = {
        "bing": [{"title": "Tracked", "href": "/go/v1/abc", "body": "x"}],
        "google": [{"title": "2026  World Cup\nfinal", "href": "https://en.wikipedia.org/wiki/X", "body": "Spain won."}],
    }
    results = web.search("who won the world cup", ("duckduckgo", "bing", "google"))
    assert fake_ddgs.calls == ["duckduckgo", "bing", "google"]
    assert results == [{"title": "2026 World Cup final", "url": "https://en.wikipedia.org/wiki/X",
                        "snippet": "Spain won."}]


def test_search_raises_when_every_engine_fails(fake_ddgs):
    with pytest.raises(web.SearchUnavailable, match="yahoo"):
        web.search("anything", ("duckduckgo", "yahoo"))


def test_news_queries_use_news_search_with_source_and_date(fake_ddgs):
    fake_ddgs.news_rows = [{"title": "Budget passed", "url": "https://news.example/a", "body": "b",
                            "date": "2026-12-22T07:29:00+00:00", "source": "Reuters"}]
    [row] = web.search("Sri Lanka news", ("duckduckgo",))
    assert fake_ddgs.calls == ["news"]
    assert row["date"] == "2026-12-22" and row["source"] == "Reuters"
    assert "(Reuters · 2026-12-22)" in web.format_results("Sri Lanka news", [row])


def test_news_failure_falls_back_to_web_search(fake_ddgs):
    fake_ddgs.news_rows = Exception("ratelimit")
    fake_ddgs.text_by_backend = {"google": [{"title": "T", "href": "https://a.example", "body": ""}]}
    assert web.search("latest headlines", ("google",))[0]["url"] == "https://a.example"
    assert fake_ddgs.calls == ["news", "google"]


def test_format_results_marks_content_untrusted():
    out = web.format_results("q", [{"title": "T", "url": "https://a.example", "snippet": "s"}])
    assert out.startswith(web.UNTRUSTED)
    assert "1. T\n   https://a.example\n   s" in out
    assert web.format_results("q", []) == "No web results for 'q'."


@pytest.mark.parametrize("url", [
    "file:///etc/passwd",
    "http://127.0.0.1:7777/api/facts",
    "http://localhost:11434/api/tags",
    "http://192.168.1.1/",
    "http://[::1]/",
    "ftp://example.com/",
])
def test_check_public_url_rejects_local_and_non_http(url):
    with pytest.raises(ValueError):
        web.check_public_url(url)


def _fake_public_dns(monkeypatch):
    """Hostnames resolve to a public IP; IP literals resolve to themselves, as in real DNS."""
    def getaddrinfo(host, *a, **k):
        try:
            ipaddress.ip_address(host)
            addr = host
        except ValueError:
            addr = "93.184.215.14"
        return [(None, None, None, None, (addr, 0))]
    monkeypatch.setattr(web.socket, "getaddrinfo", getaddrinfo)


def test_read_page_extracts_and_truncates(monkeypatch):
    _fake_public_dns(monkeypatch)
    page = "<html><body><article>" + "<p>Spain beat Argentina in the final.</p>" * 200 + "</article></body></html>"
    transport = httpx.MockTransport(lambda req: httpx.Response(200, html=page))
    real_client = httpx.Client
    monkeypatch.setattr(web.httpx, "Client", lambda **kw: real_client(transport=transport, **kw))

    out = web.read_page("https://example.com/final", max_chars=300)
    assert out.startswith(web.UNTRUSTED)
    assert "Spain beat Argentina" in out
    assert out.endswith("…(truncated)")


def test_read_page_rechecks_redirect_targets(monkeypatch):
    _fake_public_dns(monkeypatch)
    transport = httpx.MockTransport(
        lambda req: httpx.Response(302, headers={"location": "http://127.0.0.1:7777/api/facts"}))
    real_client = httpx.Client
    monkeypatch.setattr(web.httpx, "Client", lambda **kw: real_client(transport=transport, **kw))
    with pytest.raises(ValueError, match="local or private"):
        web.read_page("https://example.com/")


def test_read_page_reports_http_errors(monkeypatch):
    _fake_public_dns(monkeypatch)
    transport = httpx.MockTransport(lambda req: httpx.Response(402, text="paywall"))
    real_client = httpx.Client
    monkeypatch.setattr(web.httpx, "Client", lambda **kw: real_client(transport=transport, **kw))
    assert "HTTP 402" in web.read_page("https://example.com/")


def test_tools_registered_only_when_search_enabled(tmp_memory, fake_ddgs):
    off = Toolbox(tmp_memory, confirm=lambda *_: False, cloud_available=False)
    assert "web_search" not in off.tools and "read_webpage" not in off.tools

    on = Toolbox(tmp_memory, confirm=lambda *_: False, cloud_available=False,
                 search_backends=("duckduckgo",))
    assert "unavailable" in on.call("web_search", {"query": "x"})
    assert "can't read that page" in on.call("read_webpage", {"url": "http://localhost/"})


@pytest.mark.parametrize("text", [
    "what's the latest news in Sri Lanka",
    "who won the match last night",
    "current price of bitcoin",
    "look up the population of Kandy",
])
def test_router_offers_tools_for_web_questions(text):
    assert needs_tools(text)
