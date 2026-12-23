"""Synthetic regression tests, not reviewer or scientific performance results."""
import copy
import unittest

from backend.phase5_review import compare, resolve, template
from backend.slr import FUSION_VERSION, counts, run, validate_protocol
from benchmarks.phase5_discovery import plan, score
from test_slr import P, Client, MATCH, OTHER, DEFER, MISSING, response, retrieval


class FusionClient(Client):
    def get(self, url, **kwargs):
        if "europepmc" in url:
            return response({"resultList":{"result":[{"doi":DEFER},{"doi":MATCH}]},
                             "hitCount":2},url)
        if url.endswith("/works"):
            return response({"message":{"items":[{"DOI":OTHER},{"DOI":MATCH},{"DOI":MATCH}],
                                        "total-results":3}},url)
        return super().get(url, **kwargs)


def filled(t, rid, label):
    out = copy.deepcopy(t)
    out.update(reviewer_id=rid, blind_to_other_reviews_and_model_verdicts=True)
    for a in out["answers"]:
        a.update(label=label, rationale="Synthetic judgment")
    return out


class Phase5Tests(unittest.TestCase):
    def test_plans_equal_budget_and_no_seeds(self):
        for r in ("Abgaz_2023","Lewowski_2021","Brons_2024"):
            for s in ("crossref","fusion","domain_fusion"):
                p = validate_protocol(plan(r,s))
                self.assertEqual(sum(q["rows"] for q in p["queries"]),150)
                self.assertEqual(p["seed_dois"],[])
        self.assertEqual(sum(q["rows"] for q in plan("Brons_2024","fusion")["queries"]
                             if q["database"]=="Europe PMC"),75)
        self.assertTrue(all("TITLE_ABS:" in q["query"] for q in
                            plan("Brons_2024","domain_fusion")["queries"] if q["database"]=="Europe PMC"))

    def test_fusion_dedup_and_per_registry_contribution(self):
        p = copy.deepcopy(P)
        p.update(protocol=FUSION_VERSION, seed_dois=[], queries=[
            {"database":"Crossref","query":"transformer","rows":10},
            {"database":"Europe PMC","query":"transformer","rows":10}])
        r = run(p,FusionClient(),metadata_only=True)
        self.assertEqual(r["records"][0]["doi"],MATCH)
        self.assertEqual(counts(r)["duplicate_records_removed"],2)
        m = score(r,{MATCH:1,DEFER:1,OTHER:0})
        self.assertEqual(m["by_database"]["Europe PMC"]["exclusive_known_included"],1)
        self.assertEqual(m["comparison"]["stages"]["discovered"]["known_included_recovery"],1)

    def test_blind_screen_includes_machine_exclusions_and_missing(self):
        r = run(copy.deepcopy(P),Client(),metadata_only=True)
        t = template(r,"screening")
        self.assertIn(OTHER,[c["id"] for c in t["cases"]])
        self.assertIn(MISSING,t["unavailable_metadata"])
        self.assertTrue(all("status" not in c and "reason" not in c for c in t["cases"]))
        a,b = filled(t,"A","include"),filled(t,"B","exclude")
        stats, third = compare(t,a,b)
        self.assertEqual(stats["agreement"],0)
        with self.assertRaises(ValueError):
            resolve(t,a,b)
        final = resolve(t,a,b,filled(third,"C","unclear"))
        self.assertFalse(final["scientific_readiness"])
        self.assertTrue(all(c["label"]=="unclear" for c in final["decisions"]))
        with self.assertRaises(ValueError):
            compare(t,a,filled(t,"a","include"))
        b["answers"][0]["case_sha256"]="0"*64
        with self.assertRaises(ValueError):
            compare(t,a,b)

    def test_evidence_provenance_and_blind_review(self):
        r = run(copy.deepcopy(P),Client(),retrieval=retrieval,
                writer=lambda objective,evidence,revise: {
                    "sources": {f"E{i+1}":e for i,e in enumerate(evidence)},
                    "claims":[{"claim":"The sample was evaluated.","citations":["E1"],
                               "status":"model_supported_not_human_verified"}]})
        t = template(r,"evidence")
        self.assertNotIn("status",t["cases"][0])
        a,b = filled(t,"A","supported"),filled(t,"B","supported")
        self.assertEqual(resolve(t,a,b)["decisions"][0]["label"],"supported")
        r["draft_evidence"][0]["passage"]="Tampered"
        with self.assertRaisesRegex(ValueError,"provenance"):
            template(r,"evidence")


if __name__ == "__main__":
    unittest.main()
