"""Private, blinded full-text screening/quality review packets; no generated ratings."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from backend.slr import sha, canonical, counts, require, validate_protocol
from backend.slr_citations import review_from_file

PROTOCOL = "agentstudio-slr-independent-review-v1"
RATINGS = ("yes","no","unclear","not_applicable")
ELIGIBILITY = ("include","exclude","unclear")
NOTICE = ("Blank forms or declared independent human reviews only. Reviewer identity, independence, "
          "source version/license and actual full-text reading require external oversight. "
          "Nothing in this tool certifies scientific quality or a final PRISMA flow.")


def criteria_checked(criteria):
    require(isinstance(criteria,list) and 1<=len(criteria)<=20,"Specify 1–20 preregistered quality criteria")
    seen=set()
    for c in criteria:
        require(isinstance(c,dict) and set(c)=={"id","question"} and
                isinstance(c["id"],str) and re.fullmatch(r"[a-z][a-z0-9_]{0,63}",c["id"]) and c["id"] not in seen and c["id"] != "eligibility" and
                isinstance(c["question"],str) and 5<=len(c["question"].strip())<=500,"Invalid quality criterion")
        seen.add(c["id"])
    return criteria


def packet_cases(report):
    validate_protocol(report["protocol"])
    require(sha(canonical(report["protocol"]))==report["protocol_sha256"],"Protocol hash mismatch")
    require(counts(report)==report["prisma"],"Original ledger mismatch")
    out=[]
    for r in report["records"]:
        if r["status"] not in ("fulltext_review_required","retrieved_without_passages"):
            continue
        m,ret=r["metadata"],r["retrieval"]
        require(re.fullmatch(r"[0-9a-f]{64}",ret["source_sha256"]) is not None,"Invalid source digest")
        # No synthesis claims, audit outputs, or model-selected passages are shared.
        out.append({"doi":r["doi"],"title":m["title"],"year":m["year"],"authors":m["authors"],
                    "source_url":ret["source_url"],"source_sha256":ret["source_sha256"],"format":ret["format"]})
    require(out and len({r["doi"] for r in out})==len(out),"No unique full-text review cases")
    return out


def blank(cases, criteria, protocol, digest):
    return {"protocol":PROTOCOL,"source_report_sha256":digest,"research_protocol":protocol,
            "quality_criteria":criteria,"cases":cases,"notice":NOTICE,
            "reviewer_id":None,"blind_to_model_outputs":None,
            "answers":[{"doi":r["doi"],"source_sha256":None,"full_text_reviewed":None,
                        "eligibility":None,"eligibility_rationale":None,
                        "quality":{c["id"]:{"rating":None,"rationale":None} for c in criteria}} for r in cases]}


def parse(packet, template):
    require(all(packet.get(k)==template[k] for k in ("protocol","source_report_sha256","research_protocol",
            "quality_criteria","cases","notice")),"Reviewer packet/source/criteria changed")
    rid=packet.get("reviewer_id")
    require(isinstance(rid,str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,80}",rid) and
            packet.get("blind_to_model_outputs") is True,"Independent blind reviewer declaration required")
    answers=packet.get("answers"); cases={r["doi"]:r for r in template["cases"]}
    require(isinstance(answers,list) and len(answers)==len(cases),"Incomplete reviewer answers")
    rows={}
    ids={c["id"] for c in template["quality_criteria"]}
    def rationale(s): return isinstance(s,str) and 1<=len(s.strip())<=2000
    for a in answers:
        require(isinstance(a,dict) and set(a)=={"doi","source_sha256","full_text_reviewed","eligibility",
                "eligibility_rationale","quality"},"Malformed reviewer answer")
        d=a["doi"]
        require(d in cases and d not in rows and a["source_sha256"]==cases[d]["source_sha256"] and
                a["full_text_reviewed"] is True,"Exact source/full-text declaration required")
        require(a["eligibility"] in ELIGIBILITY and rationale(a["eligibility_rationale"]),"Missing eligibility decision/reason")
        require(isinstance(a["quality"],dict) and set(a["quality"])==ids,"Missing/extra quality criteria")
        for q in a["quality"].values():
            require(isinstance(q,dict) and set(q)=={"rating","rationale"} and q["rating"] in RATINGS and
                    rationale(q["rationale"]),"Missing quality rating/reason")
        rows[d]=a
    return rid,rows


def compare(first,second,template):
    ra,a=parse(first,template); rb,b=parse(second,template)
    require(ra.casefold()!=rb.casefold(),"Reviewers must be distinct")
    disputed={}
    for d in a:
        fields=[]
        if a[d]["eligibility"]!=b[d]["eligibility"]: fields.append("eligibility")
        for k in a[d]["quality"]:
            if a[d]["quality"][k]["rating"]!=b[d]["quality"][k]["rating"]: fields.append(k)
        if fields: disputed[d]=fields
    n=len(a); agree=sum(a[d]["eligibility"]==b[d]["eligibility"] for d in a)/n
    ca,cb=[Counter(x["eligibility"] for x in rows.values()) for rows in (a,b)]
    expected=sum(ca[k]*cb[k] for k in ELIGIBILITY)/(n*n)
    stats={"cases":n,"eligibility_agreement":agree,"eligibility_kappa":(agree-expected)/(1-expected) if expected<1 else None,
           "disputed_cases":len(disputed),"disputed_fields":disputed,
           "quality_agreement":{k:sum(a[d]["quality"][k]["rating"]==b[d]["quality"][k]["rating"] for d in a)/n
                                for k in next(iter(a.values()))["quality"]}}
    return (ra,a),(rb,b),stats


def third_template(template,stats):
    return blank([r for r in template["cases"] if r["doi"] in stats["disputed_fields"]],
                 template["quality_criteria"],template["research_protocol"],template["source_report_sha256"])


def resolve(first,second,third,template):
    (ra,a),(rb,b),stats=compare(first,second,template)
    require(bool(stats["disputed_fields"])==(third is not None),"Adjudication required only for disputes")
    rt,t=parse(third,third_template(template,stats)) if third is not None else (None,{})
    if rt: require(rt.casefold() not in (ra.casefold(),rb.casefold()),"Distinct adjudicator required")
    records=[]
    for d in a:
        fields=stats["disputed_fields"].get(d,[])
        e=t[d] if "eligibility" in fields else a[d]
        quality={k:(t[d]["quality"][k] if k in fields else a[d]["quality"][k]) for k in a[d]["quality"]}
        records.append({"doi":d,"declared_eligibility":e["eligibility"],
                        "eligibility_rationale":e["eligibility_rationale"],"quality":quality,
                        "reviewer_ids":[ra,rb],"adjudicated_fields":fields,"adjudicator_id":rt if fields else None})
    return {"notice":NOTICE,"source_report_sha256":template["source_report_sha256"],"agreement":stats,
            "review_packet_sha256":{"first":sha(canonical(first)),"second":sha(canonical(second)),
                                    "third":sha(canonical(third)) if third is not None else None},
            "records":records,"declared_eligibility_counts":dict(Counter(r["declared_eligibility"] for r in records)),
            "final_prisma_flow":False,"independence_authenticated":False}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="mode",required=True)
    for mode in ("packets","compare","resolve"):
        s=sub.add_parser(mode)
        for name in ("report","criteria","output"):
            s.add_argument("--"+name,type=Path,required=True)
        if mode!="packets":
            s.add_argument("--first",type=Path,required=True); s.add_argument("--second",type=Path,required=True)
        if mode=="resolve": s.add_argument("--third",type=Path)
    a=p.parse_args()
    require(not a.output.exists(),"Use a new output directory")
    def read(path):
        require(path.stat().st_size<=32_000_000,"Oversized review input")
        return json.loads(path.read_bytes())
    report,digest=review_from_file(a.report)
    template=blank(packet_cases(report),criteria_checked(read(a.criteria)),report["protocol"],digest)
    with TemporaryDirectory(dir=a.output.parent) as tmp:
        out=Path(tmp)/"bundle"; out.mkdir()
        def write(name,obj): (out/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding="utf-8")
        if a.mode=="packets":
            write("A.json",template); write("B.json",template)
            result={"blank_packets":2,"papers":len(template["cases"]),"labels":0}
        elif a.mode=="compare":
            _,_,result=compare(read(a.first),read(a.second),template)
            write("agreement.json",result)
            if result["disputed_fields"]: write("third.json",third_template(template,result))
        else:
            result=resolve(read(a.first),read(a.second),read(a.third) if a.third else None,template)
            write("review-decisions.json",result)
        out.rename(a.output)
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
