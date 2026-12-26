"""External-labelled, fixed SciFact dev pilot: closed-corpus retrieval and rationale coverage.

No labels are used to rank, no source text is included in the artifact. Abstract-only;
not an end-to-end web search or independent human review of generated summaries.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
from statistics import mean

from backend.academic_analysis import analyze_document, digest
from backend.academic_discovery import MODEL, load_embedder, rank
from benchmarks.phase4_scifact import read_dataset

ARCHIVE_SHA = "11c621288d41ac144d29b13b0f8503b3820b7d6e8b1f6ff24dff335c196d76be"
REVISION = "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a"
SEED = "academic-pro-scifact-v1"


def choose(claims):
    eligible = [c for c in claims if c["evidence"]]
    return sorted(eligible, key=lambda c: digest(f"{SEED}:{c['id']}"))[:30]


def metrics(order, gold, k=10):
    hits = len(set(order[:k]) & gold)
    reciprocal = next((1/(i+1) for i, d in enumerate(order) if d in gold), 0)
    return {"recall_at_10": hits/len(gold), "precision_at_10": hits/k, "mrr": reciprocal}


def abstract_lines(doc):
    # Some annotated sentences contain embedded line breaks. Normalize them
    # within each sentence before joining so TXT line i is gold sentence i.
    # This is a deterministic input transformation, not a gold-based choice.
    return [" ".join(s.splitlines()) for s in doc["abstract"]]


def extraction(doc, claim, rationales):
    # Use original sentence boundaries as TXT lines, no gold sentences selected in input.
    data = "\n".join(abstract_lines(doc)).encode()
    report = analyze_document("abstract.txt", data, claim)
    selected = {int(e["locator"].split()[-1])-1 for e in report["categories"]["Findings"]}
    all_selected = {int(e["locator"].split()[-1])-1 for items in report["categories"].values() for e in items}
    gold = {i for r in rationales for i in r["sentences"]}
    if not gold or not gold <= set(range(len(doc["abstract"]))):
        raise ValueError("Invalid gold rationale")
    return {"gold_indices": sorted(gold), "finding_indices": sorted(selected),
            "all_category_indices": sorted(all_selected),
            "finding_rationale_recall": len(gold & selected)/len(gold),
            "any_category_rationale_recall": len(gold & all_selected)/len(gold),
            "source_sha256": hashlib.sha256(data).hexdigest()}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archive",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    if args.archive.stat().st_size > 64*1024*1024 or hashlib.sha256(args.archive.read_bytes()).hexdigest()!=ARCHIVE_SHA:
        raise ValueError("SciFact archive identity mismatch")
    if os.environ.get("AGENTSTUDIO_HF_REVISION")!=REVISION:
        raise ValueError("Incorrect model revision")
    claims, corpus = read_dataset(args.archive)
    docs={str(d["doc_id"]):d for d in corpus}
    sample=choose(claims)
    if len(docs)!=5183 or len(sample)!=30:
        raise ValueError("Unexpected dataset size")
    # Full corpus, no gold-injected shortlist or negative sampling.
    candidates=[{"doi":k,"title":d["title"],"abstract":" ".join(d["abstract"])} for k,d in sorted(docs.items())]
    model=load_embedder(REVISION)
    model.max_seq_length=256  # recorded benchmark input cap; match production below
    vectors=model.encode([c["title"]+"\n"+c["abstract"] for c in candidates],normalize_embeddings=True,show_progress_bar=True,batch_size=32).tolist()
    queries=model.encode(["Represent this sentence for searching relevant passages: "+c["claim"] for c in sample],normalize_embeddings=True,show_progress_bar=False).tolist()
    rows=[]
    for c,qv in zip(sample,queries):
        gold=set(c["evidence"])
        if not gold<=docs.keys(): raise ValueError("Missing evidence ID")
        lex,_=rank(c["claim"],candidates)
        hybrid,status=rank(c["claim"],candidates,True,lambda q,t:[qv]+vectors)
        if status!="hybrid": raise ValueError("Semantic fallback invalidates this pilot")
        row={"claim_id":c["id"],"gold_doc_ids":sorted(gold),"ranking":{},"extraction":[]}
        for name,items in (("lexical",lex),("hybrid",hybrid)):
            order=[x["doi"] for x in items]
            row["ranking"][name]={"top_10":order[:10],**metrics(order,gold)}
        for did,rationales in c["evidence"].items():
            row["extraction"].append({"doc_id":did,**extraction(docs[did],c["claim"],rationales)})
        rows.append(row)
    extraction_rows=[e for r in rows for e in r["extraction"]]
    report={"scope":"Fixed external-labelled dev pilot; abstract-line coverage, not claim entailment or PDF validation",
            "source":"https://github.com/allenai/scifact","archive_sha256":ARCHIVE_SHA,"model":MODEL,
            "model_revision":REVISION,"max_sequence_length":256,"corpus_size":len(docs),"query_count":len(rows),
            "selection_seed":SEED,"ranking_metrics":{name:{k:mean(r["ranking"][name][k] for r in rows) for k in ("recall_at_10","precision_at_10","mrr")} for name in ("lexical","hybrid")},
            "extraction_pairs":len(extraction_rows),
            "extraction_metrics":{k:mean(e[k] for e in extraction_rows) for k in ("finding_rationale_recall","any_category_rationale_recall")},
            "scientific_validation":"not_certified; report-only pilot, original release gates unchanged","rows":rows}
    args.output.write_text(json.dumps(report,indent=2))
    print(json.dumps({k:v for k,v in report.items() if k!="rows"},indent=2))


if __name__=="__main__":
    main()

