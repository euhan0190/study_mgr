"""문제지/답안지(pdf, hwp, hwpx, doc, docx, 이미지, txt/md)와 답안 사진 읽기.

Claude 에게는 MCP 도구로 '텍스트' 와 '쪽 이미지(JPEG base64)' 를 준다.
hwp·doc 는 한컴오피스/Word 가 있으면 PDF 로 바꿔 쪽 이미지까지, 없으면 텍스트만 준다.
"""
from __future__ import annotations

import base64
import io
import re
import struct
import zipfile
import zlib
from pathlib import Path

from PIL import Image, ImageOps

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
DOC_EXT = {".pdf", ".hwp", ".hwpx", ".doc", ".docx", ".txt", ".md"} | IMAGE_EXT
PHOTO_SIDE = 1800      # 답안 사진 긴 변
PAGE_DPI = 110         # 문제지 쪽 이미지


# ---------------------------------------------------------------- 이미지
def jpeg_b64(img: Image.Image, side: int, quality: int = 82) -> str:
    img = ImageOps.exif_transpose(img)
    if img.mode not in ("RGB", "L"):
        img = img.convert("RGB")
    img.thumbnail((side, side))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality)
    return base64.standard_b64encode(buf.getvalue()).decode()


def photo_b64(path: Path, side: int = PHOTO_SIDE) -> str:
    with Image.open(path) as img:
        return jpeg_b64(img, side)


def thumbnail_bytes(path: Path, side: int = 360) -> bytes:
    with Image.open(path) as img:
        img = ImageOps.exif_transpose(img)
        if img.mode not in ("RGB", "L"):
            img = img.convert("RGB")
        img.thumbnail((side, side))
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=80)
        return buf.getvalue()


def list_images(folder: Path) -> list[Path]:
    if not folder.exists():
        return []
    return sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXT)


# ---------------------------------------------------------------- Office → PDF
def _com_convert(path: Path, out: Path, kind: str) -> bool:
    try:
        import pythoncom
        import win32com.client
    except ImportError:
        return False
    pythoncom.CoInitialize()
    app = None
    try:
        if kind == "word":
            app = win32com.client.DispatchEx("Word.Application")
            app.Visible = False
            app.DisplayAlerts = 0
            doc = app.Documents.Open(str(path.resolve()), ReadOnly=True)
            doc.SaveAs2(str(out.resolve()), FileFormat=17)
            doc.Close(False)
        else:
            app = win32com.client.DispatchEx("HWPFrame.HwpObject")
            try:
                app.RegisterModule("FilePathCheckDLL", "FilePathCheckerModule")
            except Exception:
                pass
            app.Open(str(path.resolve()), "", "forceopen:true")
            app.SaveAs(str(out.resolve()), "PDF", "")
        return out.exists()
    except Exception:
        return False
    finally:
        if app is not None:
            try:
                app.Quit()
            except Exception:
                pass
        pythoncom.CoUninitialize()


def as_pdf(path: Path) -> Path | None:
    """pdf 는 그대로, doc/docx/hwp/hwpx 는 변환본(.cache) 경로. 변환 불가면 None."""
    ext = path.suffix.lower()
    if ext == ".pdf":
        return path
    if ext not in (".doc", ".docx", ".hwp", ".hwpx"):
        return None
    out = path.parent / ".cache" / (path.stem + ".pdf")
    if out.exists() and out.stat().st_mtime >= path.stat().st_mtime:
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    return out if _com_convert(path, out, "word" if ext in (".doc", ".docx") else "hwp") else None


# ---------------------------------------------------------------- 텍스트 추출
def docx_text(path: Path) -> str:
    import docx
    d = docx.Document(str(path))
    parts = [p.text for p in d.paragraphs]
    for t in d.tables:
        for row in t.rows:
            parts.append(" | ".join(c.text.strip() for c in row.cells))
    return "\n".join(parts)


def hwp_text(path: Path) -> str:
    """한글(.hwp 5.x) 본문 텍스트. 그림·수식은 빠진다."""
    import olefile
    ole = olefile.OleFileIO(str(path))
    try:
        header = ole.openstream("FileHeader").read()
        if header[36] & 2:
            raise ValueError("암호가 걸린 한글 파일입니다.")
        compressed = bool(header[36] & 1)
        sections = sorted((e for e in ole.listdir() if e[0] == "BodyText" and e[1].startswith("Section")),
                          key=lambda e: int(e[1][7:]))
        out = []
        for sec in sections:
            data = ole.openstream(sec).read()
            if compressed:
                data = zlib.decompress(data, -15)
            out.append(_hwp_records_text(data))
        return "\n".join(out)
    finally:
        ole.close()


_HWP_SKIP8 = {1, 2, 3, 4, 5, 6, 7, 8, 11, 12, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23}


def _hwp_records_text(data: bytes) -> str:
    pos, n, lines = 0, len(data), []
    while pos + 4 <= n:
        h = struct.unpack_from("<I", data, pos)[0]
        pos += 4
        tag, size = h & 0x3FF, (h >> 20) & 0xFFF
        if size == 0xFFF:
            size = struct.unpack_from("<I", data, pos)[0]
            pos += 4
        body = data[pos:pos + size]
        pos += size
        if tag != 67:                     # HWPTAG_PARA_TEXT
            continue
        chars, i = [], 0
        while i + 2 <= len(body):
            c = struct.unpack_from("<H", body, i)[0]
            if c in _HWP_SKIP8:           # 인라인/확장 컨트롤: 16바이트
                i += 16
                continue
            if c == 9:                    # 탭(인라인 컨트롤)
                chars.append("\t")
                i += 16
                continue
            if c in (10, 13):
                chars.append("\n")
            elif c >= 32:
                chars.append(chr(c))
            i += 2
        lines.append("".join(chars).rstrip())
    return "\n".join(lines)


def hwpx_text(path: Path) -> str:
    with zipfile.ZipFile(path) as z:
        names = sorted(n for n in z.namelist() if re.match(r"Contents/section\d+\.xml", n))
        out = []
        for name in names:
            xml = z.read(name).decode("utf-8", "ignore")
            xml = re.sub(r"</hp:p>", "\n", xml)
            out.append(re.sub(r"<[^>]+>", "", xml))
        return "\n".join(out)


def pdf_text(path: Path) -> str:
    import pymupdf
    with pymupdf.open(str(path)) as d:
        return "\n".join(f"[{i + 1}쪽]\n{p.get_text()}" for i, p in enumerate(d))


def extract_text(path: Path) -> str:
    ext = path.suffix.lower()
    if ext == ".pdf":
        return pdf_text(path)
    if ext == ".docx":
        return docx_text(path)
    if ext == ".doc":
        pdf = as_pdf(path)
        return pdf_text(pdf) if pdf else ""
    if ext == ".hwp":
        return hwp_text(path)
    if ext == ".hwpx":
        return hwpx_text(path)
    if ext in (".txt", ".md"):
        return path.read_text(encoding="utf-8-sig", errors="ignore")
    return ""


# ---------------------------------------------------------------- 쪽 이미지
def page_count(path: Path) -> int:
    if path.suffix.lower() in IMAGE_EXT:
        return 1
    pdf = as_pdf(path)
    if not pdf:
        return 0
    import pymupdf
    with pymupdf.open(str(pdf)) as d:
        return d.page_count


def page_image_b64(path: Path, page: int) -> str:
    """page: 1부터. 이미지 파일이면 그 이미지."""
    if path.suffix.lower() in IMAGE_EXT:
        return photo_b64(path)
    pdf = as_pdf(path)
    if not pdf:
        raise ValueError(f"{path.name}: 쪽 이미지를 만들 수 없습니다(한글/Word 프로그램 없음). 텍스트를 쓰세요.")
    import pymupdf
    with pymupdf.open(str(pdf)) as d:
        if not 1 <= page <= d.page_count:
            raise ValueError(f"{path.name}: 1~{d.page_count}쪽만 있습니다.")
        pix = d[page - 1].get_pixmap(dpi=PAGE_DPI)
        img = Image.open(io.BytesIO(pix.tobytes("png")))
        return jpeg_b64(img, 2000, 85)
