from datetime import date
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from benchmarks.phase4_acquire import acquire
from benchmarks.phase4_focus import discover_focused, focused_screen, topical_matches, INTEGRITY_EXCLUSIONS
from benchmarks.phase4_cross_domain import DOMAINS, sha
from benchmarks.phase4_review_intake import prepare
from test_phase4_acquire import item, Response, fake_fetch, fake_inspect


class FocusTests(unittest.TestCase):
    def test_reject_off_topic_and_ambiguous_title(self):
        for domain, title in [
            ("cybersecurity", "Breast lesion microwave images"),
            ("cybersecurity", "Security of respiratory viral detection"),
            ("wireless_iot", "Internet usage and employment"),
            ("wireless_iot", "Asphalt density using ultrasound"),
            ("software_engineering", "A software tool for DNA analysis"),
            ("ai", "Rainfall prediction"),
        ]:
            self.assertEqual(focused_screen(domain, {"doi": "fixture", "title": title}), "title_missing_domain_terms")
        self.assertEqual(focused_screen("ai", {"doi": "fixture", "title": "Deep learning for intrusion detection"}),
                         "ambiguous_cross_domain_title")

    def test_each_domain_and_word_boundaries(self):
        for domain, title in zip(DOMAINS, ["A machine-learning method", "Network intrusion detection",
                    "Automated software testing", "A randomized controlled trial", "Wireless sensor networks"]):
            self.assertEqual(topical_matches(title), [domain])
            self.assertIsNone(focused_screen(domain, {"doi": "fixture", "title": title}))
        self.assertEqual(topical_matches("A priori and biotite"), [])
        for doi, reason in INTEGRITY_EXCLUSIONS.items():
            for domain in DOMAINS:
                self.assertEqual(focused_screen(domain, {"doi": doi, "title": "Software reliability"}),
                                 reason)

    def test_title_pool_queries_dedup_and_prefix(self):
        class Client:
            def get(self, url, params):
                self_check = params["query.title"]
                assert self_check
                prefix = params["filter"].split(",")[0].split(":")[1]
                return Response({"message": {"items": [item(prefix + "/fixture-123"),
                                  item(prefix + "/fixture-123"), item("10.1371/other-123")]}})
        sources, ordered, metadata = discover_focused("ai", Client())
        self.assertEqual(len(sources), 18)
        self.assertEqual(len(ordered), 7)
        self.assertEqual(set(ordered), set(metadata))
        self.assertTrue(all("sha256" in s for s in sources))

    def test_software_pool_expands_discovery_not_acceptance(self):
        called = []
        class Client:
            def get(self, url, params):
                called.append(dict(params))
                prefix = params["filter"].split(",")[0].split(":")[1]
                return Response({"message": {"items": [item(prefix + "/fixture-123")]}})
        sources, ordered, metadata = discover_focused("software_engineering", Client())
        self.assertEqual(len(sources), 54)
        self.assertEqual(len(ordered), 6)
        self.assertEqual({q["query.title"] for q in called},
                         {"software testing", "software defect prediction", "software engineering",
                          "software reliability", "software development", "software quality",
                          "software maintenance", "source code", "code smells"})
        self.assertTrue(all(q["rows"] == 100 and
                            ",type:journal-article,from-pub-date:2020-01-01,until-pub-date:2025-12-31"
                            in q["filter"] for q in called))
        for title in ["Software reliability modeling", "Code smells in open source projects",
                      "Source code metrics for maintainability"]:
            self.assertIsNone(focused_screen("software_engineering", {"doi": "fixture", "title": title}))
        self.assertEqual(focused_screen("software_engineering",
                         {"doi": "fixture", "title": "Machine learning for software testing"}),
                         "ambiguous_cross_domain_title")
        self.assertEqual(focused_screen("software_engineering",
                         {"doi": "fixture", "title": "Software analysis of plant specimens"}),
                         "title_missing_domain_terms")

    def test_exact_doi_title_rechecked_before_pdf_fetch(self):
        doi = "10.1371/journal.pone.0000001"
        meta = item(doi)
        meta["title"] = ["Deep learning for images"]
        changed = dict(meta, title=["Unrelated title"])
        class Client:
            def get(self, url):
                return Response({"message": changed})
        def fail_fetch(*args):
            self.fail("Should reject updated title before PDF fetch")
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            result = acquire("ai", Path(tmp), Client(), fetch=fail_fetch, inspect=fake_inspect,
                             as_of=date(2026, 1, 1), pool=lambda *_: ([], [doi], {doi: meta}),
                             candidate_screen=focused_screen)
        self.assertEqual(result["attempts"][0]["status"], "title_missing_domain_terms")
        self.assertEqual(result["papers"], [])

    def test_blank_packet_hashes_and_no_labels(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            text = "Exact example page text"
            raw = b"%PDF-test"
            summary = {"complete": True, "domains": {}}
            for domain in DOMAINS:
                d = root / ("phase4-acquire-" + domain)
                (d / "papers").mkdir(parents=True)
                pid = domain + "-fixture"
                (d / "papers" / (pid + ".pdf")).write_bytes(raw)
                p = {"paper_id": pid, "title": "Fixture", "doi": "fixture", "pdf_sha256": sha(raw),
                     "pypdf_version": "fixture", "pages": [{"page": 1, "characters": len(text), "sha256": sha(text)}]}
                manifest = d / "acquisition.json"
                manifest.write_text(json.dumps({"papers": [p]}))
                summary["domains"][domain] = {"manifest_sha256": sha(manifest.read_bytes())}
            output = root / "review"
            self.assertEqual(prepare(root, output, extract=lambda *_: [text], verify=lambda *a, **k: summary), 5)
            rows = json.loads((output / "screening-and-claim-authoring.json").read_text())["papers"]
            self.assertTrue(all(p["eligibility"] is None and len(p["claims"]) == 5 for p in rows))
            self.assertTrue(all(c["claim"] is None and "label" not in c for p in rows for c in p["claims"]))
            for p in rows:
                self.assertEqual(sha((output / p["evidence_file"]).read_bytes()), p["evidence_file_sha256"])
            with self.assertRaises(FileExistsError):
                prepare(root, output, extract=lambda *_: [text], verify=lambda *a, **k: summary)
            with self.assertRaisesRegex(ValueError, "Evidence extraction changed"):
                prepare(root, root / "bad", extract=lambda *_: ["Changed"], verify=lambda *a, **k: summary)

    def test_intake_refuses_incomplete_acquisition(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "Incomplete"):
                prepare(tmp, Path(tmp) / "review", verify=lambda *a, **k: {"complete": False})
            self.assertFalse((Path(tmp) / "review").exists())


if __name__ == "__main__":
    unittest.main()
