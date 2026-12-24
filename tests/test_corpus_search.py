import pytest
from backend import corpus_search as c
from backend.corpus_acquire import collect
from fastapi.testclient import TestClient
from backend.main import app

def test_import_keeps_non_doi_and_ignores_labels():
    data=b"title,abstract,doi,included\nfirst,alpha,10.1234/a,1\ncopy,beta,10.1234/a,0\nsecond,beta,,1\n,,,"
    docs,dup,n=c.parse_export(data,"csv")
    assert n==4 and len(docs)==3 and dup==[{"row":1,"duplicate_of":0}]
    assert docs[-1].doi is None and not hasattr(docs[0],"included")
    r=c.CorpusRanker(docs,"alpha study")
    assert set(r.rank({}))=={0,1,2}
    assert r.rank({0:1,1:0})==[2]

def test_ris_and_no_auto_exclusion():
    docs,dup,n=c.parse_export(b"TY  - JOUR\nTI  - Test\nAB  - Abstract\nDO  - 10.1234/a\nER  -\n","ris")
    assert docs[0].title=="Test" and docs[0].doi=="10.1234/a"
    with pytest.raises(ValueError):c.parse_export(b"TY  - JOUR\nTI  - Test","ris")

def test_api_persistence_and_review(monkeypatch,tmp_path):
    monkeypatch.setenv("AGENTSTUDIO_DB",str(tmp_path/"db.sqlite"))
    client=TestClient(app)
    r=client.post("/research/corpus/import",params={"fmt":"csv","source":"export","question":"alpha study"},
                  content=b"title,abstract,doi\nalpha,positive,10.1234/a\nbeta,negative,10.1234/b")
    assert r.status_code==200
    token=r.json()["token"];url="/research/corpus/"+token
    assert client.get(url+"/next").json()["remaining"]==2
    assert client.post(url+"/decision",json={"record_id":"0","label":1,"reason":"Reviewer's decision"}).status_code==200
    assert client.post(url+"/decision",json={"record_id":"0","label":0,"reason":"second"}).status_code==400
    assert client.get(url+"/next").json()["remaining"]==1
    assert client.get(url+"/audit").json()["decisions"]["0"]["label"]==1
    assert client.delete(url).status_code==200
    assert client.get(url+"/next").status_code==404

def test_acquisition_ledger_and_partial_coverage(monkeypatch,tmp_path):
    import httpx
    monkeypatch.setenv("AGENTSTUDIO_DB",str(tmp_path/"db.sqlite"))
    class Client:
        def get(self,url,**kwargs):
            return httpx.Response(200,request=httpx.Request("GET",url),json={"message":{
                "items":[{"DOI":"10.1234/a","title":["alpha"],"abstract":"<p>abstract</p>"}],"total-results":1}})
    token,m=collect([{"provider":"Crossref","query":"alpha study","years":[2000,2024],"pages":1}],
                    "alpha study",{"Crossref":Client()})
    assert m["acquisition"]["all_sources_exhausted"]
    assert not m["global_coverage_verified"] and m["unique_records"]==1
    assert c.read(token)[2][0].abstract.strip()=="abstract"

def test_no_external_without_consent():
    client=TestClient(app)
    assert client.post("/research/corpus/collect",json={"sources":[{"provider":"Crossref","query":"alpha study","years":[2000,2024],"pages":1}],"question":"alpha study","allow_external":False}).status_code==400

def test_multi_export_fills_abstract_and_keeps_all_origins(monkeypatch,tmp_path):
    import base64
    monkeypatch.setenv("AGENTSTUDIO_DB",str(tmp_path/"db.sqlite"))
    client=TestClient(app)
    files=[b"Title,Abstract,DOI\nAlpha,,10.1234/a\nMissing DOI,Text,",
           b"TY  - JOUR\nTI  - Alpha variant\nAB  - Complementary abstract\nDO  - 10.1234/a\nER  -\n"]
    r=client.post("/research/corpus/import-many",json={"question":"alpha study","exports":[
        {"fmt":fmt,"source":fmt,"data_base64":base64.b64encode(data).decode()} for fmt,data in zip(("csv","ris"),files)]})
    assert r.status_code==200,r.text
    token=r.json()["token"];m=r.json()["manifest"];rows=c.read(token)[2]
    assert [x["sha256"] for x in m["inputs"]]==[c.sha(data) for data in files]
    assert m["metadata_field_sources"]["0"]=={"title":0,"abstract":2}
    assert rows[0].title=="Alpha" and rows[0].abstract=="Complementary abstract"
    assert m["records_imported"]==3 and m["unique_records"]==2 and m["missing_doi"]==1

def test_native_dblp_and_epmc_union(monkeypatch,tmp_path):
    import httpx
    monkeypatch.setenv("AGENTSTUDIO_DB",str(tmp_path/"db.sqlite"))
    class Client:
        def get(self,url,**kwargs):
            if "dblp.org" in url:
                assert kwargs["params"]["app"]=="AgentStudio_2.0"
                d={"result":{"hits":{"@total":"3","hit":[{"info":{"title":"Alpha","doi":"10.1234/a","year":"2022"}},{"info":{"title":"No DOI","year":"2022"}},{"info":{"title":"Old","year":"1999"}}]}}}
            else:d={"resultList":{"result":[{"doi":"10.1234/a","title":"Alpha","abstractText":"Supplemented abstract"}]},"hitCount":1}
            return httpx.Response(200,json=d,request=httpx.Request("GET",url))
    client=Client()
    token,m=collect([{"provider":p,"query":"alpha study","years":[2000,2024],"pages":1} for p in ["DBLP","Europe PMC"]],"alpha study",{"DBLP":client,"Europe PMC":client})
    assert m["unique_records"]==2 and m["missing_abstract"]==1
    assert m["acquisition"]["ledger"][0]["date_filtered"]==1
    assert c.read(token)[2][0].abstract=="Supplemented abstract"

def test_evidence_only_actual_xml_identity_license_and_hash(monkeypatch,tmp_path):
    import httpx
    from backend import slr,slr_workspace
    monkeypatch.setenv("AGENTSTUDIO_DB",str(tmp_path/"db.sqlite"))
    token,_=c.create(b"title,abstract,doi\nAlpha study,Alpha evidence,10.1234/a\nWrong study,Unknown,10.1234/b","csv","fixture","alpha study")
    c.decide(token,"0",1,"potentially relevant")
    c.decide(token,"1",0,"outside topic")
    p=dict(protocol=slr.VERSION,research_question="alpha study",queries=[],seed_dois=[],year_range=[2000,2025],
      eligible_types=["journal-article"],include_title_any=[],exclude_title_any=[],max_retrieval=1,max_passages_per_paper=5,max_evidence_passages=5)
    with pytest.raises(ValueError):c.followup(token,["1"],p)
    p=c.followup(token,["0"],p)
    xml=b'<article xmlns:xlink="http://www.w3.org/1999/xlink"><front><article-meta><article-id pub-id-type="doi">10.1234/a</article-id><permissions><license xlink:href="https://creativecommons.org/licenses/by/4.0/"/></permissions></article-meta></front><body><p>The alpha study documented evidence using an independently controlled experimental dataset.</p></body></article>'
    def handler(req):
        if req.url.host=="api.crossref.org":
            return httpx.Response(200,json={"message":{"DOI":"10.1234/a","title":["Alpha study"],"published":{"date-parts":[[2022]]},"type":"journal-article"}})
        if req.url.path.endswith("/search"):return httpx.Response(200,json={"resultList":{"result":[{"doi":"10.1234/a","pmcid":"PMC123","isOpenAccess":"Y"}]}})
        return httpx.Response(200,content=xml)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        report=slr.run(p,client,evidence_only=True,writer=lambda *_a,**_k:pytest.fail("No model call"))
    assert report["draft_review"] is None and report["draft_status"]=="not_requested_evidence_only"
    assert report["records"][0]["retrieval"]["license_url"]=="https://creativecommons.org/licenses/by/4.0/"
    assert report["evidence"][0]["sha256"]==slr.sha(xml)
    assert report["evidence"][0]["passage_sha256"]==slr.sha(report["evidence"][0]["passage"])

def test_linked_protocol_provenance_and_changed_selection_rejection(monkeypatch,tmp_path):
    from backend import slr,slr_workspace as ws
    monkeypatch.setenv("AGENTSTUDIO_DB",str(tmp_path/"db.sqlite"))
    token,m=c.create(b"title,doi\nAlpha study,10.1234/a","csv","fixture","alpha study")
    c.decide(token,"0",1,"potentially relevant")
    p=dict(protocol=slr.VERSION,research_question="alpha study",queries=[],seed_dois=["10.1234/a"],year_range=[2000,2025],
      eligible_types=["journal-article"],include_title_any=[],exclude_title_any=[],max_retrieval=1,max_passages_per_paper=5,max_evidence_passages=5)
    req=ws.StartRequest(protocol=p,metadata_only=False,evidence_only=True,allow_external=True,corpus={"token":token,"record_ids":["0"]})
    proof=ws.validate_start(req)
    assert proof["manifest_sha256"]==m["manifest_sha256"] and proof["selected"]==[{"doi":"10.1234/a","record_id":"0"}]
    p["seed_dois"]=["10.1234/b"]
    response=TestClient(app).post("/research/protocol/run",json={"protocol":p,"metadata_only":False,"evidence_only":True,"allow_external":True,"corpus":{"token":token,"record_ids":["0"]}})
    assert response.status_code==400

def test_explicit_license_required_for_corpus_evidence():
    from backend.autonomous import retrieve
    import httpx
    xml=b'<article><front><article-meta><article-id pub-id-type="doi">10.1234/a</article-id></article-meta></front><body><p>Alpha study evidence without explicit reuse permission.</p></body></article>'
    def handler(req):
        if req.url.path.endswith("/search"):return httpx.Response(200,json={"resultList":{"result":[{"doi":"10.1234/a","pmcid":"PMC123","isOpenAccess":"Y"}]}})
        return httpx.Response(200,content=xml)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        assert retrieve({"doi":"10.1234/a","title":"Alpha study"},"Alpha study",client,require_license=True) is None

def test_validation_plan_has_no_doi_seeds():
    from benchmarks.corpus_end_to_end import source_plan,COHORT,METHODS,TARGET
    for review,spec in COHORT.items():
        plan=source_plan(review)
        assert 3<=len(plan)<=8 and all(set(s)=={"provider","query","years","pages"} for s in plan)
        assert all("10." not in s["query"] and s["years"]==METHODS[review].get("years",spec["years"]) for s in plan)
        assert sum(s["pages"] for s in plan)*100<=c.MAX_ROWS and TARGET==.95

def test_public_cross_domain_index_adapters(monkeypatch,tmp_path):
    import httpx
    from backend.corpus_acquire import request,parse
    monkeypatch.setenv("AGENTSTUDIO_DB",str(tmp_path/"db.sqlite"))
    _,params,_=request("OpenAlex","climate adaptation",1900,2021,"*",1,None,None)
    assert params["page"]==2 and "cursor" not in params and "api_key" not in params
    _,params,_=request("OpenAIRE","climate adaptation",1900,2021,"*",1,None,None)
    assert params["page"]==2 and params["fromPublicationYear"]==1900
    x={"header":{"numFound":1},"results":[{"mainTitle":"Climate adaptation","descriptions":["Climate adaptation evidence"],"pids":[{"scheme":"doi","value":"10.1234/a"}]}]}
    _,_,_,fn=parse("OpenAIRE",x)
    assert fn(x["results"][0])==("Climate adaptation","Climate adaptation evidence","10.1234/a",None)
    x["results"][0]["pids"].append({"scheme":"doi","value":"10.1234/b"})
    assert fn(x["results"][0])[2]==""


def test_openalex_rate_limit_circuit_preserves_failure_and_other_sources(monkeypatch,tmp_path):
    import httpx
    monkeypatch.setenv("AGENTSTUDIO_DB",str(tmp_path/"db.sqlite"))
    class Limited:
        calls=0
        def get(self,url,**kwargs):
            self.calls+=1
            return httpx.Response(429,headers={"Retry-After":"90"},request=httpx.Request("GET",url))
    class Available:
        def get(self,url,**kwargs):
            return httpx.Response(200,request=httpx.Request("GET",url),json={"message":{"items":[{"DOI":"10.1234/a","title":["alpha"]}],"total-results":1}})
    provider=Limited()
    token,m=collect([{"provider":p,"query":"alpha study","years":[2000,2024],"pages":2}
                     for p in ["OpenAlex","Crossref","OpenAlex"]],"alpha study",
                    {"OpenAlex":provider,"Crossref":Available()})
    assert provider.calls==1 and m["unique_records"]==1
    assert not m["acquisition"]["execution_complete"]
    assert m["acquisition"]["ledger"][0]["http_status"]==429
    assert m["acquisition"]["ledger"][0]["rate_limit_headers"]["Retry-After"]==90
    assert m["acquisition"]["ledger"][-1]["stop"]=="provider_circuit_open"


def test_citation_expansion_uses_only_returned_openalex_references(monkeypatch,tmp_path):
    import httpx
    monkeypatch.setenv("AGENTSTUDIO_DB",str(tmp_path/"db.sqlite"))
    class Client:
        def get(self,url,**kwargs):
            p=kwargs["params"]
            if "search" in p:
                items=[{"id":"https://openalex.org/W1","doi":"https://doi.org/10.1234/a","title":"Alpha",
                        "publication_year":2020,"referenced_works":["https://openalex.org/W2","https://openalex.org/W3","https://bad.example/W4"]}]
            else:
                assert p["filter"].startswith("openalex:W2|W3,")
                items=[{"id":"https://openalex.org/W2","doi":"https://doi.org/10.1234/b","title":"Alpha reference",
                        "publication_year":2018}]
            return httpx.Response(200,request=httpx.Request("GET",url),json={"results":items,"meta":{"count":len(items)}})
    token,m=collect([{"provider":"OpenAlex","query":"alpha research","years":[2000,2024],"pages":1}],
                  "alpha research",{"OpenAlex":Client()})
    assert m["unique_records"]==2
    assert m["acquisition"]["citation_expansion"]["returned"]==1
    assert m["acquisition"]["ledger"][-1]["requested_work_ids"]==["W2","W3"]
