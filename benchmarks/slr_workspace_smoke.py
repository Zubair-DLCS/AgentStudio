"""Actual live HTTP review workflow, including Word, ledger and review-packet exports."""
import argparse
import io
import json
from pathlib import Path
from zipfile import ZipFile

from docx import Document
import httpx

from backend.slr import sha, require
from benchmarks.slr_smoke import PROTOCOL, score


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--base-url",default="http://127.0.0.1:8000")
    args=p.parse_args()
    args.output.mkdir(parents=True,exist_ok=False)
    def write(name,obj):
        (args.output/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding="utf-8")
    base=args.base_url+"/api/research/protocol"
    with httpx.Client(timeout=httpx.Timeout(1200,connect=10)) as client:
        config=client.get(base+"/config"); config.raise_for_status()
        require(config.json()["live_draft_available"],"Real live provider required")
        events=[];bundle=None
        with client.stream("POST",base+"/run",json={"protocol":PROTOCOL,"metadata_only":False,"allow_external":True}) as r:
            r.raise_for_status()
            for line in r.iter_lines():
                if not line:continue
                e=json.loads(line)
                if e["stage"]=="result":
                    require(bundle is None,"Duplicate result");bundle=e["bundle"];write("workspace-run.json",bundle)
                else:
                    events.append(e);print(json.dumps(e,ensure_ascii=False),flush=True)
        write("activity.json",events)
        require(bundle is not None,"No terminal review bundle")
        report=bundle["report"];result=score(report);write("benchmark.json",result)
        print(json.dumps({"rubric":result,"citation_audit":bundle["citation_audit"],"prisma":report["prisma"]},ensure_ascii=False),flush=True)
        require(report["execution_complete"],"Protocol execution incomplete")
        require(result["execution_complete"],"Expected paper retrieval/reference evidence incomplete")
        require(bundle["citation_audit"] is None or bundle["citation_audit"]["execution_complete"],"Citation audit incomplete")
        files={}
        for route,name in (("ledger","Canonical_Review_Ledger.json"),("export","Systematic_Review_Draft.docx"),("packets","Independent_Review_Packets.zip")):
            r=client.post(base+"/"+route,json={"bundle":bundle});r.raise_for_status()
            (args.output/name).write_bytes(r.content);files[route]=r.content
        require(sha(files["ledger"])==bundle["report_sha256"],"Exported ledger hash mismatch")
        require(json.loads(files["ledger"])==report,"Exported ledger differs")
        text="\n".join(x.text for x in Document(io.BytesIO(files["export"])).paragraphs)
        require("Preliminary Draft" in text and "Search and screening ledger" in text and report["protocol_sha256"] in text,"Invalid Word report")
        for claim in (report["draft_review"] or {}).get("claims",[]):
            require(claim["claim"] in text,"Word claim missing")
        with ZipFile(io.BytesIO(files["packets"])) as z:
            a,b=[json.loads(z.read(x)) for x in ("A.json","B.json")]
            require(a==b and a["source_report_sha256"]==bundle["report_sha256"],"Packet provenance mismatch")
            require(len(a["cases"])==2 and a["reviewer_id"] is None and a["blind_to_model_outputs"] is None,
                    "Invalid blank packets")
            require(all(x["eligibility"] is None and x["full_text_reviewed"] is None and
                        all(v["rating"] is None and v["rationale"] is None for v in x["quality"].values())
                        for x in a["answers"]),"Nonblank review decision")
        result["exports_verified"]=True
        result["review_packets"]=2
        result["independent_labels"]=0
        result["export_sha256"]={k:sha(v) for k,v in files.items()}
        write("benchmark.json",result)
        print(json.dumps(result,ensure_ascii=False),flush=True)


if __name__=="__main__":
    main()
