"""문제지 PDF 에서 문제 하나하나의 자리(네모)를 찾는다 — '일부 출력' 의 문제 고르기.

1. 책마다 문제 번호의 글꼴·크기가 정해져 있고 번호가 1씩 늘어난다 → 몇십 쪽을 훑어 그 모양을 알아낸다(_learn).
2. 쪽에서 그 모양의 번호를 찾아, 같은 단의 다음 번호·유형 상자·공통 지문 앞까지를 문제 하나로 본다(_detect).
3. '[0017~0018] 다음 그림에서 …' 같은 공통 지문은 해당 문제에 stem 으로 붙인다.
스캔본처럼 글자가 없는 쪽은 찾지 못한다 → 선생님이 화면에서 네모를 그리면 쪽 단위로 저장해 두고 그것을 쓴다.

네모는 모두 화면에 보이는 쪽 기준 비율 [x0, y0, x1, y1] (0~1).
저장: <작업폴더>\\출력기록\\문제영역\\<파일번호>.json = {"13": [{no, box, stem?}, …]}
"""
from __future__ import annotations

import io
import json
import re
import threading
from collections import defaultdict
from pathlib import Path

from PIL import Image, ImageDraw

from . import printout

_NUM = re.compile(r"^\s*([A-Z]?\d{1,4})\s*([.)]?)(?=\s|$|[^\d.,:~∼/|\-])")
_GROUP = re.compile(r"^\s*[\[［]\s*(\d{1,4})\s*[~∼〜–-]\s*(\d{1,4})\s*[\]］]")
_HEAD = re.compile(r"^\s*(((핵심|필수|대표)\s*)?유형|STEP|Step)\s*\d{0,3}(\s|$)")
FOOT = 0.92                      # 이 아래는 쪽 번호 자리
_SAVE_LOCK = threading.Lock()
_STYLES: dict[tuple[str, float], tuple] = {}
_PAGES: dict[tuple[str, float, int], dict] = {}


# ---------------------------------------------------------------- 글줄
def _lines(p) -> list[dict]:
    """쪽의 글줄: {t, box, font, size} — 보이는 쪽(회전 반영) 좌표."""
    import pymupdf
    out = []
    for b in p.get_text("dict", flags=pymupdf.TEXT_PRESERVE_WHITESPACE)["blocks"]:
        for ln in b.get("lines", []):
            spans = [s for s in ln["spans"] if s["text"].strip() and s["size"] >= 4]
            if not spans:
                continue
            r = pymupdf.Rect(spans[0]["bbox"])
            for s in spans[1:]:
                r |= pymupdf.Rect(s["bbox"])
            if p.rotation:
                r = r * p.rotation_matrix
                r.normalize()
            out.append({"t": "".join(s["text"] for s in ln["spans"] if s["size"] >= 4), "box": r,
                        "font": spans[0]["font"], "size": spans[0]["size"], "n0": spans[0]["text"]})
    return out


def _number(ln: dict) -> tuple[str, tuple] | None:
    m = _NUM.match(ln["t"])
    if not m or _int(m[1]) == 0:
        return None
    return m[1], (ln["font"], round(ln["size"]), ("A" if m[1][0].isalpha() else "") + m[2])


def _int(no: str) -> int:
    return int(re.sub(r"\D", "", no) or 0)


def _body_size(lines: list[dict]) -> float:
    """본문 글자 크기. 숨은 풀이(교사용 작은 글씨)가 더 많은 책도 있어, 12% 넘게 쓰인 크기 중 가장 큰 것."""
    w: dict[float, int] = defaultdict(int)
    for ln in lines:
        w[round(ln["size"] * 2) / 2] += len(ln["t"].strip())
    total = sum(w.values())
    return max((k for k, v in w.items() if v >= .12 * total), default=max(w, key=w.get)) if w else 10.0


def _gutter(lines: list[dict], marks: list, width: float) -> float | None:
    """두 단이면 가운데 경계의 x, 한 단이면 None."""
    right = [m["box"].x0 for m in marks if 0.44 * width < m["box"].x0 < 0.62 * width]
    g = min(right) - 5 if right else width / 2
    body = [ln for ln in lines if ln["box"].width > 0.12 * width]
    cross = sum(1 for ln in body if ln["box"].x0 < g - 12 and ln["box"].x1 > g + 12)
    if body and cross > 0.3 * len(body):
        return None
    return g


# ---------------------------------------------------------------- 책의 번호 모양
def _learn(d) -> tuple:
    """문제 번호로 쓰인 (글꼴, 크기, 점) 모양들. 없으면 ()."""
    n = d.page_count
    if n <= 50:
        runs = [range(n)]
    else:                                         # 다섯 군데에서 9쪽씩 이어서
        runs = [range(s, min(s + 9, n)) for s in (int(n * f) for f in (.06, .25, .42, .6, .78))]
    links: dict[tuple, int] = defaultdict(int)
    count: dict[tuple, int] = defaultdict(int)
    paged: dict[tuple, int] = defaultdict(int)     # 쪽이 넘어간 만큼만 늘어난 횟수(= 쪽 번호)
    bodies: list[float] = []
    for run in runs:
        prev: dict[tuple, int] = {}
        at: dict[tuple, int] = {}
        for i in run:
            p = d[i]
            lines, w, h = _lines(p), p.rect.width, p.rect.height
            if lines:
                bodies.append(_body_size(lines))
            found = []
            for ln in lines:
                r = _number(ln)
                if r and ln["box"].y0 < FOOT * h:
                    found.append((ln["box"].x0 > .44 * w, round(ln["box"].y0 / 6), ln["box"].x0, _int(r[0]), r[1]))
            for *_, no, st in sorted(found):
                count[st] += 1
                if no - prev.get(st, -9) == 1:
                    links[st] += 1
                if st in prev and at[st] != i and no - prev[st] == i - at[st]:
                    paged[st] += 1
                prev[st], at[st] = no, i
    body = sorted(bodies)[len(bodies) // 2] if bodies else 10.0

    def score(st):
        ratio = links[st] / max(count[st] - 1, 1)
        big = 1.6 if st[1] >= body * 1.15 else 1.0 if st[2] else .5     # 본문보다 크거나 '7.' 처럼 점이 있다
        return links[st] * ratio * big

    ok = [st for st in count if links[st] >= 2 and links[st] >= .5 * (count[st] - 1)
          and paged[st] < .6 * (count[st] - 1)]
    if not ok:
        return ()
    best = max(ok, key=score)
    more = [st for st in ok if st != best and st[1] >= body * 1.15 and links[st] >= max(8, .25 * links[best])
            and links[st] >= .7 * (count[st] - 1)]
    return (best, *more)


# ---------------------------------------------------------------- 쪽에서 찾기
def _ink(p, rules: list):
    """쪽을 그린 흑백 그림(진한 것만 흰색) — 연한 워터마크와 단 구분선(rules)은 빼고 내용이 있는 자리를 본다."""
    import pymupdf
    z = 1.5
    pix = p.get_pixmap(matrix=pymupdf.Matrix(z, z), alpha=False, colorspace=pymupdf.csGRAY)
    img = Image.open(io.BytesIO(pix.tobytes("png"))).convert("L").point(lambda v: 255 if v < 165 else 0)
    dr = ImageDraw.Draw(img)
    n = 16                                        # 그림·합쳐진 선으로 그린 구분선: 쪽의 30% 넘게 이어진 세로·가로 줄
    for vert, need in ((True, 5), (False, 10)):
        size = (img.width, n) if vert else (n, img.height)
        px = img.resize(size, Image.BOX).load()
        for i in range(img.width if vert else img.height):
            run = 0
            for k in range(n + 1):
                if k < n and (px[i, k] if vert else px[k, i]) >= 235:
                    run += 1
                    continue
                if run >= need:
                    a, b = (k - run - 1) / n, (k + 1) / n
                    dr.rectangle([i - 1, a * img.height, i + 1, b * img.height] if vert
                                 else [a * img.width, i - 1, b * img.width, i + 1], fill=0)
                run = 0
    for b in rules:
        dr.rectangle([b.x0 * z - 2, b.y0 * z - 2, b.x1 * z + 2, b.y1 * z + 2], fill=0)
    return img, z


def _shapes(p) -> list:
    """쪽의 선·상자 자리(보이는 쪽 좌표)."""
    out = []
    for g in p.get_drawings():
        r = g["rect"]
        if p.rotation:
            r = r * p.rotation_matrix
            r.normalize()
        out.append(r)
    return out


def _crop(ink, box):
    img, z = ink
    px = (max(0, int(box[0] * z)), max(0, int(box[1] * z)), min(img.width, int(box[2] * z)), min(img.height, int(box[3] * z)))
    return (img.crop(px), px, z) if px[2] - px[0] >= 4 and px[3] - px[1] >= 2 else (None, px, z)


def _rise(ink, x0, x1, b) -> float:
    """번호(b) 줄의 실제 위 끝. 번호보다 위로 솟은 분수·연립식은 넣고, 떨어져 있는 꼬리표는 넣지 않는다."""
    im, px, z = _crop(ink, (x0, b.y0 - 16, x1, b.y0 + .55 * b.height))
    if im is None:
        return b.y0
    rows = im.getprojection()[1]
    k = len(rows) - 1
    while k >= 0 and rows[k]:
        k -= 1
    return b.y0 if k < 0 or k == len(rows) - 1 else max(0.0, (px[1] + k + 1) / z - 1.5)


def _untail(ink, box, lines, need: float = 14) -> float:
    """아래에 붙은 다음 문제의 꼬리표(빈칸 뒤 끝에 붙은 낮은 줄)를 뺀 아래 끝."""
    im, px, z = _crop(ink, box)
    if im is None:
        return box[3]
    rows = im.getprojection()[1]
    n = k = len(rows)
    while k > 0 and not rows[k - 1]:
        k -= 1
    if (n - k) / z > 24:                      # 다음 문제에 붙어 있지 않다
        return box[3]
    top = k
    while top > 0 and (rows[top - 1] or any(rows[max(0, top - 5):top])):
        top -= 1
    gap = top
    while gap > 0 and not rows[gap - 1]:
        gap -= 1
    y = (px[1] + top) / z - 1
    if gap > 0 and (n - top) / z <= 32 and (top - gap) / z >= need and not any(       # 보기 줄은 문제의 것이다
            re.match(r"\s*([①-⑳]|\(\d|[㉠-㉭⑴-⒇])", ln["t"]) and y - 6 < (ln["box"].y0 + ln["box"].y1) / 2 < box[3]
            and box[0] <= ln["box"].x0 < box[2] for ln in lines):
        return y
    return box[3]


def _trim(ink, box, keep=None, shapes=()):
    """내용이 있는 데까지 줄인다. keep(번호 자리)은 꼭 넣고, 걸친 상자(shapes)는 테두리까지 넣는다. 내용이 없으면 None."""
    x0, y0, x1, y1 = box
    im, px, z = _crop(ink, box)
    bb = im.getbbox() if im is not None else None
    if not bb:
        return None
    r = [(px[0] + bb[0]) / z - 3, (px[1] + bb[1]) / z - 3, (px[0] + bb[2]) / z + 3, (px[1] + bb[3]) / z + 4]
    if keep:
        r = [min(r[0], keep[0] - 2), min(r[1], keep[1]), max(r[2], keep[2] + 2), max(r[3], keep[3])]
    for b in shapes:
        if (b.width > 40 and b.height > 12 and b.x0 >= x0 and b.x1 <= x1 + 2 and b.y0 >= y0 and b.y1 <= y1
                and b.y0 < r[3] and b.y1 > r[1] and b.x0 < r[2] and b.x1 > r[0]):
            r = [min(r[0], b.x0 - 1), min(r[1], b.y0 - 1), max(r[2], b.x1 + 1), max(r[3], b.y1 + 1)]
    return [max(r[0], x0), max(r[1], y0), min(r[2], x1), min(r[3], y1)]


def _head_top(ln, shapes, colw: float, h: float) -> float:
    """유형 제목 줄이 든 상자의 위 끝 (상자가 없으면 줄의 위 끝)."""
    r = ln["box"]
    return min([r.y0] + [b.y0 for b in shapes if b.x0 <= r.x0 + 2 and b.y0 <= r.y0 + 2 and b.y1 >= r.y1 - 2
                         and b.x1 >= r.x1 - 2 and b.width <= colw * 1.15 and b.height < h * .4])


def _detect(p, styles: tuple) -> list[dict]:
    lines, w, h = _lines(p), p.rect.width, p.rect.height
    marks = []
    for ln in lines:
        r = _number(ln)
        if r and r[1] in styles and ln["box"].y0 < FOOT * h:
            no, b = r[0], ln["box"]
            for o in lines:                                # '0' + '137' 처럼 떨어진 앞자리
                if (o is not ln and re.fullmatch(r"\s*\d{1,3}\s*", o["t"]) and abs(o["box"].y1 - b.y1) < 3
                        and abs(o["size"] - ln["size"]) < 1 and -2 < b.x0 - o["box"].x1 < 3):
                    no, b = o["t"].strip() + no, b | o["box"]
            marks.append({"no": no, "box": b, "line": ln})
    if not marks:
        return []
    g = _gutter(lines, marks, w)
    cols = [(0.0, w)] if g is None else [(0.0, g), (g, w)]
    shapes = _shapes(p)
    rules = [b for b in shapes if (b.width < 4 and b.height > .3 * h) or (b.height < 4 and b.width > .6 * w)]
    foot = min([ln["box"].y0 for ln in lines if ln["box"].y0 >= FOOT * h
                or (ln["box"].y0 >= .88 * h and re.fullmatch(r"[\s|/]*\d{1,3}[\s|/]*", ln["t"]) and ln not in [m["line"] for m in marks])]
               + [b.y0 for b in rules if b.width > b.height and b.y0 > .85 * h] + [.96 * h]) - 2
    shapes = [b for b in shapes if b not in rules]
    body = max(_body_size(lines), 9.7 * h / 840)
    ink = _ink(p, rules)
    out = []
    if g is not None:                                     # 오른쪽 단은 왼쪽 단과 같은 너비까지(가장자리 단원 색인 빼기)
        la, ra = ([m["box"].x0 for m in marks if (m["box"].x0 < g) == s] for s in (True, False))
        if la and ra:
            ends = [ln["box"].x1 for ln in lines if min(la) - 3 <= ln["box"].x0 and ln["box"].x1 < g]
            cols[1] = (g, min(w, min(ra) + max(ends + [g - 12]) - min(la) + 8))
    for cx0, cx1 in cols:
        inside = lambda b: cx0 <= b.x0 + 1 < cx1
        ms = sorted((m for m in marks if inside(m["box"])), key=lambda m: (m["box"].y0, m["box"].x0))
        if not ms:
            continue
        left = min(m["box"].x0 for m in ms)
        rows: list[list[dict]] = []                        # 같은 높이의 번호들(0017 | 0018)
        for m in ms:
            if rows and abs(rows[-1][0]["box"].y0 - m["box"].y0) < 7:
                rows[-1].append(m)
            else:
                rows.append([m])
        for r in rows:
            r.sort(key=lambda m: m["box"].x0)
            b = r[0]["box"]
            r[0]["top"] = _rise(ink, max(cx0, b.x0 - 4), cx1 - 2, b)
        stops, stems = [r[0]["top"] for r in rows], []
        for ln in lines:
            b = ln["box"]
            if not inside(b) or any(ln is m["line"] for m in ms):
                continue
            gm = _GROUP.match(ln["t"])
            if gm:
                stems.append((b.y0 - 2, int(gm[1]), int(gm[2])))
                stops.append(b.y0 - 2)
            elif _HEAD.match(ln["t"]):
                stops.append(_head_top(ln, shapes, cx1 - cx0, h) - 1)
            elif ln["size"] >= body * 1.18 and abs(b.x0 - left) < 14 and re.search(r"[가-힣]{2}", ln["t"]):
                stops.append(b.y0 - 3)                     # 단 왼쪽에 붙은 큰 글씨 = 다음 소제목
        stops.sort()

        def below(y):
            return next((s for s in stops if s > y + 6), foot)

        boxes_stem = []
        for y, a, b in stems:
            t = _trim(ink, (max(cx0, left - 8), y, cx1, min(below(y), foot)), None, shapes)
            if t and a <= b:
                boxes_stem.append((a, b, t))
        for row in rows:
            y0 = row[0]["top"]
            y1 = min(below(y0), foot)
            for i, m in enumerate(row):
                b = m["box"]
                x0 = max(cx0, b.x0 - 6)
                x1 = row[i + 1]["box"].x0 - 4 if i + 1 < len(row) else cx1
                yy = _untail(ink, (x0, y0, x1, y1), lines, 14 if y1 < foot else 60)
                t = _trim(ink, (x0, y0, x1, yy), (b.x0, max(y0, b.y0), b.x1, b.y1), shapes)
                if not t or t[3] - t[1] < 8:
                    continue
                it = {"no": m["no"], "box": _ratio(t, w, h)}
                st = next((s for a, b, s in boxes_stem if a <= _int(m["no"]) <= b), None)
                if st:
                    it["stem"] = _ratio(st, w, h)
                out.append(it)
    return out


def _ratio(b, w, h) -> list[float]:
    return [round(b[0] / w, 5), round(b[1] / h, 5), round(b[2] / w, 5), round(b[3] / h, 5)]


# ---------------------------------------------------------------- 직접 고친 네모
def clean_box(b) -> list[float]:
    try:
        x0, y0, x1, y1 = (min(max(float(v), 0.0), 1.0) for v in b)
    except (TypeError, ValueError):
        raise ValueError("문제 자리(네모)가 잘못되었습니다.")
    if x1 < x0:
        x0, x1 = x1, x0
    if y1 < y0:
        y0, y1 = y1, y0
    if not (x1 - x0 >= .01 and y1 - y0 >= .005):
        raise ValueError("문제 네모가 너무 작습니다.")
    return [round(v, 5) for v in (x0, y0, x1, y1)]


def clean_items(items) -> list[dict]:
    out = []
    for it in items or []:
        if not isinstance(it, dict):
            raise ValueError("문제 목록이 잘못되었습니다.")
        o = {"no": str(it.get("no") or "").strip()[:20], "box": clean_box(it.get("box"))}
        if it.get("stem"):
            o["stem"] = clean_box(it["stem"])
        out.append(o)
    return out


def _store(reg, fid: str) -> Path:
    return reg.dir / "문제영역" / f"{fid}.json"


def _load(reg, fid: str) -> dict:
    try:
        return json.loads(_store(reg, fid).read_text(encoding="utf-8")) if fid else {}
    except FileNotFoundError:
        return {}


def save_page(reg, src: Path, page: int, items: list | None) -> None:
    """쪽의 네모를 통째로 저장한다. items=None 이면 고친 것을 지우고 자동 찾기로 돌아간다."""
    if not 1 <= page <= printout.page_count(src):
        raise ValueError(f"없는 쪽입니다: {page}")
    cleaned = None if items is None else clean_items(items)
    with _SAVE_LOCK:
        fid = reg.file_id(src)
        data = _load(reg, fid)
        if cleaned is None:
            data.pop(str(page), None)
        else:
            data[str(page)] = cleaned
        f = _store(reg, fid)
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(f)


# ---------------------------------------------------------------- 밖에서 쓰는 것
def find(src: Path, page: int, reg=None) -> dict:
    """쪽의 문제들: {page, w, h, items:[{no, box, stem?}], manual, text}. text=False 면 글자가 없는(스캔) 쪽."""
    pdf = printout._pdf_of(src)
    key = (str(pdf).lower(), pdf.stat().st_mtime)
    with printout._LOCK:
        d = printout._doc(pdf)
        if not 1 <= page <= d.page_count:
            raise ValueError(f"1~{d.page_count}쪽만 있습니다.")
        hit = _PAGES.get((*key, page))
        if hit is None:
            if key not in _STYLES:
                _STYLES[key] = _learn(d)
            p = d[page - 1]
            hit = {"page": page, "w": p.rect.width, "h": p.rect.height, "text": bool(p.get_text().strip()),
                   "items": _detect(p, _STYLES[key]) if _STYLES[key] else []}
            _PAGES[(*key, page)] = hit
            if len(_PAGES) > 2000:
                _PAGES.pop(next(iter(_PAGES)))
    saved = _load(reg, reg.find_id(src)).get(str(page)) if reg else None
    return {**hit, "items": hit["items"] if saved is None else saved, "manual": saved is not None}
