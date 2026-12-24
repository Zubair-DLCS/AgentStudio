from backend.bioc_access import parse_bioc,BASE
from backend.slr import collected_evidence
import httpx
from backend.autonomous import retrieve

P={'doi':'10.1234/example','title':'A controlled study of climate demand'}
RAW=b'''<collection><document><id>PMC123</id><infon key="license">CC BY</infon><passage><infon key="section_type">TITLE</infon><infon key="type">front</infon><infon key="article-id_doi">10.1234/example</infon><infon key="article-id_pmc">PMC123</infon><infon key="license">This article is licensed under a Creative Commons Attribution 4.0 International License. https://creativecommons.org/licenses/by/4.0/</infon><text>A controlled study of climate demand</text></passage><passage><infon key="section_type">RESULTS</infon><infon key="type">paragraph</infon><text>Climate demand increased significantly in the controlled experimental study.</text></passage><passage><infon key="section_type">REF</infon><infon key="type">paragraph</infon><text>Climate demand reference must never be used as article evidence.</text></passage></document></collection>'''

def test_bioc_identity_rights_and_evidence():
    d=parse_bioc(RAW,'PMC123',P,'climate demand',5)
    assert d['source_url']==BASE+'PMC123/unicode'
    assert len(collected_evidence(d,P,5))==1
    for bad in (RAW.replace(b'10.1234/example',b'10.1234/wrong'),RAW.replace(b'CC BY',b'CC BY-NC'),RAW.replace(b'Creative Commons Attribution 4.0',b'Creative Commons Attribution 3.0'),RAW.replace(b'A controlled study of climate demand',b'Incorrect title')):
        assert parse_bioc(bad,'PMC123',P,'climate demand',5) is None

def test_bioc_provider_route():
    def handler(req):
        if req.url.path.endswith('/search'):
            return httpx.Response(200,json={'resultList':{'result':[{'doi':P['doi'],'pmcid':'PMC123','isOpenAccess':'Y'}]}})
        assert str(req.url)==BASE+'PMC123/unicode'
        return httpx.Response(200,content=RAW)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        assert retrieve(P,'climate demand',client,require_license=True)['format']=='NCBI BioC XML'
