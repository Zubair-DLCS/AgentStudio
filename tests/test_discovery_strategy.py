import copy
import unittest

from backend.slr import VERSION, VERSION_V2, run, validate_protocol
from benchmarks.discovery_strategy_comparison import REVIEWS, plan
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
