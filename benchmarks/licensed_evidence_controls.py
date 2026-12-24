"""Positive controls only: explicitly selected licensed articles, no discovery claim.
All three controls must independently pass source identity, license and extraction.
"""
import argparse,json
from pathlib import Path
import httpx
from backend import slr, slr_workspace as ws
CONTROLS={
 "computing":("10.1007/s12599-024-00868-5","waiting times in business process mining event logs"),
 "medical":("10.1186/s13023-024-03271-1","Wilson disease therapies trientine zinc penicillamine outcomes"),
 "environment":("10.1038/s41467-021-25504-8","climate change energy demand building heating cooling uncertainty")
}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    slr.require(not a.output.exists(),"Do not overwrite result")
    results=[]
    with httpx.Client(timeout=25,follow_redirects=False,headers={"User-Agent":"AgentStudioResearch/2.0"}) as raw:
        client=slr.PacedClient(raw,min_interval=2,max_cooldown=60)
        for domain,(doi,question) in CONTROLS.items():
            protocol=dict(protocol=slr.VERSION,research_question=question,queries=[],seed_dois=[doi],
               year_range=[1900,2026],eligible_types=["journal-article"],include_title_any=[],exclude_title_any=[],
               max_retrieval=1,max_passages_per_paper=5,max_evidence_passages=5)
            report=slr.run(protocol,client,evidence_only=True)
            bundle={"workspace":ws.WORKSPACE_VERSION,"report":report,"report_sha256":slr.sha(slr.canonical(report)),
              "citation_audit":None,"citation_audit_sha256":slr.sha(slr.canonical(None)),"mode":"evidence_only","provider":"no_model"}
            ws.checked_bundle(bundle)
            row=report["records"][0];retrieval=row.get("retrieval",{})
            passed=bool(report["evidence"] and slr.permissive_license(retrieval.get("license_url")))
            result={"domain":domain,"doi":doi,"passed":passed,"status":row["status"],"reason":row.get("reason"),
                    "passages":len(report["evidence"]),"retrieval":retrieval,"report_sha256":bundle["report_sha256"]}
            print(json.dumps(result),flush=True);results.append({**result,"report":report})
    a.output.write_text(json.dumps({"scope":"Explicit licensed positive controls; not discovery or scientific acceptance","controls":results},indent=2))
    if not all(r["passed"] for r in results):raise SystemExit(1)
if __name__=="__main__":main()
