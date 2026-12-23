import unittest
from benchmarks.published_review_discovery import git_blob, labels_from_csv, evaluate, protocol, REVIEWS
from backend.slr import validate_protocol


class PublishedReviewTests(unittest.TestCase):
    def test_all_frozen_protocols_valid(self):
        for s in REVIEWS.values():
            baseline, expanded = protocol(s), protocol(s, "expanded")
            validate_protocol(baseline)
            validate_protocol(expanded)
            diversified = protocol(s, "diversified")
            validate_protocol(diversified)
            self.assertEqual(sum(q["rows"] for q in diversified["queries"]), 150)
            self.assertEqual(len(diversified["queries"]), 6)
            self.assertEqual(diversified["seed_dois"], [])
            self.assertEqual(sum(q["rows"] for q in baseline["queries"]), 75)
            self.assertEqual(sum(q["rows"] for q in expanded["queries"]), 150)
            self.assertEqual([q["query"] for q in baseline["queries"]],
                             [q["query"] for q in expanded["queries"]])
            self.assertEqual(expanded["seed_dois"], [])
            self.assertEqual(baseline["include_title_any"], expanded["include_title_any"])

    def test_missing_duplicate_conflicted_labels_and_unknown_are_not_negatives(self):
        data=b'doi,label_included\n10.1000/a,1\nhttps://doi.org/10.1000/A,1\n10.1000/b,0\n10.1000/c,0\n10.1000/c,1\n,1\n10.1000/e,1\n'
        counts,gold,conflicts=labels_from_csv(data,git_blob(data))
        self.assertEqual(counts["included_rows_without_doi"],1)
        self.assertEqual(counts["distinct_doi_included"],2)
        self.assertEqual(conflicts,["10.1000/c"])
        with self.assertRaisesRegex(ValueError,"blob mismatch"):labels_from_csv(data,"0"*40)
        report={"draft_status":"not_requested","records":[
            {"doi":"10.1000/a","status":"screen_excluded"},{"doi":"10.1000/b","status":"retrieval_deferred"},
            {"doi":"10.1000/unknown","status":"retrieval_deferred"}]}
        out=evaluate(report,gold)
        self.assertEqual(out["stages"]["discovered"]["known_included_recovery"],.5)
        self.assertEqual(out["stages"]["discovered"]["unknown_label"],1)
        self.assertEqual(out["stages"]["retained_by_rules"]["unknown_label"],1)
        self.assertEqual(out["known_included_not_discovered"],["10.1000/e"])
        self.assertEqual(out["known_included_discovered_not_retained"],["10.1000/a"])


if __name__=="__main__":unittest.main()
