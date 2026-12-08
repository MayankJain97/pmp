import os
from pathlib import Path

import pytest

PMBOK = Path(os.environ.get("PMBOK_PDF", Path.home() / "Downloads" / "PMBOK-Guide-8th-Edition_PDF.pdf"))


def _make_pdf(path: Path, blank_pages: int = 1, image_pages: int = 1) -> Path:
    """Build a PDF with blank pages and image-only (scanned-looking) pages."""
    from PIL import Image, ImageDraw

    imgs = []
    for _ in range(image_pages):
        im = Image.new("RGB", (600, 800), "white")
        ImageDraw.Draw(im).text((50, 50), "Scanned page text", fill="black")
        imgs.append(im)
    img_pdf = path.with_suffix(".img.pdf")
    imgs[0].save(img_pdf, save_all=True, append_images=imgs[1:])
    import pypdf

    w = pypdf.PdfWriter()
    for _ in range(blank_pages):
        w.add_blank_page(612, 792)
    for p in pypdf.PdfReader(str(img_pdf)).pages:
        w.add_page(p)
    with open(path, "wb") as f:
        w.write(f)
    return path


def test_book_requires_ownership_attestation(users, tmp_path):
    from pmp.services import books

    pdf = _make_pdf(tmp_path / "b.pdf")
    with pytest.raises(PermissionError):
        books.register_book(users["editor"], pdf, "T", "A", "1", "P", owner_attested=False)


def test_student_cannot_manage_books(users, tmp_path):
    from pmp.rbac import PermissionDenied
    from pmp.services import books

    pdf = _make_pdf(tmp_path / "b.pdf")
    with pytest.raises(PermissionDenied):
        books.register_book(users["s1"], pdf, "T", "A", "1", "P", owner_attested=True)


def test_blank_and_ocr_pages_are_flagged_not_claimed_read(users, tmp_path):
    from pmp.services import books

    pdf = _make_pdf(tmp_path / "b.pdf", blank_pages=2, image_pages=2)
    bid = books.register_book(users["editor"], pdf, "Synthetic", "Me", "1", "Me", True)
    pr = books.progress(bid)
    assert pr["pending"] == 4 and pr["processed"] == 0
    pr = books.process_book(users["editor"], bid, pdf)
    assert pr["total_pages"] == 4
    assert pr["ocr_required"] == 2 and pr["blank_pages"] == 2
    assert pr["fully_read"] is False  # OCR pages outstanding -> never claimed as fully read


def test_password_protected_pdf_is_refused(users, tmp_path):
    import pypdf

    from pmp.services import books

    w = pypdf.PdfWriter()
    w.add_blank_page(612, 792)
    w.encrypt(user_password="secret", owner_password="owner")
    p = tmp_path / "locked.pdf"
    with open(p, "wb") as f:
        w.write(f)
    with pytest.raises(PermissionError, match="password"):
        books.register_book(users["editor"], p, "Locked", "", "", "", True)


def test_section_to_eco_mapping():
    from pmp.services.books import map_tasks, section_for_page

    assert "D3.T5" in map_tasks("2.7 Risk Performance Domain")
    assert "D2.T8" in map_tasks("2.3 Schedule Performance Domain")
    toc = [{"depth": 1, "title": "Section 2", "page": 10}, {"depth": 2, "title": "2.7 Risk", "page": 20}]
    assert section_for_page(toc, 25)["title"] == "2.7 Risk" and section_for_page(toc, 12)["title"] == "Section 2"


@pytest.mark.skipif(not PMBOK.exists(), reason="User's PMBOK PDF not present on this machine")
def test_process_real_pmbok_sample(users, tmp_path, monkeypatch):
    from pmp import config
    from pmp.services import books

    monkeypatch.setattr(books, "PRIVATE_DIR", tmp_path / "private")
    bid = books.register_book(users["editor"], PMBOK, "PMBOK Guide", "PMI", "8th", "PMI", True)
    pr = books.process_book(users["editor"], bid, PMBOK, 150, 165)
    assert pr["processed"] == 16 and pr["errors"] == 0
    chs = books.chapters(bid)
    # Chapters are the book's depth-2 outline entries; pages 150-165 fall in the performance-domains section
    ch = next(c for c in chs if c["start"] <= 150 <= c["end"])
    assert "Performance Domains" in ch["title"] and ch["end"] >= 165
    assert len(chs) >= 15
    prog = books.progress(bid)
    assert prog["fully_read"] is False  # only 16 pages processed: must never claim the book is read
