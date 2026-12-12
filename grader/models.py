"""채점 결과 데이터 구조 (채점결과.json 형식)."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Kind = Literal["객관식", "단답형", "서술형"]
Outcome = Literal["정답", "오답", "부분정답", "무응답", "판독불가"]
# 틀린 원인 (정답이면 빈 문자열). 보고서의 '틀린 원인' 표와 이후 약점 분석에 쓴다.
ERROR_TYPES = ["계산실수", "개념부족", "문제이해", "조건누락", "표기·단위", "무응답", "판독불가"]


class Question(BaseModel):
    number: str = Field(description="문제 번호 (문제지에 적힌 그대로, 예: '3', '5-2')")
    kind: Kind
    topic: str = Field(description="단원/유형 (예: 분수의 덧셈)")
    question_text: str = Field(description="문제지 원문 그대로. 객관식이면 보기 ①~⑤ 포함")
    has_figure: bool = Field(description="그림·도표·그래프가 있어야 풀 수 있는 문제면 true")
    source_file: str = Field(description="문제가 있는 문제지 파일 이름 (모르면 빈 문자열)")
    source_page: int = Field(description="문제가 있는 쪽 번호(1부터). 모르면 0")
    correct_answer: str
    student_answer: str = Field(description="학생이 쓴 답 그대로. 서술형은 풀이 요약")
    score: float
    max_score: float
    result: Outcome
    feedback: str = Field(description="틀린 이유나 칭찬을 한두 문장으로")
    needs_review: bool = Field(description="글씨 판독이 불확실하거나 채점 판단이 애매하면 true")
    review_reason: str = Field("", description="needs_review 인 까닭 한 줄 (예: '7과 1이 헷갈림')")
    error_type: str = Field("", description="틀린 원인: " + "|".join(ERROR_TYPES) + ". 정답이면 빈 문자열")
    answer_photo: str = Field("", description="학생 답이 보이는 사진 파일 이름 (검토 화면에 띄움)")
    figure_box: list[float] = Field(default_factory=list, description=(
        "source_file 의 source_page 에서 이 문제(그림 포함) 영역 [왼쪽, 위, 오른쪽, 아래] — 0~1 비율. "
        "재시험지에 이 영역을 잘라 넣는다. 모르면 빈 목록"))
    teacher_checked: bool = Field(False, description="선생님이 검토 화면에서 확인함 (Claude 는 쓰지 않음)")


class GradingResult(BaseModel):
    exam_title: str
    total_score: float
    max_score: float
    questions: list[Question]
    strengths: list[str]
    weaknesses: list[str]
    study_advice: list[str]
    teacher_notes: list[str] = Field(description="선생님이 직접 확인해야 할 사항")
    parent_summary: str = Field(description="학부모에게 보낼 요약 (3~5문장, 존댓말)")


class RecordMeta(BaseModel):
    """기록 폴더의 메타 정보 (채점결과.json 의 일부로 저장)."""
    student: str
    date: str
    exam_name: str
    exam_folder: str
    guide: str
    photos: list[str]
    engine: str = "claude-code"
    model: str = ""
    kakao_sent: bool = False
    kakao_sent_at: str = ""
    reviewed_at: str = ""            # 선생님 검토 완료 시각
    outputs_stale: bool = False      # 검토로 고친 뒤 보고서·재시험지를 아직 다시 만들지 않음
    edits: list[dict] = Field(default_factory=list)   # 고친 이력 [{at, number, field, before, after}]


class Record(BaseModel):
    meta: RecordMeta
    result: GradingResult

    @property
    def wrong(self) -> list[Question]:
        return [q for q in self.result.questions if q.result != "정답"]

    @property
    def pending_review(self) -> list[Question]:
        return [q for q in self.result.questions if q.needs_review and not q.teacher_checked]
