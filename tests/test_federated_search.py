import unittest
from unittest.mock import patch
from backend.federated_search import PROVIDERS, ALLOCATION, discover, parse, request, validate_groups, datacite_hold
from benchmarks.final_scientific_validation import COHORT, score
from benchmarks.published_review_discovery import protocol
from test_slr import response

class Client:
    def __init__(self, provider, fail=False):
        self.provider,self.fail=provider,fail
        self.calls=[]
    def get(self,url,**kwargs):
        self.calls.append(kwargs)
        p=kwargs["params"]
        if self.fail:
            return response({},url,429)
        n=p.get("rows",p.get("pageSize",p.get("limit",p.get("page[size]"))))
        prefix={"Crossref":"cr","Europe PMC":"ep","Semantic Scholar":"ss","DataCite":"dc"}[self.provider]
        ids=[f"10.1234/{prefix}{i}" for i in range(n)]
        if prefix=="cr":
            return response({"message":{"items":[{"DOI":d} for d in ids],"total-results":n}},url)
        if prefix=="ep":
            return response({"resultList":{"result":[{"doi":d} for d in ids]},"hitCount":n},url)
        if prefix=="ss":
            return response({"data":[{"externalIds":{"DOI":d}} for d in ids],"total":n},url)
        return response({"data":[{"id":d,"attributes":{"doi":d}} for d in ids],"meta":{"total":n}},url)

class FederatedTests(unittest.TestCase):
    def setUp(self):
        self.spec=COHORT["Adamo_2021"]
        self.plan=protocol(self.spec,"expanded")
        self.clients={s:Client(s) for s in PROVIDERS}

    def test_native_request_and_strict_concepts(self):
        for p in PROVIDERS:
            url,params=request(p,"topic query",self.spec["groups"][0],[1900,2021],20)
            self.assertTrue(url.startswith("https://"))
            if p=="Europe PMC":
                self.assertIn("TITLE_ABS:",params["query"])
            if p=="DataCite":
                self.assertIn("publicationYear:",params["query"])
        with self.assertRaises(ValueError):
            validate_groups([["process OR *:*"],["model"]])

    def test_invalid_data_cite_identity_and_missing_doi(self):
        r=response({"data":[{"id":"10.1234/a","attributes":{"doi":"10.1234/b"}}],"meta":{"total":1}})
        self.assertEqual(parse("DataCite",r,2)[0],[None])
        r=response({"data":[{"externalIds":None}],"total":1})
        self.assertEqual(parse("Semantic Scholar",r,2)[0],[None])

    def test_equal_budget_dedup_scoring_secret_and_shared_prefix(self):
        self.assertEqual(sum(ALLOCATION.values())*3,150)
        with patch("backend.federated_search.verify",return_value={"metadata":{},"status":"retrieval_deferred"}) as verify:
            r=discover(self.plan,self.spec["groups"],self.clients,semantic_key="secret-value")
        self.assertEqual(r["actual_rows"],{"crossref_baseline":150,"federated":150})
        self.assertEqual(len(r["records"]),80)
        self.assertEqual(verify.call_count,80)
        self.assertNotIn("secret-value",str(r))
        self.assertTrue(all(c["headers"]=={"x-api-key":"secret-value"} for c in self.clients["Semantic Scholar"].calls))
        self.assertTrue(all(c["headers"]=={} for p in PROVIDERS if p!="Semantic Scholar" for c in self.clients[p].calls))
        m=score(r,{"10.1234/cr30":1,"10.1234/ss0":1,"10.1234/cr0":1,"10.1234/dc0":0})
        self.assertEqual(m["arms"]["crossref_baseline"]["discovered"],2)
        self.assertEqual(m["arms"]["federated"]["discovered"],2)
        self.assertEqual(m["providers"]["Semantic Scholar"]["exclusive_known_included"],1)

    def test_datacite_identity_verified_but_manual_gate_preserved(self):
        class Exact:
            def get(self,url):
                return response({"data":{"id":"10.1234/example","attributes":{"doi":"10.1234/example",
                    "state":"findable","titles":[{"title":"Example"}],"publicationYear":2020}}},url)
        prior={"status":"metadata_unavailable"}
        r=datacite_hold("10.1234/example",Exact(),prior)
        self.assertEqual(r["status"],"metadata_review_required")
        self.assertEqual(r["metadata"]["source"],"DataCite")
        self.assertEqual(datacite_hold("10.1234/other",Exact(),prior)["status"],"metadata_unavailable")

    def test_provider_failure_preserves_partial_but_not_complete(self):
        self.clients["Semantic Scholar"]=Client("Semantic Scholar",True)
        with patch("backend.federated_search.verify",return_value={"status":"metadata_unavailable"}):
            r=discover(self.plan,self.spec["groups"],self.clients)
        self.assertFalse(r["execution_complete"])
        self.assertTrue(r["arm_search_complete"]["crossref_baseline"])
        self.assertFalse(r["arm_search_complete"]["federated"])
        self.assertEqual(r["actual_rows"]["federated"],120)
        self.assertEqual(sum(s["status"]=="failed" for s in r["searches"]),3)
        self.assertEqual(sum("params" in c for c in self.clients["DataCite"].calls),3)


def test_unscoreable_frozen_review_is_reported_without_search():
    from benchmarks.final_scientific_validation import evaluate_frozen
    from unittest.mock import Mock
    search=Mock(side_effect=AssertionError("ineligible cohort must not search"))
    with patch("benchmarks.final_scientific_validation.labels_from_csv",
               return_value=({"distinct_doi_included":0,"distinct_doi_excluded":1},{"10.1234/x":0},[])):
        result=evaluate_frozen("Kapuka_2021",b"test",search)
    assert result["execution_complete"] is False
    assert result["evaluation_status"]=="unscoreable_cohort"
    assert result["arms"] is None
    search.assert_not_called()


def test_semantic_scholar_respects_extended_retry_after():
    import httpx
    from backend.slr import PacedClient
    clock=[0]
    class Retry:
        def __init__(self): self.n=0
        def get(self,url,**kwargs):
            self.n+=1
            if self.n==1:
                return httpx.Response(429,headers={"Retry-After":"65"})
            return httpx.Response(200)
    retry=Retry()
    pacer=PacedClient(retry,clock=lambda:clock[0],sleep=lambda s:clock.__setitem__(0,clock[0]+s),
                     min_interval=10,max_cooldown=120,attempts=4,retry_base=15)
    assert pacer.get("https://api.semanticscholar.org").status_code==200
    assert clock[0]==65
    pacer.get("https://api.semanticscholar.org")
    assert clock[0]==75
