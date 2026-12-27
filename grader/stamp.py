"""출력물 꼬리말(QR + 코드)과 출력 기록 — 학생이 찍어 보낸 사진에서 어느 교재 몇 쪽인지 찾는다.

QR 내용:  HG1|<파일번호>|<원본 쪽>|<출력번호>     예) HG1|3K9Q|37|7K3Q
          문제만 골라 모은 출력은 뒤에 |<몇 번째 장> 이 붙는다 → 출력 기록의 sheets 에서 그 장의 문제들을 찾는다.
글자:     HG F:3K9Q p37 · P:7K3Q · 2/5            (QR 을 못 읽으면 Claude 가 이 글자를 읽는다)

- 파일번호: 문제은행 파일마다 하나. 파일 내용(크기+앞부분 해시)으로 기억하므로 이름을 바꾸거나 옮겨도 찾는다.
- 출력번호: 한 번 출력할 때마다 하나 (언제·어느 파일·어느 쪽을 뽑았는지).
- 학생 이름 같은 개인정보는 QR 에 넣지 않는다. 받는 학생·꼬리말 글은 출력 기록에 남기고(QR → 출력번호 → 학생),
  꼬리말 왼쪽에 글자로 찍는다(예: "20261212 시그마수학 홍길동").

기록: <작업폴더>\\출력기록\\파일번호.json, <작업폴더>\\출력기록\\출력\\<출력번호>.json
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import secrets
import threading
from datetime import datetime
from pathlib import Path

log = logging.getLogger(__name__)

ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"     # 0·1·I·O 처럼 헷갈리는 글자는 뺐다
PREFIX = "HG1"
BAND_PT = 54          # 꼬리말 띠 높이 (약 19mm) — 원본 쪽은 A4 기준 약 94% 로 줄어든다
QR_PT = 38            # QR 한 변 (약 13mm, 조용한 여백 포함)
EDGE_R, EDGE_B = 28, 14   # 종이 오른쪽·아래 끝에서 띄우는 거리(약 10mm·5mm) — 프린터가 못 찍는 가장자리 피하기
_LOCK = threading.Lock()


def _new_code(n: int = 4) -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(n))


# ---------------------------------------------------------------- 파일번호 · 출력 기록
class Registry:
    def __init__(self, root: Path, bank: Path):
        self.dir = root / "출력기록"
        self.bank = bank
        self.files_json = self.dir / "파일번호.json"
        self.prints_dir = self.dir / "출력"

    # -- 파일번호
    def _load_files(self) -> dict:
        try:
            return json.loads(self.files_json.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _save_files(self, data: dict) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = self.files_json.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.files_json)

    @staticmethod
    def fingerprint(p: Path) -> str:
        """크기 + 앞 1MB 해시 — 큰 PDF 도 빠르게."""
        h = hashlib.sha1()
        with open(p, "rb") as f:
            h.update(f.read(1 << 20))
        return f"{p.stat().st_size}:{h.hexdigest()[:16]}"

    def _rel(self, p: Path) -> str:
        try:
            return p.resolve().relative_to(self.bank.resolve()).as_posix()
        except ValueError:
            return str(p.resolve())

    def file_id(self, src: Path) -> str:
        """문제은행 파일의 파일번호(없으면 새로 만든다)."""
        with _LOCK:
            data = self._load_files()
            fp, rel = self.fingerprint(src), self._rel(src)
            for fid, e in data.items():
                if e.get("fp") == fp:
                    if e.get("path") != rel:          # 옮기거나 이름을 바꿈
                        e["path"] = rel
                        self._save_files(data)
                    return fid
            fid = _new_code()
            while fid in data:
                fid = _new_code()
            data[fid] = {"path": rel, "fp": fp, "name": src.name, "added": datetime.now().strftime("%Y-%m-%d %H:%M")}
            self._save_files(data)
            return fid

    def resolve_file(self, fid: str) -> Path | None:
        """파일번호 → 지금 파일 위치. 옮겨졌으면 같은 크기 파일 중 내용이 같은 것을 찾아 기록을 고친다."""
        fid = fid.upper()
        data = self._load_files()
        e = data.get(fid)
        if not e:
            return None
        p = Path(e["path"])
        p = p if p.is_absolute() else self.bank / p
        if p.is_file():
            return p
        size = int(e["fp"].split(":")[0])
        for cand in self.bank.rglob("*"):
            try:
                if cand.is_file() and cand.stat().st_size == size and self.fingerprint(cand) == e["fp"]:
                    with _LOCK:
                        data = self._load_files()
                        data[fid]["path"] = self._rel(cand)
                        self._save_files(data)
                    return cand
            except OSError:
                continue
        return None

    def find_id(self, src: Path) -> str:
        """이미 있는 파일번호만 찾는다(없으면 ''). 기록을 만들지 않는다."""
        data = self._load_files()
        if not data:
            return ""
        fp = self.fingerprint(src)
        return next((fid for fid, e in data.items() if e.get("fp") == fp), "")

    # -- 출력 기록
    def new_print(self, fid: str, src: Path, pages: list[int], **extra) -> str:
        self.prints_dir.mkdir(parents=True, exist_ok=True)
        code = _new_code()
        while (self.prints_dir / f"{code}.json").exists():
            code = _new_code()
        rec = {"code": code, "at": datetime.now().strftime("%Y-%m-%d %H:%M"), "file_id": fid,
               "path": self._rel(src), "name": src.name, "pages": pages, **extra}
        (self.prints_dir / f"{code}.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
        return code

    def get_print(self, code: str) -> dict | None:
        p = self.prints_dir / f"{code.upper()}.json"
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def set_print_out(self, code: str, out: Path) -> None:
        rec = self.get_print(code)
        if rec:
            rec["out"] = str(out)
            (self.prints_dir / f"{code}.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")


# ---------------------------------------------------------------- 꼬리말 그리기
def payload(fid: str, page: int, pcode: str, sheet: int = 0) -> str:
    return f"{PREFIX}|{fid}|{page}|{pcode}" + (f"|{sheet}" if sheet else "")


def label(fid: str, page: int, pcode: str, i: int, n: int) -> str:
    return f"HG F:{fid} p{page} · P:{pcode} · {i}/{n}"


def draw_qr(pg, text: str, rect) -> None:
    """QR 을 벡터 사각형으로 그린다 (어느 크기로 인쇄해도 선명, 그림 파일이 필요 없음)."""
    import pymupdf
    from reportlab.graphics.barcode.qrencoder import QRCode, QRErrorCorrectLevel
    q = QRCode(None, QRErrorCorrectLevel.M)
    q.addData(text)
    q.make()
    n, quiet = q.getModuleCount(), 2
    cell = rect.width / (n + 2 * quiet)
    sh = pg.new_shape()
    sh.draw_rect(rect)
    sh.finish(color=None, fill=(1, 1, 1))
    for r in range(n):
        for c in range(n):
            if q.isDark(r, c):
                x, y = rect.x0 + (c + quiet) * cell, rect.y0 + (r + quiet) * cell
                sh.draw_rect(pymupdf.Rect(x, y, x + cell + 0.05, y + cell + 0.05))   # 칸 사이 틈이 안 보이게
    sh.finish(color=None, fill=(0, 0, 0), width=0)
    sh.commit()


def content_rect(width: float, height: float, top: float = 0, footer: bool = True):
    """원본 쪽을 넣을 자리: 위 머리글(top)과 아래 꼬리말 띠를 비우고, 비율을 지켜 가운데."""
    import pymupdf
    bottom = height - (BAND_PT if footer else 0)
    w = width * (bottom - top) / height
    x0 = (width - w) / 2
    return pymupdf.Rect(x0, top, x0 + w, bottom)


FONT_FILE = Path(r"C:\Windows\Fonts\malgunbd.ttf")     # 꼬리말 글(한글) — 맑은 고딕 굵게
FONT_FALLBACK = Path(r"C:\Windows\Fonts\malgun.ttf")
_font = None


def _note_font():
    """(이름, 파일, pymupdf.Font) — 한글이 되는 글꼴. 없으면 pymupdf 내장 한국어 글꼴."""
    global _font
    if _font is None:
        import pymupdf
        f = FONT_FILE if FONT_FILE.exists() else FONT_FALLBACK if FONT_FALLBACK.exists() else None
        _font = ("hgnote", str(f), pymupdf.Font(fontfile=str(f))) if f else ("korea", None, pymupdf.Font("korea"))
    return _font


def note_text(template: str, student: str = "", academy: str = "", teacher: str = "", when=None) -> str:
    """꼬리말 글 틀 → 실제 글. {날짜}=20261212, {학원}, {학생}, {선생님}. 빈 칸 때문에 생긴 겹친 띄어쓰기는 줄인다."""
    when = when or datetime.now()
    t = (template or "")
    for k, v in (("날짜", when.strftime("%Y%m%d")), ("학원", academy), ("학생", student), ("선생님", teacher)):
        t = t.replace("{" + k + "}", v or "")
    return re.sub(r"\s{2,}", " ", t).strip()


def draw_footer(pg, fid: str, page: int, pcode: str, i: int, n: int, note: str = "",
                sheet: int = 0) -> None:
    """꼬리말 띠: 왼쪽 = 꼬리말 글(받는 학생 등), 오른쪽 = 코드 글자 + QR. fid 가 없으면 QR·코드 없이 글만."""
    import pymupdf
    r = pg.rect
    qr = pymupdf.Rect(r.x1 - EDGE_R - QR_PT, r.y1 - EDGE_B - QR_PT, r.x1 - EDGE_R, r.y1 - EDGE_B)
    mid = qr.y0 + QR_PT / 2
    right = r.x1 - EDGE_R
    if fid:
        draw_qr(pg, payload(fid, page, pcode, sheet), qr)
        txt = label(fid, page, pcode, i, n)
        size = 7.5
        w = pymupdf.get_text_length(txt, fontname="helv", fontsize=size)
        right = qr.x0 - 6 - w
        pg.insert_text((right, mid + size / 3), txt, fontname="helv", fontsize=size, color=(.35, .35, .35))
        right -= 14
    left = r.x0 + EDGE_R
    pg.draw_line((r.x0 + 18, r.y1 - BAND_PT + 1), ((qr.x0 - 6) if fid else (r.x1 - 18), r.y1 - BAND_PT + 1),
                 color=(.82, .82, .82), width=0.4)
    note = (note or "").strip()
    if note:
        fname, ffile, font = _note_font()
        size = 11
        while size > 7 and font.text_length(note, fontsize=size) > right - left:
            size -= 0.5
        if font.text_length(note, fontsize=size) > right - left:       # 그래도 길면 뒤를 줄임표로
            while note and font.text_length(note + "…", fontsize=size) > right - left:
                note = note[:-1]
            note += "…"
        pg.insert_text((left, mid + size / 3), note, fontname=fname, fontfile=ffile, fontsize=size, color=(.1, .1, .1))


# ---------------------------------------------------------------- 사진에서 읽기
_RX = re.compile(rf"^{PREFIX}\|([{ALPHABET}]{{4}})\|(\d+)\|([{ALPHABET}]{{4}})(?:\|(\d+))?$")
_TXT = re.compile(rf"F\s*[:：]?\s*([{ALPHABET}]{{4}})\s*p\s*(\d+)(?:\s*.{{0,3}}P\s*[:：]?\s*([{ALPHABET}]{{4}})(?:\s*.{{0,3}}?\b(\d+)\s*/\s*\d+)?)?", re.I)
_cache: dict[tuple[str, float], list[dict]] = {}


def parse(text: str) -> dict | None:
    m = _RX.match((text or "").strip())
    if m:
        return {"file_id": m[1], "page": int(m[2]), "print_id": m[3], **({"sheet": int(m[4])} if m[4] else {})}
    m = _TXT.search(text or "")     # 사람이 옮겨 적은 글자 'F:3K9Q p37 P:7K3Q'
    if m:
        return {"file_id": m[1].upper(), "page": int(m[2]), "print_id": (m[3] or "").upper(),
                **({"sheet": int(m[4])} if m[4] else {})}
    return None


def decoder_ok() -> bool:
    try:
        import zxingcpp  # noqa: F401
        return True
    except Exception:
        return False


def read_photo(path: Path) -> list[dict]:
    """사진 한 장에서 학습관리 QR 을 읽는다. 못 읽으면 []. (전체 → 아래쪽 확대 순서로 시도)"""
    key = (str(path), path.stat().st_mtime)
    if key in _cache:
        return _cache[key]
    out: list[dict] = []
    try:
        import zxingcpp
        from PIL import Image, ImageOps
        with Image.open(path) as im:
            img = ImageOps.exif_transpose(im).convert("L")
        tries = [img]
        w, h = img.size
        if max(w, h) > 2400:
            small = img.copy()
            small.thumbnail((2400, 2400))
            tries.insert(0, small)
        for frac in ((0, .6, 1, 1), (0, 0, 1, .4)):      # 아래쪽(거꾸로 찍었으면 위쪽)을 잘라 크게
            c = img.crop((int(w * frac[0]), int(h * frac[1]), int(w * frac[2]), int(h * frac[3])))
            if c.width < 1600:
                c = c.resize((c.width * 2, c.height * 2))
            tries.append(c)
        for t in tries:
            for r in zxingcpp.read_barcodes(t, formats=zxingcpp.BarcodeFormat.QRCode):
                d = parse(r.text)
                if d and d not in out:
                    out.append(d)
            if out:
                break
    except Exception as e:  # noqa: BLE001
        log.warning("QR 읽기 실패 %s: %s", path.name, e)
    _cache[key] = out
    if len(_cache) > 500:
        _cache.pop(next(iter(_cache)))
    return out


def describe(reg: Registry, codes: list[dict]) -> list[dict]:
    """읽은 코드 → 파일 위치·원본 쪽·출력 기록."""
    out = []
    for c in codes:
        f = reg.resolve_file(c["file_id"])
        pr = reg.get_print(c["print_id"]) if c.get("print_id") else None
        out.append({**c, "file": str(f) if f else "", "folder": str(f.parent) if f else "",
                    "name": f.name if f else "", "printed_at": (pr or {}).get("at", ""),
                    "student": (pr or {}).get("student", ""), "note": (pr or {}).get("note", ""),
                    "found": bool(f), "problems": sheet_problems(pr, c.get("sheet"))})
    return out


def sheet_problems(pr: dict | None, sheet: int | None = None) -> list[dict]:
    """문제만 골라 뽑은 출력이면 그 장(모르면 모든 장)에 실린 문제 [{no, page, box}]. 쪽 출력이면 []."""
    sheets = (pr or {}).get("sheets") or []
    if sheet and 1 <= sheet <= len(sheets):
        return sheets[sheet - 1]
    return [x for s in sheets for x in s]
