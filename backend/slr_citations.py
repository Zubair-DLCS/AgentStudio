"""Supplementary citation relevance audit; original model claims remain immutable."""
import argparse
import json
import os
from pathlib import Path

from backend.providers import generate
from backend.slr import sha, require
from backend.synthesis import audit_claim, absence_target

NOTICE = ("Model-only citation sufficiency recommendations, not independently verified relevance. "
          "A passage insufficient alone can still contribute to joint evidence. "
          "Original draft and citation identifiers are retained.")


def review_from_file(path):
    require(path.stat().st_size <= 32_000_000, "Oversized draft")
    raw = path.read_bytes()
    data = json.loads(raw)
    return data.get("review", data), sha(raw)


def check_source_map(report):
    draft = report["draft_review"]
    require(isinstance(draft, dict) and draft["sources"] ==
            {f"E{i+1}": e for i,e in enumerate(report["draft_evidence"])}, "Invalid original source mapping")
    require(len(draft["sources"]) <= 40 and len(draft["claims"]) <= 30, "Original budget exceeded")
    for e in draft["sources"].values():
        require(sha(e["passage"]) == e["passage_sha256"], "Passage hash mismatch")
    for c in draft["claims"]:
        require(c["status"] == "model_supported_not_human_verified" and c["citations"] and
                all(i in draft["sources"] for i in c["citations"]), "Invalid accepted claim mapping")
    return draft


def recommendations(report, model):
    draft = check_source_map(report)
    output = []
    def check(claim, ids):
        try:
            raw = audit_claim(claim, ids, draft["sources"], model)
            v = raw.strip().rstrip(".").strip().upper() if isinstance(raw, str) else ""
            return {"verdict":v if v in ("SUPPORTED","UNSUPPORTED") else "INVALID",
                    "raw":raw if isinstance(raw,str) else None}
        except Exception as exc:
            return {"verdict":"ERROR","error_type":type(exc).__name__}
    for index,c in enumerate(draft["claims"]):
        ids = list(dict.fromkeys(c["citations"]))
        claim = c["claim"]
        r = {"claim_index":index,"claim":claim,"original_citations":c["citations"],
             "recommended_citations":list(c["citations"]),"standalone":{},"status":"joint_support_requires_review"}
        if absence_target(claim) is not None:
            # Reducing the scope could make an absence proposition easier to support.
            r["joint_recheck"] = check(claim, ids)
            r["status"] = "preserved_missing_information_scope"
        else:
            r["standalone"] = {i:check(claim,[i]) for i in ids}
            if any(x["verdict"] in ("ERROR","INVALID") for x in r["standalone"].values()):
                r["status"] = "citation_audit_incomplete"
            else:
                sufficient = [i for i in ids if r["standalone"][i]["verdict"] == "SUPPORTED"]
                if sufficient:
                    joint = check(claim,sufficient)
                    r["joint_recheck"] = joint
                    if joint["verdict"] == "SUPPORTED":
                        r["recommended_citations"] = sufficient
                        r["status"] = "standalone_sufficient_subset" if sufficient != ids else "all_standalone_sufficient"
                    elif joint["verdict"] in ("ERROR","INVALID"):
                        r["status"] = "citation_audit_incomplete"
                    else:
                        r["status"] = "inconsistent_model_verdict_requires_review"
                else:
                    r["joint_recheck"] = check(claim,ids)
        if r.get("joint_recheck",{}).get("verdict") in ("ERROR","INVALID"):
            r["status"] = "citation_audit_incomplete"
        elif r.get("joint_recheck",{}).get("verdict") == "UNSUPPORTED":
            r["status"] = "inconsistent_model_verdict_requires_review"
        output.append(r)
    return {"notice":NOTICE,"claims":output,
            "execution_complete":all(r["status"]!="citation_audit_incomplete" for r in output),
            "recommendations_changed":sum(r["recommended_citations"]!=r["original_citations"] for r in output)}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input",type=Path,required=True); p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    require(os.getenv("AGENTSTUDIO_PROVIDER","demo")!="demo","Live model required")
    report,digest=review_from_file(a.input)
    result=recommendations(report,generate); result["original_file_sha256"]=digest
    a.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(result,ensure_ascii=False,indent=2),flush=True)
    if not result["execution_complete"]:
        raise SystemExit(1)


if __name__=="__main__":
    main()
