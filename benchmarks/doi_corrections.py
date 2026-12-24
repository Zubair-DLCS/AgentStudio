"""Post-hoc documentary DOI reconciliation, diagnostic only.
Never consumed by retrieval or used to change raw benchmark denominators.
"""
RECONCILIATION={
 "10.1109/vr46266.2020.00-73":{
    "candidate":"10.1109/vr46266.2020.00031",
    "title":"Comparing the Quality of Highly Realistic Digital Humans in 3DoF and 6DoF: A Volumetric Video Case Study",
    "year":2020,
    "sources":["https://ir.cwi.nl/pub/30094","https://cordis.europa.eu/project/id/762111/results",
               "https://ir.cwi.nl/pub/30094/30094.pdf"],
    "explanation":"Original conference PDF prints 00-73; institutional record and EU project record cite 00031."},
 "10.34190/gbl.20.076":{
    "candidate":None,"title":"Creating a more immersive and VR-like 360-degree video experience: Development of an immersive and interactive alcohol resistance training tool",
    "year":2020,"sources":["https://pure.au.dk/portal/en/publications/creating-a-more-immersive-and-vr-like-360-degree-video-experience/",
    "https://portal.findresearcher.sdu.dk/en/publications/creating-a-more-immersive-and-vr-like360-degree-video-experience-/"],
    "explanation":"Two university records corroborate the printed DOI, but no replacement registered DOI has been established."},
 "10.1007/978-3-642-39103-3-5":{
    "candidate":"10.1007/978-3-642-39103-3_5",
    "title":"Climate Change Impacts on the Energy Sector and Adaptation Options",
    "year":2014,"sources":["https://link.springer.com/chapter/10.1007/978-3-642-39103-3_5"],
    "explanation":"Publisher chapter page identifies underscore, not hyphen. Mapping requires independent registry title/year check."}
}

def reconcile_documented(doi,client):
    """Diagnostic of a known transcription defect; no labels or fetch seeds change."""
    from backend.slr import exact_metadata, norm, require, failure, permissive_license
    correction=RECONCILIATION.get(doi)
    if not correction:return None
    result={"original":doi,**correction,"status":"documented_registry_unresolved"}
    if correction["candidate"]:
        try:
            paper=exact_metadata(correction["candidate"],client)
            require(paper["doi"]==correction["candidate"] and
                    norm(paper["title"])==norm(correction["title"]) and
                    paper["year"]==correction["year"],"Canonical title/year mismatch")
            result.update(status="documented_canonical_verified",
                          registry_sha256=paper["metadata_response_sha256"],
                          explicit_vor_license_supported=bool(permissive_license(paper.get("publisher_vor_license"))))
        except Exception as exc:result.update(failure(exc))
    return result
