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


def _file_name(src: Path, what: str, light: bool, prints: list[dict]) -> str:
    who = prints[0]["student"] if len(prints) == 1 else f"{len(prints)}명"
    tag = "_".join(x for x in (who, prints[0]["print_id"] if len(prints) == 1 else "") if x)
    return re.sub(r'[\\/:*?"<>|]', "_", f"{src.stem}_{what}{'_가볍게' if light else ''}{'_' + tag if tag else ''}.pdf")


def _writable(out: Path) -> Path:
    """같은 이름의 PDF 를 다른 프로그램이 열어 두었으면 '이름 (2).pdf' 처럼 비어 있는 이름을 쓴다."""
    for i in range(1, 100):
        p = out if i == 1 else out.with_name(f"{out.stem} ({i}){out.suffix}")
        try:
            if p.exists():
                p.unlink()
            return p
        except OSError:
            continue
    return out


def _copies(copies) -> list[dict]:
    return [c for c in (copies or []) if c.get("student") or c.get("note")] or [{"student": "", "note": ""}]


def _jpeg(p, dpi: int, clip=None) -> bytes:
    pix = p.get_pixmap(dpi=dpi, alpha=False, clip=clip)
    img = Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return buf.getvalue()


def extract(src: Path, spec: str, out_dir: Path, light: bool = False, dpi: int = 150, reg=None,
            keep_days: int = KEEP_DAYS, legacy: bool = False, copies: list[dict] | None = None,
            header: dict | None = None) -> dict:
    """쪽을 뽑아 PDF 하나로 만든다.
    reg(stamp.Registry) 가 있으면 쪽마다 아래에 QR·코드 꼬리말을 넣는다(원본 쪽은 띠 높이만큼 줄여 넣음).
    copies = [{"student": 이름, "note": 꼬리말 글}, …] — 학생마다 한 벌씩(출력번호도 따로) 이어 붙인다.
    없으면 한 벌. note 가 있으면 QR 이 없어도 꼬리말 띠에 글을 찍는다.
    header = {academy, title, sub, unit, guide}: 학생마다 첫 쪽 위에 머리글과 이름 칸, 다음 쪽부터는 한 줄
    (원본 쪽은 머리글 높이만큼 더 줄여 넣음)."""
    import pymupdf
    from . import stamp
    dpi = max(72, min(int(dpi or 150), 600))
    copies = _copies(copies)
    header = clean_header(header)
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
        out = _writable(out_dir / _file_name(src, f"{_spec_text(pages)}쪽", light, prints))
        new = pymupdf.open()
        jpeg: dict[int, bytes] = {}                 # 가볍게: 학생 여러 명이어도 쪽 그림은 한 번만 그린다
        try:
            for pr in prints:
                for i, n in enumerate(pages, 1):
                    p = d[n - 1]
                    if not footer and not header and not light:  # 머리글·꼬리말 없음: 쪽을 통째로 옮긴다
                        new.insert_pdf(d, from_page=n - 1, to_page=n - 1)
                        continue
                    np = new.new_page(width=p.rect.width, height=p.rect.height)
                    top = _draw_header(np, header, pr["student"], None, i == 1, PAGE_TOP) if header else 0
                    rect = stamp.content_rect(p.rect.width, p.rect.height, top, footer)
                    if light or p.rotation:                 # 돌아간 쪽은 그림으로 (그대로 옮기면 잘린다)
                        if n not in jpeg:
                            jpeg[n] = _jpeg(p, dpi if light else 300)
                        np.insert_image(rect, stream=jpeg[n])
                    else:
                        np.show_pdf_page(rect, d, n - 1)        # 원본 그대로(벡터) 옮긴다
                    if footer:
                        stamp.draw_footer(np, fid, n, pr["print_id"], i, len(pages), pr["note"])
            if footer or header:
                new.subset_fonts()                            # 머리글·꼬리말 한글 글꼴은 쓴 글자만 넣는다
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


# ---------------------------------------------------------------- 문제만 골라 모으기
A4_W, A4_H = 595.28, 841.89
SIDE, TOP, COL_GAP = 34, 34, 22           # 종이 옆·위 여백, 단 사이 (pt)
MIN_GAP = 12                              # 풀이 여백이 0 이어도 문제 사이는 이만큼 띄운다 (pt)
SPACE_MM = 50                             # 문제 아래 풀이 여백 기본값 (mm)


HEAD_H, HEAD_GUIDE_H, RUN_H = 82, 20, 32  # 머리글 높이: 첫 장 / 안내문 줄 / 둘째 장부터 (pt)
PAGE_TOP = 24                             # 쪽 출력의 머리글 위 여백 (원본 쪽을 덜 줄이려고 TOP 보다 좁게)
_INK, _SUB, _LINE = (.1, .1, .1), (.27, .27, .27), (.47, .47, .47)


def clean_header(h) -> dict | None:
    """머리글 {academy, title, sub, unit, guide} — 모두 비었으면 넣지 않는다(None)."""
    if not isinstance(h, dict):
        return None
    out = {k: re.sub(r"\s+", " ", str(h.get(k) or "")).strip()[:120] for k in ("academy", "title", "sub", "unit", "guide")}
    return out if any(out.values()) else None


class _Pen:
    """한글 글 쓰기: 자리에 넘치면 글자를 줄이고, 그래도 넘치면 줄임표.
    k = 배율. 자리·크기는 A4 기준으로 적고, 종이가 크거나 작으면 그만큼 키우거나 줄여 그린다."""

    def __init__(self, pg, k: float = 1.0):
        import pymupdf
        self.pg, self.k, self.f = pg, k, {}
        for name, file in (("hdr", r"C:\Windows\Fonts\malgun.ttf"), ("hdb", r"C:\Windows\Fonts\malgunbd.ttf")):
            ok = Path(file).exists()
            self.f[name] = (name if ok else "korea", file if ok else None,
                            pymupdf.Font(fontfile=file) if ok else pymupdf.Font("korea"))

    def text(self, x, y, t, size, bold=False, width=1e9, align="l", color=_INK) -> float:
        """(x, y) = 글 밑줄 자리. align r/c 는 x 가 오른쪽 끝/가운데. 쓴 너비를 돌려준다."""
        name, file, font = self.f["hdb" if bold else "hdr"]
        low = size * .65
        while size > low and font.text_length(t, fontsize=size) > width:
            size -= .5
        if font.text_length(t, fontsize=size) > width:
            while t and font.text_length(t + "…", fontsize=size) > width:
                t = t[:-1]
            t += "…"
        w = font.text_length(t, fontsize=size)
        x -= w if align == "r" else w / 2 if align == "c" else 0
        if t:
            self.pg.insert_text((x * self.k, y * self.k), t, fontname=name, fontfile=file, fontsize=size * self.k, color=color)
        return w

    def line(self, x0, y0, x1, y1, width) -> None:
        k = self.k
        self.pg.draw_line((x0 * k, y0 * k), (x1 * k, y1 * k), color=_INK, width=width * k)

    def rect(self, x0, y0, x1, y1, fill=None) -> None:
        k = self.k
        self.pg.draw_rect((x0 * k, y0 * k, x1 * k, y1 * k), color=_LINE, fill=fill, width=.7 * k)


def _draw_header(pg, h: dict, student: str, count: int | None, first: bool, y: float = TOP) -> float:
    """머리글을 그리고 그 아래 끝 높이(pt)를 돌려준다. count = 문제 수(모르면 None → 빈칸), y = 위 여백."""
    k = min(pg.rect.width, pg.rect.height) / A4_W             # B4·B5 쪽도 A4 와 같은 비율로 보이게
    pen, x0, x1 = _Pen(pg, k), SIDE, pg.rect.width / k - SIDE
    if not first:
        pen.text(x0, y + 9, h["academy"], 9.5, width=230)
        pen.text(x1, y + 9, " · ".join(v for v in (h["title"], h["unit"].split("·")[-1].strip()) if v), 9.5, width=280, align="r")
        pen.line(x0, y + 18, x1, y + 18, .7)
        return (y + 22) * k
    tw, lw, rh = 165, 51, 20                                  # 오른쪽 표: 이름 · 날짜 · 맞은 개수
    tx, room = x1 - tw, x1 - tw - 14 - x0
    pen.text(x0, y + 10, h["academy"], 11, True, room)
    w = pen.text(x0, y + 37, h["title"], 21, True, room if not h["sub"] else room * .72)
    if h["sub"]:
        gap = 7 if h["title"] else 0
        pen.text(x0 + w + gap, y + 37, h["sub"], 14, width=room - w - gap)
    pen.text(x0, y + 55, h["unit"], 9.5, width=room, color=_SUB)
    for i, name in enumerate(("이름", "날짜", "맞은 개수")):
        ry = y + i * rh
        pen.rect(tx, ry, tx + lw, ry + rh, (.95, .95, .95))
        pen.rect(tx + lw, ry, x1, ry + rh)
        pen.text(tx + lw / 2, ry + 13.5, name, 9.5, align="c")
    mid = tx + lw + (tw - lw) / 2
    pen.text(mid, y + 13.5, student, 10.5, True, tw - lw - 10, "c")
    pen.text(mid - 14, y + rh + 13.5, "월", 9.5, align="c")
    pen.text(mid + 22, y + rh + 13.5, "일", 9.5, align="c")
    if count is None:                                         # 쪽 출력: 문제 수를 몰라 손으로 적게 비워 둔다
        pen.text(x1 - 40, y + 2 * rh + 13.5, "/", 9.5)
    else:
        pen.text(x1 - 8, y + 2 * rh + 13.5, f"/ {count}", 9.5, align="r")
    pen.line(x0, y + 68, x1, y + 68, 1.6)
    pen.text(x0, y + 86, h["guide"], 10, width=x1 - x0)
    return (y + (92 if h["guide"] else 72)) * k


def _layout(blocks: list[dict], cols: int, gap: float, bottom: float, tops: tuple = (TOP, TOP)) -> list[list[dict]]:
    """문제들을 A4 에 차례로 놓는다 → 장마다 [{block, parts:[(조각, x, y, 배율)]}].
    block = {"item", "parts": [{"page", "clip", "stem"}]}. 문제 하나는 단·쪽에서 나누지 않고, 넘칠 때만 줄인다.
    단의 맨 아래 문제도 풀이 여백(gap)이 남아야 놓는다. 문제+여백이 한 단보다 길면 단 하나를 혼자 쓴다.
    tops = (첫 장, 둘째 장부터) 문제가 시작하는 높이 — 머리글 아래."""
    colw = (A4_W - 2 * SIDE - (cols - 1) * COL_GAP) / cols
    sheets: list[list[dict]] = [[]]
    top = y = tops[0]
    col, seen = 0, None                       # seen: 이 장에서 바로 앞에 찍은 공통 지문
    for b in blocks:
        stem_key = next((p["key"] for p in b["parts"] if p["stem"]), None)

        def fit(parts):
            sizes, full = [], bottom - top
            for p in parts:
                s = min(1.0, colw / p["clip"].width)
                sizes.append((p, s, p["clip"].height * s))
            tall = sum(h for *_, h in sizes) + 6 * (len(sizes) - 1)
            if tall > full:
                k = full / tall
                sizes = [(p, s * k, h * k) for p, s, h in sizes]
                tall = full
            return sizes, tall

        short = [p for p in b["parts"] if not (p["stem"] and stem_key == seen)]
        sizes, tall = fit(short)
        if y > top and y + tall + (gap if gap > MIN_GAP else 0) > bottom + .5:        # 다음 단·다음 장
            col, y = col + 1, top
            if col >= cols:
                sheets.append([])
                top = y = tops[1]
                col, seen = 0, None
                sizes, tall = fit(b["parts"])         # 새 장에는 공통 지문을 다시 넣는다
        x, placed = SIDE + col * (colw + COL_GAP), []
        for p, s, h in sizes:
            placed.append((p, x, y, s))
            y += h + 6
        y += gap - 6
        seen = stem_key
        sheets[-1].append({"item": b["item"], "parts": placed})
    return sheets


def extract_items(src: Path, items: list[dict], out_dir: Path, light: bool = False, dpi: int = 150, reg=None,
                  keep_days: int = KEEP_DAYS, legacy: bool = False, copies: list[dict] | None = None,
                  cols: int = 2, space: float = SPACE_MM, header: dict | None = None) -> dict:
    """고른 문제만 A4 에 모아 PDF 하나로 만든다. items = [{page, no, box, stem?}] (적은 순서대로). space = 문제 아래 풀이 여백(mm).
    header = {academy, title, sub, unit, guide}: 첫 장 위에 제목과 이름·날짜·맞은 개수 칸, 다음 장부터는 한 줄.
    출력 기록의 sheets 에 장마다 실린 문제를 남겨, 채점할 때 QR 로 어느 문제가 있는 장인지 찾는다."""
    import pymupdf
    from . import problems, stamp
    if not items:
        raise ValueError("출력할 문제를 고르세요.")
    if len(items) > 500:
        raise ValueError("한 번에 500문제까지 출력할 수 있습니다.")
    dpi = max(72, min(int(dpi or 150), 600))
    cols = 1 if int(cols or 2) == 1 else 2
    try:
        gap = max(MIN_GAP, min(max(float(space), 0), 250) * 72 / 25.4)
    except (TypeError, ValueError):
        raise ValueError("풀이 여백은 0~250mm 숫자로 적으세요.")
    header = clean_header(header)
    tops = (TOP + HEAD_H + (HEAD_GUIDE_H if header["guide"] else 0), TOP + RUN_H) if header else (TOP, TOP)
    copies = _copies(copies)
    try:
        nums = [int(it.get("page")) for it in items]
    except (TypeError, ValueError, AttributeError):
        raise ValueError("문제 목록이 잘못되었습니다.")
    items = [{**c, "page": n} for c, n in zip(problems.clean_items(items), nums)]
    pdf = _pdf_of(src)
    out_dir.mkdir(parents=True, exist_ok=True)
    _cleanup(out_dir, keep_days, legacy)
    fid = reg.file_id(src) if reg else ""
    footer = bool(reg) or any(c.get("note") for c in copies)
    with _LOCK:
        d = _doc(pdf)
        blocks = []
        for it in items:
            if not 1 <= it["page"] <= d.page_count:
                raise ValueError(f"1~{d.page_count}쪽만 있습니다: {it['page']}")
            r = d[it["page"] - 1].rect
            parts = []
            for name in ("stem", "box"):
                if it.get(name):
                    b = it[name]
                    parts.append({"page": it["page"], "stem": name == "stem", "key": (it["page"], *b),
                                  "clip": pymupdf.Rect(b[0] * r.width, b[1] * r.height, b[2] * r.width, b[3] * r.height)})
            blocks.append({"item": it, "parts": parts})
        sheets = _layout(blocks, cols, gap, A4_H - (stamp.BAND_PT + 6 if footer else TOP), tops)
        pages = sorted({it["page"] for it in items})
        log = [[{"no": b["item"]["no"], "page": b["item"]["page"], "box": b["item"]["box"]} for b in s] for s in sheets]
        prints = []
        for c in copies:
            pc = reg.new_print(fid, src, pages, light=light, dpi=dpi if light else 0, student=c.get("student", ""),
                               note=c.get("note", ""), sheets=log) if reg else ""
            prints.append({"student": c.get("student", ""), "note": c.get("note", ""), "print_id": pc})
        first = items[0]["no"] or f"{items[0]['page']}쪽"
        what = f"문제 {first}" + (f" 외 {len(items) - 1}" if len(items) > 1 else "")
        out = _writable(out_dir / _file_name(src, what, light, prints))
        new = pymupdf.open()
        jpeg: dict[tuple, bytes] = {}
        try:
            for pr in prints:
                for i, s in enumerate(sheets, 1):
                    np = new.new_page(width=A4_W, height=A4_H)
                    for b in s:
                        for p, x, y, k in b["parts"]:
                            sp, clip = d[p["page"] - 1], p["clip"]
                            rect = pymupdf.Rect(x, y, x + clip.width * k, y + clip.height * k)
                            if light or sp.rotation:              # 돌아간 쪽은 그림으로 (자리 계산이 확실하다)
                                if p["key"] not in jpeg:
                                    jpeg[p["key"]] = _jpeg(sp, dpi if light else 300, clip)
                                np.insert_image(rect, stream=jpeg[p["key"]])
                            else:
                                np.show_pdf_page(rect, d, p["page"] - 1, clip=clip)
                    if header:
                        _draw_header(np, header, pr["student"], len(items), i == 1)
                    if cols == 2:
                        np.draw_line((A4_W / 2, tops[0 if i == 1 else 1]), (A4_W / 2, A4_H - (stamp.BAND_PT + 6 if footer else TOP)),
                                     color=(.85, .85, .85), width=.4)
                    if footer:
                        stamp.draw_footer(np, fid, s[0]["item"]["page"], pr["print_id"], i, len(sheets), pr["note"], sheet=i)
            if footer or header:
                new.subset_fonts()
            new.save(str(out), garbage=4, deflate=True)
        finally:
            new.close()
    _save_manifest(out_dir, _manifest(out_dir) + [out.name])
    if reg:
        for pr in prints:
            reg.set_print_out(pr["print_id"], out)
    return {"file": str(out), "name": out.name, "pages": pages, "sheets": len(sheets), "problems": len(items),
            "size": out.stat().st_size, "src_size": src.stat().st_size, "light": light, "dpi": dpi if light else 0,
            "file_id": fid, "print_id": prints[0]["print_id"], "prints": prints}
