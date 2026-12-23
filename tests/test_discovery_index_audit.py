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
