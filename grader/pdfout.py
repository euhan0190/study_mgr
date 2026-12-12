"""재시험지 / 보고서 PDF 만들기 (reportlab, 맑은 고딕)."""
from __future__ import annotations

import io
from collections import OrderedDict
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (Image as RLImage, KeepTogether, PageBreak, Paragraph,
                                SimpleDocTemplate, Spacer, Table, TableStyle)

from .models import Record

FONT, FONT_B = "Malgun", "MalgunBold"
_registered = False


def _fonts():
    global _registered
    if _registered:
        return
    fdir = Path(r"C:\Windows\Fonts")
    pdfmetrics.registerFont(TTFont(FONT, str(fdir / "malgun.ttf")))
    pdfmetrics.registerFont(TTFont(FONT_B, str(fdir / "malgunbd.ttf")))
    pdfmetrics.registerFontFamily(FONT, normal=FONT, bold=FONT_B, italic=FONT, boldItalic=FONT_B)
    _registered = True


def _styles():
    _fonts()
    base = ParagraphStyle("base", fontName=FONT, fontSize=10.5, leading=16)
    return {
        "base": base,
        "title": ParagraphStyle("title", parent=base, fontName=FONT_B, fontSize=18, leading=24, alignment=TA_CENTER),
        "h2": ParagraphStyle("h2", parent=base, fontName=FONT_B, fontSize=13, leading=20, spaceBefore=10, spaceAfter=4,
                             textColor=colors.HexColor("#1f3a5f")),
        "q": ParagraphStyle("q", parent=base, fontSize=11.5, leading=19),
        "small": ParagraphStyle("small", parent=base, fontSize=9, leading=13, textColor=colors.HexColor("#555555")),
        "cell": ParagraphStyle("cell", parent=base, fontSize=9.5, leading=13),
    }


def _p(text: str, style) -> Paragraph:
    """일반 글자 (태그 문자도 그대로 보이게 이스케이프)."""
    return Paragraph(escape(text or "").replace("\n", "<br/>"), style)


def _m(markup: str, style) -> Paragraph:
    """<b>, <font> 같은 서식 태그를 쓰는 문단."""
    return Paragraph(markup, style)


IMAGE_EXT = (".jpg", ".jpeg", ".png", ".webp", ".bmp")


def find_source(rec: Record, name: str) -> Path | None:
    """문항의 source_file → 실제 파일. 시험 폴더의 pdf·사진, 변환된 pdf(.cache), 학생 답안 사진 순으로 찾는다."""
    if not name:
        return None
    folder = Path(rec.meta.exam_folder)
    cands = [folder / name, folder / ".cache" / (Path(name).stem + ".pdf")]
    cands += [Path(p) for p in rec.meta.photos if Path(p).name == name]
    for c in cands:
        if c.exists() and c.suffix.lower() in (".pdf", *IMAGE_EXT):
            return c
    return None


def valid_box(box) -> tuple[float, float, float, float] | None:
    """[왼쪽, 위, 오른쪽, 아래] 0~1 비율이 말이 되면 여백을 조금 붙여 돌려준다."""
    try:
        x0, y0, x1, y1 = (float(v) for v in box)
    except (TypeError, ValueError):
        return None
    if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1) or (x1 - x0) * (y1 - y0) < 0.005:
        return None
    m = 0.015
    return max(0.0, x0 - m), max(0.0, y0 - m), min(1.0, x1 + m), min(1.0, y1 + m)


def source_image(src: Path, page: int = 1, box=None, max_side: int = 1800):
    """문제지 쪽(또는 사진)을 PIL 이미지로. box 가 있으면 그 영역만 자른다. 실패하면 None."""
    from PIL import Image, ImageOps
    b = valid_box(box) if box else None
    try:
        if src.suffix.lower() == ".pdf":
            import pymupdf
            with pymupdf.open(str(src)) as d:
                if not 1 <= (page or 1) <= d.page_count:
                    return None
                pg = d[(page or 1) - 1]
                r = pg.rect
                clip = pymupdf.Rect(r.x0 + r.width * b[0], r.y0 + r.height * b[1],
                                    r.x0 + r.width * b[2], r.y0 + r.height * b[3]) if b else None
                pix = pg.get_pixmap(dpi=170 if b else 130, clip=clip)
                img = Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")
        else:
            with Image.open(src) as im:
                img = ImageOps.exif_transpose(im).convert("RGB")
            if b:
                w, h = img.size
                img = img.crop((int(w * b[0]), int(h * b[1]), int(w * b[2]), int(h * b[3])))
        img.thumbnail((max_side, max_side))
        return img
    except Exception:
        return None


def _rl_image(img, width: float, max_height: float | None = None) -> RLImage:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    w, h = width, width * img.height / img.width
    if max_height and h > max_height:
        w, h = w * max_height / h, max_height
    return RLImage(buf, width=w, height=h)


# ---------------------------------------------------------------- 재시험지
def make_retest(rec: Record, out: Path, answer_out: Path | None = None) -> Path | None:
    """틀린 문제(오답·부분정답·무응답·판독불가)를 원문 그대로 다시 낸다."""
    wrong = rec.wrong
    if not wrong:
        return None
    st = _styles()
    doc = SimpleDocTemplate(str(out), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=16 * mm, bottomMargin=16 * mm,
                            title=f"{rec.meta.student} 재시험지")
    story = [
        _p(f"{rec.result.exam_title or rec.meta.exam_name} — 재시험", st["title"]),
        Spacer(1, 4 * mm),
        Table([[_p(f"이름: {rec.meta.student}", st["base"]), _p("날짜:            ", st["base"]),
                _p(f"문항 수: {len(wrong)}", st["base"]), _p("점수:        ", st["base"])]],
              colWidths=[45 * mm, 45 * mm, 40 * mm, 44 * mm],
              style=TableStyle([("BOX", (0, 0), (-1, -1), 0.6, colors.grey),
                                ("INNERGRID", (0, 0), (-1, -1), 0.3, colors.lightgrey),
                                ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)])),
        Spacer(1, 6 * mm),
    ]
    figure_pages: "OrderedDict[tuple[Path, int], list[str]]" = OrderedDict()
    for q in wrong:
        text = q.question_text.strip() or f"(문제 원문이 없습니다 — 원본 문제지 {q.number}번을 보세요)"
        block = [Paragraph(f"<b>{escape(q.number)}.</b> {escape(text).replace(chr(10), '<br/>')}"
                           f"  <font size=9 color='#888888'>[{q.max_score:g}점]</font>", st["q"])]
        src = find_source(rec, q.source_file)
        crop = source_image(src, q.source_page or 1, q.figure_box) if (src and q.has_figure and q.figure_box) else None
        if crop is not None:
            block += [Spacer(1, 2 * mm), _rl_image(crop, 120 * mm, 95 * mm)]
        elif q.has_figure:
            if src and (q.source_page or src.suffix.lower() != ".pdf"):
                figure_pages.setdefault((src, q.source_page or 1), []).append(q.number)
                where = "원본 사진" if src.suffix.lower() != ".pdf" else f"원본 문제지 {q.source_page}쪽"
                block.append(_p(f"※ 그림은 뒤쪽 '{where}'을 보세요.", st["small"]))
            else:
                block.append(_p("※ 그림이 있는 문제입니다. 원본 문제지를 함께 주세요.", st["small"]))
        space = 12 if q.kind == "객관식" else 22 if q.kind == "단답형" else 55
        block += [Spacer(1, 2 * mm), _p("답:", st["base"]), Spacer(1, space * mm)]
        story.append(KeepTogether(block))
    for (src, page), nums in figure_pages.items():
        img = source_image(src, page)
        if img is not None:
            where = f"원본 사진 {src.name}" if src.suffix.lower() != ".pdf" else f"원본 문제지 {page}쪽"
            story += [PageBreak(), _p(f"{where} (문제 {', '.join(nums)}번)", st["h2"]), _rl_image(img, 170 * mm, 235 * mm)]
    doc.build(story)

    if answer_out:
        adoc = SimpleDocTemplate(str(answer_out), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                                 topMargin=16 * mm, bottomMargin=16 * mm, title="재시험 정답지")
        rows = [[_p(h, st["cell"]) for h in ("번호", "정답", "지난번 학생 답", "지난번 피드백")]]
        rows += [[_p(q.number, st["cell"]), _p(q.correct_answer, st["cell"]),
                  _p(q.student_answer, st["cell"]), _p(q.feedback, st["cell"])] for q in wrong]
        t = Table(rows, colWidths=[14 * mm, 45 * mm, 50 * mm, 65 * mm], repeatRows=1)
        t.setStyle(_table_style())
        adoc.build([_p(f"{rec.meta.student} 재시험 정답지 (선생님용)", st["title"]), Spacer(1, 6 * mm), t])
    return out


def _table_style() -> TableStyle:
    return TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8eef6")),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#b0b8c4")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ])


# ---------------------------------------------------------------- 보고서
MARK = {"정답": "O", "오답": "X", "부분정답": "△", "무응답": "-", "판독불가": "?"}


def make_report(rec: Record, out: Path, past: list[tuple[str, str, float]] | None = None,
                academy: str = "", teacher: str = "") -> Path:
    """학부모용 보고서. past = [(날짜, 시험이름, 백분율점수)] 최신순."""
    st = _styles()
    r = rec.result
    doc = SimpleDocTemplate(str(out), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=16 * mm, bottomMargin=16 * mm, title=f"{rec.meta.student} 학습 보고서")
    pct = 100 * r.total_score / r.max_score if r.max_score else 0
    story = [
        _p(f"{rec.meta.student} 학생 학습 보고서", st["title"]),
        _p(f"{rec.meta.date}  ·  {r.exam_title or rec.meta.exam_name}"
           + (f"  ·  {academy}" if academy else "") + (f"  ·  담당 {teacher}" if teacher else "")
           + ("  ·  선생님 검토 완료" if rec.meta.reviewed_at else ""), st["small"]),
        Spacer(1, 5 * mm),
    ]
    counts = {k: sum(1 for q in r.questions if q.result == k) for k in MARK}
    summary = Table([[_m("<b>점수</b>", st["base"]), _p(f"{r.total_score:g} / {r.max_score:g}  ({round(pct, 1):g}점)", st["base"]),
                      _m("<b>정답</b>", st["base"]), _p(f"{counts['정답']}문항", st["base"]),
                      _m("<b>틀림·부분</b>", st["base"]),
                      _p(f"{len(r.questions) - counts['정답']}문항", st["base"])]],
                    colWidths=[18 * mm, 46 * mm, 18 * mm, 24 * mm, 26 * mm, 42 * mm])
    summary.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#1f3a5f")),
                                 ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f4f7fb")),
                                 ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    story += [summary, Spacer(1, 3 * mm)]

    story.append(_p("선생님 한마디", st["h2"]))
    story.append(_p(r.parent_summary, st["base"]))

    # 단원별
    topics: "OrderedDict[str, list[float]]" = OrderedDict()
    for q in r.questions:
        t = topics.setdefault(q.topic or "기타", [0.0, 0.0])
        t[0] += q.score
        t[1] += q.max_score
    story.append(_p("단원별 성취", st["h2"]))
    rows = [[_p(h, st["cell"]) for h in ("단원/유형", "득점", "성취도")]]
    for name, (got, full) in topics.items():
        rate = 100 * got / full if full else 0
        bar = "■" * round(rate / 10) + "□" * (10 - round(rate / 10))
        rows.append([_p(name, st["cell"]), _p(f"{got:g} / {full:g}", st["cell"]),
                     _m(f"<font color='#1f3a5f'>{bar}</font> {rate:.0f}%", st["cell"])])
    t = Table(rows, colWidths=[70 * mm, 30 * mm, 74 * mm], repeatRows=1)
    t.setStyle(_table_style())
    story.append(t)

    story.append(_p("문항별 결과", st["h2"]))
    rows = [[_p(h, st["cell"]) for h in ("번호", "결과", "점수", "단원", "코멘트")]]
    for q in r.questions:
        rows.append([_p(q.number, st["cell"]), _p(f"{MARK[q.result]} {q.result}", st["cell"]),
                     _p(f"{q.score:g}/{q.max_score:g}", st["cell"]), _p(q.topic, st["cell"]),
                     _p(q.feedback, st["cell"])])
    t = Table(rows, colWidths=[13 * mm, 24 * mm, 17 * mm, 38 * mm, 82 * mm], repeatRows=1)
    ts = _table_style()
    for i, q in enumerate(r.questions, start=1):
        if q.result != "정답":
            ts.add("BACKGROUND", (0, i), (-1, i), colors.HexColor("#fff3f0"))
    t.setStyle(ts)
    story.append(t)

    causes: "OrderedDict[str, list[str]]" = OrderedDict()
    for q in rec.wrong:
        if q.error_type:
            causes.setdefault(q.error_type, []).append(q.number)
    if causes:
        story.append(_p("틀린 원인", st["h2"]))
        rows = [[_p(h, st["cell"]) for h in ("원인", "문항 수", "문항 번호")]]
        rows += [[_p(k, st["cell"]), _p(f"{len(v)}", st["cell"]), _p(", ".join(v), st["cell"])]
                 for k, v in sorted(causes.items(), key=lambda kv: -len(kv[1]))]
        t = Table(rows, colWidths=[40 * mm, 24 * mm, 110 * mm], repeatRows=1)
        t.setStyle(_table_style())
        story.append(t)

    for title, items in (("잘한 점", r.strengths), ("보완할 점", r.weaknesses), ("가정에서 도와주실 점", r.study_advice)):
        if items:
            story.append(_p(title, st["h2"]))
            story += [_p(f"• {x}", st["base"]) for x in items]

    if rec.wrong:
        story.append(_p("재시험 안내", st["h2"]))
        story.append(_p(f"틀린 {len(rec.wrong)}문항(번호: {', '.join(q.number for q in rec.wrong)})으로 "
                        "재시험을 볼 예정입니다.", st["base"]))

    if past:
        story.append(_p("최근 시험 기록", st["h2"]))
        rows = [[_p(h, st["cell"]) for h in ("날짜", "시험", "점수(100점 환산)")]]
        for d, name, p in past[:8]:
            rows.append([_p(d, st["cell"]), _p(name, st["cell"]), _p(f"{p:.0f}", st["cell"])])
        t = Table(rows, colWidths=[30 * mm, 110 * mm, 34 * mm])
        t.setStyle(_table_style())
        story.append(t)

    doc.build(story)
    return out


# ---------------------------------------------------------------- 카톡 메시지
def greeting(student: str, parent: str) -> str:
    """보호자 칸 → 인사말 호칭. '보호자'·빈칸 → 학생 학부모님, 'OO맘' → 학생 어머님, 'OO파' → 학생 아버님."""
    p = (parent or "").strip()
    if not p or p in ("보호자", "학부모"):
        return f"{student} 학부모님"
    if p.endswith(("맘", "엄마", "어머니", "모")):
        return f"{student} 어머님"
    if p.endswith(("파", "아빠", "아버지", "부")):
        return f"{student} 아버님"
    return f"{p}님"


def kakao_message(rec: Record, parent: str = "", academy: str = "", teacher: str = "") -> str:
    r = rec.result
    pct = 100 * r.total_score / r.max_score if r.max_score else 0
    who = greeting(rec.meta.student, parent)
    lines = [
        f"안녕하세요, {who}." + (f" {academy}" if academy else "") + (f" {teacher}입니다." if teacher else ""),
        "",
        f"[{rec.meta.date}] {r.exam_title or rec.meta.exam_name} 결과 안내드립니다.",
        f"■ 점수: {r.total_score:g} / {r.max_score:g} ({round(pct, 1):g}점)",
    ]
    if rec.wrong:
        lines.append(f"■ 틀린 문항: {', '.join(q.number for q in rec.wrong)}번 → 재시험 예정")
    lines += ["", r.parent_summary]
    if r.study_advice:
        lines += ["", "■ 가정에서 도와주실 점"] + [f"- {x}" for x in r.study_advice[:3]]
    lines += ["", "자세한 내용은 첨부한 보고서를 확인해 주세요. 감사합니다."]
    return "\n".join(lines)
