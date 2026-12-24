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
