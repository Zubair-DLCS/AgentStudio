import unittest
from unittest.mock import patch
from backend.deep_discovery import search_pages, citation_candidates, discover, seed_matches
from benchmarks.phase6_discovery import COHORT, score
from benchmarks.published_review_discovery import protocol
from test_slr import response

class PageClient:
    def __init__(self, repeat=False):
        self.calls=[]
        self.repeat=repeat
    def get(self,url,**kwargs):
        p=kwargs["params"]
        self.calls.append(p.copy())
        second=p.get("offset",0)>0 and not self.repeat
        start=50 if second else 0
        return response({"message":{"items":[{"DOI":f"10.1234/p{i}"} for i in range(start,start+50)],
                                    "total-results":100,"next-cursor":"next"}})

class GraphClient:
    def get(self,url,**kwargs):
        a="omid:br/1 doi:10.1234/seed"
        b="omid:br/2 doi:10.1234/candidate"
        return response([{"cited":a,"citing":b},{"cited":"doi:10.1234/wrong","citing":b},
                         {"cited":a,"citing":"doi:10.1234/seed"},
                         {"cited":a,"citing":"doi:10.1234/a doi:10.1234/b"}])

class DeepTests(unittest.TestCase):
    def test_pagination_provenance_and_cap(self):
        p=protocol(COHORT["Chueca_2023"],"expanded")
        c=PageClient()
        pages,ids=search_pages(p,c,2)
        self.assertEqual(len(pages),6)
        self.assertEqual(len(ids),100)
        self.assertEqual(sum(x["returned"] for x in pages),300)
        self.assertNotIn("offset",c.calls[0])
        self.assertEqual(c.calls[1]["offset"],50)
        self.assertEqual(c.calls[0]["filter"],c.calls[1]["filter"])
        with self.assertRaises(ValueError):
            search_pages(p,c,4)

    def test_repeated_page_fails_closed(self):
        p=protocol(COHORT["Chueca_2023"],"expanded")
        pages,_=search_pages(p,PageClient(repeat=True),2)
        self.assertEqual(sum(x["status"]=="failed" for x in pages),3)

    def test_edge_direction_identity_and_ambiguous_ids(self):
        ids,info=citation_candidates("10.1234/seed","citations",GraphClient())
        self.assertEqual(ids,["10.1234/candidate"])
        self.assertEqual(info["invalid_edges"],3)
        ids,_=citation_candidates("10.1234/seed","references",GraphClient())
        self.assertEqual(ids,[])

    def test_nested_stage_recall_and_bounded_seed_choice(self):
        p=protocol(COHORT["Chueca_2023"],"expanded")
        with patch("backend.deep_discovery.verify",return_value={"status":"retrieval_deferred","metadata":{}}),patch(
                "backend.deep_discovery.citation_candidates",return_value=(["10.1234/new"],{"status":"completed"})) as graph:
            r=discover(p,PageClient(),pages=2)
        self.assertEqual(graph.call_count,4)
        self.assertEqual(len(r["citation_seeds"]),2)
        m=score(r,{"10.1234/p1":1,"10.1234/p51":1,"10.1234/new":1,"10.1234/p2":0})
        self.assertEqual([m[s]["known_included_retained"] for s in ("first_pages","deep_pages","citation_expanded")],[1,2,3])
        self.assertTrue(r["execution_complete"])

    def test_seed_groups_require_both_concepts(self):
        groups=[["game","games"],["software","development"]]
        self.assertFalse(seed_matches({"status":"retrieval_deferred","metadata":{"title":"A game of chance"}},groups))
        self.assertTrue(seed_matches({"status":"retrieval_deferred","metadata":{"title":"Software development for games"}},groups))
        self.assertFalse(seed_matches({"status":"security_review_required","metadata":{"title":"Software development for games"}},groups))

    def test_citation_failure_is_not_silent_success(self):
        p=protocol(COHORT["Chueca_2023"],"expanded")
        with patch("backend.deep_discovery.verify",return_value={"status":"retrieval_deferred","metadata":{}}),patch(
                "backend.deep_discovery.citation_candidates",side_effect=TimeoutError):
            r=discover(p,PageClient(),pages=1)
        self.assertFalse(r["execution_complete"])
        self.assertEqual(len(r["citation_searches"]),4)
