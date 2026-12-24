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
