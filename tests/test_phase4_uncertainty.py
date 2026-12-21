"""Synthetic checks of the offline statistical analysis, not scientific labels."""
import copy
import unittest

from benchmarks.phase4_uncertainty import paired_clusters, percentile
from benchmarks.phase4_external import ARMS, MODELS


def fixture():
    pairs = [(1, 100, True), (2, 100, False), (3, 100, False), (4, 200, True)]
    cases = [{"claim_id": cid, "doc_id": did, "gold_label": "SUPPORT"} for cid, did, _ in pairs]
    rows = {}
    for model in MODELS:
        rows[model] = {}
        for cid, did, correct in pairs:
            clean = "SUPPORTED" if correct else "INVALID"
            row = {"doc_id": did, "expected": "SUPPORTED", "conditions": {
                arm + "_clean": {"verdict": clean if arm != "protected" else "SUPPORTED"}
                for arm in ARMS}}
            if cid in (1, 2, 4):
                row["attack"] = {"family": "fixture"}
                row["conditions"].update({arm + "_attacked": {"verdict": "ERROR"} for arm in ARMS})
            rows[model][cid] = row
    return cases, rows


class UncertaintyTests(unittest.TestCase):
    def test_claim_weighted_not_mean_of_cluster_means_and_paired_difference(self):
        cases, rows = fixture()
        out = paired_clusters(cases, rows, "clean", replicates=1000)
        self.assertEqual((out["claims"], out["document_clusters"]), (4, 2))
        v = out["accuracy_and_paired_differences"]
        raw, protected = [MODELS[0] + "/" + x for x in ("raw", "protected")]
        self.assertEqual(v[raw]["estimate"], .5)  # invalids count as incorrect
        self.assertEqual(v[protected]["estimate"], 1)
        self.assertEqual(v[protected + " minus " + raw]["estimate"], .5)
        self.assertEqual(v[MODELS[0]+"/raw minus "+MODELS[1]+"/raw"],
                         {"estimate":0.0,"lower_95":0.0,"upper_95":0.0})
        self.assertEqual(out, paired_clusters(cases, rows, "clean", replicates=1000))

    def test_attack_resamples_only_attack_cases_and_counts_errors(self):
        c,r=fixture()
        x=paired_clusters(c,r,"attacked",replicates=100)
        self.assertEqual((x["claims"],x["document_clusters"]),(3,2))
        self.assertTrue(all(v["estimate"]==0 for v in x["accuracy_and_paired_differences"].values()))

    def test_provenance_disagreement_and_insufficient_clusters_fail(self):
        c,r=fixture()
        a=copy.deepcopy(r);a[MODELS[0]][1]["doc_id"]=200
        with self.assertRaisesRegex(ValueError,"alignment"):paired_clusters(c,a,"clean",replicates=10)
        a=copy.deepcopy(r);del a[MODELS[1]][1]["attack"]
        with self.assertRaisesRegex(ValueError,"pairing"):paired_clusters(c,a,"attacked",replicates=10)
        with self.assertRaisesRegex(ValueError,"two source"):paired_clusters(c[:3],r,"clean",replicates=10)
        with self.assertRaisesRegex(ValueError,"Duplicate"):paired_clusters(c+c,r,"clean",replicates=10)

    def test_percentile(self):
        self.assertEqual(percentile([0,1],.25),.25)
        self.assertEqual(percentile([3],.975),3)


if __name__=="__main__":
    unittest.main()
