"""Optional bounded local OCR for empty PDF pages; no network calls."""
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

MAX_OCR_PAGES = 5

def recover_pages(data, pages):
    """Best-effort OCR on at most five selected pages per document."""
    converter, ocr = shutil.which("pdftoppm"), shutil.which("tesseract")
    if not converter or not ocr:
        return {}, "ocr_tools_unavailable"
    recovered = {}
    with TemporaryDirectory(prefix="agentstudio-ocr-") as tmp:
        source=Path(tmp)/"source.pdf"
        source.write_bytes(data)
        for page in pages[:MAX_OCR_PAGES]:
            raster=Path(tmp)/f"page-{page}"
            try:
                subprocess.run([converter,"-f",str(page),"-l",str(page),"-scale-to","1600","-singlefile","-png",str(source),str(raster)],
                               check=True,timeout=12,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                proc=subprocess.run([ocr,str(raster)+".png","stdout","-l","eng"],check=True,timeout=15,
                                    stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
                if len(proc.stdout)<=400_000:
                    value=proc.stdout.decode("utf-8",errors="replace")
                    if value.strip():
                        recovered[page]=value
            except (OSError,subprocess.SubprocessError):
                continue
    return recovered,"ocr_attempted"
