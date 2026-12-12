"""문제지 일부 출력: 큰 PDF(수백 MB)에서 필요한 쪽만 뽑아 작은 PDF 로 만든다.

- 보통: 원본 쪽을 그대로 옮긴다(글자·선이 선명, 원본 그림이 크면 파일도 클 수 있음).
- 가볍게: 쪽을 그림(JPEG)으로 다시 그린다. 원본 그림이 아무리 커도 쪽마다 수백 KB 라 프린트가 빠르다.
결과는 설정의 보관 폴더(기본 <작업폴더>\\출력\\)에 두고, 보관 일수(기본 7일)가 지난 것은 다음에 만들 때 지운다.
지우는 것은 이 프로그램이 만든 파일(폴더의 _학습관리_출력목록.json 에 적힌 것)뿐이다 — 보관 폴더를 다른 파일이 있는 곳으로 정해도 안전.
hwp·doc 는 docloader.as_pdf 로 PDF 로 바꾼 뒤 같은 방법으로 처리한다.
"""
from __future__ import annotations

import io
import re
import threading
import time
from pathlib import Path

from PIL import Image

from . import docloader

KEEP_DAYS = 7                        # 기본 보관 일수 (설정 print_keep_days)
MANIFEST = "_학습관리_출력목록.json"   # 이 프로그램이 만든 PDF 이름 목록
_LOCK = threading.Lock()            # pymupdf 는 여러 스레드에서 한 문서를 같이 쓰면 안 된다
_DOCS: dict[str, tuple[float, object]] = {}   # 열어 둔 문서 (썸네일을 빨리 그리려고), 최근 4개


def _pdf_of(src: Path) -> Path:
    pdf = docloader.as_pdf(src)
    if not pdf:
        raise ValueError(f"{src.name}: PDF 로 바꿀 수 없는 파일입니다(pdf·hwp·hwpx·doc·docx 만, 한글/Word 프로그램 필요).")
    return pdf


def _doc(pdf: Path):
    import pymupdf
    key, mt = str(pdf).lower(), pdf.stat().st_mtime
    hit = _DOCS.get(key)
    if hit and hit[0] == mt:
        _DOCS[key] = _DOCS.pop(key)          # 최근 사용으로
        return hit[1]
    if hit:
        hit[1].close()
        _DOCS.pop(key)
    d = pymupdf.open(str(pdf))
    _DOCS[key] = (mt, d)
    while len(_DOCS) > 4:
        _DOCS.pop(next(iter(_DOCS)))[1].close()
    return d


def page_count(src: Path) -> int:
    with _LOCK:
        return _doc(_pdf_of(src)).page_count


def page_thumb(src: Path, page: int, side: int = 260) -> bytes:
    """page: 1부터. 긴 변이 side 픽셀인 JPEG."""
    import pymupdf
    with _LOCK:
        d = _doc(_pdf_of(src))
        if not 1 <= page <= d.page_count:
            raise ValueError(f"1~{d.page_count}쪽만 있습니다.")
        p = d[page - 1]
        z = side / max(p.rect.width, p.rect.height)
        pix = p.get_pixmap(matrix=pymupdf.Matrix(z, z), alpha=False)
        data = pix.tobytes("png")
    img = Image.open(io.BytesIO(data)).convert("RGB")
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=75)
    return buf.getvalue()


def parse_pages(spec: str, total: int) -> list[int]:
    """'3-7, 10, 12~13' → [3,4,5,6,7,10,12,13] (1부터, 적은 순서 그대로, 중복 제거)."""
    out: list[int] = []
    for part in re.split(r"[,\s]+", (spec or "").strip()):
        if not part:
            continue
        m = re.fullmatch(r"(\d+)(?:\s*[-~]\s*(\d+))?", part)
        if not m:
            raise ValueError(f"쪽 번호를 알 수 없습니다: '{part}' (예: 3-7, 10, 12)")
        a = int(m[1]); b = int(m[2] or m[1])
        if a > b:
            a, b = b, a
        if a < 1 or b > total:
            raise ValueError(f"1~{total}쪽만 있습니다: '{part}'")
        out += [n for n in range(a, b + 1) if n not in out]
    if not out:
        raise ValueError("출력할 쪽을 적으세요. 예: 3-7, 10")
    return out


def _spec_text(pages: list[int]) -> str:
    """[3,4,5,9] → '3-5,9' (파일 이름용)"""
    runs, s = [], pages[0]
    for a, b in zip(pages, pages[1:] + [None]):
        if b != a + 1:
            runs.append(f"{s}-{a}" if s != a else f"{s}")
            s = b
    t = ",".join(runs)
    return t if len(t) <= 40 else f"{pages[0]}-{pages[-1]}_{len(pages)}쪽"


def _manifest(folder: Path) -> list[str]:
    import json
    try:
        return list(json.loads((folder / MANIFEST).read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        return []


def _save_manifest(folder: Path, names: list[str]) -> None:
    import json
    try:
        (folder / MANIFEST).write_text(json.dumps(sorted(set(names)), ensure_ascii=False, indent=0), encoding="utf-8")
    except OSError:
        pass


def _cleanup(folder: Path, keep_days: int = KEEP_DAYS, legacy: bool = False) -> None:
    """보관 일수가 지난, 이 프로그램이 만든 PDF 를 지운다. keep_days<=0 이면 지우지 않는다.
    legacy=True(기본 폴더 작업폴더\\출력)이면 목록에 없는 옛 출력 PDF 도 지운다(목록을 만들기 전 판에서 만든 것)."""
    names = _manifest(folder)
    if keep_days <= 0:
        return
    limit = time.time() - keep_days * 86400
    keep = []
    cands = set(names) | ({f.name for f in folder.glob("*.pdf")} if legacy else set())
    for n in cands:
        f = folder / n
        try:
            if not f.exists():
                continue
            if f.stat().st_mtime < limit:
                f.unlink()
                continue
        except OSError:
            pass
        if n in names:
            keep.append(n)
    if keep != names:
        _save_manifest(folder, keep)


def extract(src: Path, spec: str, out_dir: Path, light: bool = False, dpi: int = 150, reg=None,
            keep_days: int = KEEP_DAYS, legacy: bool = False, copies: list[dict] | None = None) -> dict:
    """쪽을 뽑아 PDF 하나로 만든다.
    reg(stamp.Registry) 가 있으면 쪽마다 아래에 QR·코드 꼬리말을 넣는다(원본 쪽은 띠 높이만큼 줄여 넣음).
    copies = [{"student": 이름, "note": 꼬리말 글}, …] — 학생마다 한 벌씩(출력번호도 따로) 이어 붙인다.
    없으면 한 벌. note 가 있으면 QR 이 없어도 꼬리말 띠에 글을 찍는다."""
    import pymupdf
    from . import stamp
    dpi = max(72, min(int(dpi or 150), 600))
    copies = [c for c in (copies or []) if c.get("student") or c.get("note")] or [{"student": "", "note": ""}]
    pdf = _pdf_of(src)
    out_dir.mkdir(parents=True, exist_ok=True)
    _cleanup(out_dir, keep_days, legacy)
    fid = reg.file_id(src) if reg else ""
    footer = bool(reg) or any(c.get("note") for c in copies)
    prints: list[dict] = []
    with _LOCK:
        d = _doc(pdf)
        pages = parse_pages(spec, d.page_count)
        for c in copies:
            pc = reg.new_print(fid, src, pages, light=light, dpi=dpi if light else 0,
                               student=c.get("student", ""), note=c.get("note", "")) if reg else ""
            prints.append({"student": c.get("student", ""), "note": c.get("note", ""), "print_id": pc})
        who = prints[0]["student"] if len(prints) == 1 else f"{len(prints)}명"
        tag = "_".join(x for x in (who, prints[0]["print_id"] if len(prints) == 1 else "") if x)
        name = re.sub(r'[\\/:*?"<>|]', "_", f"{src.stem}_{_spec_text(pages)}쪽{'_가볍게' if light else ''}"
                                              f"{'_' + tag if tag else ''}.pdf")
        out = out_dir / name
        new = pymupdf.open()
        jpeg: dict[int, bytes] = {}                 # 가볍게: 학생 여러 명이어도 쪽 그림은 한 번만 그린다
        try:
            for pr in prints:
                for i, n in enumerate(pages, 1):
                    p = d[n - 1]
                    if not footer and not light:                 # 꼬리말 없음: 쪽을 통째로 옮긴다
                        new.insert_pdf(d, from_page=n - 1, to_page=n - 1)
                        continue
                    np = new.new_page(width=p.rect.width, height=p.rect.height)
                    rect = stamp.content_rect(p.rect.width, p.rect.height) if footer else np.rect
                    if light:
                        if n not in jpeg:
                            pix = p.get_pixmap(dpi=dpi, alpha=False)
                            img = Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")
                            buf = io.BytesIO()
                            img.save(buf, format="JPEG", quality=85)
                            jpeg[n] = buf.getvalue()
                        np.insert_image(rect, stream=jpeg[n])
                    else:
                        np.show_pdf_page(rect, d, n - 1)        # 원본 그대로(벡터) 옮긴다
                    if footer:
                        stamp.draw_footer(np, fid, n, pr["print_id"], i, len(pages), pr["note"])
            if footer:
                new.subset_fonts()                            # 꼬리말 한글 글꼴은 쓴 글자만 넣는다
            new.save(str(out), garbage=4, deflate=True)       # 안 쓰는 그림·글꼴은 빼고 저장
        finally:
            new.close()
    _save_manifest(out_dir, _manifest(out_dir) + [out.name])
    if reg:
        for pr in prints:
            reg.set_print_out(pr["print_id"], out)
    return {"file": str(out), "name": out.name, "pages": pages, "size": out.stat().st_size,
            "src_size": src.stat().st_size, "light": light, "dpi": dpi if light else 0,
            "file_id": fid, "print_id": prints[0]["print_id"], "prints": prints}
