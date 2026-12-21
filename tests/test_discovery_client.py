from email.utils import formatdate

import httpx
import pytest

from benchmarks.phase4_candidates import DiscoveryClient, collect, retry_after
from benchmarks.phase4_cross_domain import DOMAINS, rank


@pytest.fixture
def registry():
    now = [0.0]
    calls = []
    responses = []

    def request(req):
        calls.append((req.url.path, now[0]))
        item = responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def sleep(delay):
        now[0] += delay

    with httpx.Client(transport=httpx.MockTransport(request)) as client:
        yield DiscoveryClient(client, lambda: now[0], sleep), calls, responses


def test_shared_pacing_and_transient_recovery(registry):
    client, calls, responses = registry
    responses.extend([httpx.Response(429, headers={"Retry-After": "7"}),
                      httpx.Response(503), httpx.ReadTimeout("timeout"),
                      httpx.Response(200), httpx.Response(200)])
    client.get("https://api.crossref.org/works").raise_for_status()
    client.get("https://api.crossref.org/works/10.1234/a").raise_for_status()
    assert [t for _, t in calls] == [0, 7, 11, 19, 20]
    assert client.events == {"429": 1, "503": 1, "ReadTimeout": 1, "200": 2}


def test_http_date_and_invalid_delay(monkeypatch):
    monkeypatch.setattr("time.time", lambda: 100)
    assert retry_after(formatdate(115, usegmt=True)) == 15
    assert retry_after("unknown") == 0


@pytest.mark.parametrize("code", [408, 429, 500, 502, 503, 504])
def test_exhausted_errors_are_not_accepted(registry, code):
    client, calls, responses = registry
    responses.extend(httpx.Response(code) for _ in range(4))
    with pytest.raises(httpx.HTTPStatusError):
        client.get("https://api.crossref.org/works").raise_for_status()
    assert len(calls) == 4


def test_budget_does_not_override_server_delay(registry):
    client, calls, responses = registry
    responses.append(httpx.Response(429, headers={"Retry-After": "3600"}))
    assert client.get("https://api.crossref.org/works").status_code == 429
    with pytest.raises(TimeoutError):
        client.get("https://api.crossref.org/works/10.1234/b")
    assert len(calls) == 1


def test_permanent_errors_are_reported_without_sensitive_details(registry):
    client, calls, responses = registry
    responses.append(httpx.Response(200, json={"message": {"items": [{"DOI": "10.1234/a"}]}}))
    responses.append(httpx.Response(404, text="private response"))
    responses.extend(httpx.Response(403) for _ in range(4))
    report = collect(client)
    assert len(calls) == 6
    assert report["unique_dois"] == 0 and not report["complete"]
    assert report["domains"]["ai"]["verification_failures"] == [
        {"doi": "10.1234/a", "error_type": "HTTPStatusError", "http_status": 404}]
    assert report["errors"][-1]["http_status"] == 403
    assert "private response" not in str(report)


def test_real_verifier_rechecks_metadata_after_retry(registry):
    client, calls, responses = registry
    doi = "10.1234/example"
    for _ in range(5):
        responses.extend([
            httpx.Response(200, json={"message": {"items": [{"DOI": doi}]}}),
            httpx.Response(503),
            httpx.Response(200, json={"message": {"DOI": "10.1234/wrong", "title": ["Mismatch"]}}),
        ])
    report = collect(client)
    assert len(calls) == 15
    assert not report["complete"] and report["unique_dois"] == 0
    assert all(d["verification_failures"][0]["error_type"] == "ValueError"
               for d in report["domains"].values())


@pytest.mark.parametrize("size, complete", [(19, False), (20, True)])
def test_discovery_threshold_after_transient_http_errors(registry, size, complete):

    client, calls, responses = registry
    for domain in DOMAINS:
        items = [{"DOI": f"10.1234/{domain}-{n}", "title": ["Search result"]} for n in range(size)]
        responses.append(httpx.Response(200, json={"message": {"items": items}}))
        # Use the actual requested DOI so a different search ordering cannot
        # silently match another paper's metadata.
        for item in sorted(items, key=lambda row: rank(domain, row["DOI"])):
            responses.extend([httpx.Response(429), httpx.Response(200, json={
                "message": {"DOI": item["DOI"], "title": ["Verified record"]}})])
    report = collect(client)
    assert report["complete"] is complete
    assert report["unique_dois"] == len(DOMAINS) * size
    assert all(n == size for n in report["counts"].values())
    assert len(calls) == len(DOMAINS) * (1 + 2 * size)
    assert all(p["title"] == "Verified record" for d in report["domains"].values()
               for p in d["candidates"])
