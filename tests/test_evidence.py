from io import BytesIO
import pytest
from pypdf import PdfWriter
from backend.evidence import extract_pdf

def test_blank_page_disclosed():
    writer=PdfWriter()
    writer.add_blank_page(width=200,height=200)
    stream=BytesIO()
    writer.write(stream)
    result=extract_pdf(stream.getvalue(),"RF jamming")
    assert result["pages"]==1
    assert result["empty_pages"]==[1]
    assert result["passages"]==[]
    assert len(result["sha256"])==64

def test_invalid_pdf():
    with pytest.raises(ValueError):
        extract_pdf(b"not a PDF","RF jamming")
