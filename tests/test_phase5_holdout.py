import unittest
from backend.slr import validate_protocol
from benchmarks.phase5_holdout import COHORT, STRATEGIES, plan, summarize
from benchmarks.published_review_discovery import REVIEWS

class HoldoutTests(unittest.TestCase):
    def test_disjoint_frozen_cohort(self):
        self.assertFalse(set(COHORT) & set(REVIEWS))
        for review in COHORT:
            for strategy in STRATEGIES:
                p = validate_protocol(plan(review,strategy))
                self.assertEqual(sum(q["rows"] for q in p["queries"]),150)
                self.assertEqual(p["seed_dois"],[])
                self.assertEqual(p,plan(review,strategy))

    def test_aggregate_rejects_incomplete_and_duplicate(self):
        with self.assertRaises(ValueError):
            summarize([])
        with self.assertRaises(ValueError):
            summarize([{"review":"Deckers_2022","strategy":"crossref"}]*9)

    def test_complete_aggregate_checks_provenance(self):
        from backend.slr import sha, canonical
        from benchmarks.published_review_discovery import DATASET_COMMIT
        items=[]
        for review, spec in COHORT.items():
            for strategy in STRATEGIES:
                items.append({"review":review,"strategy":strategy,"dataset_commit":DATASET_COMMIT,
                              "protocol_sha256":sha(canonical(plan(review,strategy))),
                              "label_blob":spec["blob"],"label_sha256":sha(review),
                              "label_counts":{"distinct_doi_included":5},
                              "actual_rows":100,"report":{"execution_complete":True},
                              "comparison":{"stages":{"discovered":{"known_included":2},
                                                      "retained_by_rules":{"known_included":1}}}})
        summary=summarize(items)
        self.assertEqual(summary["totals"]["crossref"]["denominator"],15)
        self.assertEqual(summary["totals"]["crossref"]["counts"]["discovered"],6)
        items[0]["label_sha256"]="wrong"
        with self.assertRaisesRegex(ValueError,"Inconsistent"):
            summarize(items)
