from benchmarks.discovery_index_audit import audit, registry_record, title_probe
from benchmarks.discovery_v5 import plan
from test_slr import response, crossref
from unittest.mock import patch

A="10.1234/a"
B="10.1234/b"

class Registry:
    def get(self,url,**kwargs):
        if "params" in kwargs:
            return response({"message":{"total-results":1,"items":[{"DOI":A,"title":["Agroforestry"]}]}},url)
        d=url.rsplit("/works/",1)[1]
        if d==B:return response({},url,404)
        return response({"message":crossref(d,"Agroforestry systems",
            abstract="<jats:p>We study supply chains and market structures.</jats:p>")},url)

def test_registry_coverage_and_oracle_isolation():
    r=audit("Low_2023",{A:1,B:1,"10.1234/excluded":0},{"Crossref":Registry()})
    assert r["counts"]["denominator"]==2 and r["counts"]["crossref_registered"]==1
    assert r["counts"]["title_all_blocks"]==0 and r["counts"]["title_or_abstract_all_blocks"]==1
    assert r["counts"]["missing_or_unavailable"]==1
    assert r["title_probes"]["Crossref title"]=={"matched":1}
    assert not r["execution_complete"]
    assert "oracle" in r["notice"]


def test_alias_reported_separately_from_exact_and_missing():
    import httpx
    class Aliased(Registry):
        def get(self,url,**kwargs):
            if url.endswith(A):
                return httpx.Response(301,headers={"Location":"/works/"+B},
                                      request=httpx.Request("GET",url))
            if url.endswith(B):
                return response({"message":crossref(B,"Canonical title")},url)
            return super().get(url,**kwargs)
    r=audit("Low_2023",{A:1,B:1},{"Crossref":Aliased()})
    assert r["counts"]["denominator"]==2
    assert r["counts"]["crossref_registered"]==1
    assert r["counts"]["alias_resolved"]==1
    assert r["counts"]["missing_or_unavailable"]==0
    assert r["alias_records"][0]["canonical_doi"]==B
    assert r["execution_complete"]


def test_alternate_index_only_diagnostic_and_strict_identity():
    from benchmarks.discovery_index_audit import alternate_registry
    class Data:
        def __init__(self,doi):self.doi=doi
        def get(self,url,**kwargs):
            return response({"data":{"id":self.doi,"attributes":{"doi":self.doi,"state":"findable","titles":[{"title":"Alternate"}]}}},url)
    out=alternate_registry(A,{"DataCite":Data(A)})
    assert out[0]["status"]=="exact_index_match" and len(out[0]["response_sha256"])==64
    assert alternate_registry(A,{"DataCite":Data(B)})[0]["status"]=="unavailable"
    r=audit("Low_2023",{A:1,B:1},{"Crossref":Registry(),"DataCite":Data(B)})
    assert r["counts"]["alternate_exact_index_matches"]==1
    assert r["counts"]["missing_or_unavailable"]==1
    assert not r["execution_complete"]  # Do not weaken original Crossref coverage gate.


def test_documentary_reconciliation_does_not_change_raw_denominator():
    from benchmarks.doi_corrections import RECONCILIATION
    original="10.1109/vr46266.2020.00-73"
    spec=RECONCILIATION[original]
    class RegistryWithCorrection(Registry):
        def get(self,url,**kw):
            if url.endswith(original):return response({},url,404)
            if url.endswith(spec["candidate"]):
                return response({"message":crossref(spec["candidate"],spec["title"])},url)
            return super().get(url,**kw)
    r=audit("Low_2023",{original:1},{"Crossref":RegistryWithCorrection()})
    assert r["counts"]["denominator"]==1 and r["counts"]["missing_or_unavailable"]==1
    assert r["counts"]["documented_canonical_verified"]==1
    assert r["documented_reconciliation"][0]["candidate"]==spec["candidate"]
    assert not r["execution_complete"]

def test_resolver_distinguishes_genuine_not_found_from_gateway():
    import httpx
    from benchmarks.discovery_index_audit import alternate_registry
    class Resolver:
        def __init__(self,body):self.body=body
        def get(self,url,**kwargs):
            assert url=="https://doi.org/"+B and kwargs["follow_redirects"] is False
            return httpx.Response(404,text=self.body,request=httpx.Request("GET",url))
    assert alternate_registry(B,{"DOI resolver":Resolver("DOI Not Found: "+B)})[0]["status"]=="resolver_confirmed_not_found"
    assert alternate_registry(B,{"DOI resolver":Resolver("Gateway 404")})[0]["status"]=="unavailable"

def test_environmental_chapter_reconciliation_preserves_original_identity():
    from benchmarks.doi_corrections import reconcile_documented,RECONCILIATION
    original="10.1007/978-3-642-39103-3-5"
    spec=RECONCILIATION[original]
    class Chapter:
        def get(self,url,**kwargs):
            assert url.endswith(spec["candidate"])
            data=crossref(spec["candidate"],spec["title"])
            data["published"]={"date-parts":[[2014]]}
            return response({"message":data},url)
    r=reconcile_documented(original,Chapter())
    assert r["original"]==original and r["candidate"]==spec["candidate"]
    assert r["status"]=="documented_canonical_verified" and not r["explicit_vor_license_supported"]
