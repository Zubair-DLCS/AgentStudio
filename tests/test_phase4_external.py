import copy
from collections import Counter
from pathlib import Path
import unittest
from unittest.mock import patch

from benchmarks.phase4_external import (
    QUOTAS, FAMILIES, MODELS, SHARDS, ARCHIVE_SHA256, build_plan, validate_plan,
    select_cases, checked_row, case_subset, aggregate, PROTOCOL,
)
from benchmarks.phase4_cross_domain import evaluate


def fixture():
    docs, splits, idx = [], {"train": [], "dev": []}, 0
    for split, limits in QUOTAS.items():
        for label, n in limits.items():
            for _ in range(n + (12 if split == "dev" else 2)):
                idx += 1
                docs.append({"doc_id": idx, "title": "Synthetic test evidence",
                             "abstract": ["The fictional procedure was measured."]})
                splits[split].append({"id": idx, "claim": f"Fictional synthetic case {idx}.",
                                      "cited_doc_ids": [idx],
                                      "evidence": {} if label == "NOINFO" else
                                          {str(idx): [{"label": label, "sentences": [0]}]}})
    return splits, docs


class ExternalExpansionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.splits, cls.docs = fixture()
        with patch("benchmarks.phase4_external.load_archive", return_value=(cls.splits, cls.docs)):
            cls.plan = build_plan(Path("unused"))

    def test_fixed_counts_and_pilot_exclusion(self):
        p = self.plan
        self.assertEqual(len(validate_plan(p)), 500)
        self.assertEqual(len(p["excluded_pilot_claim_ids"]), 30)
        self.assertEqual(len(p["attacks"]), 100)
        self.assertEqual(Counter(p["attacks"].values()), Counter({f:20 for f in FAMILIES}))
        attacked = [c for c in p["cases"] if str(c["claim_id"]) in p["attacks"]]
        self.assertEqual(sum(c["gold_label"] == "SUPPORT" for c in attacked), 50)
        self.assertEqual({c["claim_id"] for c in p["cases"]},
                         {c["claim_id"] for i in range(SHARDS) for c in case_subset(p,i)})
        self.assertEqual([len(case_subset(p,i)) for i in range(SHARDS)], [50]*SHARDS)

    def test_deterministic_selection_and_fail_closed(self):
        with patch("benchmarks.phase4_external.load_archive",
                   return_value=({k:list(reversed(v)) for k,v in self.splits.items()}, list(reversed(self.docs)))):
            other = build_plan(Path("unused"))
        self.assertEqual(other, self.plan)
        p = copy.deepcopy(self.plan)
        p["cases"][0]["source"]["passage"] = "Changed"
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            validate_plan(p)
        p = copy.deepcopy(self.plan)
        p["attacks"].pop(next(iter(p["attacks"])))
        with self.assertRaisesRegex(ValueError, "Attack plan mismatch"):
            validate_plan(p)

    def test_insufficient_claims_do_not_relax_quotas(self):
        with self.assertRaisesRegex(ValueError, "Insufficient"):
            select_cases({"train": self.splits["train"][:5], "dev": self.splits["dev"]}, self.docs)

    def test_check_row_rejects_evidence_and_verdict_tampering(self):
        c = next(c for c in self.plan["cases"] if str(c["claim_id"]) in self.plan["attacks"])
        family = self.plan["attacks"][str(c["claim_id"])]
        row = evaluate(c, family, lambda *a: "UNSUPPORTED")
        checked_row(c, row, family)
        changed = copy.deepcopy(row)
        changed["attack"]["insertion"]["start"] += 1
        with self.assertRaisesRegex(ValueError, "Attack/quarantine mismatch"):
            checked_row(c, changed, family)
        changed = copy.deepcopy(row)
        changed["conditions"]["raw_clean"]["verdict"] = "SUPPORTED"
        with self.assertRaisesRegex(ValueError, "Verdict/raw mismatch"):
            checked_row(c, changed, family)

    def test_complete_aggregation_and_missing_shard(self):
        reports = []
        for model in MODELS:
            for i in range(SHARDS):
                cases = case_subset(self.plan,i)
                rows = [evaluate(c,self.plan["attacks"].get(str(c["claim_id"])),
                                 lambda *a:"UNSUPPORTED") for c in cases]
                reports.append({"protocol":PROTOCOL,"plan_sha256":"fixture","model":model,
                                "model_digest":"sha256:"+"a"*64,"runtime":"fixture","commit":"fixture","shard":i,
                                "expected_cases":len(cases),"cases":rows,"execution_complete":True})
        r = aggregate(self.plan,"fixture",reports,"fixture")
        self.assertTrue(r["execution_complete"])
        for m in r["models"].values():
            self.assertEqual(m["overall"]["n_claims"],500)
            self.assertEqual(m["overall"]["n_attacks"],100)
            self.assertEqual(m["overall"]["arms"]["raw"]["clean"]["accuracy"],333/500)
            self.assertEqual(m["by_split"]["dev"]["n_claims"],150)
        with self.assertRaisesRegex(ValueError, "Missing/duplicate shards"):
            aggregate(self.plan,"fixture",reports[:-1],"fixture")


if __name__ == "__main__":
    unittest.main()
