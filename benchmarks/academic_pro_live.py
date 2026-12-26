"""Live smoke, not a scientific recall/precision benchmark. No uploaded papers."""
import argparse
import json
import os
from pathlib import Path
from backend.academic_discovery import MODEL, rank, search

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    # Real-model smoke: synthetic text, no claims about research performance.
    candidates=[
        {"doi":"10.0000/fixture-a","title":"Detecting intentional radio interference in wireless networks"},
        {"doi":"10.0000/fixture-b","title":"Soil nutrient density and seasonal crop yields"},
        {"doi":"10.0000/fixture-c","title":"Mitigating radio jamming attacks with signal classification"}]
    ordered,status=rank("Wireless communication jammer detection",candidates,semantic=True)
    report={"scope":"Technical live smoke, not independently labelled scientific validation",
            "model":MODEL,"model_revision":os.environ.get("AGENTSTUDIO_HF_REVISION"),
            "model_mode":status,"fixture_ranking":[{"id":x["doi"],"semantic_similarity":x["semantic_similarity"]} for x in ordered],
            "searches":[]}
    ok=status=="hybrid"
    for topic in ("Radio frequency jamming detection using machine learning","Neural machine translation transformer architecture"):
        result=search(topic,5,semantic=True)
        papers=[{k:x.get(k) for k in ("doi","title","year","metadata_response_sha256","lexical_overlap","semantic_similarity","source")} for x in result["papers"]]
        report["searches"].append({k:v for k,v in result.items() if k!="papers"} | {"topic":topic,"papers":papers})
        ok=ok and result["ranking_mode"]=="hybrid" and bool(papers) and result["execution_complete"]
    report["technical_smoke_passed"]=ok
    args.output.write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps({"technical_smoke_passed":ok,"model_mode":status,"model_revision":report["model_revision"],
                      "searches":[{"topic":x["topic"],"verified":len(x["papers"]),"execution_complete":x["execution_complete"],"ranking_mode":x["ranking_mode"]} for x in report["searches"]]}),flush=True)
    if not ok:
        raise SystemExit(1)

if __name__=="__main__":
    main()
