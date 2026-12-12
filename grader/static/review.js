/* 선생님 검토: Claude 가 '확인 필요'로 둔 문항을 사진과 나란히 보고 고친다 → 보고서·재시험지 다시 만들기 */
"use strict";

const RESULTS = [["정답", "O", "1"], ["오답", "X", "2"], ["부분정답", "△", "3"], ["무응답", "-", "4"], ["판독불가", "?", "5"]];
const ERROR_TYPES = ["계산실수", "개념부족", "문제이해", "조건누락", "표기·단위", "무응답", "판독불가"];
const baseName = (p) => String(p || "").split(/[\\/]/).pop();

// ------------------------------------------------------------------ 상단 '검토' 버튼 숫자
async function loadReviewCount() {
  const list = await api("GET", "/review/pending").catch(() => null);
  if (!list) return;
  S.reviewPending = list;
  const b = $('.topbar [data-act="review"]');
  if (!b) return;
  b.querySelector(".cnt")?.remove();
  if (list.length) b.append(h("span", { class: "cnt", title: "검토가 남은 채점 기록" }, String(list.length)));
}

// ------------------------------------------------------------------ 검토 목록 (모든 학생)
ACTIONS.review = () => openTab("review", "검토", "검토할 기록", (t) => {
  const tbody = h("tbody");
  t.pane.append(
    h("div", { class: "toolbar" }, h("b", {}, "검토가 남은 채점 기록"),
      h("button", { onclick: () => t.refresh() }, "새로 고침"), h("span", { class: "spacer" }),
      h("span", { class: "muted small" }, "Claude 가 '확인 필요'로 둔 문항, 고친 뒤 보고서를 다시 만들지 않은 기록")),
    h("div", { class: "scroll" }, h("table", { class: "grid" },
      h("thead", {}, h("tr", {}, ["날짜", "학생", "시험", "점수", "확인 필요 문항", "상태", "카톡", ""].map((x) => h("th", {}, x)))), tbody)));
  t.refresh = async () => {
    await loadReviewCount();
    const rows = S.reviewPending || [];
    tbody.replaceChildren(...rows.map((r) => h("tr", { class: "click", ondblclick: () => openReviewTab(r.folder) },
      h("td", { class: "c" }, r.date), h("td", {}, h("b", {}, r.student)), h("td", { style: "min-width:200px" }, r.title),
      h("td", { class: "num" }, r.score),
      h("td", {}, r.review.length ? h("span", { class: "badge warn" }, r.review.join(", ")) : h("span", { class: "muted" }, "없음")),
      h("td", { class: "c" }, r.stale ? h("span", { class: "badge warn" }, "결과물 다시 만들기 필요") : ""),
      h("td", { class: "c" }, r.kakao_sent ? h("span", { class: "badge ok" }, "보냄") : h("span", { class: "badge" }, "안 보냄")),
      h("td", { class: "c" }, h("button", { class: "primary", onclick: () => openReviewTab(r.folder) }, "검토하기")))));
    if (!rows.length) tbody.append(h("tr", {}, h("td", { colspan: 8, class: "muted" }, "검토할 기록이 없습니다. 👍")));
  };
  t.onShow = () => t.refresh();
  t.refresh();
});

// ------------------------------------------------------------------ 기록 1건 검토
function openReviewTab(folder) {
  return openTab("rv:" + folder, "검토", baseName(folder), (t) => {
    let rec = null, sum = null, cur = null, filter = "review", photoIdx = 0, view = "photo";
    const bar = h("div", { class: "toolbar" });
    const listEl = h("div", { class: "rv-list" });
    const viewEl = h("div", { class: "rv-view" });
    const formEl = h("div", { class: "rv-form" });
    t.pane.append(bar, h("div", { class: "rv-grid" }, listEl, viewEl, formEl));

    const qs_ = () => rec.result.questions;
    const pending = (q) => q.needs_review && !q.teacher_checked;
    const shown = () => qs_().filter((q) => filter === "all" || (filter === "wrong" ? q.result !== "정답" || pending(q) : q.needs_review));

    async function load() {
      const r = await api("GET", "/record?" + qs({ folder }));
      rec = r.record; sum = r.summary;
      setTabTitle(t, `${rec.meta.student} 검토`);
      if (cur !== "report" && !qs_().some((q) => q.number === cur)) cur = (qs_().find(pending) || shown()[0] || qs_()[0])?.number ?? "report";
      if (!shown().length && filter === "review") filter = "wrong";
      render();
    }
    t.refresh = load;

    function render() { renderBar(); renderList(); renderView(); renderForm(); }

    function renderBar() {
      const m = rec.meta, r = rec.result;
      const left = qs_().filter(pending).length, flagged = qs_().filter((q) => q.needs_review).length;
      const sel = h("select", { title: "왼쪽 목록에 보일 문항" },
        [["review", "확인 필요 문항"], ["wrong", "틀린·확인 필요 문항"], ["all", "전체 문항"]].map(([v, l]) => h("option", { value: v, selected: v === filter }, l)));
      sel.addEventListener("change", () => { filter = sel.value; renderList(); });
      fill(bar,
        h("b", {}, `${m.student} · ${r.exam_title || m.exam_name}`), h("span", { class: "badge" }, m.date),
        h("span", { class: "badge" }, `${r.total_score} / ${r.max_score}`),
        flagged ? h("span", { class: "badge " + (left ? "warn" : "ok") }, left ? `확인 남음 ${left} / ${flagged}` : `확인 ${flagged}개 끝`) : null,
        m.reviewed_at && !m.outputs_stale ? h("span", { class: "badge ok" }, "검토 완료 " + m.reviewed_at.slice(5)) : null,
        m.outputs_stale ? h("span", { class: "badge warn", title: "고친 내용이 보고서·재시험지·카톡 메시지에 아직 반영되지 않았습니다" }, "결과물 다시 만들기 필요") : null,
        h("span", { class: "sep" }), h("label", {}, "보기"), sel,
        h("span", { class: "spacer" }),
        h("button", { title: "고친 결과에 맞춰 학부모 요약·잘한 점·보완할 점을 Claude 가 다시 씁니다", onclick: askRewrite }, "💬 보고서 글 다시 쓰기"),
        h("button", { onclick: () => openRecordTab(folder) }, "기록 보기"),
        h("button", { class: "primary", title: "남은 확인 필요 문항을 '확인함'으로 두고 보고서·재시험지·카톡 메시지를 다시 만듭니다", onclick: finish }, "✔ 검토 끝 · 결과물 만들기"));
    }

    function renderList() {
      const items = shown().map((q) => {
        const [mk, cls] = MARK[q.result] || ["", ""];
        return h("div", { class: "rv-item" + (q.number === cur ? " sel" : "") + (pending(q) ? " pend" : ""), onclick: () => go(q.number), title: q.review_reason || q.topic },
          h("span", { class: "n" }, q.number), h("span", { class: "mark " + cls }, mk),
          h("span", { class: "t" }, q.topic || q.kind),
          pending(q) ? h("span", { class: "badge warn" }, "확인") : q.teacher_checked ? h("span", { class: "badge ok" }, "✔") : null);
      });
      fill(listEl,
        items.length ? items : h("div", { class: "muted small", style: "padding:8px" }, "해당 문항이 없습니다."),
        h("div", { class: "rv-item rv-report" + (cur === "report" ? " sel" : ""), onclick: () => go("report") }, "📝 보고서 글 고치기"),
        h("div", { class: "muted small", style: "padding:8px;line-height:1.6" }, "단축키 (입력칸 밖): 1 정답 · 2 오답 · 3 부분 · 4 무응답 · 5 판독불가 · Enter 확인→다음 · ↑↓ 이동"));
    }

    function photosFor(q) {
      const ps = rec.meta.photos || [];
      const want = q && (q.answer_photo || q.source_file);
      const i = want ? ps.findIndex((p) => baseName(p) === want) : -1;
      return i >= 0 ? i : Math.min(photoIdx, Math.max(ps.length - 1, 0));
    }

    function renderView() {
      const q = qs_().find((x) => x.number === cur);
      const ps = rec.meta.photos || [];
      const hasSrc = q && q.source_file;
      if (view === "figure" && !hasSrc) view = "photo";
      const tabs = h("div", { class: "rv-tabs" },
        h("button", { class: view === "photo" ? "on" : "", onclick: () => { view = "photo"; renderView(); } }, "답안 사진"),
        hasSrc ? h("button", { class: view === "figure" ? "on" : "", title: `${q.source_file} ${q.source_page || ""}쪽` + (q.figure_box?.length ? " (문제 영역)" : ""),
          onclick: () => { view = "figure"; renderView(); } }, q.figure_box?.length ? "문제 영역 (재시험지에 들어감)" : "문제 출처") : null,
        h("span", { class: "spacer" }),
        view === "photo" && ps.length ? h("span", { class: "muted small" }, `${photoIdx + 1} / ${ps.length} · 클릭: 크게`) : null);
      let body;
      if (view === "figure") {
        body = h("div", { class: "rv-img" }, h("img", { src: "/api/record/figure?" + qs({ folder, number: q.number, _: Date.now() }),
          onerror: (e) => e.target.replaceWith(h("div", { class: "muted", style: "padding:20px" }, "문제 출처 파일을 찾지 못했습니다.")) }));
      } else if (!ps.length) {
        body = h("div", { class: "muted", style: "padding:20px" }, "답안 사진이 없습니다.");
      } else {
        const img = h("img", { src: "/api/thumb?" + qs({ path: ps[photoIdx], side: 1600 }) });
        const wrap = h("div", { class: "rv-img", onclick: () => wrap.classList.toggle("zoom") }, img);
        body = h("div", { class: "rv-photo" }, wrap,
          ps.length > 1 ? h("div", { class: "rv-strip" }, ps.map((p, i) => h("img", { class: i === photoIdx ? "on" : "", title: baseName(p),
            src: "/api/thumb?" + qs({ path: p, side: 160 }), onclick: () => { photoIdx = i; renderView(); } }))) : null);
      }
      fill(viewEl, tabs, body);
    }

    function field(label, el, hint) { return h("label", { class: "rv-field" }, h("span", { class: "l" }, label), el, hint ? h("span", { class: "muted small" }, hint) : null); }

    function renderForm() {
      if (cur === "report") return renderReportForm();
      const q = qs_().find((x) => x.number === cur);
      if (!q) return fill(formEl, h("div", { class: "muted" }, "문항을 고르세요."));
      const v = { result: q.result };
      const score = h("input", { type: "number", step: "0.5", min: 0, max: q.max_score, value: q.score, style: "width:80px" });
      const resBtns = h("div", { class: "rv-seg" }, RESULTS.map(([r, mk, key]) => h("button", { "data-r": r, class: r === q.result ? "on" : "", title: `${r} (${key})`,
        onclick: () => setResult(r) }, `${mk} ${r}`)));
      function setResult(r) {
        v.result = r;
        resBtns.querySelectorAll("button").forEach((b) => b.classList.toggle("on", b.dataset.r === r));
        score.value = r === "정답" ? q.max_score : r === "부분정답" ? (q.score > 0 && q.score < q.max_score ? q.score : q.max_score / 2) : 0;
        if (r === "정답") err.value = "";
        else if ((r === "무응답" || r === "판독불가") && !err.value) err.value = r;
      }
      const sa = h("input", { value: q.student_answer }), ca = h("input", { value: q.correct_answer });
      const err = h("select", {}, h("option", { value: "" }, "(없음)"), ERROR_TYPES.map((e) => h("option", { value: e, selected: e === q.error_type }, e)));
      const topic = h("input", { value: q.topic });
      const fb = h("textarea", { rows: 3 }, q.feedback);
      const qt = h("textarea", { rows: 5, class: "rv-qt" }, q.question_text);
      formEl._setResult = setResult;
      const collect = () => {
        const c = { result: v.result, score: Number(score.value), student_answer: sa.value, correct_answer: ca.value,
          error_type: v.result === "정답" ? "" : err.value, topic: topic.value, feedback: fb.value, question_text: qt.value };
        return Object.fromEntries(Object.entries(c).filter(([k, x]) => x !== q[k]));
      };
      formEl._collect = collect;
      fill(formEl,
        h("div", { class: "rv-head" }, h("b", { style: "font-size:16px" }, `${q.number}번`), h("span", { class: "badge" }, q.kind),
          h("span", { class: "muted small" }, `배점 ${q.max_score}`), q.has_figure ? h("span", { class: "badge" }, "그림 있음") : null,
          q.teacher_checked ? h("span", { class: "badge ok" }, "확인함") : null),
        q.needs_review ? h("div", { class: "rv-why" + (pending(q) ? "" : " done") }, "⚠ Claude 가 확인을 부탁한 까닭: ", h("b", {}, q.review_reason || "(까닭 없음 — 글씨·채점이 애매함)")) : null,
        field("결과", resBtns),
        h("div", { class: "rv-row" }, field("점수", h("span", {}, score, ` / ${q.max_score}`)), field("틀린 원인", err)),
        h("div", { class: "rv-row" }, field("학생 답", sa), field("정답", ca)),
        field("코멘트 (보고서에 나감)", fb),
        field("단원·유형", topic),
        h("details", {}, h("summary", { class: "muted small" }, "문제 원문 (재시험지에 그대로 인쇄됨)"), qt),
        h("div", { class: "rv-actions" },
          h("button", { onclick: () => save(false) }, "저장"),
          h("button", { class: "primary", onclick: () => save(true) }, "✔ 확인 → 다음 (Enter)")),
        editsFor(q.number));
    }

    function editsFor(num) {
      const es = (rec.meta.edits || []).filter((e) => e.number === num);
      if (!es.length) return null;
      const show = (x) => Array.isArray(x) ? x.join(", ") : String(x ?? "");
      return h("details", { class: "rv-edits" }, h("summary", { class: "muted small" }, `고친 이력 ${es.length}건`),
        h("ul", { class: "plain small" }, es.map((e) => h("li", {}, `${e.at} · ${e.field}: `, h("s", { class: "muted" }, show(e.before).slice(0, 60)), " → ", show(e.after).slice(0, 60)))));
    }

    function renderReportForm() {
      const r = rec.result;
      const ps = h("textarea", { rows: 6 }, r.parent_summary);
      const lines = (xs) => (xs || []).join("\n");
      const st = h("textarea", { rows: 3 }, lines(r.strengths)), wk = h("textarea", { rows: 3 }, lines(r.weaknesses)),
        ad = h("textarea", { rows: 3 }, lines(r.study_advice));
      formEl._collect = null;
      fill(formEl,
        h("div", { class: "rv-head" }, h("b", { style: "font-size:16px" }, "보고서 글"), h("span", { class: "muted small" }, "학부모님께 그대로 나갑니다. 한 줄에 한 가지씩.")),
        r.teacher_notes?.length ? h("div", { class: "rv-why done" }, h("b", {}, "선생님 확인 사항"), h("ul", { class: "plain small" }, r.teacher_notes.map((x) => h("li", {}, x)))) : null,
        field("학부모 요약 (카톡·보고서 '선생님 한마디')", ps),
        field("잘한 점", st), field("보완할 점", wk), field("가정에서 도와주실 점", ad),
        h("div", { class: "rv-actions" },
          h("button", { onclick: askRewrite }, "💬 Claude 에게 다시 쓰게 하기"),
          h("button", { class: "primary", onclick: () => safe(async () => {
            const rr = await api("POST", "/record/text", { folder, changes: { parent_summary: ps.value, strengths: st.value, weaknesses: wk.value, study_advice: ad.value } });
            rec = rr.record; sum = rr.summary; toast("보고서 글을 저장했습니다. '검토 끝' 을 누르면 보고서에 반영됩니다.", "ok"); renderBar();
          }) }, "저장")),
        editsFor(""));
    }

    function go(num) {
      const c = formEl._collect?.();
      if (c && Object.keys(c).length && !confirm("이 문항에서 고친 내용을 저장하지 않고 넘어갈까요?")) return;
      cur = num;
      const q = qs_().find((x) => x.number === num);
      if (q) photoIdx = photosFor(q);
      view = "photo";
      renderList(); renderView(); renderForm();
    }

    async function save(confirmNext) {
      const q = qs_().find((x) => x.number === cur);
      const changes = formEl._collect?.() || {};
      if (confirmNext) changes.teacher_checked = true;
      if (!Object.keys(changes).length) { if (confirmNext) next(); return; }
      const r = await safe(() => api("POST", "/record/question", { folder, number: q.number, changes }));
      if (!r) return;
      rec = r.record; sum = r.summary;
      renderBar();
      if (confirmNext) next(); else { renderList(); renderForm(); toast(`${q.number}번을 저장했습니다.`, "ok"); }
      loadReviewCount();
    }

    function next() {
      const list = shown();
      const i = list.findIndex((x) => x.number === cur);
      const after = list.slice(i + 1).find(pending) || list.find(pending) || list[i + 1];
      if (after) go(after.number);
      else { renderList(); renderForm(); toast("확인할 문항을 모두 봤습니다. '✔ 검토 끝' 을 누르면 보고서·재시험지를 다시 만듭니다.", "ok"); }
    }

    async function finish() {
      const c = formEl._collect?.();
      if (c && Object.keys(c).length && !(await confirmBox("지금 문항에서 고친 내용이 저장되지 않았습니다. 저장하지 않고 끝낼까요?", "끝내기"))) return;
      const left = qs_().filter(pending).map((q) => q.number);
      if (left.length && !(await confirmBox(`아직 확인하지 않은 문항이 있습니다: ${left.join(", ")}번\n지금 채점 그대로 '확인함' 으로 두고 끝낼까요?`, "확인함으로 끝내기"))) return;
      toast("보고서·재시험지를 다시 만드는 중…");
      const r = await safe(() => api("POST", "/record/finish", { folder }));
      if (!r) return;
      toast("검토를 마쳤습니다. 보고서·재시험지·카톡 메시지를 다시 만들었습니다.", "ok");
      await load(); loadReviewCount(); refreshTabs("결과"); refreshTabs("기록"); refreshTabs("검토", "review");
    }

    function askRewrite() {
      clAsk([`채점 기록 폴더: ${folder}`,
        "선생님이 검토 화면에서 채점을 고쳤습니다. get_record 로 지금 결과(문항별 결과·점수·코멘트·틀린 원인·고친 이력)를 읽고,",
        "그 결과에 맞게 parent_summary·strengths·weaknesses·study_advice 를 다시 써서 update_report_text 로 저장해 주세요.",
        "문항 결과·점수는 바꾸지 마세요. 기록에 없는 내용은 쓰지 말고, 근거가 된 문항 번호·단원을 구체적으로 드세요."].join("\n"));
    }

    t.onKey = (e) => {
      if (/^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) || e.ctrlKey || e.altKey) return;
      const r = RESULTS.find((x) => x[2] === e.key);
      if (r && formEl._setResult && cur !== "report") { e.preventDefault(); formEl._setResult(r[0]); }
      else if (e.key === "Enter" && cur !== "report" && e.target.tagName !== "BUTTON" && e.target.tagName !== "SUMMARY") { e.preventDefault(); save(true); }
      else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        const list = shown(), i = list.findIndex((x) => x.number === cur);
        const n = list[i + (e.key === "ArrowDown" ? 1 : -1)];
        if (n) { e.preventDefault(); go(n.number); }
      }
    };
    t.isDirty = () => { const c = formEl._collect?.(); return !!(c && Object.keys(c).length); };
    load();
  });
}

document.addEventListener("keydown", (e) => {
  if ($("#modal-root").children.length) return;
  const t = currentTab();
  if (t?.kind === "검토" && t.onKey) t.onKey(e);
});
window.addEventListener("load", () => setTimeout(loadReviewCount, 500));
