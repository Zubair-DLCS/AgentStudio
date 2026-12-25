"""Opt-in, audited synthesis of server-extracted passages; no uploaded code executed."""
import os
import re
from backend.synthesis import synthesize
from backend.academic_analysis import digest

def select_evidence(report, maximum=15):
    """Round robin both documents and categories; deduplicate same source spans."""
    categories = ("Findings", "Methods", "Objectives", "Limitations", "Future work")
    selected, seen = [], set()
    documents = report["documents"]
    for depth in range(5):
        for category in categories:
            for doc in documents:
                items = doc.get("categories", {}).get(category, [])
                if len(items) <= depth:
                    continue
                item = items[depth]
                key = (doc["sha256"], item["locator"], item["offset"], item["passage_sha256"])
                if key in seen or "(OCR;" in item["locator"] or digest(item["excerpt"]) != item["passage_sha256"]:
                    continue
                seen.add(key)
                # Opaque source names prevent filename-injection into model prompts.
                source_number = documents.index(doc) + 1
                selected.append({"name":f"Document {source_number}", "sha256":doc["sha256"],
                                 "locator":item["locator"], "passage":item["excerpt"],
                                 "passage_sha256":item["passage_sha256"], "offset":item["offset"],
                                 "category":category, "document_number":source_number})
                if len(selected) == maximum:
                    return selected
    return selected

def add_synthesis(report, objective, model=None):
    if model is None and os.getenv("AGENTSTUDIO_PROVIDER","demo") == "demo":
        return {"status":"provider_unavailable","notice":"No live model is configured; the source-grounded extractive report is unchanged."}
    evidence = select_evidence(report)
    if not evidence:
        return {"status":"insufficient_evidence","notice":"No suitable extracted passages; no synthesis generated."}
    try:
        result = synthesize(objective or "Summarize the major findings, methods and limitations of the supplied documents.", evidence, model=model, revise=False)
    except Exception:
        # Preserve extraction even on provider, schema, or auditor failure; never
        # expose raw provider errors, prompts, credentials, or unreviewed draft.
        return {"status":"failed_closed","notice":"Model drafting or auditing failed; no generated claims released."}
    # One extra conservative structural gate: reported numeric tokens must
    # occur verbatim (ignoring thousands separators) in cited excerpts.
    # This is not a substitute for context, units and entailment verification.
    def numeric_tokens(text):
        return {m.replace(",","") for m in re.findall(r"(?<![\w.])[-+]?\d+(?:,\d{3})*(?:\.\d+)?(?!\w|\.\d)",text)}
    retained = []
    for claim in result["claims"]:
        cited = [result["sources"][i] for i in claim["citations"]]
        claim_text = claim["claim"]
        for src in cited:
            claim_text = re.sub(r"\b"+re.escape(src["name"])+r"\b", "", claim_text, flags=re.I)
        actual = set().union(*(numeric_tokens(src["passage"]) for src in cited))
        if not numeric_tokens(claim_text).issubset(actual):
            result["rejected"].append({"claim":claim["claim"], "reason":"Numeric token not found in cited evidence"})
            continue
        retained.append(claim)
    result["claims"] = retained
    result["status"] = "model_audited_draft" if result["claims"] else "no_supported_claims"
    result["notice"] = "Automatically audited draft; not independently human-verified. Only selected excerpts were considered. Confirm scope, numerical results, citations and methodology against the source papers."
    return result
