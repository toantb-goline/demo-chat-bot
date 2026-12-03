"""Validate uploads, extract text, and build Anthropic content blocks. Nothing is written to disk."""

from __future__ import annotations

import base64
import html
import io
import logging
import unicodedata
from dataclasses import dataclass
from pathlib import PurePath

from config import Settings

SOURCE_MTIME = __import__("os").path.getmtime(__file__)  # app.py reloads this module when the file changes

logger = logging.getLogger("tutor.attachments")

IMAGE_EXTS = {"png", "jpg", "jpeg", "webp"}
SUPPORTED_EXTS = sorted(IMAGE_EXTS | {"pdf", "docx", "txt", "md"})
BINARY_KINDS = {"image", "pdf_scan"}
SCAN_CHARS_PER_PAGE = 50
THUMBNAIL_EDGE = 240
TEXT_ENCODINGS = ["utf-8-sig", "cp1258"]

UNSUPPORTED_HINTS = {
    "doc": "File Word cũ (.doc) chưa được hỗ trợ. Hãy lưu lại dưới dạng .docx.",
    "pptx": "File PowerPoint chưa được hỗ trợ.",
    "xlsx": "File Excel chưa được hỗ trợ.",
    "xls": "File Excel chưa được hỗ trợ.",
}


class AttachmentError(Exception):
    def __init__(self, message_vi: str):
        super().__init__(message_vi)
        self.message_vi = message_vi


@dataclass
class Attachment:
    name: str
    kind: str  # "image" | "pdf_text" | "pdf_scan" | "docx" | "text"
    size_bytes: int
    media_type: str
    text: str | None = None
    data_b64: str | None = None
    pages: int | None = None
    truncated: bool = False
    thumbnail: bytes | None = None

    @property
    def is_binary(self) -> bool:
        return self.kind in BINARY_KINDS


class LocalFile:
    """A file on disk with the same interface as Streamlit's UploadedFile (for scripts)."""

    def __init__(self, path):
        from pathlib import Path

        self._path = Path(path)
        self.name = self._path.name
        self.size = self._path.stat().st_size

    def getvalue(self) -> bytes:
        return self._path.read_bytes()


def _ext(name: str) -> str:
    return PurePath(name).suffix.lower().lstrip(".")


def _file_bytes(file) -> bytes:
    return file.getvalue() if hasattr(file, "getvalue") else file.read()


def validate_upload(file, settings: Settings) -> str | None:
    """Return a Vietnamese error message, or None if the file is acceptable."""
    ext = _ext(file.name)
    if ext not in SUPPORTED_EXTS:
        hint = UNSUPPORTED_HINTS.get(ext, "")
        allowed = ", ".join(SUPPORTED_EXTS)
        return f"Không hỗ trợ file «{file.name}». {hint} Chỉ nhận: {allowed}.".replace("  ", " ")
    size = getattr(file, "size", None)
    if size is None:
        size = len(_file_bytes(file))
    if size > settings.max_file_bytes:
        return (
            f"File «{file.name}» nặng {size / 1024 / 1024:.1f} MB, "
            f"vượt giới hạn {settings.max_file_mb} MB."
        )
    if size == 0:
        return f"File «{file.name}» rỗng."
    return None


def _limit_text(text: str, settings: Settings) -> tuple[str, bool]:
    text = text.strip()
    if len(text) > settings.max_file_chars:
        return text[: settings.max_file_chars], True
    return text, False


def _process_image(name: str, data: bytes, settings: Settings) -> Attachment:
    from PIL import Image, ImageOps

    with Image.open(io.BytesIO(data)) as img:
        img.load()
        img = ImageOps.exif_transpose(img)
        if img.mode in ("RGBA", "LA", "P"):
            img = img.convert("RGBA")
            background = Image.new("RGB", img.size, "white")
            background.paste(img, mask=img.split()[-1])
            img = background
        else:
            img = img.convert("RGB")
        img.thumbnail((settings.image_max_edge, settings.image_max_edge), Image.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=85)
        jpeg = buf.getvalue()

        thumb = img.copy()
        thumb.thumbnail((THUMBNAIL_EDGE, THUMBNAIL_EDGE))
        tbuf = io.BytesIO()
        thumb.save(tbuf, format="JPEG", quality=80)

    return Attachment(
        name=name,
        kind="image",
        size_bytes=len(data),
        media_type="image/jpeg",
        data_b64=base64.standard_b64encode(jpeg).decode("ascii"),
        thumbnail=tbuf.getvalue(),
    )


def _process_pdf(name: str, data: bytes, settings: Settings) -> Attachment:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted and not reader.decrypt(""):
        raise AttachmentError(f"Không đọc được file «{name}» (file có mật khẩu).")
    pages = len(reader.pages)
    if pages > settings.max_pdf_pages:
        raise AttachmentError(
            f"File «{name}» có {pages} trang, vượt giới hạn {settings.max_pdf_pages} trang."
        )
    page_texts = [(page.extract_text() or "") for page in reader.pages]
    full_text = "\n\n".join(t.strip() for t in page_texts if t.strip())
    if pages == 0 or len(full_text) / max(pages, 1) < SCAN_CHARS_PER_PAGE:
        return Attachment(
            name=name,
            kind="pdf_scan",
            size_bytes=len(data),
            media_type="application/pdf",
            data_b64=base64.standard_b64encode(data).decode("ascii"),
            pages=pages,
        )
    text, truncated = _limit_text(full_text, settings)
    return Attachment(
        name=name,
        kind="pdf_text",
        size_bytes=len(data),
        media_type="application/pdf",
        text=text,
        pages=pages,
        truncated=truncated,
    )


def _process_docx(name: str, data: bytes, settings: Settings) -> Attachment:
    import docx

    document = docx.Document(io.BytesIO(data))
    parts = [p.text.strip() for p in document.paragraphs if p.text.strip()]
    for table in document.tables:
        for row in table.rows:
            cells = []
            for cell in row.cells:
                value = cell.text.strip()
                if value and (not cells or cells[-1] != value):  # merged cells repeat
                    cells.append(value)
            if cells:
                parts.append(" | ".join(cells))
    text, truncated = _limit_text("\n".join(parts), settings)
    return Attachment(
        name=name,
        kind="docx",
        size_bytes=len(data),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        text=text,
        truncated=truncated,
    )


def _process_text(name: str, data: bytes, settings: Settings) -> Attachment:
    for encoding in TEXT_ENCODINGS:
        try:
            decoded = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise AttachmentError(f"Không đọc được file «{name}» (mã hóa ký tự không hỗ trợ).")
    text, truncated = _limit_text(unicodedata.normalize("NFC", decoded), settings)
    return Attachment(
        name=name,
        kind="text",
        size_bytes=len(data),
        media_type="text/plain",
        text=text,
        truncated=truncated,
    )


def process_upload(file, settings: Settings) -> Attachment:
    """Turn an uploaded file into an Attachment. Raises AttachmentError with a Vietnamese message."""
    error = validate_upload(file, settings)
    if error:
        raise AttachmentError(error)
    name = file.name
    data = _file_bytes(file)
    ext = _ext(name)
    try:
        if ext in IMAGE_EXTS:
            att = _process_image(name, data, settings)
        elif ext == "pdf":
            att = _process_pdf(name, data, settings)
        elif ext == "docx":
            att = _process_docx(name, data, settings)
        else:
            att = _process_text(name, data, settings)
    except AttachmentError:
        raise
    except Exception as exc:
        logger.warning("Cannot process %s: %s", name, exc)
        raise AttachmentError(f"Không đọc được file «{name}».") from exc
    if att.kind in {"pdf_text", "docx", "text"} and not att.text:
        raise AttachmentError(f"File «{name}» không có nội dung chữ.")
    return att


def placeholder(att: Attachment) -> str:
    if att.kind == "image":
        return f"[Đã đính kèm ảnh: {att.name}]"
    if att.kind == "pdf_scan":
        return f"[Đã đính kèm PDF scan: {att.name}]"
    return f"[Đã đính kèm file: {att.name}]"


def to_content_blocks(attachments: list[Attachment], include_binary: bool) -> list[dict]:
    """Build Anthropic content blocks. Without include_binary, images and scans become placeholders."""
    blocks: list[dict] = []
    for att in attachments:
        if att.kind == "image":
            if include_binary:
                blocks.append(
                    {
                        "type": "image",
                        "source": {"type": "base64", "media_type": att.media_type, "data": att.data_b64},
                    }
                )
            else:
                blocks.append({"type": "text", "text": placeholder(att)})
        elif att.kind == "pdf_scan":
            if include_binary:
                blocks.append(
                    {
                        "type": "document",
                        "source": {"type": "base64", "media_type": "application/pdf", "data": att.data_b64},
                    }
                )
            else:
                blocks.append({"type": "text", "text": placeholder(att)})
        else:
            name = html.escape(att.name, quote=True)
            blocks.append({"type": "text", "text": f'<file name="{name}">\n{att.text}\n</file>'})
    return blocks
