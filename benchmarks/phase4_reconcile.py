"""Deterministically choose 20 distinct verified candidates per domain from bounded reserves.

Original acquisition artifacts remain unchanged. The usual strict verifier is
run again on the selected corpus. This is candidate selection, not gold review.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import shutil

from benchmarks.phase4_acquire import TARGET
from benchmarks.phase4_acquisition_summary import summarize
from benchmarks.phase4_cross_domain import DOMAINS, sha


def select(pools, target=TARGET):
    """Maximum bipartite matching of domain slots to DOI/PDF identity groups.

    A connected component containing equal DOI or equal PDF hash is treated
    as one identity, conservatively also handling inconsistent metadata.
    """
    parent = {}

    def find(key):
        parent.setdefault(key, key)
        while parent[key] != key:
            key = parent[key]
        return key

    for domain in DOMAINS:
        for paper in pools[domain]:
            a, b = find(("doi", paper["doi"])), find(("pdf", paper["pdf_sha256"]))
            if a != b:
                parent[b] = a

    options = {}
    for domain in DOMAINS:
        choices = {}
        for paper in pools[domain]:
            choices.setdefault(find(("doi", paper["doi"])), paper)
        options[domain] = choices

    assigned = {}
    def augment(slot, visited):
        domain, _ = slot
        for group in options[domain]:
            if group in visited:
                continue
            visited.add(group)
            owner = assigned.get(group)
            if owner is None or augment(owner, visited):
                assigned[group] = slot
                return True
        return False

    for domain in sorted(DOMAINS, key=lambda d: (len(options[d]), DOMAINS.index(d))):
        for index in range(target):
            if not augment((domain, index), set()):
                raise ValueError("Insufficient distinct verified candidates for all domain quotas")
    selected = {d: [] for d in DOMAINS}
    for group, (domain, _) in assigned.items():
        selected[domain].append(options[domain][group])
    for domain in DOMAINS:
        ids = {p["paper_id"] for p in selected[domain]}
        selected[domain] = [p for p in pools[domain] if p["paper_id"] in ids]
    return selected


def reconcile(root, output, *, verify=summarize, audit_path=None):
    root, output = Path(root), Path(output)
    if output.resolve().is_relative_to(root.resolve()) or root.resolve().is_relative_to(output.resolve()):
        raise ValueError("Selection output must be separate from original artifacts")
    if output.exists():
        raise FileExistsError(output)
    audit = verify(root, reserve_pool=True)
    if audit_path is not None:
        Path(audit_path).write_text(json.dumps(audit, indent=2), encoding="utf-8")
    print(json.dumps({"reserve_pool": audit}), flush=True)
    if (audit["errors"] or len(audit["extractor_versions"]) != 1
            or set(audit["domains"]) != set(DOMAINS)
            or any(v["verified_pdfs"] != v["count"] for v in audit["domains"].values())):
        raise ValueError("Unverifiable candidate reserve pool")
    source = {}
    for domain in DOMAINS:
        folder = root / ("phase4-acquire-" + domain)
        raw = (folder / "acquisition.json").read_bytes()
        if sha(raw) != audit["domains"][domain]["manifest_sha256"]:
            raise ValueError("Candidate manifest changed during reconciliation")
        source[domain] = json.loads(raw)
    selected = select({d: source[d]["papers"] for d in DOMAINS})
    output.mkdir()
    selection = {"protocol": "phase4b-reserve-selection-v1", "candidate_verification": audit,
                 "notice": "Deterministic candidate selection only; independent review required.", "domains": {}}
    for domain in DOMAINS:
        src = root / ("phase4-acquire-" + domain)
        dst = output / src.name
        (dst / "papers").mkdir(parents=True)
        original = source[domain]
        papers = selected[domain]
        ids = {p["paper_id"] for p in papers}
        pairs = {(p["doi"], p["pdf_sha256"]) for p in papers}
        attempts = []
        for attempt in original["attempts"]:
            attempt = dict(attempt)
            if attempt["status"] == "acquired" and (attempt["doi"], attempt.get("pdf_sha256")) not in pairs:
                attempt["status"] = "reserve_not_selected"
            attempts.append(attempt)
        for paper in papers:
            file = paper["paper_id"] + ".pdf"
            shutil.copyfile(src / "papers" / file, dst / "papers" / file)
        manifest = dict(original, papers=papers, attempts=attempts, reserve=0, complete=True,
                        counts=dict(Counter(a["status"] for a in attempts)))
        (dst / "acquisition.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        selection["domains"][domain] = {"selected": sorted(ids),
            "omitted": [p["paper_id"] for p in original["papers"] if p["paper_id"] not in ids],
            "source_manifest_sha256": audit["domains"][domain]["manifest_sha256"],
            "selected_manifest_sha256": sha((dst / "acquisition.json").read_bytes())}
    (output / "selection.json").write_text(json.dumps(selection, indent=2), encoding="utf-8")
    result = verify(output)
    if not result["complete"]:
        raise ValueError("Selected corpus failed strict independent verification")
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--summary", required=True, type=Path)
    p.add_argument("--audit", required=True, type=Path)
    a = p.parse_args()
    result = reconcile(a.root, a.output, audit_path=a.audit)
    a.summary.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2), flush=True)


if __name__ == "__main__":
    main()
