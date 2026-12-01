import io

import pytest
from PIL import Image

from attachments import AttachmentError, process_upload, to_content_blocks, validate_upload
from config import load_settings


class FakeUpload:
    """Mimics Streamlit's UploadedFile (name, size, getvalue)."""

    def __init__(self, name: str, data: bytes):
        self.name = name
        self.size = len(data)
        self._data = data

    def getvalue(self) -> bytes:
        return self._data


@pytest.fixture
def settings(tmp_path, monkeypatch):
    for name in ["MAX_FILE_MB", "MAX_PDF_PAGES", "MAX_FILE_CHARS", "IMAGE_MAX_EDGE"]:
        monkeypatch.delenv(name, raising=False)
    return load_settings(tmp_path / "none.env")


def make_image(width, height, fmt="JPEG", exif_orientation=None) -> bytes:
    img = Image.new("RGB", (width, height), "white")
    buf = io.BytesIO()
    if exif_orientation:
        exif = Image.Exif()
        exif[0x0112] = exif_orientation
        img.save(buf, format=fmt, exif=exif)
    else:
        img.save(buf, format=fmt)
    return buf.getvalue()


def make_pdf(pages: int, text: str | None) -> bytes:
    from fpdf import FPDF

    pdf = FPDF()
    pdf.set_font("Helvetica", size=12)
    for _ in range(pages):
        pdf.add_page()
        if text:
            pdf.multi_cell(0, 8, text)
    return bytes(pdf.output())


def decode_image(att) -> Image.Image:
    import base64

    return Image.open(io.BytesIO(base64.b64decode(att.data_b64)))


def test_large_image_is_resized(settings):
    att = process_upload(FakeUpload("photo.jpg", make_image(4000, 3000)), settings)
    assert att.kind == "image"
    assert att.media_type == "image/jpeg"
    img = decode_image(att)
    assert max(img.size) == settings.image_max_edge
    assert img.size == (1568, 1176)
    assert att.thumbnail and max(Image.open(io.BytesIO(att.thumbnail)).size) <= 240


def test_exif_rotation_applied(settings):
    # Orientation 6 = rotate 90° clockwise: a 400x200 landscape becomes 200x400 portrait.
    att = process_upload(FakeUpload("phone.jpg", make_image(400, 200, exif_orientation=6)), settings)
    assert decode_image(att).size == (200, 400)


def test_png_with_alpha(settings):
    img = Image.new("RGBA", (50, 50), (255, 0, 0, 0))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    att = process_upload(FakeUpload("a.png", buf.getvalue()), settings)
    assert decode_image(att).mode == "RGB"


def test_file_too_large(settings):
    big = FakeUpload("big.txt", b"a" * (settings.max_file_bytes + 1))
    assert "vượt giới hạn" in validate_upload(big, settings)
    with pytest.raises(AttachmentError):
        process_upload(big, settings)


@pytest.mark.parametrize("name", ["sheet.xlsx", "old.doc", "slides.pptx", "song.mp3", "noext"])
def test_unsupported_extension(settings, name):
    message = validate_upload(FakeUpload(name, b"data"), settings)
    assert message and "Không hỗ trợ" in message


def test_pdf_too_many_pages(settings):
    data = make_pdf(settings.max_pdf_pages + 1, "Hello world. " * 10)
    with pytest.raises(AttachmentError, match="trang"):
        process_upload(FakeUpload("long.pdf", data), settings)


def test_blank_pdf_is_scan(settings):
    att = process_upload(FakeUpload("scan.pdf", make_pdf(2, None)), settings)
    assert att.kind == "pdf_scan"
    assert att.data_b64 and att.text is None
    assert att.pages == 2


def test_text_pdf_is_pdf_text(settings):
    text = "My favourite hobby is playing football with my friends every weekend."
    att = process_upload(FakeUpload("essay.pdf", make_pdf(1, text)), settings)
    assert att.kind == "pdf_text"
    assert "football" in att.text
    assert att.data_b64 is None


def test_docx_with_table(settings):
    import docx

    document = docx.Document()
    document.add_paragraph("First paragraph.")
    document.add_paragraph("")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Cell A"
    table.cell(0, 1).text = "Cell B"
    buf = io.BytesIO()
    document.save(buf)
    att = process_upload(FakeUpload("essay.docx", buf.getvalue()), settings)
    assert att.kind == "docx"
    assert "First paragraph." in att.text
    assert "Cell A" in att.text and "Cell B" in att.text


def test_txt_cp1258_vietnamese(settings):
    # cp1258 stores Vietnamese with combining tone marks; result must be NFC.
    raw = ("Ti" + "ê" + "́" + "ng Vi" + "ê" + "̣" + "t").encode("cp1258")
    att = process_upload(FakeUpload("note.txt", raw), settings)
    assert att.text == "Tiếng Việt"


def test_txt_utf8_and_bom(settings):
    att = process_upload(FakeUpload("a.md", "﻿Xin chào".encode("utf-8")), settings)
    assert att.text == "Xin chào"


def test_long_text_truncated(settings):
    att = process_upload(FakeUpload("long.txt", ("x" * (settings.max_file_chars + 50)).encode()), settings)
    assert att.truncated is True
    assert len(att.text) == settings.max_file_chars


def test_corrupt_file(settings):
    with pytest.raises(AttachmentError, match="Không đọc được"):
        process_upload(FakeUpload("broken.docx", b"not a zip"), settings)


def test_content_blocks_without_binary(settings):
    image = process_upload(FakeUpload("photo.jpg", make_image(100, 100)), settings)
    scan = process_upload(FakeUpload("scan.pdf", make_pdf(1, None)), settings)
    text = process_upload(FakeUpload("essay.txt", b"Hello there"), settings)

    with_binary = to_content_blocks([image, scan, text], include_binary=True)
    assert [b["type"] for b in with_binary] == ["image", "document", "text"]
    assert '<file name="essay.txt">' in with_binary[2]["text"]

    without = to_content_blocks([image, scan, text], include_binary=False)
    assert all(b["type"] == "text" for b in without)
    joined = " ".join(b["text"] for b in without)
    assert image.data_b64 not in joined and scan.data_b64 not in joined
    assert "[Đã đính kèm ảnh: photo.jpg]" in joined
