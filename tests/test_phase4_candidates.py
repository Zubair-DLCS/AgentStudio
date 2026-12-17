import contextlib
import io
import json
import unittest

from benchmarks.phase4_candidates import collect, QUERIES
from benchmarks.phase4_cross_domain import DOMAINS


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload
        self.content = json.dumps(payload).encode()

    def raise_for_status(self):
        pass

    def json(self):
        return self.payload


class FakeCrossref:
    def __init__(self, count=30):
        self.count = count

    def get(self, url, params=None):
        if params:
            domain = next(d for d, q in QUERIES.items() if q == params["query.bibliographic"])
            items = [{"DOI": f"10.1234/{domain}-{i}", "title": [f"Fixture {i}"]} for i in range(self.count)]
            items.append(items[0])  # duplicate search hit
            return FakeResponse({"message": {"items": items}})
        doi = url.split("/works/")[1]
        return FakeResponse({"message": {"DOI": doi, "title": ["Offline fixture"]}})


def fake_verify(doi, client):
    item = client.get("https://api.crossref.org/works/" + doi).json()["message"]
    return {"doi": item["DOI"], "title": item["title"][0], "evidence_level": "metadata_only"}


def collect_fixture(client):
    return collect(client, fake_verify, lambda doi: doi.lower().strip())


class CandidateTests(unittest.TestCase):
    def test_success_metadata_only_and_unique(self):
        with contextlib.redirect_stdout(io.StringIO()):
            a = collect_fixture(FakeCrossref())
            b = collect_fixture(FakeCrossref())
        self.assertTrue(a["complete"])
        self.assertEqual(a["unique_dois"], 125)
        self.assertEqual(a["domains"], b["domains"])
        for domain in DOMAINS:
            self.assertEqual(a["counts"][domain], 25)
            self.assertTrue(all(p["screening_status"] == "unscreened_metadata_only"
                                for p in a["domains"][domain]["candidates"]))

    def test_shortfall_not_fabricated(self):
        with contextlib.redirect_stdout(io.StringIO()):
            report = collect_fixture(FakeCrossref(3))
        self.assertFalse(report["complete"])
        self.assertEqual(report["unique_dois"], 15)
        self.assertEqual(len(report["errors"]), 5)


if __name__ == "__main__":
    unittest.main()
