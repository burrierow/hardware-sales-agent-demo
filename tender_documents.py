"""Read text from a tender attachment without storing or executing it."""

from collections.abc import Iterable
from io import BytesIO
from pathlib import PurePosixPath
from typing import BinaryIO
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

from docx import Document
from docx.table import _Cell
from docx.text.paragraph import Paragraph
from pypdf import PdfReader

from domain import DemoError


MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_TEXT_CHARS = 24_000
_MAX_EXPANDED_BYTES = 16 * 1024 * 1024
_FORMATS = {"txt", "pdf", "docx"}


def _bounded_text(chunks: Iterable[str]) -> str:
    parts = []
    length = 0
    for chunk in chunks:
        chunk = chunk.replace("\r\n", "\n").replace("\r", "\n").strip()
        if not chunk:
            continue
        length += len(chunk) + (2 if parts else 0)
        if length > MAX_TEXT_CHARS:
            raise DemoError("提取的文字超过 24,000 字符，请人工核对并粘贴相关条款。", 413)
        parts.append(chunk)
    return "\n\n".join(parts)


def _read_txt(data: bytes) -> tuple[str, list[str]]:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise DemoError("无法读取 TXT，请另存为 UTF-8 或人工粘贴正文。", 422) from None
    if "\x00" in text:
        raise DemoError("TXT 含无效字符，请另存为 UTF-8 或人工粘贴正文。", 422)
    return _bounded_text([text]), []


def _read_pdf(data: bytes) -> tuple[str, list[str]]:
    if not data.startswith(b"%PDF-") or b"%%EOF" not in data:
        raise DemoError("PDF 文件格式无效或内容不完整，请人工核对或粘贴正文。", 422)
    blank_pages = []

    def paragraphs():
        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted:
            raise DemoError("PDF 已加密，请上传解密后的副本或人工粘贴正文。", 422)
        expanded = 0
        for page_number, page in enumerate(reader.pages, start=1):
            contents = page.get_contents()
            if contents is not None:
                expanded += len(contents.get_data())
                if expanded > _MAX_EXPANDED_BYTES:
                    raise DemoError("PDF 页面内容过大，请人工核对并粘贴相关条款。", 413)
            text = (page.extract_text() or "").replace("\x00", "").strip()
            if text:
                yield text
            else:
                blank_pages.append(page_number)

    try:
        text = _bounded_text(paragraphs())
    except DemoError:
        raise
    except Exception:
        raise DemoError("PDF 无法读取，文件可能损坏。请人工核对或粘贴正文。", 422) from None
    if not text:
        raise DemoError("PDF 未提取到文字，可能是扫描件或空白文档。请人工识别并粘贴正文。", 422)
    warnings = []
    if blank_pages:
        pages = "、".join(map(str, blank_pages[:12]))
        if len(blank_pages) > 12:
            pages += f"等 {len(blank_pages)}"
        warnings.append(f"PDF 第 {pages} 页未提取到文字，可能是扫描页或空白页，请人工核对。")
    return text, warnings


def _docx_blocks(container) -> Iterable[str]:
    for block in container.iter_inner_content():
        if isinstance(block, Paragraph):
            yield block.text
        else:
            for row in block.rows:
                # Read each physical cell once. Merged-cell grid spans can repeat content.
                yield "\t".join(
                    _bounded_text(_docx_blocks(_Cell(cell, row))) for cell in row._tr.tc_lst
                )


def _read_docx(data: bytes) -> tuple[str, list[str]]:
    try:
        with ZipFile(BytesIO(data)) as archive:
            entries = archive.infolist()
            names = [entry.filename.casefold() for entry in entries]
            if len(entries) > 1024 or sum(entry.file_size for entry in entries) > _MAX_EXPANDED_BYTES:
                raise DemoError("DOCX 解包体积过大，请人工核对并粘贴相关条款。", 413)
            if any(entry.flag_bits & 1 for entry in entries):
                raise DemoError("DOCX 已加密，请上传解密后的副本或人工粘贴正文。", 422)
            if any(entry.compress_type not in {ZIP_STORED, ZIP_DEFLATED} for entry in entries):
                raise DemoError("DOCX 压缩格式无法读取，请另存标准 DOCX 或人工粘贴正文。", 422)
            content_types = archive.read("[Content_Types].xml").lower().replace(b"\x00", b"")
            if b"macroenabled" in content_types or b"vbaproject" in content_types or any(
                PurePosixPath(name).name in {"vbaproject.bin", "vbadata.xml"} for name in names
            ):
                raise DemoError("发现 Word 宏内容，请另存无宏的 DOCX 或人工粘贴正文。", 415)
        document = Document(BytesIO(data))
        text = _bounded_text(_docx_blocks(document))
        has_extra_text = bool(document.element.xpath("//w:txbxContent | //w:sdt | //w:ins | //w:del"))
    except DemoError:
        raise
    except Exception:
        raise DemoError("DOCX 无法读取，文件可能损坏或加密。请人工核对或粘贴正文。", 422) from None
    if not text:
        raise DemoError("DOCX 未提取到正文文字，可能仅包含图片或空白内容。请人工核对并粘贴正文。", 422)
    warnings = []
    if any(name.startswith(("word/media/", "word/embeddings/")) for name in names):
        warnings.append("DOCX 包含图片或嵌入对象，请人工核对这些内容中的文字。")
    if any(name.startswith(("word/header", "word/footer", "word/footnotes", "word/endnotes")) for name in names):
        warnings.append("DOCX 包含页眉、页脚或脚注等内容，请人工核对其中的条款。")
    if has_extra_text:
        warnings.append("DOCX 包含文本框、内容控件或修订，请人工核对其中的文字。")
    return text, warnings


def extract_document(filename: str, stream: BinaryIO) -> dict:
    """Extract editable text and any manual-review notices from an uploaded file."""
    name = filename.replace("\\", "/").rsplit("/", 1)[-1].strip()
    file_format = PurePosixPath(name).suffix.lower().lstrip(".")
    if file_format in {"docm", "dotm"}:
        raise DemoError("宏格式的 Word 文件请另存无宏的 DOCX 或人工粘贴正文。", 415)
    if file_format not in _FORMATS:
        raise DemoError("仅支持 UTF-8 TXT、可提取文字的 PDF 和无宏 DOCX。", 415)
    data = stream.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise DemoError("附件超过 2 MB，请缩小附件或人工粘贴相关条款。", 413)
    if not data:
        raise DemoError("附件为空，请上传有效文档或人工粘贴正文。", 422)

    readers = {"txt": _read_txt, "pdf": _read_pdf, "docx": _read_docx}
    text, warnings = readers[file_format](data)
    if not text:
        raise DemoError("附件中没有可提取的文字，请人工核对并粘贴正文。", 422)
    return {"filename": name, "format": file_format, "text": text, "char_count": len(text), "warnings": warnings}
