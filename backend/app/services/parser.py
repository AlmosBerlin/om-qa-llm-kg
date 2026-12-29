import pdfplumber
from docx import Document
import os
import re
import struct


def extract_text_from_pdf(file_path: str) -> str:
    text = ""
    with pdfplumber.open(file_path) as pdf:
        for page in pdf.pages:
            page_text = page.extract_text()
            if page_text:
                text += page_text + "\n"
    return text.strip()


def extract_text_from_docx(file_path: str) -> str:
    doc = Document(file_path)
    text = "\n".join([para.text for para in doc.paragraphs])
    return text.strip()


def _is_chinese_char(code: int) -> bool:
    return 0x4E00 <= code <= 0x9FFF


def _is_valid_char(code: int) -> bool:
    return (_is_chinese_char(code)
            or 0x3000 <= code <= 0x303F
            or 0x0020 <= code <= 0x007E
            or 0xFF00 <= code <= 0xFFEF
            or 0x2000 <= code <= 0x206F
            or code in (0x000D, 0x000A, 0x0009)
            or 0x0030 <= code <= 0x0039
            or 0x0041 <= code <= 0x005A
            or 0x0061 <= code <= 0x007A)


def _extract_unicode_text_from_bytes(data: bytes) -> str:
    """Extract readable text from raw bytes, keeping only runs with Chinese content."""
    # Collect all valid chars and mark invalid runs
    chars = []
    for i in range(0, len(data) - 1, 2):
        try:
            code = struct.unpack_from("<H", data, i)[0]
            if _is_valid_char(code):
                chars.append(chr(code))
            else:
                chars.append("\x00")
        except Exception:
            chars.append("\x00")

    text = "".join(chars)

    # Split on invalid-character runs (marked as \x00)
    segments = text.split("\x00")

    # Only keep segments that have at least 3 consecutive Chinese chars or mixed content > 20 chars
    clean_segments = []
    for seg in segments:
        seg = seg.strip()
        if not seg:
            continue
        cn_chars = sum(1 for c in seg if _is_chinese_char(ord(c)))
        seg_len = len(seg)
        # Keep if at least 15% Chinese and longer than 10 chars, or very long (>50 chars)
        if seg_len > 50:
            clean_segments.append(seg)
        elif seg_len > 10 and cn_chars >= 3 and cn_chars / seg_len > 0.1:
            clean_segments.append(seg)

    result = "\n".join(clean_segments)
    result = re.sub(r"\n{3,}", "\n\n", result)
    return result.strip()


def extract_text_from_doc(file_path: str) -> str:
    """Extract text from legacy .doc (OLE format) files."""
    import olefile

    ole = olefile.OleFileIO(file_path)

    all_text = ""
    for stream_path in ole.listdir():
        stream_data = ole.openstream(stream_path).read()
        if len(stream_data) < 1000:
            continue
        text = _extract_unicode_text_from_bytes(stream_data)
        if len(text) > 100:
            all_text += text + "\n"

    if not all_text.strip():
        all_text = _extract_unicode_text_from_bytes(
            ole.openstream("WordDocument").read()
        )

    # Final cleanup: remove lines that are mostly gibberish
    lines = all_text.split("\n")
    clean_lines = []
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        cn_count = sum(1 for c in stripped if _is_chinese_char(ord(c)))
        total = len(stripped)
        # Keep line if it has Chinese chars or is a short English phrase
        if cn_count > 0 and cn_count / total > 0.05:
            clean_lines.append(stripped)
        elif total < 60 and all(0x20 <= ord(c) <= 0x7E for c in stripped):
            clean_lines.append(stripped)

    return "\n".join(clean_lines)


def extract_text(file_path: str) -> str:
    ext = os.path.splitext(file_path)[1].lower()
    if ext == ".pdf":
        return extract_text_from_pdf(file_path)
    elif ext == ".docx":
        return extract_text_from_docx(file_path)
    elif ext == ".doc":
        return extract_text_from_doc(file_path)
    else:
        raise ValueError(f"Unsupported file type: {ext}")
