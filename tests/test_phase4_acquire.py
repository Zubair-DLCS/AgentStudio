import contextlib
from datetime import date
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest

from benchmarks.phase4_acquire import (
    acquire, inspect_pdf, licensed_vor, pdf_url, safe_url, screen, valid_doi,
)
from benchmarks.phase4_acquisition_summary import summarize
from benchmarks.phase4_cross_domain import sha

TODAY = date(2026, 1, 1)


def item(doi):
    return {"DOI": doi, "type": "journal-article", "title": ["New fixture results"],
            "author": [{"given": "Fixture", "family": "Author"}],
            "published": {"date-parts": [[2024, 2, 1]]},
            "license": [{"URL": "https://creativecommons.org/licenses/by/4.0/",
                         "content-version": "vor", "start": {"date-parts": [[2024, 2, 1]]}}],
            "link": [{"URL": "https://link.springer.com/content/pdf/" + doi + ".pdf",
                      "content-type": "application/pdf", "content-version": "vor"}]}


class Response:
    def __init__(self, data):
        self.content = json.dumps(data).encode()
        self.data = data

    def json(self):
        return self.data

    def raise_for_status(self):
        pass


class Client:
    def get(self, url, params=None):
        if params:
            prefix = params["filter"].split(",")[0].split(":")[1]
            doi = prefix + ("/journal.pone.0000001" if prefix == "10.1371" else "/fixture-123")
            return Response({"message": {"items": [item(doi)]}})
        return Response({"message": item(url.split("/works/", 1)[1])})


def fake_fetch(client, url):
    return b"%PDF-fixture " + url.encode(), url


def fake_inspect(data, paper):
    return {"pypdf_version": "fixture", "pages": [{"page": 1, "characters": 1234, "sha256": sha(data)}]}


def simple_pdf(lines):
    """Minimal valid one-page PDF with a text stream, no real source content."""
    stream = b"BT /F1 11 Tf 50 750 Td " + b" ".join(
        b"(" + line.encode().replace(b"(", b"\\(").replace(b")", b"\\)") + b") Tj 0 -14 Td" for line in lines
    ) + b" ET"
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
    ]
    data = b"%PDF-1.4\n"
    offsets = [0]
    for i, obj in enumerate(objs, 1):
        offsets.append(len(data))
        data += str(i).encode() + b" 0 obj\n" + obj + b"\nendobj\n"
    xref = len(data)
    data += b"xref\n0 6\n0000000000 65535 f \n"
    data += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets[1:])
    data += f"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return data


class AcquisitionTests(unittest.TestCase):
    def test_retraction_registry_and_license_fail_closed(self):
        doi = "10.1186/fixture-123"
        x = item(doi)
        self.assertIsNotNone(screen(x, doi, TODAY)[0])
        x["title"] = ["Retracted: New fixture results"]
        self.assertEqual(screen(x, doi, TODAY)[1], "post_publication_update_or_withdrawal")
        x = item(doi)
        x["updated-by"] = [{"type": "retraction"}]
        self.assertEqual(screen(x, doi, TODAY)[1], "post_publication_update_or_withdrawal")
        x = item(doi)
        x["type"] = "dataset"
        self.assertEqual(screen(x, doi, TODAY)[1], "not_journal_article")
        x = item(doi)
        x["license"][0]["content-version"] = "tdm"
        self.assertIsNone(licensed_vor(x, TODAY))
        x = item(doi)
        x["license"][0]["start"] = {"date-parts": [[2028]]}
        self.assertIsNone(licensed_vor(x, TODAY))

    def test_doi_bound_pdf_routes_and_host_allowlist(self):
        doi = "10.1371/journal.pone.0000001"
        self.assertIn("journals.plos.org/plosone/article/file", pdf_url(item(doi), doi))
        self.assertTrue(safe_url(pdf_url(item(doi), doi)))
        doi = "10.1186/fixture-123"
        x = item(doi)
        self.assertEqual(pdf_url(x, doi), "https://link.springer.com/content/pdf/" + doi + ".pdf")
        x["link"][0]["URL"] = "https://untrusted.example/fixture.pdf"
        self.assertIsNone(pdf_url(x, doi))
        self.assertFalse(safe_url("https://link.springer.com.evil.example/path"))
        self.assertFalse(safe_url("https://user@link.springer.com/path"))
        self.assertFalse(safe_url("http://link.springer.com/path"))
        self.assertFalse(valid_doi("10.1186/foo/../bar"))

    def test_partial_acquisition_and_intake_are_honest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "phase4-acquire-ai"
            with contextlib.redirect_stdout(io.StringIO()):
                r = acquire("ai", out, Client(), fake_fetch, fake_inspect, TODAY)
            self.assertEqual(len(r["papers"]), 3)
            self.assertFalse(r["complete"])
            intake = json.loads((out / "screening-intake.json").read_text())
            self.assertTrue(all(p["eligibility"] is None and p["claims"] == [] for p in intake["papers"]))
            self.assertEqual(len(list((out / "papers").glob("*.pdf"))), 3)
            summary = summarize(root, fake_inspect)
            self.assertEqual(summary["unique_verified_dois"], 3)
            self.assertFalse(summary["complete"])
            # Tampering is detected independently.
            (out / "papers" / (r["papers"][0]["paper_id"] + ".pdf")).write_bytes(b"tampered")
            summary = summarize(root, fake_inspect)
            self.assertEqual(summary["unique_verified_dois"], 2)
            self.assertTrue(any(e["error"] == "PDF hash mismatch" for e in summary["errors"]))

    @unittest.skipUnless(importlib.util.find_spec("pypdf"), "pypdf unavailable in local environment")
    def test_real_pdf_extraction_identity_and_license(self):
        doi = "10.1371/journal.pone.0000001"
        p = {"title": "New fixture results", "doi": doi, "license": "https://creativecommons.org/licenses/by/4.0/"}
        lines = ["New fixture results", doi, "Creative Commons Attribution License"] + ["This is fixture text." * 3] * 20
        raw = simple_pdf(lines)
        result = inspect_pdf(raw, p)
        self.assertEqual(len(result["pages"]), 1)
        self.assertGreaterEqual(result["pages"][0]["characters"], 1000)
        with self.assertRaisesRegex(ValueError, "DOI"):
            inspect_pdf(raw, dict(p, doi="10.1371/journal.pone.000000"))
        with self.assertRaisesRegex(ValueError, "license"):
            inspect_pdf(simple_pdf([lines[0], lines[1]] + lines[3:]), p)
        with self.assertRaisesRegex(ValueError, "conflicting license"):
            inspect_pdf(simple_pdf([lines[0], lines[1], "Creative Commons Attribution NonCommercial License"] + lines[3:]), p)


if __name__ == "__main__":
    unittest.main()
