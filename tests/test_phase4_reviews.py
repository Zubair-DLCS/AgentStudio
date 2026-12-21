"""Synthetic software tests only. No research data or reference annotations."""
import sys

import pypdf
import pytest
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from benchmarks import phase4_reviews as coordinator
from benchmarks.phase4_cross_domain import DOMAINS, LABELS, pdf_pages, sha, load_corpus
from benchmarks.phase4_review_intake import prepare, write_json


def fixture(root):
    domains = {}
    for domain in DOMAINS:
        folder = root / ("phase4-acquire-" + domain)
        (folder / "papers").mkdir(parents=True)
        papers = []
        for i in range(20):
            pid = f"{domain}-{i}"
            path = folder / "papers" / (pid + ".pdf")
            writer = pypdf.PdfWriter()
            page = writer.add_blank_page(width=200, height=200)
            font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                                     NameObject("/Subtype"): NameObject("/Type1"),
                                     NameObject("/BaseFont"): NameObject("/Helvetica")})
            page[NameObject("/Resources")] = DictionaryObject({
                NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
            stream = DecodedStreamObject()
            stream.set_data(f"BT /F1 10 Tf 10 10 Td (Fixture {pid}) Tj ET".encode())
            page[NameObject("/Contents")] = stream
            writer.write(path)
            raw = path.read_bytes()
            text, = pdf_pages(raw, pypdf.__version__)
            assert text.strip()
            papers.append(dict(paper_id=pid, domain=domain, doi=f"10.1234/{pid}",
                               title=pid, license="fixture", source_url=f"https://example.invalid/{pid}",
                               pdf_sha256=sha(raw), pypdf_version=pypdf.__version__,
                               pages=[dict(page=1, characters=len(text), sha256=sha(text))]))
        manifest = folder / "acquisition.json"
        write_json(manifest, {"papers": papers})
        domains[domain] = {"manifest_sha256": sha(manifest.read_bytes())}
    return {"complete": True, "domains": domains}


def test_full_review_pipeline(tmp_path, monkeypatch):
    root, intake = tmp_path / "root", tmp_path / "intake"
    summary = fixture(root)
    prepare(root, intake, verify=lambda *a, **k: summary)
    path = intake / "screening-and-claim-authoring.json"
    sheet = coordinator.read_json(path)
    monkeypatch.chdir(tmp_path)

    def run(mode, output, *extra):
        monkeypatch.setattr(sys, "argv", ["reviews", mode, "--intake", "intake",
                                         "--output", output, *extra])
        coordinator.main()

    with pytest.raises(ValueError, match="screening"):
        run("packets", "packets")
    assert not (tmp_path / "packets").exists()
    for row in sheet["papers"]:
        row.update(eligibility="include", full_text_reviewed=True, reviewer_id="screen")
        for c in row["claims"]:
            c.update(claim="Synthetic " + c["claim_id"], page=1, start=0, end=7)
    write_json(path, sheet)
    run("packets", "packets")
    with pytest.raises(ValueError, match="new output"):
        run("packets", "packets")
    for rid in ("A", "B"):
        packet = coordinator.read_json(tmp_path / "packets" / (rid + ".json"))
        packet.update(reviewer_id=rid, blind_to_model_outputs=True)
        for i, answer in enumerate(packet["answers"]):
            assert answer["label"] is None
            answer.update(label=LABELS[i % 3], rationale="Fixture")
        if rid == "B":
            packet["answers"][0]["label"] = LABELS[1]
        write_json(tmp_path / (rid + ".json"), packet)
    pair = ["--first", "A.json", "--second", "B.json"]
    run("compare", "review", *pair)
    stats = coordinator.read_json(tmp_path / "review/agreement.json")
    assert stats["agreement"] == 499 / 500 and 0.99 < stats["cohen_kappa"] < 1
    third = coordinator.read_json(tmp_path / "review/third.json")
    assert len(third["cases"]) == 1 and third["answers"][0]["label"] is None
    opts = pair + ["--root", "root", "--sampling", "Synthetic only"]
    with pytest.raises(ValueError, match="adjudication"):
        run("freeze", "corpus", *opts)
    third.update(reviewer_id="C", blind_to_model_outputs=True)
    third["answers"][0].update(label=LABELS[0], rationale="Fixture")
    write_json(tmp_path / "third.json", third)
    run("freeze", "corpus", *opts, "--third", "third.json")
    assert len(load_corpus(tmp_path / "corpus")[1]) == 500
    pdf = next(root.rglob("*.pdf"))
    pdf.write_bytes(b"%PDF-edited")
    with pytest.raises(ValueError, match="PDF hash"):
        run("freeze", "bad", *opts, "--third", "third.json")
    assert not (tmp_path / "bad").exists()


def test_review_integrity():
    cases = [{"claim_id": "one", "passage": "Original"}]

    def reviewed(rid, label):
        packet = coordinator.blank(cases)
        packet.update(reviewer_id=rid, blind_to_model_outputs=True)
        packet["answers"][0].update(label=label, rationale="Fixture")
        return packet

    a, b = reviewed("alpha", LABELS[0]), reviewed("beta", LABELS[1])
    pairs, conflicts, _ = coordinator.compare(cases, a, b)
    with pytest.raises(ValueError, match="adjudicator"):
        coordinator.resolve(pairs, conflicts, a)
    with pytest.raises(ValueError, match="distinct"):
        coordinator.compare(cases, a, a)
    with pytest.raises(ValueError, match="changed"):
        coordinator.answers(dict(a, cases=[]), cases)
    with pytest.raises(ValueError, match="Incomplete"):
        coordinator.answers(dict(a, answers=[]), cases)
    with pytest.raises(ValueError, match="blind"):
        coordinator.answers(dict(a, blind_to_model_outputs=False), cases)
    pairs, conflicts, stats = coordinator.compare(cases, a, reviewed("beta", LABELS[0]))
    assert stats["cohen_kappa"] is None
    assert coordinator.resolve(pairs, conflicts, None)[0]["label"] == LABELS[0]
