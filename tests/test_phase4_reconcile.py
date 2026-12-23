import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from benchmarks.phase4_acquire import acquire
from benchmarks.phase4_acquisition_summary import summarize
from benchmarks.phase4_cross_domain import DOMAINS, sha
from benchmarks.phase4_reconcile import select, reconcile
from test_phase4_acquire import fake_inspect, fake_fetch, Client, TODAY, item


def candidate(domain, doi, data):
    return {"paper_id": domain + "-" + sha(doi)[:16], "doi": doi,
            "domain": domain, "pdf_sha256": sha(data), "title": "Fixture",
            **fake_inspect(data, {})}


def fixtures(root, reserve=True):
    for i, domain in enumerate(DOMAINS):
        folder = root / ("phase4-acquire-" + domain)
        (folder / "papers").mkdir(parents=True)
        rows = []
        for j in range(21 if reserve else 20):
            doi = "10.1371/journal.pone." + ("duplicate" if i < 2 and j == 0 else f"{i}-{j}")
            raw = b"%PDF-fixture " + doi.encode()
            p = candidate(domain, doi, raw)
            (folder / "papers" / (p["paper_id"] + ".pdf")).write_bytes(raw)
            rows.append(p)
        (folder / "acquisition.json").write_text(json.dumps({
            "domain": domain, "complete": True, "papers": rows,
            "attempts": [{"doi": p["doi"], "pdf_sha256": p["pdf_sha256"], "status": "acquired"} for p in rows]
        }))


class ReconcileTests(unittest.TestCase):
    def test_reserve_selection_repairs_duplicate_and_preserves_original(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            root, out = Path(tmp) / "original", Path(tmp) / "selected"
            fixtures(root)
            before = {p: sha(p.read_bytes()) for p in root.rglob("*") if p.is_file()}
            verify = lambda path, **kw: summarize(path, fake_inspect, **kw)
            report = reconcile(root, out, verify=verify)
            self.assertTrue(report["complete"])
            self.assertEqual(report["unique_verified_dois"], 100)
            self.assertEqual(report["verified_pdf_instances"], 100)
            self.assertEqual(before, {p: sha(p.read_bytes()) for p in root.rglob("*") if p.is_file()})
            for domain in DOMAINS:
                self.assertEqual(report["domains"][domain]["count"], 20)
                self.assertEqual(report["domains"][domain]["attempt_statuses"]["reserve_not_selected"], 1)
            self.assertTrue((out / "selection.json").is_file())

    def test_inadequate_reserve_and_tampered_bytes_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            root, out = Path(tmp) / "original", Path(tmp) / "selected"
            fixtures(root, reserve=False)
            verify = lambda path, **kw: summarize(path, fake_inspect, **kw)
            with self.assertRaisesRegex(ValueError, "Insufficient distinct"):
                reconcile(root, out, verify=verify)
            self.assertFalse(out.exists())
            next(root.rglob("*.pdf")).write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError, "Unverifiable"):
                reconcile(root, out, verify=verify)
            self.assertFalse(out.exists())

    def test_matching_reassigns_shared_identity_to_constrained_domain(self):
        pools = {d: [candidate(d, "doi-" + d, d.encode())] for d in DOMAINS}
        a, b = DOMAINS[:2]
        pools[a] = [candidate(a, "shared", b"shared"), candidate(a, "other", b"other")]
        pools[b] = [candidate(b, "shared", b"shared")]
        selected = select(pools, target=1)
        self.assertEqual(selected[a][0]["doi"], "other")
        self.assertEqual(selected[b][0]["doi"], "shared")

    def test_acquisition_reserve_bounded_and_original_gate(self):
        dois = ["10.1186/fixture-" + str(i) for i in range(30)]
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            r = acquire("ai", Path(tmp), Client(), fake_fetch, fake_inspect, TODAY,
                        pool=lambda *_: ([], dois, {d: item(d) for d in dois}), reserve=5)
            self.assertTrue(r["complete"])
            self.assertEqual(len(r["papers"]), 25)
            self.assertEqual(len(r["attempts"]), 25)
            with self.assertRaisesRegex(ValueError, "Invalid candidate reserve"):
                acquire("ai", Path(tmp), Client(), reserve=6)


if __name__ == "__main__":
    unittest.main()
