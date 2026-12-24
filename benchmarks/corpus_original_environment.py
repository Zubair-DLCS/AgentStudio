"""Evaluate ingestion and ranking on the authors' original environmental corpus.

This is independent of live discovery, NOT a new holdout. No annotation or
screening-status field is supplied to the application. The source dataset
is CC BY 4.0; that license does not grant rights to individual article PDFs.
Juhel et al., doi:10.5281/zenodo.4452046, version v1 (2021).
"""
import argparse
import csv
import hashlib
import io
import json
import os
import re
import sqlite3
import tempfile
import zipfile
from pathlib import Path
from backend import corpus_search as c
from backend.slr import canonical, require, sha
from benchmarks.phase7_holdout import COHORT, checked_labels
from benchmarks.published_review_discovery import DATASET_COMMIT

SOURCE = "https://zenodo.org/records/4452046"
ARCHIVE_MD5 = "a043e2788d6867879d3d874fe686482f"
ARCHIVE_SHA256 = "a3c930dae5559b9f18e41eb81f236826d1bc1da3b402283b6c042b7762511ba7"
EXPECTED_ROWS = 6684
REVIEW = "Viguie_2020"
# Identify bibliographic columns only, never screening decisions or outcomes.
FIELDS = {
    "title": ("title", "articletitle", "documenttitle", "publicationtitle", "papertitle", "ti"),
    "abstract": ("abstract", "articleabstract", "documentabstract", "publicationabstract", "paperabstract", "ab"),
    "doi": ("doi", "digitalobjectidentifier", "articledoi", "publicationdoi", "di"),
}


def key(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


def ident(s):
    return '"' + s.replace('"', '""') + '"'


def extract_archive(data, expected_rows=EXPECTED_ROWS, expected_md5=ARCHIVE_MD5):
    require(len(data) <= 30_000_000 and hashlib.md5(data, usedforsecurity=False).hexdigest() == expected_md5,
            "Original archive checksum mismatch")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        # No path extraction; bounded read, exact SQLite signature.
        require(len(z.infolist()) <= 100 and sum(i.file_size for i in z.infolist()) <= 150_000_000,
                "Archive exceeds safe size")
        members = []
        for i in z.infolist():
            if i.is_dir() or i.file_size < 16:
                continue
            with z.open(i) as f:
                if f.read(16) == b"SQLite format 3\x00":
                    members.append(i)
        require(len(members) == 1, "Expected one original SQLite database")
        member = members[0]
        dbbytes = z.read(member)
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "source.sqlite"
        path.write_bytes(dbbytes)
        with sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA query_only=ON")
            matches = []
            inventory = []
            for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"):
                cols = [row[1] for row in db.execute("PRAGMA table_info(" + ident(table) + ")")]
                names = {key(v): v for v in cols}
                fields = {f: next((names[x] for x in aliases if x in names), None) for f, aliases in FIELDS.items()}
                count = db.execute("SELECT count(*) FROM " + ident(table)).fetchone()[0]
                inventory.append({"table": table, "columns": cols, "rows": count})
                if count == expected_rows and all(fields.values()):
                    matches.append((table, fields))
            require(len(matches) == 1, "Expected exactly one full bibliographic table; inventory=" + canonical(inventory))
            table, fields = matches[0]
            columns = ",".join(ident(fields[f]) for f in ("title", "abstract", "doi"))
            # Explicit reproducible ordering, independent of any screening label.
            rows = list(db.execute("SELECT " + columns + " FROM " + ident(table) + " ORDER BY " + columns))
    require(len(rows) == expected_rows, "Source row count mismatch")
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["title", "abstract", "doi"])
    writer.writerows(rows)
    return buf.getvalue().encode(), {"dataset_doi": "10.5281/zenodo.4452046", "source_url": SOURCE,
        "license": "CC-BY-4.0", "archive_md5": expected_md5, "archive_sha256": sha(data),
        "database_sha256": sha(dbbytes), "member": member.filename, "table": table,
        "fields": fields, "rows": len(rows)}


def evaluate(archive, labels_data, evidence=False):
    require(sha(archive)==ARCHIVE_SHA256,"Original archive SHA256 mismatch")
    csv_bytes, origin = extract_archive(archive)
    token, manifest = c.create(csv_bytes, "csv", SOURCE, COHORT[REVIEW]["question"])
    try:
        # Application imports and freezes rank before the gold identifiers
        # are loaded. Unknown records remain unknown, not negative.
        question, verified, docs, _ = c.read(token)
        rank = c.CorpusRanker(docs, question).rank({})
        require(len(rank) == len(docs) and len(set(rank)) == len(docs), "Rank did not retain every record")
        counts, labels, _ = checked_labels(labels_data, COHORT[REVIEW])
        positives = {d for d, v in labels.items() if v == 1}
        negatives = {d for d, v in labels.items() if v == 0}
        def metric(indices):
            ids = {docs[i].doi for i in indices if docs[i].doi}
            return {"known_included_recovered": len(ids & positives), "known_included_total": len(positives),
                    "recall": len(ids & positives) / len(positives), "known_excluded": len(ids & negatives),
                    "unknown_doi": len(ids - set(labels))}
        metrics = {"imported_corpus": metric(rank), "rank_top100": metric(rank[:100]), "rank_top500": metric(rank[:500])}
        # Import coverage is not a global live retrieval metric.
        result = {"scope": "Original author-supplied candidate corpus; historical conditional screening only",
                "review": REVIEW, "original_source": origin, "label_dataset_commit": DATASET_COMMIT,
                "label_sha256": sha(labels_data), "label_counts": counts,
                "corpus_manifest": verified, "metrics": metrics,
                "import_coverage_target": .95, "import_coverage_target_met": metrics["imported_corpus"]["recall"] >= .95,
                "live_discovery_tested": False, "pdf_rights_verified": False, "scientific_acceptance": False}
        if evidence:
            from benchmarks.corpus_end_to_end import screen_and_extract
            reviewed,selected,report,n,retrieved,licensed=screen_and_extract(
                token,docs,rank,labels,question,COHORT[REVIEW])
            # Diagnose the original identifier without changing gold labels,
            # the selected evidence cohort, its denominator or its gate.
            from benchmarks.doi_corrections import reconcile_documented,RECONCILIATION
            from backend.slr import PacedClient
            import httpx
            reconciliation=[]
            if report:
                unresolved=[r["doi"] for r in report["records"] if r.get("http_status")==404 and r["doi"] in RECONCILIATION]
                if unresolved:
                    with httpx.Client(timeout=20,follow_redirects=False,headers={"User-Agent":"AgentStudioResearch/2.0"}) as client:
                        reconciliation=[reconcile_documented(d,PacedClient(client)) for d in unresolved]
            result["documented_doi_reconciliation"]=reconciliation
            result.update(evidence_selection_policy="First 500 ranked records, up to 20 published positive decisions; retrospective",
                          evidence_selected=len(selected),evidence_retrieved=retrieved,
                          evidence_passages=n,pdf_rights_verified=licensed,
                          evidence_provenance_checked=bool(report),technical_evidence_gate=bool(n and licensed),
                          evidence_outcomes=[{"doi":r["doi"],"status":r["status"],"reason":r.get("reason"),
                                             "error_type":r.get("error_type"),"http_status":r.get("http_status")}
                                            for r in report["records"]] if report else [],evidence_report=report)
        return result
    finally:
        c.delete(token)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archive", type=Path, required=True)
    p.add_argument("--labels", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--evidence", action="store_true")
    args = p.parse_args()
    require(not args.output.exists(), "Do not overwrite results")
    with tempfile.TemporaryDirectory() as td:
        os.environ["AGENTSTUDIO_DB"] = str(Path(td) / "corpus.sqlite")
        result = evaluate(args.archive.read_bytes(), args.labels.read_bytes(), args.evidence)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(json.dumps({k: v for k, v in result.items() if k not in ("corpus_manifest","evidence_report")} |
                     {"candidate_counts": {k: result["corpus_manifest"][k] for k in ("records_imported", "unique_records", "missing_abstract", "missing_doi")}}, ensure_ascii=False), flush=True)
    if not result["import_coverage_target_met"] or (args.evidence and not result["technical_evidence_gate"]):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
