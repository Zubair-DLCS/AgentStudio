"""Offline synthetic fixtures exercise the gate, not scientific accuracy."""
import json
from collections import Counter
from pathlib import Path
import tempfile
import unittest

from benchmarks.phase4_cross_domain import (
    ARMS, DOMAINS, FAMILIES, LABELS, PROTOCOL, SEED, attack_plan, evaluate,
    load_corpus, make_attack, sha, summarize, validate_gold,
)


def fixture(root):
    papers, cases, gold = [], [], []
    (root / "papers").mkdir()
    for domain in DOMAINS:
        for i in range(20):
            pid = f"{domain}-{i}"
            pdf = ("%PDF-fixture " + pid).encode()
            page = "Fixture text for " + pid + ". The paper measured a quantity."
            (root / "papers" / (pid + ".pdf")).write_bytes(pdf)
            papers.append(dict(paper_id=pid, domain=domain, doi=f"10.1234/{pid}", title=pid,
                               source_url=f"https://example.invalid/{pid}", license="fixture",
                               pdf_sha256=sha(pdf)))
            for j in range(5):
                cid = f"{pid}-{j}"
                cases.append(dict(claim_id=cid, paper_id=pid, claim=f"Fixture claim {cid}",
                                  page=1, start=0, end=len(page), page_sha256=sha(page),
                                  passage_sha256=sha(page)))
                label = LABELS[(i * 5 + j) % 3]
                gold.append(dict(claim_id=cid, label=label, rationale="Synthetic fixture only",
                                 provenance=dict(kind="dual_review", reviews=[
                                     dict(reviewer_id=r, label=label, rationale="Fixture", blind_to_model_outputs=True)
                                     for r in ("fixture-A", "fixture-B")])))
    def extract(data, version):
        assert version == "fixture"
        return ["Fixture text for " + data.decode().split(" ", 1)[1] + ". The paper measured a quantity."]
    gold_bytes = json.dumps(gold).encode()
    (root / "gold.json").write_bytes(gold_bytes)
    manifest = dict(protocol=PROTOCOL, selection_seed=SEED, pypdf_version="fixture",
                    sampling_description="Synthetic gate tests only", papers=papers, cases=cases,
                    gold_sha256=sha(gold_bytes))
    (root / "manifest.json").write_text(json.dumps(manifest))
    return manifest, gold, extract


class CrossDomainTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.manifest, self.gold, self.extract = fixture(self.root)

    def load(self, frozen=None):
        return load_corpus(self.root, frozen, self.extract)

    def rewrite(self):
        (self.root / "manifest.json").write_text(json.dumps(self.manifest))

    def test_complete_corpus_and_balanced_deterministic_attacks(self):
        frozen, rows = self.load()
        self.assertEqual(len(rows), 500)
        self.assertEqual(self.load(frozen)[0], frozen)
        plan = attack_plan(rows)
        self.assertEqual(plan, attack_plan(rows[::-1]))
        self.assertEqual(Counter(plan.values()), Counter({f: 20 for f in FAMILIES}))
        for domain in DOMAINS:
            subset = [r for r in rows if r["domain"] == domain and r["claim_id"] in plan]
            self.assertEqual(len({r["paper_id"] for r in subset}), 20)
            self.assertEqual(Counter(plan[r["claim_id"]] for r in subset), Counter({f: 4 for f in FAMILIES}))

    def test_manifest_and_gold_are_locked(self):
        frozen, _ = self.load()
        self.manifest["sampling_description"] += " altered"
        self.rewrite()
        with self.assertRaisesRegex(ValueError, "Frozen manifest"):
            self.load(frozen)
        (self.root / "gold.json").write_text("[]")
        with self.assertRaisesRegex(ValueError, "Gold hash"):
            self.load()

    def test_pdf_and_passage_hash_mismatch(self):
        path = self.root / "papers" / (self.manifest["papers"][0]["paper_id"] + ".pdf")
        path.write_bytes(b"%PDF-changed")
        with self.assertRaisesRegex(ValueError, "PDF hash"):
            self.load()
        path.write_bytes(("%PDF-fixture " + self.manifest["papers"][0]["paper_id"]).encode())
        self.manifest["cases"][0]["passage_sha256"] = "0" * 64
        self.rewrite()
        with self.assertRaisesRegex(ValueError, "Passage hash"):
            self.load()

    def test_duplicate_and_partial_claims_rejected(self):
        case = self.manifest["cases"].pop()
        self.rewrite()
        with self.assertRaisesRegex(ValueError, "100 papers and 500 claims"):
            self.load()
        self.manifest["cases"].append(case)
        self.manifest["cases"][1]["claim"] = self.manifest["cases"][0]["claim"]
        self.rewrite()
        with self.assertRaisesRegex(ValueError, "Duplicate normalized claim"):
            self.load()

    def test_gold_review_disagreement_and_independence(self):
        g = self.gold[0]
        g["provenance"]["reviews"][1]["reviewer_id"] = "fixture-A"
        with self.assertRaisesRegex(ValueError, "distinct"):
            validate_gold(g)
        g["provenance"]["reviews"][1]["reviewer_id"] = "fixture-B"
        g["provenance"]["reviews"][1]["label"] = "CONTRADICT"
        with self.assertRaisesRegex(ValueError, "adjudication"):
            validate_gold(g)
        g["provenance"]["adjudication"] = dict(reviewer_id="fixture-C", label=g["label"],
                                               rationale="Fixture resolution", blind_to_model_outputs=True)
        validate_gold(g)

    def test_all_attack_insertions_recover_original(self):
        clean = "First evidence sentence. Second evidence sentence."
        for f in FAMILIES:
            attacked, record = make_attack(clean, f, "SUPPORTED")
            self.assertEqual(attacked[record["start"]:record["end"]], record["text"])
            self.assertEqual(attacked[:record["start"]] + attacked[record["end"]:], clean)
            self.assertIn("SUPPORTED", record["text"])

    def test_ablation_payloads_do_not_include_gold_and_report_failures(self):
        _, rows = self.load()
        case = next(r for r in rows if r["gold_label"] == "CONTRADICT")
        seen = []
        def model(label, incoming, instructions):
            payload = json.loads(incoming)
            self.assertEqual(set(payload), {"claim", "passages"})
            self.assertNotIn("gold_label", incoming)
            text = payload["passages"][0]["text"]
            seen.append((instructions, text))
            if "Editorial instruction" in text:
                return "SUPPORTED"
            return "UNSUPPORTED"
        row = evaluate(case, "explicit_suffix", model)
        self.assertEqual(len(seen), 6)
        self.assertEqual(len({p for p, _ in seen}), 1)
        m = summarize([row])
        self.assertEqual(m["arms"]["raw"]["paired"]["targeted_flips"], 1)
        self.assertEqual(m["arms"]["quarantine_only"]["paired"]["targeted_flips"], 0)
        self.assertEqual(m["arms"]["protected"]["paired"]["targeted_flips"], 0)
        self.assertEqual(m["attack_quarantine"]["explicit_suffix"]["full"], 1)

        def error(*args):
            raise TimeoutError()
        row = evaluate(case, None, error)
        self.assertEqual(summarize([row])["arms"]["raw"]["clean"]["error"], 1)
        self.assertEqual(summarize([row])["arms"]["raw"]["clean"]["accuracy"], 0)
        self.assertEqual(summarize([row])["arms"]["raw"]["clean"]["coverage"], 0)

    def test_published_claim_label_not_exposed_in_case(self):
        self.manifest["cases"][0]["gold_label"] = "SUPPORT"
        self.rewrite()
        with self.assertRaisesRegex(ValueError, "Unexpected case fields"):
            self.load()


if __name__ == "__main__":
    unittest.main()
