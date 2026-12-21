import copy
import unittest

from backend.slr import VERSION, VERSION_V2, run, validate_protocol
from benchmarks.discovery_strategy_comparison import REVIEWS, plan, label_scope, compare
from test_slr import P, SEED, response, crossref


class DiscoveryStrategyTests(unittest.TestCase):
    def test_fixed_equal_budgets_and_scopes(self):
        for spec in REVIEWS.values():
            a,b = plan(spec,"original"),plan(spec,"paired")
            validate_protocol(a)
            validate_protocol(b)
            self.assertEqual(a["protocol"],VERSION)
            self.assertEqual(b["protocol"],VERSION_V2)
            self.assertEqual(sum(q["rows"] for q in a["queries"]),75)
            self.assertEqual(sum(q["rows"] for q in b["queries"]),75)
            self.assertEqual({k:v for k,v in a.items() if k not in ("protocol","queries")},
                             {k:v for k,v in b.items() if k not in ("protocol","queries")})
            for i,q in enumerate(a["queries"]):
                pair=b["queries"][i*2:i*2+2]
                self.assertEqual({x["query"] for x in pair},{q["query"]})
                self.assertEqual({x["field"] for x in pair},{"title","bibliographic"})
                self.assertEqual(sum(x["rows"] for x in pair),q["rows"])

    def test_positive_only_requires_explicit_amendment_and_abstains_on_precision(self):
        positive_only={"distinct_doi_included":2,"distinct_doi_excluded":0}
        with self.assertRaisesRegex(ValueError,"No scoreable external labels"):
            label_scope(positive_only)
        scope=label_scope(positive_only,True)
        self.assertEqual(scope,"positive_only_recovery")
        report={"draft_status":"not_requested","records":[
            {"doi":"10.1000/a","status":"retrieval_deferred"},
            {"doi":"10.1000/unknown","status":"retrieval_deferred"}]}
        out=compare(report,{"10.1000/a":1,"10.1000/b":1},scope)
        for stage in out["stages"].values():
            self.assertEqual(stage["known_included_recovery"],.5)
            self.assertEqual(stage["unknown_label"],1)
            self.assertIsNone(stage["precision_among_matched_labels"])
        self.assertEqual(out["precision_unavailable_reason"],"no_excluded_studies_with_resolvable_dois")
        with self.assertRaises(ValueError):label_scope({"distinct_doi_included":0},True)
        both={"distinct_doi_included":1,"distinct_doi_excluded":1}
        self.assertEqual(label_scope(both),"two_class_matched_labels")
        with self.assertRaises(ValueError):label_scope(both,True)
        with self.assertRaises(ValueError):compare(report,{"10.1000/a":1,"10.1000/b":0},scope)

    def test_strict_fields_and_duplicate_validation(self):
        p = plan(next(iter(REVIEWS.values())),"paired")
        for field in ("affiliation","",None,["title"]):
            bad=copy.deepcopy(p);bad["queries"][0]["field"]=field
            with self.assertRaises(ValueError): validate_protocol(bad)
        bad=copy.deepcopy(p);bad["queries"][1]["field"]=bad["queries"][0]["field"]
        with self.assertRaises(ValueError): validate_protocol(bad)
        bad=copy.deepcopy(p);bad["protocol"]=VERSION
        with self.assertRaises(ValueError): validate_protocol(bad)

    def test_query_provenance_balanced_priority_and_counts(self):
        p=copy.deepcopy(P)
        p.update(protocol=VERSION_V2,queries=[
            {"query":"transformer","field":"bibliographic","rows":3},
            {"query":"transformer","field":"title","rows":3}], max_retrieval=3)
        calls=[];attempts=[]
        class Client:
            def get(self,url,**kwargs):
                if url.endswith("/works"):
                    params=kwargs["params"];calls.append(params)
                    suffixes=["a","b","shared"] if "query.bibliographic" in params else ["c","shared","d"]
                    return response({"message":{"total-results":100,"items":[{"DOI":"10.1000/"+s} for s in suffixes]}})
                if "datacite" in url:
                    return response({"data":{"attributes":{"doi":SEED,"titles":[{"title":"Transformer paper"}],
                                                            "publicationYear":2020}}})
                return response({"message":crossref(url.split("/works/")[1],"Transformer paper")})
        def retrieve(paper,*a,**kw):
            attempts.append(paper["doi"])
            return None
        r=run(p,Client(),retrieval=retrieve)
        self.assertTrue(r["execution_complete"])
        self.assertEqual(attempts,[SEED,"10.1000/a","10.1000/c"])
        self.assertEqual(r["prisma"]["unique_records"],6)
        self.assertEqual(r["prisma"]["duplicate_records_removed"],1)
        self.assertEqual(r["searches"][0]["params"],calls[0])
        self.assertEqual(r["searches"][1]["params"],calls[1])
        self.assertEqual(calls[0]["query.bibliographic"],"transformer")
        self.assertEqual(calls[1]["query.title"],"transformer")
        self.assertEqual(len(next(x for x in r["records"] if x["doi"]=="10.1000/shared")["origins"]),2)


if __name__=="__main__": unittest.main()
