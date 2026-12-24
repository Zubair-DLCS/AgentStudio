"""Historical public-label, full acquisition-to-evidence development evaluation.

Frozen queries derive from review scope, not relevant DOI seeds or titles.
Only after complete acquisition and frozen ranking are publication labels used
to score known outcomes and simulate explicit screening of known records.
Unknowns remain unlabeled. Not a new independent held-out scientific validation.
"""
import argparse,json,os,tempfile
from pathlib import Path
import httpx
from backend import corpus_search as c, corpus_acquire as a, slr, slr_workspace as ws
from benchmarks.phase7_holdout import COHORT,checked_labels
from benchmarks.published_review_discovery import DATASET_COMMIT
# Topic-only lanes are intentionally broader than full research questions.
TOPIC={"Ali_2024":("business process","process mining","DBLP"),
       "Appenzeller-Herzog_2019":("Wilson disease","hepatolenticular degeneration","Europe PMC"),
       "Viguie_2020":("climate adaptation energy demand","climate adaptation cooling","Crossref title")}
NATIVE_QUERY={
 "Ali_2024":'("business process" OR "process mining") AND ("waiting time" OR "delay" OR "event log")',
 "Appenzeller-Herzog_2019":'("Wilson disease" OR "hepatolenticular degeneration") AND ("treatment" OR "therapy")',
 "Viguie_2020":'("climate adaptation" OR "climate change adaptation") AND ("energy demand" OR "energy consumption" OR "electricity demand" OR "cooling")'}
PAGES=5
# Additional conservative acquisition target; not a replacement for scientific gates.
TARGET=.95

def source_plan(review):
    s=COHORT[review];core,alt,native=TOPIC[review]
    lanes=[("Crossref",s["queries"][0]),("Crossref title",core),
           (native,core),(native,alt),("OpenAlex",NATIVE_QUERY[review]),
           ("OpenAIRE",NATIVE_QUERY[review]),("OpenAlex",alt)]
    # Keyless bounded OpenAlex basic pagination and OpenAIRE are available by
    # default. Keys increase budgets; unavailable lanes fail visibly.
    if os.getenv("SEMANTIC_SCHOLAR_API_KEY"):lanes.append(("Semantic Scholar",core))
    return [{"provider":p,"query":q,"years":s["years"],"pages":PAGES} for p,q in dict.fromkeys(lanes)]

def evaluate(review,data,collector=a.live,runner=None):
    spec=COHORT[review];plan=source_plan(review)
    # No gold identifiers are passed to the acquisition or ranking implementation.
    token,manifest=collector(plan,spec["question"])
    question,m,docs,_=c.read(token)
    rank=c.CorpusRanker(docs,question).rank({})
    counts,labels,conflicts=checked_labels(data,spec)
    positive={d for d,v in labels.items() if v==1}
    negative={d for d,v in labels.items() if v==0}
    found={d.doi for d in docs if d.doi}
    # All candidate DOI records form acquisition denominator; no unknown-as-negative.
    def metric(indices):
        ids={docs[i].doi for i in indices if docs[i].doi}
        return {"recovered":len(ids&positive),"denominator":len(positive),
                "recall":len(ids&positive)/len(positive),"known_excluded":len(ids&negative),
                "unknown":len(ids-set(labels)),"unique_dois":len(ids)}
    metrics={"acquisition":metric(range(len(docs))),"rank_top100":metric(rank[:100]),"rank_top500":metric(rank[:500])}
    reviewed=[];selected=[]
    for i in rank[:100]:
        d=docs[i]
        if d.doi not in labels:continue
        label=labels[d.doi]
        c.decide(token,d.id,label,"Published review annotation, retrospective simulation only")
        reviewed.append(d.id)
        if label==1 and len(selected)<5:selected.append(d.id)
    report=None;provenance=None
    if selected:
        p={"protocol":slr.VERSION,"research_question":question,"queries":[],"seed_dois":[],
           "year_range":spec["years"],"eligible_types":["journal-article","proceedings-article","posted-content","preprint","book-chapter"],
           "include_title_any":[],"exclude_title_any":[],"max_retrieval":len(selected),
           "max_passages_per_paper":5,"max_evidence_passages":24}
        p,provenance=c.evidence_provenance(token,selected,p)
        if runner is None:
            with httpx.Client(timeout=25,follow_redirects=False,headers={"User-Agent":"AgentStudioResearch/2.0"}) as client:
                report=slr.run(p,slr.PacedClient(client),evidence_only=True)
        else:report=runner(p)
        report["corpus_provenance"]=provenance
        bundle={"workspace":ws.WORKSPACE_VERSION,"report":report,"report_sha256":slr.sha(slr.canonical(report)),
                "citation_audit":None,"citation_audit_sha256":slr.sha(slr.canonical(None)),"mode":"evidence_only","provider":"no_model"}
        ws.checked_bundle(bundle)
    evidence_count=len(report["evidence"]) if report else 0
    retrieved=sum("retrieval" in r for r in report["records"]) if report else 0
    licensed=bool(report and retrieved and all(slr.permissive_license(r["retrieval"].get("license_url")) for r in report["records"] if "retrieval" in r))
    result={"review":review,"dataset_commit":DATASET_COMMIT,"label_sha256":slr.sha(data),"label_counts":counts,
            "scope":"Historical public-label development comparison; not new independent holdout or completeness guarantee",
            "source_plan":plan,"source_plan_sha256":slr.sha(slr.canonical(plan)),"manifest":m,"metrics":metrics,
            "published_labels_simulated":len(reviewed),"unknown_policy":"unreviewed",
            "evidence_selected":len(selected),"evidence_retrieved":retrieved,"evidence_passages":evidence_count,
            "evidence_provenance_checked":bool(report),"explicit_license_verified":licensed,"evidence_report":report,
            "acquisition_target":TARGET,"acquisition_target_met":metrics["acquisition"]["recall"]>=TARGET,
            "technical_evidence_gate":bool(evidence_count and licensed),"scientific_acceptance":False,
            "execution_complete":m["acquisition"]["execution_complete"]}
    c.delete(token)
    return result

def main():
    parser=argparse.ArgumentParser();parser.add_argument("--review",choices=COHORT,required=True);parser.add_argument("--labels",type=Path,required=True);parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args();slr.require(not args.output.exists(),"Do not overwrite")
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["AGENTSTUDIO_DB"]=str(Path(tmp)/"corpus.sqlite")
        result=evaluate(args.review,args.labels.read_bytes())
    args.output.write_text(json.dumps(result,indent=2,ensure_ascii=False))
    print(json.dumps({k:v for k,v in result.items() if k not in ("manifest","evidence_report")} |
                     {"candidate_counts":{k:result["manifest"][k] for k in ("records_imported","unique_records","missing_abstract","missing_doi")},
                      "acquisition":result["manifest"]["acquisition"]},ensure_ascii=False),flush=True)
    if not (result["execution_complete"] and result["acquisition_target_met"] and result["technical_evidence_gate"]):
        raise SystemExit(1)
if __name__=="__main__":main()
