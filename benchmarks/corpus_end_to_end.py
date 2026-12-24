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
# Source-method-informed development revision. These are approximations of
# original review methods, not a reproduction of restricted indexes or a
# fresh holdout. No relevant DOI or title is used to formulate the lanes.
METHODS = {
 "Ali_2024": {
   "method_source":"https://doi.org/10.1007/s12599-024-00868-5",
   "original_indexes":["ACM DL","IEEE Xplore","Scopus","Web of Science"],
   "limitation":"Original full-text searching and backward citation chasing are not reproduced by title-centric public indexes.",
   "lanes":[("OpenAlex",'("event log" OR "process mining" OR "workflow mining") AND ("waiting time" OR delay OR "shelf time" OR idle)'),
            ("OpenAIRE",'"process mining" AND "waiting time"'),
            ("Crossref","process mining waiting time delay"),
            ("Crossref title","process mining performance analysis"),
            ("DBLP","process mining"),("DBLP","event log"),
            ("OpenAlex",'"workflow mining" AND (delay OR idle OR performance)')]},
 "Appenzeller-Herzog_2019": {
   "method_source":"https://doi.org/10.1111/liv.14179",
   "original_indexes":["MEDLINE via Ovid","Embase","CENTRAL"],
   "limitation":"Year filter approximates search ending January 2019; no Embase/CENTRAL subscription or backward reference search.",
   "lanes":[("Europe PMC",'TITLE:"Wilson disease" OR TITLE:"Wilson\'s disease" OR TITLE:"hepatolenticular degeneration"'),
            ("Europe PMC",'(ABSTRACT:"Wilson disease" OR ABSTRACT:"Wilson\'s disease" OR KW:"Wilson Disease") AND (penicillamine OR trientine OR zinc OR tetrathiomolybdate)'),
            ("Europe PMC",'(TITLE:"hepatolenticular degeneration" OR ABSTRACT:"hepatolenticular degeneration") AND (treatment OR therapy OR trial)'),
            ("Crossref title","Wilson disease treatment"),("Crossref title","hepatolenticular degeneration"),
            ("OpenAlex",'("Wilson disease" OR "hepatolenticular degeneration") AND (penicillamine OR trientine OR zinc)'),
            ("OpenAIRE",'"Wilson disease" AND "treatment"')]},
 "Viguie_2020": {
   "method_source":"https://doi.org/10.1088/1748-9326/abc044",
   "original_indexes":["Scopus","Web of Science"],
   "limitation":"Original proximity search and November 2019 cutoff approximated by broader concept groups and year bounds.",
   "years":[1900,2019],
   "lanes":[("OpenAlex",'("climate change" OR "global warming" OR "future climate") AND ("energy demand" OR "energy consumption" OR "electricity use")'),
            ("OpenAIRE",'"climate change" AND "energy demand"'),
            ("OpenAlex",'("climate change" OR "future climate") AND ("heating demand" OR "cooling demand" OR "building energy")'),
            ("Crossref title","climate change energy consumption"),
            ("Crossref title","climate change heating cooling demand"),
            ("Crossref","global warming electricity demand impacts"),
            ("OpenAIRE",'"global warming" AND "energy consumption"')]}
}
PAGES=10
# Preserved conservative acquisition target; not a replacement for scientific gates.
TARGET=.95

def source_plan(review):
    spec=COHORT[review];profile=METHODS[review]
    lanes=list(profile["lanes"])
    if os.getenv("SEMANTIC_SCHOLAR_API_KEY"):
        lanes.append(("Semantic Scholar",spec["queries"][0]))
    return [{"provider":p,"query":q,"years":profile.get("years",spec["years"]),
             "pages":5 if p=="OpenAlex" and not os.getenv("OPENALEX_API_KEY") else PAGES} for p,q in lanes]

def screen_and_extract(token,docs,rank,labels,question,spec,runner=None):
    reviewed=[];selected=[]
    for i in rank[:500]:
        d=docs[i]
        if d.doi not in labels:continue
        label=labels[d.doi]
        c.decide(token,d.id,label,"Published review annotation, retrospective simulation only")
        reviewed.append(d.id)
        if label==1 and len(selected)<20:selected.append(d.id)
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
    return reviewed,selected,report,evidence_count,retrieved,licensed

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
    reviewed,selected,report,evidence_count,retrieved,licensed=screen_and_extract(
        token,docs,rank,labels,question,spec,runner)
    result={"review":review,"dataset_commit":DATASET_COMMIT,"label_sha256":slr.sha(data),"label_counts":counts,
            "scope":"Historical public-label development comparison; not new independent holdout or completeness guarantee",
            "source_method":METHODS[review],"source_plan":plan,"source_plan_sha256":slr.sha(slr.canonical(plan)),"manifest":m,"metrics":metrics,
            "published_labels_simulated":len(reviewed),"unknown_policy":"unreviewed",
            "evidence_selection_policy":"First 500 ranked candidates, up to 20 known positives in rank order; retrospective only",
            "evidence_selected":len(selected),"evidence_selected_from_top100":sum(docs[i].id in selected for i in rank[:100]),"evidence_retrieved":retrieved,"evidence_passages":evidence_count,
            "evidence_provenance_checked":bool(report),"explicit_license_verified":licensed,"evidence_report":report,
            "evidence_outcomes":[{"doi":r["doi"],"status":r["status"],"reason":r.get("reason"),
                                  "http_status":r.get("http_status"),"error_type":r.get("error_type")}
                                 for r in report["records"]] if report else [],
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
