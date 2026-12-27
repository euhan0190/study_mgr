/* 탭 화면: 채점 · 결과 · 기록 · 지침 · 문제은행 · 학생 정보 · 설정 */
"use strict";

const MARK = { "정답": ["O", "o"], "오답": ["X", "x"], "부분정답": ["△", "p"], "무응답": ["-", "x"], "판독불가": ["?", "p"] };
/** replaceChildren + 배열 펼치기 + null 빼기 */
const fill = (el, ...xs) => el.replaceChildren(...xs.flat(2).filter((x) => x != null && x !== false));
const pct = (v) => (v == null ? "-" : Math.round(v * 10) / 10 + "");

// ================================================================== 채점
ACTIONS.grade = () => {
  if (!S.student) return toast("왼쪽에서 학생을 고르세요.");
  openGradeTab(S.student);
};
function openGradeTab(student) {
  return openTab("grade:" + student, "채점", student, (t) => {
    t.student = student;
    const hint = h("input", { type: "search", placeholder: "🔍 예) 2023 해법수학 — 낱말 모두 포함", style: "width:280px" });
    const note = h("textarea", { rows: 2, placeholder: "Claude 에게 덧붙일 말 (선택) 예) 5번은 부분점수 주지 마세요", style: "width:100%;resize:vertical" });
    const go = h("button", { class: "primary grade-go", onclick: () => start() }, "▶ Claude 로 채점");
    const thumbs = h("div", { class: "thumbs" });
    const info = h("div", { class: "muted small" });
    const chosen = h("span", { class: "exam-chosen" });
    const pickList = h("div", { class: "pick-list" });
    let leftPane, splitter;
    const cnt = h("span", { class: "muted small" });
    const dirOf = (fp) => fp.replace(/[\\/][^\\/]*$/, "");
    const tr = makeBankTree({ key: "grader.bank.open.grade", multi: true, picks: S.examFiles || [],
      onPicks: (list) => { S.examFiles = list; S.examFolder = list.length ? dirOf(list[0]) : null; showChosen(); },
      onRender: () => { cnt.textContent = hint.value.trim() ? `찾은 줄 ${tr.shown}개` : `파일 ${tr.total}개`; } });
    function showChosen() {
      const list = S.examFiles || [];
      chosen.replaceChildren(list.length
        ? h("span", { class: "chip", title: list.join("\n") }, h("span", { class: "t" }, `✔ 시험지 파일 ${list.length}개`),
            h("span", { class: "x", title: "모두 풀기 (Claude 가 찾기)", onclick: () => tr.setPicks([]) }, "✕"))
        : h("span", { class: "muted" }, "고르지 않음 → Claude 가 사진을 보고 찾습니다"));
      fill(pickList, list.length ? [
        h("div", { class: "pl-head" }, h("b", {}, `고른 파일 ${list.length}개`),
          h("span", { class: "muted small" }, " — 문제지·답안지·틀린 문제를 뽑을 문제지 등 여러 개 골라도 됩니다"),
          h("span", { class: "spacer" }), h("button", { onclick: () => tr.setPicks([]) }, "모두 풀기")),
        list.map((fp, i) => {
          const rel = tr.relOf(fp) || fp, kind = tr.kindOf(fp);
          return h("div", { class: "pl-row", title: fp, ondblclick: () => openPath(fp) },
            h("span", { class: "n" }, i + 1 + "."),
            kind ? h("span", { class: "kind " + (kind === "답안" ? "ans" : "prob") }, kind) : null,
            h("span", { class: "t" }, rel.split("/").slice(-2).join(" / ")),
            h("span", { class: "x", title: "풀기", onclick: () => tr.setPicks(list.filter((x) => x !== fp)) }, "✕"));
        })] : []);
      pickList.hidden = !list.length;
    }
    t.pane.append(
      h("div", { class: "toolbar" }, h("b", {}, student), h("span", { class: "sep" }),
        h("label", {}, "지침"), h("b", { class: "g-name" }), h("span", { class: "sep" }),
        h("label", {}, "시험"), chosen,
        h("span", { class: "spacer" }), go),
      h("div", { class: "split2" },
        leftPane = h("div", { class: "scroll grade-left" }, h("h3", {}, "답안 사진 ", info), thumbs,
          h("h3", {}, "덧붙일 말"), note),
        splitter = h("div", { class: "splitter", title: "끌어서 넓이 조절 · 두 번 클릭: 처음 넓이" }),
        h("div", { class: "grade-bank", style: "flex:1" },
          h("div", { class: "toolbar sub" }, h("b", {}, "시험 고르기"), hint,
            h("button", { title: "모두 펼치기", onclick: () => tr.expandAll() }, "⊞"),
            h("button", { title: "모두 접기", onclick: () => tr.collapseAll() }, "⊟"),
            h("button", { title: "문제은행 다시 읽기", onclick: () => tr.load(true) }, "↻"), cnt),
          pickList,
          h("div", { class: "scroll tree-wrap" }, tr.el))));
    // 사진 | 시험 고르기 사이 경계를 마우스로 끌어 넓이 조절 (넓이는 기억)
    const SPLIT_KEY = "grader.grade.split";
    const setLeft = (px) => { leftPane.style.flex = `0 0 ${Math.round(px)}px`; };
    setLeft(Number(localStorage.getItem(SPLIT_KEY)) || 440);
    splitter.addEventListener("mousedown", (e) => {
      e.preventDefault();
      const box = splitter.parentElement.getBoundingClientRect();
      splitter.classList.add("drag"); document.body.classList.add("resizing");
      const move = (ev) => setLeft(Math.min(Math.max(ev.clientX - box.left, 200), box.width - 260));
      const up = () => {
        document.removeEventListener("mousemove", move); document.removeEventListener("mouseup", up);
        splitter.classList.remove("drag"); document.body.classList.remove("resizing");
        localStorage.setItem(SPLIT_KEY, String(leftPane.getBoundingClientRect().width));
      };
      document.addEventListener("mousemove", move); document.addEventListener("mouseup", up);
    });
    splitter.addEventListener("dblclick", () => { localStorage.removeItem(SPLIT_KEY); setLeft(440); });
    let ft;
    hint.addEventListener("input", () => { clearTimeout(ft); ft = setTimeout(() => tr.setQuery(hint.value), 150); });
    hint.addEventListener("keydown", (e) => { if (e.key === "Escape") { hint.value = ""; tr.setQuery(""); } });
    t.refresh = async () => {
      t.pane.querySelector(".g-name").textContent = S.guide || "(지침 없음)";
      thumbs.replaceChildren();
      const sub = (S.submissions || []).find((x) => x.folder === S.photoFolder);
      if (S.student !== student || !sub) {
        info.textContent = S.student !== student ? "(왼쪽에서 이 학생을 고르면 사진이 보입니다)" : "제출 사진이 없습니다. 제출함 폴더에 사진을 넣으세요.";
        go.disabled = true;
        return;
      }
      go.disabled = false;
      info.textContent = `${sub.name} · ${sub.photos.length}장 · ${sub.folder}`;
      const caps = {};
      for (const p of sub.photos) {
        const name = p.split(/[\\/]/).pop();
        caps[name] = h("figcaption", {}, name);
        thumbs.append(h("figure", { onclick: () => viewImage(p, name) },
          h("img", { src: "/api/thumb?" + qs({ path: p }), loading: "lazy" }), caps[name]));
      }
      // 출력물 QR: 학습관리에서 출력한 문제지면 어느 교재 몇 쪽인지 바로 안다
      const folder = sub.folder, seq = (t.qrSeq = (t.qrSeq || 0) + 1);
      api("GET", "/photos/codes?" + qs({ folder })).then((r) => {
        if (S.photoFolder !== folder || seq !== t.qrSeq) return;     // 그새 다시 그렸으면 이 결과는 버린다
        for (const it of r.photos) for (const c of it.codes)
          caps[it.photo]?.append(h("span", { class: "badge ok", style: "margin-left:4px", title: c.file || "문제은행에서 파일을 찾지 못함" }, `QR ${c.page}쪽`));
        const fs = r.files.filter((f) => f.found);
        if (fs.length) info.append(h("div", { class: "qr-found" }, "📎 출력물 QR: ",
          fs.map((f) => h("span", { title: f.file }, h("b", {}, f.name), f.problems?.length ? ` 문제 ${f.problems.map((x) => x.no || `(${x.page}쪽)`).join(", ")} ` : ` ${f.pages.join(", ")}쪽 `)),
          h("span", { class: "muted" }, "— Claude 가 이 파일·쪽으로 채점합니다")));
        const who = [...new Set(r.files.flatMap((f) => f.students || []))];
        if (who.length) info.append(h("div", { class: who.some((w) => w !== student) ? "qr-warn" : "qr-found" },
          "👤 출력할 때 정한 학생: ", h("b", {}, who.join(", ")),
          who.some((w) => w !== student) ? ` — 지금 고른 학생(${student})과 다릅니다. Claude 가 채점 전에 확인합니다.` : ""));
        else if (!r.decoder) info.append(h("div", { class: "muted small" }, "(QR 읽기 모듈이 없어 출력물 QR 을 읽지 않았습니다)"));
      }).catch(() => {});
    };
    t.onShow = () => t.refresh();
    async function start() {
      if (!S.guide) return toast("지침을 고르세요.", "err");
      const sub = (S.submissions || []).find((x) => x.folder === S.photoFolder);
      if (!sub) return toast("제출 사진이 없습니다.", "err");
      const lines = [`${student} 학생 답안을 '${S.guide}' 지침으로 채점해 주세요.`,
        `사진 폴더: ${sub.folder} (${sub.photos.length}장)`,
      ];
      const files = S.examFiles || [];
      if (files.length) {
        lines.push(`선생님이 고른 시험지 파일 ${files.length}개 (문제지·답안지·틀린 문제를 뽑을 문제지 등 — 각 파일이 무엇인지는 읽어 보고 판단):`);
        files.forEach((fp, i) => { const k = tr.kindOf(fp); lines.push(`  ${i + 1}. ${fp}${k ? ` (이름으로 짐작: ${k})` : ""}`); });
      } else lines.push(hint.value.trim() ? `시험 힌트: ${hint.value.trim()}` : "시험: 사진을 보고 문제은행에서 찾아 주세요.");
      if (note.value.trim()) lines.push("덧붙임: " + note.value.trim());
      clAsk(lines.join("\n"));
    }
    showChosen();
    tr.load().then(showChosen);
    t.refresh();
  });
}

// ================================================================== 결과 (채점 히스토리)
ACTIONS.history = () => {
  if (!S.student) return toast("왼쪽에서 학생을 고르세요.");
  openHistoryTab(S.student);
};
function openHistoryTab(student) {
  return openTab("hist:" + student, "결과", student, (t) => {
    const period = h("select", {}, ["전체", "1개월", "3개월", "6개월", "1년"].map((p) => h("option", {}, p)));
    const cards = h("div", { class: "cards" });
    const chart = svg("svg", { class: "chart", viewBox: "0 0 800 150", preserveAspectRatio: "none" });
    const tbody = h("tbody");
    t.pane.append(
      h("div", { class: "toolbar" }, h("b", {}, student), h("span", { class: "sep" }), h("label", {}, "기간"), period,
        h("button", { onclick: () => t.refresh() }, "새로 고침"), h("span", { class: "spacer" }),
        h("button", { onclick: () => openGradeTab(student) }, "채점하기")),
      h("div", { class: "scroll" }, cards, chart,
        h("h3", {}, "채점 기록 ", h("span", { class: "muted small" }, "(두 번 클릭: 기록 열기)")),
        h("table", { class: "grid" }, h("thead", {}, h("tr", {}, ["날짜", "시험", "점수", "100점 환산", "틀린 문항", "확인 필요", "카톡", ""].map((x) => h("th", {}, x)))), tbody)));
    period.addEventListener("change", () => t.refresh());
    t.refresh = async () => {
      let rows = await api("GET", `/students/${encodeURIComponent(student)}/history`);
      const days = { "1개월": 31, "3개월": 92, "6개월": 183, "1년": 366 }[period.value];
      if (days) { const c = new Date(Date.now() - days * 864e5).toISOString().slice(0, 10); rows = rows.filter((r) => r.date >= c); }
      const ps = rows.map((r) => r.percent).filter((v) => v != null);
      const avg = ps.length ? ps.reduce((a, b) => a + b, 0) / ps.length : null;
      const unsent = rows.filter((r) => r.kakao_sent === false).length;
      cards.replaceChildren(
        h("div", { class: "card" }, h("div", { class: "v" }, rows.length), h("div", { class: "l" }, "시험 횟수")),
        h("div", { class: "card" }, h("div", { class: "v" }, pct(avg)), h("div", { class: "l" }, "평균 (100점 환산)")),
        h("div", { class: "card" }, h("div", { class: "v" }, ps.length ? pct(ps[0]) : "-"), h("div", { class: "l" }, "최근 점수")),
        h("div", { class: "card" }, h("div", { class: "v" }, unsent), h("div", { class: "l" }, "카톡 안 보낸 기록")));
      drawChart(chart, rows.filter((r) => r.percent != null).slice().reverse());
      tbody.replaceChildren(...rows.map((r) => h("tr", { class: "click", ondblclick: () => openRecordTab(r.folder) },
        h("td", { class: "c" }, r.date), h("td", { style: "min-width:220px" }, r.title || r.exam), h("td", { class: "num" }, r.score),
        h("td", { class: "num" }, pct(r.percent)), h("td", {}, (r.wrong || []).join(", ") || (r.error ? "기록 오류" : "없음")),
        h("td", { class: "c" }, (r.review || []).length ? h("span", { class: "badge warn click", title: "검토하기", onclick: () => openReviewTab(r.folder) }, r.review.join(", "))
          : r.stale ? h("span", { class: "badge warn", title: "고친 뒤 결과물을 다시 만들지 않음" }, "다시 만들기") : r.reviewed_at ? h("span", { class: "badge ok" }, "검토 ✔") : ""),
        h("td", { class: "c" }, r.kakao_sent ? h("span", { class: "badge ok" }, "보냄 " + (r.kakao_sent_at || "").slice(5)) : h("span", { class: "badge" }, "안 보냄")),
        h("td", { class: "c" }, h("button", { onclick: () => openRecordTab(r.folder) }, "열기"),
          r.files.report ? h("button", { onclick: () => api("POST", "/record/open", { folder: r.folder, file: "report" }) }, "보고서") : null))));
      if (!rows.length) tbody.append(h("tr", {}, h("td", { colspan: 8, class: "muted" }, "채점 기록이 없습니다.")));
    };
    t.onShow = () => t.refresh();
    t.refresh();
  });
}
function drawChart(el, rows) {
  el.replaceChildren();
  const W = 800, H = 150, L = 34, R = 16, T = 18, B = 24;
  for (const v of [0, 50, 100]) {
    const y = H - B - (H - T - B) * v / 100;
    el.append(svg("line", { class: "grid", x1: L, x2: W - R, y1: y, y2: y }));
    const tx = svg("text", { x: L - 6, y: y + 3, "text-anchor": "end" }); tx.textContent = v; el.append(tx);
  }
  const ttl = svg("text", { x: L, y: 12 }); ttl.textContent = "점수 추이 (100점 환산)"; el.append(ttl);
  if (!rows.length) return;
  const step = rows.length > 1 ? (W - L - R) / (rows.length - 1) : 0;
  const pts = rows.map((r, i) => [rows.length > 1 ? L + i * step : (L + W - R) / 2, H - B - (H - T - B) * r.percent / 100]);
  if (pts.length > 1) el.append(svg("polyline", { class: "line", points: pts.map((p) => p.join(",")).join(" ") }));
  pts.forEach(([x, y], i) => {
    el.append(svg("circle", { class: "dot", cx: x, cy: y, r: 3.5 }));
    const v = svg("text", { class: "val", x, y: y - 7, "text-anchor": "middle" }); v.textContent = Math.round(rows[i].percent); el.append(v);
    const d = svg("text", { x, y: H - 8, "text-anchor": "middle" }); d.textContent = rows[i].date.slice(5); el.append(d);
  });
}

// ================================================================== 기록(채점 결과 1건)
function openRecordTab(folder) {
  return openTab("rec:" + folder, "기록", folder.split(/[\\/]/).pop(), (t) => {
    const body = h("div", { class: "scroll" });
    const bar = h("div", { class: "toolbar" });
    t.pane.append(bar, body);
    const open = (file) => safe(() => api("POST", "/record/open", { folder, file }));
    t.refresh = async () => {
      const { summary: s, record: rec } = await api("GET", "/record?" + qs({ folder }));
      const r = rec.result, m = rec.meta;
      setTabTitle(t, `${m.student} ${m.date}`);
      fill(bar,
        h("b", {}, `${m.student} · ${r.exam_title || m.exam_name}`), h("span", { class: "badge" }, m.date),
        h("span", { class: "sep" }),
        h("button", { disabled: !s.files.report, onclick: () => open("report") }, "보고서"),
        h("button", { disabled: !s.files.retest, onclick: () => open("retest") }, "재시험지"),
        h("button", { disabled: !s.files.answer, onclick: () => open("answer") }, "재시험 정답지"),
        h("button", { onclick: () => open("folder") }, "폴더"),
        h("button", { class: s.review.length ? "k-review-btn primary" : "", title: "사진과 나란히 보며 채점을 확인·수정", onclick: () => openReviewTab(folder) },
          s.review.length ? `🔎 검토 (${s.review.length})` : "🔎 검토"),
        h("button", { title: "학생 정보·설정을 바꾼 뒤 다시 만들기", onclick: () => safe(async () => { await api("POST", "/record/rebuild", { folder }); toast("다시 만들었습니다.", "ok"); t.refresh(); }) }, "다시 만들기"),
        h("span", { class: "spacer" }),
        m.kakao_sent ? h("span", { class: "badge ok" }, "카톡 보냄 " + m.kakao_sent_at) : null,
        h("button", { class: "primary", onclick: () => sendKakao(folder, () => t.refresh()) }, "카톡 보내기"),
        h("button", { class: "danger", onclick: async () => {
          if (!(await confirmBox(`이 채점 기록을 삭제할까요?\n${folder}`, "삭제"))) return;
          await safe(async () => { await api("DELETE", "/record?" + qs({ folder })); closeTab(t.id); refreshTabs("결과"); loadStudents(); });
        } }, "삭제"));
      const p = r.max_score ? (100 * r.total_score / r.max_score) : 0;
      const cnt = (k) => r.questions.filter((q) => q.result === k).length;
      fill(body,
        m.outputs_stale ? h("div", { class: "stale-bar" }, "⚠ 검토에서 고친 내용이 보고서·재시험지·카톡 메시지에 아직 반영되지 않았습니다.",
          h("button", { class: "primary", onclick: () => safe(async () => { await api("POST", "/record/finish", { folder }); toast("다시 만들었습니다.", "ok"); t.refresh(); loadReviewCount(); }) }, "검토 끝 · 다시 만들기")) : null,
        m.reviewed_at ? h("div", { class: "muted small", style: "margin-bottom:6px" }, `✔ 선생님 검토 완료 ${m.reviewed_at}` + (m.edits?.length ? ` · 고친 곳 ${m.edits.length}건` : "")) : null,
        h("div", { class: "cards" },
          h("div", { class: "card" }, h("div", { class: "v" }, `${r.total_score} / ${r.max_score}`), h("div", { class: "l" }, `점수 (${pct(p)}점)`)),
          h("div", { class: "card" }, h("div", { class: "v" }, cnt("정답")), h("div", { class: "l" }, "정답")),
          h("div", { class: "card" }, h("div", { class: "v" }, r.questions.length - cnt("정답")), h("div", { class: "l" }, "틀림·부분·무응답")),
          h("div", { class: "card" }, h("div", { class: "v" }, s.review.length), h("div", { class: "l" }, "선생님 확인 필요"))),
        r.teacher_notes.length ? [h("h3", {}, "선생님 확인 사항"), h("ul", { class: "plain" }, r.teacher_notes.map((x) => h("li", {}, x)))] : null,
        h("h3", {}, "문항별 결과"),
        h("table", { class: "grid" },
          h("thead", {}, h("tr", {}, ["번호", "결과", "점수", "유형", "단원", "학생 답", "정답", "틀린 원인", "코멘트"].map((x) => h("th", {}, x)))),
          h("tbody", {}, r.questions.map((q) => {
            const [mk, cls] = MARK[q.result] || ["", ""];
            return h("tr", { class: "click " + (q.result === "정답" ? "" : q.result === "부분정답" ? "part" : "bad"), title: (q.review_reason ? "확인 까닭: " + q.review_reason + "\n\n" : "") + q.question_text,
              ondblclick: () => openReviewTab(folder) },
              h("td", { class: "c" }, q.number), h("td", { class: "c" }, h("span", { class: "mark " + cls }, mk), " ", q.result,
                q.needs_review && !q.teacher_checked ? h("span", { class: "badge warn", style: "margin-left:4px" }, "확인") : null,
                q.teacher_checked ? h("span", { class: "badge ok", style: "margin-left:4px" }, "✔") : null),
              h("td", { class: "num" }, `${q.score}/${q.max_score}`), h("td", { class: "c" }, q.kind), h("td", {}, q.topic),
              h("td", {}, q.student_answer), h("td", {}, q.correct_answer), h("td", { class: "c" }, q.error_type || ""), h("td", {}, q.feedback));
          }))),
        h("h3", {}, "학부모 요약"), h("div", { class: "box" }, r.parent_summary),
        h("div", { class: "cols", style: "display:grid;grid-template-columns:repeat(3,1fr);gap:16px" },
          ...[["잘한 점", r.strengths], ["보완할 점", r.weaknesses], ["가정에서 도와주실 점", r.study_advice]].map(([ti, xs]) =>
            h("div", {}, h("h3", {}, ti), h("ul", { class: "plain" }, xs.map((x) => h("li", {}, x)))))),
        h("h3", {}, "답안 사진"),
        h("div", { class: "thumbs" }, m.photos.map((p) => h("figure", { onclick: () => viewImage(p) },
          h("img", { src: "/api/thumb?" + qs({ path: p }), loading: "lazy" }), h("figcaption", {}, p.split(/[\\/]/).pop())))),
        h("div", { class: "muted small", style: "margin-top:10px" }, `지침: ${m.guide} · 시험 폴더: ${m.exam_folder} · 기록: ${folder}`));
    };
    t.refresh();
  });
}
async function sendKakao(folder, after) {
  const cur = await safe(() => api("GET", "/record?" + qs({ folder })));
  if (!cur) return;
  const s = cur.summary;
  if (s.review.length || s.stale) {
    const why = s.review.length ? `Claude 가 '확인 필요'로 둔 문항이 ${s.review.length}개 남아 있습니다 (${s.review.join(", ")}번).`
      : "검토에서 고친 내용이 보고서·카톡 메시지에 아직 반영되지 않았습니다.";
    const c = await modal("보내기 전에 확인", h("div", { style: "max-width:520px;line-height:1.6" }, why, h("br"), "학부모님께 틀린 점수가 갈 수 있으니 먼저 검토하는 것을 권합니다."),
      [{ label: "취소", value: null }, { label: "그대로 보내기", value: "send" }, { label: "🔎 검토하기", value: "review", class: "primary" }]);
    if (c === "review") { openReviewTab(folder); return; }
    if (c !== "send") return;
  }
  toast("카카오톡 대화창을 여는 중…");
  const r = await safe(() => api("POST", "/record/kakao", { folder }));
  if (!r) return;
  const copied = await copyText(r.message);
  const c = r.chat || {};
  const ok = await modal("카톡 보내기 (반자동)", h("div", { style: "max-width:560px" },
    h("div", { class: "kakao-st " + (c.ok ? (c.warn ? "warn" : "ok") : "err") }, (c.ok ? (c.warn ? "⚠ " : "✔ ") : "✖ ") + (c.message || "")),
    h("ol", { class: "plain" },
      h("li", {}, copied ? "메시지를 클립보드에 복사했습니다." : "아래 메시지를 복사하세요."),
      h("li", {}, c.ok ? "열린 대화창에서 Ctrl+V 로 붙여넣습니다." : "카카오톡에서 학부모님 대화창을 열고 Ctrl+V 로 붙여넣습니다."),
      h("li", {}, "탐색기에 선택된 보고서.pdf 를 대화창으로 끌어다 놓고, 확인한 뒤 직접 보냅니다.")),
    !c.ok ? h("div", { class: "muted small" }, "학생 정보의 '카톡이름' 에 카카오톡 친구 목록에 보이는 이름을 그대로 넣으면 대화창이 바로 열립니다.") : null,
    h("div", { class: "box", style: "max-height:300px;overflow:auto;margin-top:8px" }, r.message)),
    [{ label: "다시 복사", onClick: async () => { await copyText(r.message); toast("복사했습니다.", "ok"); return false; } },
     { label: "닫기", value: false }, { label: "보냈습니다 (기록)", class: "primary", value: true }], { width: "620px" });
  if (ok) { await safe(() => api("POST", "/record/sent", { folder })); toast("카톡 전송을 기록했습니다.", "ok"); refreshTabs("결과"); after?.(); }
}

// ================================================================== 지침
ACTIONS.guides = () => openGuideList();
function openGuideList() {
  return openTab("guides", "지침", "지침 목록", (t) => {
    const tbody = h("tbody");
    t.pane.append(h("div", { class: "toolbar" }, h("b", {}, "채점 지침"),
      h("button", { class: "primary", onclick: () => newGuide() }, "+ 새 지침"),
      h("button", { title: "모든 지침에 함께 적용되는 규칙(정확성·틀린 원인·문제 뽑기·리포트 근거)", onclick: () => openGuideTab("_공통규칙") }, "공통 규칙"),
      h("button", { onclick: () => openPath(S.settings.root + "\\지침") }, "폴더 열기"),
      h("span", { class: "spacer" }), h("span", { class: "muted small" }, "Claude 에게 \"영어 받아쓰기 지침 만들어줘\" 라고 해도 됩니다")),
      h("div", { class: "scroll" }, h("table", { class: "grid" },
        h("thead", {}, h("tr", {}, ["이름", "과목", "문제폴더", ""].map((x) => h("th", {}, x)))), tbody)));
    t.refresh = async () => {
      await loadGuides();
      tbody.replaceChildren(...S.guides.map((g) => h("tr", { class: "click", ondblclick: () => openGuideTab(g.name) },
        h("td", {}, h("b", {}, g.name)), h("td", {}, g.subject), h("td", {}, g.exam),
        h("td", { class: "c" }, h("button", { onclick: () => openGuideTab(g.name) }, "편집"),
          h("button", { onclick: () => copyGuide(g.name) }, "복제"),
          h("button", { class: "danger", onclick: () => delGuide(g.name) }, "삭제")))));
    };
    t.refresh();
  });
}
async function newGuide() {
  const name = await promptBox("새 지침", "지침 이름 (예: 영어_단어시험)");
  if (name) await safe(async () => { const r = await api("POST", "/guides", { name }); refreshTabs("지침"); await loadGuides(); openGuideTab(r.name); });
}
async function copyGuide(src) {
  const name = await promptBox("지침 복제", `'${src}' 를 복제할 이름`, src + "_복사");
  if (name) await safe(async () => { const r = await api("POST", "/guides", { name, copy_from: src }); refreshTabs("지침"); await loadGuides(); openGuideTab(r.name); });
}
async function delGuide(name) {
  if (await confirmBox(`'${name}' 지침을 삭제할까요?`, "삭제"))
    await safe(async () => { await api("DELETE", "/guides/" + encodeURIComponent(name)); refreshTabs("지침"); await loadGuides(); });
}
function openGuideTab(name) {
  return openTab("guide:" + name, "지침", name, (t) => {
    const ed = h("textarea", { class: "editor", spellcheck: "false" });
    const state = h("span", { class: "muted small" });
    const save = async () => safe(async () => { await api("PUT", "/guides/" + encodeURIComponent(name), { text: ed.value }); t.dirty = false; state.textContent = "저장됨"; await loadGuides(); });
    t.pane.append(h("div", { class: "toolbar" }, h("b", {}, name), state,
      h("button", { class: "primary", onclick: save }, "저장 (Ctrl+S)"), h("button", { onclick: () => copyGuide(name) }, "복제"),
      h("span", { class: "spacer" }),
      h("span", { class: "muted small" }, "맨 위 --- 사이: 이름·과목·문제폴더·재시험정답지 / 아래: Claude 에게 그대로 전달되는 채점 규칙")), ed);
    ed.addEventListener("input", () => { t.dirty = true; state.textContent = "● 바뀜"; });
    ed.addEventListener("keydown", (e) => { if (e.ctrlKey && (e.key === "s" || e.key === "S")) { e.preventDefault(); save(); } });
    t.refresh = async () => { if (t.dirty) return; const g = await api("GET", "/guides/" + encodeURIComponent(name)); ed.value = g.text; state.textContent = ""; };
    t.refresh();
  });
}

// ================================================================== 문제은행
// 문제은행 트리 (문제은행 탭 · 채점 탭이 같이 씀). 폴더·파일 한 줄씩, ▸ 펼치기 / ▾ 접기,
// 검색하면 맞는 곳까지 자동으로 펼친다. opts.onPick 이 있으면 시험 폴더(파일이 든 폴더)를 고를 수 있다.
let BANK_CACHE = null;
async function bankData(force) {
  if (!BANK_CACHE || force) BANK_CACHE = await api("GET", "/exams/tree");
  return BANK_CACHE;
}
function makeBankTree(opts = {}) {
  const KEY = opts.key || "grader.bank.open";
  const open = new Set(JSON.parse(localStorage.getItem(KEY) || "[]"));
  const saveOpen = () => localStorage.setItem(KEY, JSON.stringify([...open]));
  let tree = null, sel = "", query = "", picked = opts.picked || "";
  const printBtn = (name, fp) => PRINTABLE.test(name)
    ? h("button", { class: "act", title: "필요한 쪽만 뽑아서 출력 (큰 PDF 를 빨리 프린트)", onclick: (e) => { e.stopPropagation(); openPrintTab(fp); } }, "🖨 일부 출력")
    : null;
  // opts.multi: 파일을 여러 개 고른다(체크). picks = 고른 파일 전체 경로 목록, opts.onPicks(목록) 로 알린다.
  const multi = !!opts.multi;
  let picks = (opts.picks || []).slice();
  const pickKey = (fp) => fp.toLowerCase();
  const isPicked = (fp) => picks.some((x) => pickKey(x) === pickKey(fp));
  function setPicks(list) { picks = list; opts.onPicks?.(picks.slice()); render(); }
  function togglePick(fp) { setPicks(isPicked(fp) ? picks.filter((x) => pickKey(x) !== pickKey(fp)) : [...picks, fp]); }
  const el = h("div", { class: "tree" + (opts.onPick || multi ? " pickable" : "") });
  const full = (path) => tree.root + (path ? "\\" + path.replaceAll("/", "\\") : "");
  const relOf = (fp) => fp && tree && fp.toLowerCase().startsWith(tree.root.toLowerCase() + "\\") ? fp.slice(tree.root.length + 1).replaceAll("\\", "/") : "";
  function walkDirs(fn, d = tree, path = "") { for (const c of d.d) { const p = path ? path + "/" + c.n : c.n; fn(c, p); walkDirs(fn, c, p); } }
  const fmtSize = (n) => n >= 1048576 ? (n / 1048576).toFixed(1) + "MB" : Math.max(1, Math.round(n / 1024)) + "KB";
  const extCls = (name) => { const e = name.split(".").pop().toLowerCase();
    return e === "pdf" ? "pdf" : e.startsWith("hwp") ? "hwp" : e.startsWith("doc") ? "doc" : ["jpg", "jpeg", "png", "webp", "bmp"].includes(e) ? "img" : "etc"; };
  const norm = (x) => x.toLowerCase().replace(/[\s_\-.()\[\]]/g, "");
  function mark(text, words) {
    if (!words.length) return text;
    const out = []; const low = text.toLowerCase(); let i = 0;
    while (i < text.length) {
      let best = -1, w = "";
      for (const x of words) { const j = low.indexOf(x, i); if (j >= 0 && (best < 0 || j < best)) { best = j; w = x; } }
      if (best < 0) { out.push(text.slice(i)); break; }
      out.push(text.slice(i, best), h("mark", {}, text.slice(best, best + w.length))); i = best + w.length;
    }
    return out;
  }
  function pick(path) {
    picked = path ? full(path) : "";
    opts.onPick?.(picked, path);
    render();
  }
  function reveal(rel) {           // 고른 폴더가 보이게 위 폴더들을 펼친다
    const parts = rel.split("/"); for (let i = 1; i < parts.length; i++) open.add(parts.slice(0, i).join("/"));
  }
  let shown = 0;
  function render() {
    if (!tree) return;
    const raw = query.trim().toLowerCase().split(/[\s,+]+/).filter(Boolean);   // 띄어쓰기·쉼표·+ 로 여러 낱말 → 모두 포함
    const words = raw.map(norm).filter(Boolean);
    const hit = (name, path) => { const k = norm(path + "/" + name); return words.every((w) => k.includes(w)); };
    const pickedRel = relOf(picked);
    const rows = []; shown = 0;
    function visit(d, path, depth) {
      const out = [];
      for (const c of d.d) {
        const p = path ? path + "/" + c.n : c.n;
        const sub = visit(c, p, depth + 1);
        if (words.length && !sub.length && !hit(c.n, path)) continue;
        const isOpen = words.length ? sub.length > 0 : open.has(p);
        out.push({ dir: c, path: p, depth, isOpen, kids: isOpen ? sub : [] });
      }
      for (const f of d.f) {
        if (words.length && !hit(f[0], path)) continue;
        out.push({ file: f, path: path ? path + "/" + f[0] : f[0], dirPath: path, depth });
      }
      return out;
    }
    const flat = (items) => { for (const it of items) { rows.push(it); if (it.kids) flat(it.kids); } };
    flat(visit(tree, "", 0));
    el.replaceChildren(...rows.map((r) => {
      shown++;
      const pad = { style: `padding-left:${8 + r.depth * 18}px` };
      if (r.dir && multi) {
        const toggle = () => { if (!words.length) { r.isOpen ? open.delete(r.path) : open.add(r.path); saveOpen(); } };
        const files = r.dir.f.map((f) => full(r.path + "/" + f[0]));
        const nOn = files.filter(isPicked).length;
        const all = files.length > 0 && nOn === files.length;
        const box = files.length ? h("input", { type: "checkbox", class: "pk", title: "이 폴더의 파일 모두 고르기/풀기",
          onclick: (e) => { e.stopPropagation();
            setPicks(all ? picks.filter((x) => !files.some((f) => pickKey(f) === pickKey(x))) : [...picks, ...files.filter((f) => !isPicked(f))]); } }) : null;
        if (box) { box.checked = all; box.indeterminate = nOn > 0 && !all; }
        return h("div", { class: "tr dir" + (r.path === sel ? " sel" : "") + (nOn ? " has-picks" : ""), ...pad, title: full(r.path),
          onclick: () => { sel = r.path; toggle(); render(); } },
          h("span", { class: "caret" }, r.dir.d.length || r.dir.f.length ? (r.isOpen ? "▾" : "▸") : ""),
          box || h("span", { class: "pk-sp" }),
          h("span", { class: "ic" }, r.isOpen ? "📂" : "📁"),
          h("span", { class: "nm" }, mark(r.dir.n, raw)),
          nOn ? h("span", { class: "pick-badge" }, `✔ ${nOn}`) : null,
          h("span", { class: "cnt" }, r.dir.c ? r.dir.c + "개" : "비어 있음"),
          h("button", { class: "act", title: "탐색기로 열기", onclick: (e) => { e.stopPropagation(); openPath(full(r.path)); } }, "열기"));
      }
      if (r.file && multi) {
        const [name, kind, size] = r.file;
        const fp = full(r.path), on = isPicked(fp);
        const box = h("input", { type: "checkbox", class: "pk", onclick: (e) => { e.stopPropagation(); togglePick(fp); } });
        box.checked = on;
        return h("div", { class: "tr file" + (r.path === sel ? " sel" : "") + (on ? " picked" : ""), ...pad,
          title: fp + "\n클릭: 고르기/풀기 · 두 번 클릭: 열기",
          onclick: () => { sel = r.path; togglePick(fp); },
          ondblclick: () => openPath(fp) },
          h("span", { class: "caret" }), box, h("span", { class: "ext " + extCls(name) }, name.split(".").pop().toUpperCase()),
          h("span", { class: "nm" }, mark(name, raw)),
          h("span", { class: "kind " + (kind === "답안" ? "ans" : "prob") }, kind),
          h("span", { class: "cnt" }, fmtSize(size)), printBtn(name, fp));
      }
      if (r.dir) {
        const isExam = opts.onPick && r.dir.f.length > 0;
        const on = isExam && r.path === pickedRel;
        const toggle = () => { if (!words.length) { r.isOpen ? open.delete(r.path) : open.add(r.path); saveOpen(); } };
        return h("div", { class: "tr dir" + (r.path === sel ? " sel" : "") + (on ? " picked" : ""), ...pad, title: full(r.path),
          onclick: () => { sel = r.path; toggle(); if (isExam && !on) pick(r.path); else render(); } },
          h("span", { class: "caret", onclick: (e) => { e.stopPropagation(); sel = r.path; toggle(); render(); } },
            r.dir.d.length || r.dir.f.length ? (r.isOpen ? "▾" : "▸") : ""),
          h("span", { class: "ic" }, r.isOpen ? "📂" : "📁"),
          h("span", { class: "nm" }, mark(r.dir.n, raw)),
          on ? h("span", { class: "pick-badge" }, "✔ 이 시험") : null,
          h("span", { class: "cnt" }, r.dir.c ? r.dir.c + "개" : "비어 있음"),
          h("button", { class: "act", title: "탐색기로 열기", onclick: (e) => { e.stopPropagation(); openPath(full(r.path)); } }, "열기"));
      }
      const [name, kind, size] = r.file;
      const on = opts.onPick && r.dirPath === pickedRel;
      return h("div", { class: "tr file" + (r.path === sel ? " sel" : "") + (on ? " in-picked" : ""), ...pad,
        title: full(r.path) + (opts.onPick ? "\n클릭: 이 파일이 든 시험 고르기 · 두 번 클릭: 열기" : "\n두 번 클릭: 열기"),
        onclick: () => { sel = r.path; if (opts.onPick && r.dirPath !== pickedRel) pick(r.dirPath); else render(); },
        ondblclick: () => openPath(full(r.path)) },
        h("span", { class: "caret" }), h("span", { class: "ext " + extCls(name) }, name.split(".").pop().toUpperCase()),
        h("span", { class: "nm" }, mark(name, raw)),
        h("span", { class: "kind " + (kind === "답안" ? "ans" : "prob") }, kind),
        h("span", { class: "cnt" }, fmtSize(size)), printBtn(name, full(r.path)));
    }));
    if (!rows.length) el.append(h("div", { class: "muted", style: "padding:20px" }, words.length ? "찾는 이름이 없습니다." : "문제은행이 비어 있습니다. '폴더 열기' 로 문제지·답안지를 넣으세요."));
    opts.onRender?.();
  }
  return {
    el, render,
    get root() { return tree?.root || ""; },
    get total() { return tree?.c || 0; },
    get shown() { return shown; },
    async load(force) { tree = await bankData(force); if (picked) reveal(relOf(picked)); picks.forEach((p) => reveal(relOf(p))); render(); },
    setQuery(q) { query = q; render(); },
    expandAll() { walkDirs((d, p) => open.add(p)); saveOpen(); render(); },
    collapseAll() { open.clear(); if (picked) reveal(relOf(picked)); picks.forEach((p) => reveal(relOf(p))); saveOpen(); render(); },
    setPicks(list) { setPicks(list.slice()); },
    get picks() { return picks.slice(); },
    relOf(fp) { return relOf(fp); },
    /** 고른 파일의 종류(문제/답안) — 문제은행이 이름으로 짐작한 것 */
    kindOf(fp) {
      const rel = relOf(fp); if (!rel) return "";
      const parts = rel.split("/"); let d = tree;
      for (const n of parts.slice(0, -1)) { d = d.d.find((c) => c.n === n); if (!d) return ""; }
      return d.f.find((f) => f[0] === parts.at(-1))?.[1] || "";
    },
    setPicked(fp) { picked = fp || ""; if (picked) reveal(relOf(picked)); render(); },
    pickedName() { return relOf(picked); },
  };
}

// ================================================================== 일부 출력
// 큰 문제지 PDF(수백 MB)에서 필요한 쪽만 골라 작은 PDF 로 만들어 열기/인쇄. 쪽 그림을 보고 클릭해서 고른다.
const PRINTABLE = /\.(pdf|hwpx?|docx?)$/i;
const fmtMB = (n) => n >= 1048576 ? (n / 1048576).toFixed(1) + "MB" : Math.max(1, Math.round(n / 1024)) + "KB";
/** '3-7, 10' → [3..7, 10] (틀린 것은 빼고) */
function parsePageSpec(spec, total) {
  const out = [];
  for (const part of String(spec).split(/[,\s]+/).filter(Boolean)) {
    const m = part.match(/^(\d+)(?:[-~](\d+))?$/); if (!m) continue;
    let a = +m[1], b = +(m[2] || m[1]); if (a > b) [a, b] = [b, a];
    for (let n = Math.max(1, a); n <= Math.min(total, b); n++) if (!out.includes(n)) out.push(n);
  }
  return out;
}
/** [3,4,5,9] → '3-5, 9' */
function pageSpecText(pages) {
  const s = [...pages].sort((a, b) => a - b), out = [];
  for (let i = 0; i < s.length; i++) { let j = i; while (j + 1 < s.length && s[j + 1] === s[j] + 1) j++; out.push(i === j ? `${s[i]}` : `${s[i]}-${s[j]}`); i = j; }
  return out.join(", ");
}
function openPrintTab(path) {
  const name = path.split(/[\\/]/).pop();
  return openTab("print:" + path.toLowerCase(), "출력", name, (t) => {
    const spec = h("input", { placeholder: "출력할 쪽 예) 3-7, 10", style: "width:200px" });
    const light = h("input", { type: "checkbox" });
    const stampChk = h("input", { type: "checkbox", checked: S.settings.print_stamp !== false });
    const dpi = S.settings.print_dpi || 150;
    // 받는 학생 + 꼬리말 글 (예: 20261212 시그마수학 홍길동) — 학생마다 한 벌씩, 출력 기록에 학생이 남는다
    let recips = S.student ? [S.student] : [];
    const recipBox = h("span", { class: "pr-recips" });
    const dlId = "pr-stu-" + t.id;
    const recipIn = h("input", { list: dlId, placeholder: "학생 이름 (Enter)", style: "width:130px" });
    const dl = h("datalist", { id: dlId }, (S.students || []).map((s) => h("option", { value: s.name }, [s.info?.학년, s.info?.반].filter(Boolean).join(" "))));
    const footIn = h("input", { value: S.settings.print_footer ?? "{날짜} {학원} {학생}", style: "width:200px",
      title: "꼬리말 왼쪽에 찍을 글. {날짜} = 20261212, {학원} = 설정의 학원·반 이름, {학생} = 받는 학생, {선생님}" });
    const footPrev = h("span", { class: "pr-foot-prev", title: "첫 번째 학생 기준 미리보기" });
    const today = () => { const d = new Date(); return `${d.getFullYear()}${String(d.getMonth() + 1).padStart(2, "0")}${String(d.getDate()).padStart(2, "0")}`; };
    const noteOf = (st) => footIn.value.replaceAll("{날짜}", today()).replaceAll("{학원}", S.settings.academy_name || "")
      .replaceAll("{학생}", st || "").replaceAll("{선생님}", S.settings.teacher_name || "").replace(/\s{2,}/g, " ").trim();
    function renderRecips() {
      fill(recipBox, recips.map((n) => h("span", { class: "chip" }, n, h("span", { class: "x", title: "빼기", onclick: () => { recips = recips.filter((x) => x !== n); renderRecips(); } }, "✕"))),
        recips.length ? null : h("span", { class: "muted small" }, "(없음 — 학생 칸 없이 한 벌)"));
      const v = noteOf(recips[0]);
      footPrev.textContent = v ? `“${v}”` + (recips.length > 1 ? ` 외 ${recips.length - 1}명 — 학생마다 한 벌씩` : "") : "(꼬리말 글 없음)";
      if (!S.settings.academy_name && footIn.value.includes("{학원}")) footPrev.title = "설정의 '학원·반 이름' 이 비어 있어 {학원} 은 빈칸이 됩니다";
    }
    function addRecip(v) {
      for (const n of String(v).split(/[,\s]+/).map((x) => x.trim()).filter(Boolean)) if (!recips.includes(n)) recips.push(n);
      recipIn.value = ""; renderRecips();
    }
    recipIn.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); addRecip(recipIn.value); } });
    recipIn.addEventListener("change", () => { if ((S.students || []).some((s) => s.name === recipIn.value)) addRecip(recipIn.value); });
    footIn.addEventListener("input", renderRecips);
    const info = h("span", { class: "muted small" });
    const result = h("div", { class: "pr-result" });
    const grid = h("div", { class: "pr-grid" });
    const jump = h("input", { type: "number", min: 1, placeholder: "쪽", style: "width:70px", title: "이 쪽으로 가기 (Enter)" });
    let total = 0, chosen = [], last = 0, busy = false;
    const thumb = (n, side) => "/api/exams/page_thumb?" + qs({ path, page: n, side });
    // ---- 문제 고르기: 쪽마다 찾은 문제 네모(비율 0~1)를 쪽 그림 위에 겹쳐 보이고, 고른 것만 새 종이에 모아 찍는다
    let mode = localStorage.getItem("grader.print.mode") === "prob" ? "prob" : "page";
    let picked = [], handOrder = false;                 // picked: [{key, page, no, box, stem}]
    const probs = new Map(), waiting = new Map();       // 쪽 → {w, h, items, manual, text}
    const pkey = (n, it) => n + ":" + it.box.join(",");
    const isOn = (n, it) => picked.some((p) => p.key === pkey(n, it));
    const pickBar = h("div", { class: "toolbar sub pr-picks" });
    const optSel = (key, opts, title) => {
      const el = h("select", { title, onchange: () => localStorage.setItem(key, el.value) }, opts.map(([v, t]) => h("option", { value: v }, t)));
      const v = localStorage.getItem(key); if (opts.some((o) => o[0] === v)) el.value = v;
      return el;
    };
    const colSel = optSel("grader.print.cols", [["2", "2단"], ["1", "1단"]], "한 장에 놓는 단 수");
    // 문제 아래 풀이 여백(mm): 슬라이더와 숫자 칸이 함께 움직인다
    const GAP_KEY = "grader.print.gap", GAP_MAX = 250;
    const gapIn = h("input", { type: "range", min: 0, max: 150, step: 5, style: "width:130px", title: "문제마다 아래에 비워 둘 풀이 자리" });
    const gapNum = h("input", { type: "number", min: 0, max: GAP_MAX, step: 5, style: "width:64px", title: `풀이 여백 0~${GAP_MAX}mm` });
    const gapVal = () => Math.min(GAP_MAX, Math.max(0, Math.round(+gapNum.value || 0)));
    function setGap(v) { gapNum.value = v; gapIn.value = v; localStorage.setItem(GAP_KEY, String(v)); }
    setGap(+(localStorage.getItem(GAP_KEY) ?? 50));
    gapIn.addEventListener("input", () => setGap(+gapIn.value));
    gapNum.addEventListener("input", () => { gapIn.value = gapVal(); localStorage.setItem(GAP_KEY, String(gapVal())); });
    gapNum.addEventListener("change", () => setGap(gapVal()));
    const gapBox = h("label", { class: "pr-gap" }, "풀이 여백", gapIn, gapNum, "mm");
    // 머리글: 첫 장 위의 제목·이름 칸 (학원 이름은 설정, 이름은 받는 학생)
    const HEAD_KEY = "grader.print.head";
    let head0 = {}; try { head0 = JSON.parse(localStorage.getItem(HEAD_KEY)) || {}; } catch { /* 처음 */ }
    // 켜고 끄기는 쪽/문제 따로 기억: 쪽 출력은 원본이 줄어들므로 처음에는 꺼 둔다
    const headOn = { prob: head0.on !== false, page: head0.pageOn === true };
    const headChk = h("input", { type: "checkbox", checked: headOn[mode] });
    const headIn = Object.fromEntries([["title", "제목", 130, "확인 테스트"], ["sub", "부제 예) 유형 익히기", 150, ""],
      ["unit", "학년·단원 예) 중2-2 · Ⅰ. 삼각형의 성질", 250, ""], ["guide", "안내문 예) 풀이 과정을 쓰시오.", 230, ""]]
      .map(([k, ph, w, def]) => [k, h("input", { placeholder: ph, title: ph, value: head0[k] ?? def, maxlength: 120, style: `width:${w}px` })]));
    const headVals = () => Object.fromEntries(Object.entries(headIn).map(([k, el]) => [k, el.value.trim()]));
    const headBar = h("div", { class: "toolbar sub pr-head" },
      h("label", { title: "첫 장 위에 학원 이름·제목·단원과 이름/날짜/맞은 개수 칸을, 다음 장부터는 학원 이름과 제목 한 줄을 넣습니다. 쪽 출력은 머리글 자리만큼 원본 쪽을 줄여 넣습니다." }, headChk, " ", h("b", {}, "머리글")),
      Object.values(headIn),
      S.settings.academy_name ? null : h("span", { class: "muted small" }, "설정의 '학원·반 이름' 을 적으면 학원 이름도 들어갑니다"));
    function saveHead() {
      headOn[mode] = headChk.checked;
      Object.values(headIn).forEach((el) => { el.disabled = !headChk.checked; });
      localStorage.setItem(HEAD_KEY, JSON.stringify({ on: headOn.prob, pageOn: headOn.page, ...headVals() }));
    }
    headBar.addEventListener("input", saveHead);
    saveHead();
    function loadProbs(n) {
      if (probs.has(n)) return Promise.resolve(probs.get(n));
      if (!waiting.has(n)) waiting.set(n, api("GET", "/exams/problems?" + qs({ path, page: n }))
        .then((r) => { probs.set(n, r); return r; }).finally(() => waiting.delete(n)));
      return waiting.get(n);
    }
    function sortPicks() {
      if (handOrder) return;
      const at = (p) => (probs.get(p.page)?.items || []).findIndex((it) => pkey(p.page, it) === p.key);
      picked.sort((a, b) => a.page - b.page || at(a) - at(b));
    }
    function setPick(n, items, on) {
      for (const it of items) {
        const key = pkey(n, it);
        if (!on) picked = picked.filter((p) => p.key !== key);
        else if (!picked.some((p) => p.key === key)) picked.push({ key, page: n, no: it.no, box: it.box, stem: it.stem });
      }
      sortPicks(); renderPicks(); drawBoxes(n);
    }
    function togglePage(n) {
      const r = probs.get(n); if (!r?.items.length) return;
      setPick(n, r.items, !r.items.every((it) => isOn(n, it)));
    }
    /** 쪽 그림 위의 네모들. 그림과 같은 비율의 viewBox 라 어떤 크기에서도 자리가 맞는다. */
    function boxSvg(n, r, onPick) {
      const el = svg("svg", { class: "pb", viewBox: `0 0 ${r.w} ${r.h}`, preserveAspectRatio: "xMidYMid meet" });
      const rect = (b, cls) => svg("rect", { class: cls, x: b[0] * r.w, y: b[1] * r.h, width: (b[2] - b[0]) * r.w, height: (b[3] - b[1]) * r.h, rx: 3 });
      for (const it of r.items) {
        const g = svg("g", { class: "pb-it" + (isOn(n, it) ? " on" : "") });
        if (it.stem) g.append(rect(it.stem, "stem"));
        g.append(rect(it.box, "box"));
        const tip = svg("title"); tip.textContent = `${it.no || "번호 없음"}${it.stem ? " (공통 지문도 함께 출력)" : ""}`; g.append(tip);
        g.addEventListener("click", (e) => { e.stopPropagation(); onPick(it); });
        el.append(g);
      }
      return el;
    }
    function drawBoxes(n) {
      const f = grid.querySelector(`figure[data-n="${n}"]`); if (!f) return;
      f.querySelector("svg.pb")?.remove();
      const cap = f.querySelector("figcaption"), r = probs.get(n);
      if (mode !== "prob") { cap.textContent = `${n}쪽`; cap.title = ""; return; }
      if (!r) { cap.textContent = `${n}쪽 · 찾는 중…`; return; }
      f.append(boxSvg(n, r, (it) => setPick(n, [it], !isOn(n, it))));
      const on = r.items.filter((it) => isOn(n, it)).length;
      cap.textContent = `${n}쪽 · ` + (r.items.length ? `문제 ${on ? on + "/" : ""}${r.items.length}개` : "문제 못 찾음") + (r.manual ? " ✏" : "");
      cap.title = r.items.length ? "누르면 이 쪽의 문제를 모두 고르기/풀기" : "두 번 클릭해 크게 본 뒤 ✏ 로 네모를 그리세요";
      f.classList.toggle("on", on > 0);
    }
    const seen = new IntersectionObserver((es) => {      // 보이는 쪽만 찾는다 (빨리 지나친 쪽은 건너뛴다)
      for (const e of es) {
        const f = e.target, n = +f.dataset.n;
        f._see = e.isIntersecting;
        if (!f._see || mode !== "prob" || probs.has(n)) continue;
        setTimeout(() => {
          if (f._see && mode === "prob") loadProbs(n).then(() => drawBoxes(n)).catch((x) => { f.querySelector("figcaption").textContent = `${n}쪽 · ${x.message}`; });
        }, 150);
      }
    }, { rootMargin: "200px" });
    const watchPages = () => grid.querySelectorAll("figure").forEach((f) => { seen.unobserve(f); seen.observe(f); });
    let dragKey = "";
    function renderPicks() {
      pickBar.style.display = mode === "prob" ? "" : "none";
      if (mode !== "prob") return;
      info.textContent = `전체 ${total}쪽 · 고른 문제 ${picked.length}개`;
      fill(pickBar, h("b", {}, "고른 문제"),
        h("span", { class: "pr-recips" }, picked.length ? picked.map((p) => {
          const c = h("span", { class: "chip", draggable: "true", title: `${p.page}쪽 — 끌어서 순서 바꾸기, 누르면 그 쪽으로` },
            h("span", { onclick: () => grid.querySelector(`figure[data-n="${p.page}"]`)?.scrollIntoView({ block: "center" }) }, p.no || `${p.page}쪽 문제`),
            h("span", { class: "x", title: "빼기", onclick: () => { picked = picked.filter((x) => x !== p); renderPicks(); drawBoxes(p.page); } }, "✕"));
          c.addEventListener("dragstart", (e) => { dragKey = p.key; e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", p.no || ""); });
          c.addEventListener("dragover", (e) => { if (dragKey) e.preventDefault(); });
          c.addEventListener("drop", (e) => {
            e.preventDefault();
            const a = picked.findIndex((x) => x.key === dragKey), b = picked.indexOf(p); dragKey = "";
            if (a < 0 || a === b) return;
            const [m] = picked.splice(a, 1); picked.splice(b, 0, m); handOrder = true; renderPicks();
          });
          c.addEventListener("dragend", () => { dragKey = ""; });
          return c;
        }) : h("span", { class: "muted small" }, "(쪽 그림에서 문제 네모를 누르세요)")),
        handOrder && picked.length ? h("button", { title: "교재에 나온 순서로 되돌리기", onclick: () => { handOrder = false; sortPicks(); renderPicks(); } }, "원본 순서") : null,
        h("span", { class: "sep" }), colSel, gapBox);
    }
    function setMode(m) {
      mode = m; localStorage.setItem("grader.print.mode", m);
      headChk.checked = headOn[m]; saveHead();
      const p = m === "prob";
      modeBtns.forEach((b) => b.classList.toggle("on", b.dataset.m === m));
      specBox.style.display = p ? "none" : "";
      grid.classList.toggle("probs", p);
      help.textContent = (p ? "문제 네모 클릭: 고르기/풀기 · 쪽 이름 클릭: 그 쪽 모두 · 두 번 클릭: 크게 보기(✏ 네모 고치기) · Ctrl+휠·−/+: 미리보기 크기"
        : "쪽 그림 클릭: 고르기/풀기 · Shift+클릭: 앞에 고른 쪽부터 여기까지 · 두 번 클릭: 크게 보기(← → 로 넘기기) · Ctrl+휠·−/+: 미리보기 크기") + keepText;
      grid.querySelectorAll("figure").forEach((f) => { f.classList.remove("on"); drawBoxes(+f.dataset.n); });
      renderPicks();
      if (p) watchPages(); else sync(false);
    }
    const modeBtns = [["page", "쪽", "쪽을 통째로 골라 출력"], ["prob", "문제", "문제만 골라 새 종이에 모아 출력"]]
      .map(([m, t, title]) => h("button", { "data-m": m, title, onclick: () => setMode(m) }, t));
    const specBox = h("label", {}, "쪽 ", spec);
    const keepText = ` · 만든 PDF 는 ${S.settings.print_dir} 에 ` + (S.settings.print_keep_days > 0 ? `${S.settings.print_keep_days}일 둡니다` : "지우지 않고 둡니다") + " (설정에서 바꿈)";
    const help = h("div", { class: "muted small pr-help" });
    function sync(fromInput) {
      if (fromInput) chosen = parsePageSpec(spec.value, total); else spec.value = pageSpecText(chosen);
      grid.querySelectorAll("figure").forEach((f) => f.classList.toggle("on", chosen.includes(+f.dataset.n)));
      info.textContent = `전체 ${total}쪽 · 고른 쪽 ${chosen.length}개`;
    }
    function toggle(n, e) {
      if (e.shiftKey && last) {          // Shift+클릭: 앞에 누른 쪽부터 여기까지
        const [a, b] = last < n ? [last, n] : [n, last];
        for (let i = a; i <= b; i++) if (!chosen.includes(i)) chosen.push(i);
      } else chosen = chosen.includes(n) ? chosen.filter((x) => x !== n) : [...chosen, n];
      chosen.sort((a, b) => a - b); last = n; sync(false);
    }
    // 크게 보기: ←/→ (PageUp/PageDown) 다음·앞 쪽, Home/End 처음·끝, Space 고르기/풀기, Esc 닫기
    function zoom(n) {
      const img = h("img", { class: "pz-img", alt: "" });
      const title = h("b"), pickBtn = h("button", {}), cnt = h("span", { class: "muted small" });
      const prev = h("button", { class: "pz-nav l", title: "앞 쪽 (←)" }, "‹"), next = h("button", { class: "pz-nav r", title: "다음 쪽 (→)" }, "›");
      const back = h("div", { class: "modal-back pz-back" });
      const wrap = h("div", { class: "pz-wrap" }, img);
      const helpZ = h("div", { class: "muted small pz-help" });
      // ✏ 네모 고치기: 빈 곳을 끌면 새 네모, 네모를 끌면 옮기기, 모서리를 끌면 크기. 바꿀 때마다 쪽 단위로 저장된다.
      let editing = false, sel = -1;
      const editBtn = h("button", { title: "문제 네모를 직접 그리거나 고칩니다 (이 파일에 저장됨)", onclick: () => { editing = !editing; sel = -1; show(n); } });
      const autoBtn = h("button", { title: "직접 고친 것을 지우고 자동으로 찾은 네모로", onclick: () => saveBoxes(null) }, "자동으로 되돌리기");
      const noIn = h("input", { placeholder: "문제 번호", style: "width:90px", maxlength: 20 });
      const delBtn = h("button", { class: "danger", onclick: () => delSel() }, "네모 삭제");
      noIn.addEventListener("keydown", (e) => { e.stopPropagation(); if (e.key === "Enter" || e.key === "Escape") noIn.blur(); });
      noIn.addEventListener("change", () => { const r = probs.get(n); if (r?.items[sel]) saveBoxes(r.items.map((it, i) => i === sel ? { ...it, no: noIn.value.trim() } : it)); });
      function delSel() { const r = probs.get(n); if (r?.items[sel]) { const l = r.items.filter((_, i) => i !== sel); sel = -1; saveBoxes(l); } }
      async function saveBoxes(items) {
        const k = n, before = probs.get(k)?.items || [];
        const was = before.map((it) => isOn(k, it));
        const r = await safe(() => api("POST", "/exams/problems", { path, page: k, items }));
        if (!r) { if (k === n) drawZoom(); return; }
        probs.set(k, r);
        // 고른 문제가 고쳐졌으면 새 네모로 바꿔 둔다 (지웠으면 뺀다)
        const keep = items && items.length >= before.length ? (i) => r.items[i] : (i) => r.items.find((x) => pkey(k, x) === pkey(k, before[i]));
        picked = picked.flatMap((p) => {
          if (p.page !== k) return [p];
          const i = before.findIndex((it) => pkey(k, it) === p.key), it = was[i] ? (items ? keep(i) : r.items.find((x) => x.no === before[i].no)) : null;
          return it ? [{ key: pkey(k, it), page: k, no: it.no, box: it.box, stem: it.stem }] : [];
        });
        picked = picked.filter((p, i) => picked.findIndex((x) => x.key === p.key) === i);
        sortPicks(); renderPicks(); drawBoxes(k);
        if (k === n) drawZoom();
      }
      function drawZoom() {
        wrap.querySelector("svg")?.remove();
        const r = probs.get(n), p = mode === "prob";
        for (const [el, on] of [[editBtn, p], [autoBtn, p && editing && r?.manual], [noIn, p && editing && sel >= 0], [delBtn, p && editing && sel >= 0]]) el.style.display = on ? "" : "none";
        editBtn.textContent = editing ? "✔ 고치기 끝" : "✏ 네모 고치기"; editBtn.className = editing ? "primary" : "";
        helpZ.textContent = !p ? "← → 쪽 넘기기 · 마우스 휠도 됨 · Home/End 처음·끝 · Space 고르기/풀기 · Esc 닫기"
          : editing ? "빈 곳 끌기: 새 네모 · 네모 끌기: 옮기기 · 모서리 끌기: 크기 · Delete: 삭제 · 바꾸면 바로 저장됩니다"
          : r && !r.items.length ? (r.text ? "이 쪽에서 문제를 찾지 못했습니다" : "글자가 없는 스캔 쪽이라 자동으로 찾지 못합니다") + " — ✏ 네모 고치기 로 직접 그리세요"
          : "문제 네모 클릭: 고르기/풀기 · ← → 쪽 넘기기 · Space 이 쪽 모두 · Esc 닫기";
        if (!p) return;
        const on = r ? r.items.filter((it) => isOn(n, it)).length : 0;
        pickBtn.textContent = !r ? "찾는 중…" : `이 쪽 모두 (${on}/${r.items.length})`; pickBtn.className = on ? "primary" : "";
        cnt.textContent = picked.length ? `고른 문제 ${picked.length}개` : "";
        if (!r) return;
        const el = boxSvg(n, r, (it) => { if (!editing) { setPick(n, [it], !isOn(n, it)); drawZoom(); } });
        el.classList.toggle("edit", editing);
        if (editing) startEdit(el, r);
        wrap.append(el);
      }
      function startEdit(el, r) {
        const gs = [...el.querySelectorAll("g.pb-it")];
        const at = (e) => { const q = new DOMPoint(e.clientX, e.clientY).matrixTransform(el.getScreenCTM().inverse()); return [Math.min(1, Math.max(0, q.x / r.w)), Math.min(1, Math.max(0, q.y / r.h))]; };
        const place = (node, b) => { node.setAttribute("x", b[0] * r.w); node.setAttribute("y", b[1] * r.h); node.setAttribute("width", (b[2] - b[0]) * r.w); node.setAttribute("height", (b[3] - b[1]) * r.h); };
        const dots = [];
        if (r.items[sel]) {
          gs[sel].classList.add("sel");
          for (const c of [0, 1, 2, 3]) { const d = svg("circle", { class: "pb-dot", r: Math.max(4, r.w / 130), "data-c": c }); dots.push(d); el.append(d); }
          setDots(r.items[sel].box);
        }
        function setDots(b) { dots.forEach((d, c) => { d.setAttribute("cx", (c & 1 ? b[2] : b[0]) * r.w); d.setAttribute("cy", (c & 2 ? b[3] : b[1]) * r.h); }); }
        el.addEventListener("pointerdown", (e) => {
          if (e.button) return;
          e.preventDefault(); noIn.blur();
          const corner = e.target.dataset?.c, i = corner != null ? sel : gs.findIndex((g) => g.contains(e.target));
          const from = at(e), b0 = i >= 0 ? r.items[i].box : [...from, ...from];
          const node = i >= 0 ? gs[i].querySelector(".box") : svg("rect", { class: "box new" });
          if (i < 0) el.append(node);
          let b = b0, moved = false;
          const move = (ev) => {
            const q = at(ev), dx = q[0] - from[0], dy = q[1] - from[1];
            if (Math.abs(dx) * r.w + Math.abs(dy) * r.h > 3) moved = true;
            if (!moved) return;
            if (corner != null) { b = [...b0]; b[corner & 1 ? 2 : 0] = q[0]; b[corner & 2 ? 3 : 1] = q[1]; }
            else if (i < 0) b = [from[0], from[1], q[0], q[1]];
            else { const mx = Math.min(1 - b0[2], Math.max(-b0[0], dx)), my = Math.min(1 - b0[3], Math.max(-b0[1], dy)); b = [b0[0] + mx, b0[1] + my, b0[2] + mx, b0[3] + my]; }
            b = [Math.min(b[0], b[2]), Math.min(b[1], b[3]), Math.max(b[0], b[2]), Math.max(b[1], b[3])];
            place(node, b); if (i === sel) setDots(b);
          };
          const up = async () => {
            el.removeEventListener("pointermove", move); el.removeEventListener("pointerup", up); el.removeEventListener("pointercancel", up);
            const big = b[2] - b[0] >= .01 && b[3] - b[1] >= .005;
            if (!moved || !big) { sel = i; noIn.value = r.items[i]?.no || ""; return drawZoom(); }
            const items = r.items.map((it, k) => k === i ? { ...it, box: b } : it);
            if (i < 0) items.push({ no: "", box: b });
            sel = i < 0 ? items.length - 1 : i; noIn.value = items[sel].no;
            await saveBoxes(items);
            if (i < 0) noIn.focus();
          };
          el.setPointerCapture(e.pointerId);
          el.addEventListener("pointermove", move); el.addEventListener("pointerup", up); el.addEventListener("pointercancel", up);
        });
      }
      const close = () => {
        back.remove(); document.removeEventListener("keydown", onKey, true);
        grid.querySelector(`figure[data-n="${n}"]`)?.scrollIntoView({ block: "nearest" });
      };
      const side = Math.min(1600, Math.round(1400 * Math.min(window.devicePixelRatio || 1, 1.15)));
      function show(k) {
        k = Math.min(Math.max(k, 1), total);
        if (k !== n) sel = -1;
        n = k;
        img.src = thumb(n, side);
        title.textContent = `${name} — ${n} / ${total}쪽`;
        const on = chosen.includes(n);
        pickBtn.textContent = on ? "✔ 고른 쪽 (Space: 풀기)" : "고르기 (Space)";
        pickBtn.className = on ? "primary" : "";
        prev.disabled = n <= 1; next.disabled = n >= total;
        cnt.textContent = chosen.length ? `고른 쪽 ${chosen.length}개` : "";
        if (n < total) new Image().src = thumb(n + 1, side);     // 다음 쪽 미리 받아 두기
        drawZoom();
        if (mode === "prob" && !probs.has(n)) loadProbs(n).then(() => { drawBoxes(k); if (k === n) drawZoom(); }).catch((e) => { if (k === n) helpZ.textContent = e.message; });
      }
      const pick = () => { if (mode === "prob") { togglePage(n); drawZoom(); } else { toggle(n, { shiftKey: false }); show(n); } };
      pickBtn.addEventListener("click", pick);
      prev.addEventListener("click", () => show(n - 1));
      next.addEventListener("click", () => show(n + 1));
      const onKey = (e) => {
        if (e.target === noIn) return;
        if (editing && sel >= 0 && e.key === "Delete") { delSel(); e.preventDefault(); e.stopPropagation(); return; }
        const k = e.key, go = { ArrowLeft: -1, ArrowUp: -1, PageUp: -1, ArrowRight: 1, ArrowDown: 1, PageDown: 1 }[k];
        if (go) show(n + go);
        else if (k === "Home") show(1);
        else if (k === "End") show(total);
        else if (k === " " || k === "Enter") pick();
        else if (k === "Escape") close();
        else return;
        e.preventDefault(); e.stopPropagation();
      };
      back.addEventListener("mousedown", (e) => { if (e.target === back) close(); });
      back.addEventListener("wheel", (e) => { if (!e.ctrlKey) { e.preventDefault(); show(n + (e.deltaY > 0 ? 1 : -1)); } }, { passive: false });
      back.append(h("div", { class: "modal pz" },
        h("header", {}, title, h("span", { class: "spacer" }), noIn, delBtn, autoBtn, editBtn, cnt, pickBtn, h("span", { class: "x", title: "닫기 (Esc)", onclick: close }, "✕")),
        h("div", { class: "pz-body" }, prev, wrap, next),
        helpZ));
      document.addEventListener("keydown", onKey, true);
      $("#modal-root").append(back);
      show(n);
    }
    // 미리보기 크기 (− / + / 슬라이더 / Ctrl+휠). 크게 하면 더 선명한 그림을 받는다.
    const SIZE_KEY = "grader.print.size";
    const sizeIn = h("input", { type: "range", min: 110, max: 640, step: 10, title: "미리보기 크기 (Ctrl+마우스 휠)", style: "width:110px" });
    const sizeTxt = h("span", { class: "muted small", style: "min-width:34px" });
    let thumbSide = 0;
    function setSize(v, save = true) {
      v = Math.min(640, Math.max(110, Math.round(v / 10) * 10));
      sizeIn.value = v;
      grid.style.setProperty("--pr-w", v + "px");
      sizeTxt.textContent = Math.round(v / 1.5) + "%";
      const want = v <= 190 ? 260 : v <= 360 ? 520 : 900;          // 칸이 커지면 더 큰 그림으로 바꾼다
      const side = Math.min(1600, Math.round(want * Math.min(window.devicePixelRatio || 1, 1.5)));
      if (side !== thumbSide) {
        thumbSide = side;
        grid.querySelectorAll("figure img").forEach((im) => { im.src = thumb(+im.closest("figure").dataset.n, thumbSide); });
      }
      if (save) localStorage.setItem(SIZE_KEY, String(v));
    }
    sizeIn.addEventListener("input", () => setSize(+sizeIn.value));
    async function make(then) {
      if (busy) return;
      const prob = mode === "prob";
      if (prob && !picked.length) return toast("출력할 문제를 고르세요. 쪽 그림에서 문제 네모를 누릅니다.", "err");
      if (!prob) chosen = parsePageSpec(spec.value, total);
      if (!prob && !chosen.length) return toast("출력할 쪽을 고르세요. 쪽 그림을 클릭하거나 '3-7, 10' 처럼 적습니다.", "err");
      busy = true; result.replaceChildren(h("span", { class: "muted" }, prob ? `${picked.length}문제 모으는 중…` : `${chosen.length}쪽 뽑는 중…`));
      try {
        if (recipIn.value.trim()) addRecip(recipIn.value);
        const r = await api("POST", "/exams/extract", { path, ...(prob ? { items: picked.map(({ page, no, box, stem }) => ({ page, no, box, stem })), cols: +colSel.value, space: gapVal() } : { pages: spec.value }), header: headChk.checked ? headVals() : null, light: light.checked, stamp: stampChk.checked,
          students: recips, footer: footIn.value, then });
        S.settings.print_footer = footIn.value;
        localStorage.setItem("grader.print.light", light.checked ? "1" : "0");
        fill(result, h("span", {}, "✔ ", h("b", {}, r.name), ` · ${r.problems ? `${r.problems}문제 · A4 ${r.sheets}장` : `${r.pages.length}쪽`} · ${fmtMB(r.size)} (원본 ${fmtMB(r.src_size)})`
          + (r.light ? ` · ${r.dpi}dpi` : "")),
          r.print_id ? h("span", { class: "badge ok", title: `파일번호 F:${r.file_id} · 출력번호 ${r.prints.map((x) => "P:" + x.print_id + (x.student ? " " + x.student : "")).join(", ")} — 쪽 아래 QR 로 채점 때 교재·쪽·학생을 찾습니다` },
            r.prints.length > 1 ? `QR ${r.prints.length}명` : `QR P:${r.print_id}`) : null,
          r.prints?.some((x) => x.student) ? h("span", { class: "muted small" }, "받는 학생: " + r.prints.map((x) => x.student).filter(Boolean).join(", ")) : null,
          h("button", { onclick: () => openPath(r.file) }, "열기"),
          h("button", { onclick: () => openPath(r.file.replace(/[\\/][^\\/]*$/, "")) }, "출력 폴더 열기"),
          !r.light && r.size > 30 * 1048576 ? h("span", { class: "warn" }, " 파일이 아직 큽니다 → '가볍게' 를 켜고 다시 만들어 보세요.") : null);
        if (r.message) toast(r.message, "ok");
      } catch (e) { result.replaceChildren(h("span", { class: "err" }, e.message)); }
      finally { busy = false; }
    }
    t.pane.append(
      h("div", { class: "toolbar" }, h("b", { title: path }, "🖨 " + name), h("span", { class: "sep" }),
        h("span", { class: "pr-mode" }, modeBtns), specBox,
        h("label", { title: `쪽을 그림으로 다시 그려 파일을 아주 작게 만듭니다(${dpi}dpi — 설정에서 바꿈). 원본 그림이 커서 프린트가 오래 걸릴 때 켜세요. 글자가 조금 덜 선명할 수 있습니다.` },
          light, ` 가볍게(빠른 프린트, ${dpi}dpi)`),
        h("label", { title: "쪽 아래에 작은 QR·코드를 넣습니다(원본은 약 6% 줄어듦). 학생이 풀어서 사진을 보내면 채점 때 어느 교재 몇 쪽인지 바로 찾습니다." },
          stampChk, " QR 꼬리말"),
        h("button", { class: "primary", onclick: () => make("print") }, "🖨 바로 인쇄"),
        h("button", { onclick: () => make("open") }, "PDF 만들어 열기"),
        h("button", { onclick: () => { if (mode === "prob") { picked = []; handOrder = false; grid.querySelectorAll("figure").forEach((f) => drawBoxes(+f.dataset.n)); renderPicks(); } else { chosen = []; sync(false); } } }, "선택 지우기"),
        h("span", { class: "spacer" }),
        h("span", { class: "pr-size" }, h("button", { title: "작게", onclick: () => setSize(+sizeIn.value - 40) }, "−"), sizeIn,
          h("button", { title: "크게", onclick: () => setSize(+sizeIn.value + 40) }, "+"), sizeTxt),
        jump, info),
      h("div", { class: "toolbar sub pr-who" }, h("b", {}, "받는 학생"), recipBox, recipIn, dl,
        h("button", { title: "왼쪽에서 고른 학생 넣기", onclick: () => S.student ? addRecip(S.student) : toast("왼쪽에서 학생을 고르세요.") }, "+ 고른 학생"),
        h("span", { class: "sep" }), h("b", {}, "꼬리말"), footIn, footPrev),
      headBar, pickBar, help,
      result,
      h("div", { class: "scroll" }, grid));
    grid.addEventListener("wheel", (e) => {       // Ctrl+휠: 미리보기 크기 (가리키던 쪽이 화면에 남게)
      if (!e.ctrlKey) return;
      e.preventDefault();
      const f = e.target.closest?.("figure");
      setSize(+sizeIn.value + (e.deltaY < 0 ? 30 : -30));
      f?.scrollIntoView({ block: "nearest" });
    }, { passive: false });
    setSize(Number(localStorage.getItem(SIZE_KEY)) || 150, false);
    renderRecips();
    spec.addEventListener("input", () => sync(true));
    spec.addEventListener("keydown", (e) => { if (e.key === "Enter") make("open"); });
    jump.addEventListener("keydown", (e) => {
      if (e.key !== "Enter") return;
      grid.querySelector(`figure[data-n="${+jump.value}"]`)?.scrollIntoView({ block: "center" });
    });
    (async () => {
      grid.replaceChildren(h("div", { class: "muted", style: "padding:20px" }, /\.pdf$/i.test(name) ? "쪽 수를 읽는 중…" : "PDF 로 바꾸는 중… (한글/Word 파일은 처음 한 번 시간이 걸립니다)"));
      const r = await safe(() => api("GET", "/exams/pages?" + qs({ path })));
      if (!r) { grid.replaceChildren(h("div", { class: "err", style: "padding:20px" }, "이 파일의 쪽을 읽을 수 없습니다.")); return; }
      total = r.pages;
      const saved = localStorage.getItem("grader.print.light");
      light.checked = saved ? saved === "1" : r.size > 50 * 1048576;     // 처음엔 50MB 넘는 파일만 '가볍게'
      jump.max = total;
      fill(grid, Array.from({ length: total }, (_, i) => {
        const n = i + 1;
        return h("figure", { "data-n": n, onclick: (e) => { if (mode !== "prob") toggle(n, e); else if (e.target.closest("figcaption")) togglePage(n); }, ondblclick: () => zoom(n), title: `${n}쪽` },
          h("img", { src: thumb(n, thumbSide), loading: "lazy" }), h("figcaption", {}, `${n}쪽`));
      }));
      setMode(mode);
    })();
  });
}

ACTIONS.exams = () => openTab("exams", "문제은행", "문제은행", (t) => {
  const q = h("input", { type: "search", placeholder: "🔍 예) 2023 해법수학 — 낱말 모두 포함", style: "width:260px" });
  const info = h("span", { class: "muted small" });
  const tr = makeBankTree({ onRender: () => {
    info.textContent = `전체 파일 ${tr.total}개` + (q.value.trim() ? ` · 찾은 줄 ${tr.shown}개` : "") + " · 파일 두 번 클릭: 열기"; } });
  t.pane.append(h("div", { class: "toolbar" }, h("b", {}, "문제은행"), q,
    h("button", { title: "모든 폴더 펼치기", onclick: () => tr.expandAll() }, "⊞ 모두 펼치기"),
    h("button", { title: "모든 폴더 접기", onclick: () => tr.collapseAll() }, "⊟ 모두 접기"),
    h("button", { title: "다시 읽기", onclick: () => t.refresh() }, "↻"),
    h("button", { onclick: () => openPath(tr.root || S.settings.root + "\\문제은행") }, "폴더 열기"),
    h("span", { class: "spacer" }), info),
    h("div", { class: "scroll tree-wrap" }, tr.el));
  let qt; q.addEventListener("input", () => { clearTimeout(qt); qt = setTimeout(() => tr.setQuery(q.value), 150); });
  q.addEventListener("keydown", (e) => { if (e.key === "Escape") { q.value = ""; tr.setQuery(""); } });
  t.refresh = () => tr.load(true);
  t.refresh();
});

// ================================================================== 학생 정보
ACTIONS.student = () => {
  if (!S.student) return toast("왼쪽에서 학생을 고르세요.");
  const name = S.student;
  openTab("stu:" + name, "학생", name, (t) => {
    const form = h("div", { class: "form" });
    t.pane.append(h("div", { class: "toolbar" }, h("b", {}, name + " 학생 정보"),
      h("button", { class: "primary", onclick: () => save() }, "저장"),
      h("button", { class: "k-result", onclick: () => openHistoryTab(name) }, "📊 결과"),
      h("button", { title: "카카오톡에서 '카톡이름'(없으면 학부모) 친구의 대화창을 엽니다", onclick: async () => {
        await save(true);
        const r = await safe(() => api("POST", "/students/" + encodeURIComponent(name) + "/kakao", {}));
        if (r) toast(r.message, r.ok ? (r.warn ? "" : "ok") : "err");
      } }, "💬 카톡 대화창")), h("div", { class: "scroll" }, form,
      h("p", { class: "muted small" }, "학부모 이름은 카톡 메시지 인사말에 들어갑니다. 바꾼 뒤 기록의 '다시 만들기' 로 메시지를 다시 만들 수 있습니다."),
      h("p", { class: "muted small" }, "카톡이름: 카카오톡 친구 목록에 보이는 이름 그대로 (예: 전송연 어머님). 비우면 학부모 칸 이름으로 찾습니다. '카톡 보내기' 때 이 친구의 대화창이 열립니다.")));
    const inputs = {};
    async function save(quiet) {
      const info = Object.fromEntries(Object.entries(inputs).map(([k, el]) => [k, el.value.trim()]));
      await safe(async () => { await api("PUT", "/students/" + encodeURIComponent(name), { info }); if (!quiet) toast("저장했습니다.", "ok"); loadStudents(); });
    }
    t.refresh = async () => {
      const st = await api("GET", "/students/" + encodeURIComponent(name));
      form.replaceChildren();
      for (const k of st.fields) {
        inputs[k] = k === "메모" ? h("textarea", { rows: 3 }, st.info[k] || "") : h("input", { value: st.info[k] || "" });
        form.append(h("label", {}, k), inputs[k]);
      }
    };
    t.refresh();
  });
};

// ================================================================== 설정
ACTIONS.settings = () => openTab("settings", "설정", "설정", (t) => {
  const F = [["data_root", "작업 폴더", "비우면 문서\\학습관리. 지침·문제은행·제출함·학생 폴더가 이 안에 생깁니다."],
    ["academy_name", "학원·반 이름", "보고서·카톡 메시지에 들어갑니다."], ["teacher_name", "선생님 이름", ""],
    ["kakao_exe", "카카오톡 실행 파일", "비우면 자동으로 찾습니다. 카톡 보내기 때 학부모 대화창을 엽니다."],
    ["sigma_url", "SIGMA 주소", "상단 SIGMA 버튼으로 여는 사이트. 기본: https://edu.ptec.kr/app/#/login"],
    ["claude_path", "Claude Code 위치", "비우면 자동으로 찾습니다."]];
  const inputs = {};
  const form = h("div", { class: "form" });
  t.pane.append(h("div", { class: "toolbar" }, h("b", {}, "설정"), h("button", { class: "primary", onclick: () => save() }, "저장"),
    h("button", { onclick: () => openPath(S.settings.root) }, "작업 폴더 열기"),
    h("button", { title: "프로그램을 받은 폴더 안의 data 폴더를 작업 폴더로 정하고 기본 폴더·지침을 만듭니다", onclick: () => defaultSetup() }, "🛠 기본설정")), h("div", { class: "scroll" }, form,
    h("h3", {}, "Claude"), h("p", { class: "muted" }, "채점은 이 PC 에 설치·로그인된 Claude Code 로 합니다(Claude API 키를 따로 넣지 않습니다). 상단 '플러그인' 에서 상태를 확인하세요.")));
  for (const [k, l, hint] of F) {
    inputs[k] = h("input", { value: S.settings[k] || "", placeholder: k === "data_root" ? S.settings.root : "" });
    form.append(h("label", {}, l), inputs[k]);
    if (hint) form.append(h("div", { class: "hint" }, hint));
  }
  // 일부 출력
  const dpiSel = h("select", {}, [[100, "100 dpi — 가장 가볍게"], [150, "150 dpi — 기본"], [200, "200 dpi — 선명"], [300, "300 dpi — 아주 선명(파일 큼)"], ["", "직접 입력…"]]
    .map(([v, l]) => h("option", { value: v }, l)));
  const dpiNum = h("input", { type: "number", min: 72, max: 600, step: 10, style: "width:90px" });
  const stampChk = h("input", { type: "checkbox" });
  const curDpi = S.settings.print_dpi || 150;
  dpiSel.value = [100, 150, 200, 300].includes(curDpi) ? String(curDpi) : "";
  dpiNum.value = curDpi; dpiNum.hidden = dpiSel.value !== "";
  dpiSel.addEventListener("change", () => { dpiNum.hidden = dpiSel.value !== ""; if (dpiSel.value) dpiNum.value = dpiSel.value; else dpiNum.focus(); });
  stampChk.checked = S.settings.print_stamp !== false;
  const outDir = h("input", { value: S.settings.print_out_dir || "", placeholder: S.settings.root + "\\출력", style: "flex:1" });
  const footTpl = h("input", { value: S.settings.print_footer ?? "{날짜} {학원} {학생}" });
  const keepDays = h("input", { type: "number", min: 0, max: 3650, step: 1, value: S.settings.print_keep_days ?? 7, style: "width:90px;flex:none" });
  t.pane.querySelector(".scroll").append(h("h3", {}, "일부 출력 (문제은행 → 🖨)"), h("div", { class: "form" },
    h("label", {}, "가볍게 해상도"), h("div", { class: "row" }, dpiSel, dpiNum),
    h("div", { class: "hint" }, "'가볍게'를 켜고 출력할 때 쪽을 이 해상도의 그림으로 다시 그립니다(72~600). 높을수록 선명하지만 파일이 커지고 프린트가 느려집니다. '가볍게'를 끄면 원본 그대로라 해상도와 상관없습니다."),
    h("label", {}, "QR 꼬리말"), h("label", { style: "color:inherit" }, stampChk, " 출력물 쪽마다 아래에 작은 QR·코드를 넣기 (기본)"),
    h("div", { class: "hint" }, "학생이 풀어서 사진을 보내면 채점 때 QR 로 어느 교재 몇 쪽인지 바로 찾습니다. 원본 쪽은 꼬리말 높이만큼(약 6%) 줄어듭니다. 출력 화면에서 한 번씩 끌 수도 있습니다."),
    h("label", {}, "꼬리말 글"), footTpl,
    h("div", { class: "hint" }, "출력물 아래 왼쪽에 찍는 글의 틀. {날짜} = 20261212, {학원} = 위의 '학원·반 이름', {학생} = 출력 화면에서 고른 받는 학생, {선생님}. 출력 화면에서 바꾸면 마지막에 쓴 것을 기억합니다."),
    h("label", {}, "만든 PDF 보관 폴더"), h("div", { class: "row" }, outDir,
      h("button", { title: "지금 보관 폴더를 탐색기로 열기", onclick: () => openPath(S.settings.print_dir) }, "열기"),
      h("button", { title: "작업폴더\\출력 으로 되돌리기", onclick: () => { outDir.value = ""; } }, "기본으로")),
    h("div", { class: "hint" }, "일부 출력으로 만든 PDF 를 두는 곳. 비우면 작업폴더\\출력. 전체 경로로 적습니다(예: D:\\학습지\\출력). 없는 폴더면 저장할 때 만듭니다."),
    h("label", {}, "보관 일수"), h("div", { class: "row" }, keepDays, h("span", { class: "muted" }, "일 (0 = 지우지 않음)")),
    h("div", { class: "hint" }, "이 일수가 지난 출력 PDF 는 다음에 출력할 때 지웁니다. 이 프로그램이 만든 PDF 만 지우므로 보관 폴더에 다른 파일이 있어도 안전합니다. QR 출력 기록(작업폴더\\출력기록)은 지우지 않습니다.")));
  async function defaultSetup() {
    const chk = (label, on = true) => { const c = h("input", { type: "checkbox", checked: on }); return [c, h("label", { style: "display:block;margin:4px 0" }, c, " " + label)]; };
    const [scC, scL] = chk("바탕화면에 '학습관리' 바로가기 만들기");
    const [plC, plL] = chk("Claude 플러그인 설치(터미널·VS Code 의 Claude Code 에서도 쓰기 · 1~2분)", false);
    const ok = await modal("기본설정", h("div", { style: "max-width:560px" },
      h("p", {}, "프로그램을 받은 폴더에서 기본 설정을 합니다."),
      h("ul", {}, h("li", {}, "작업 폴더 → ", h("b", {}, (S.settings.app_dir || "프로그램 폴더") + "\\data")),
        h("li", {}, "지침·문제은행·제출함·학생 폴더와 기본 지침을 만듭니다(이미 있는 파일은 덮어쓰지 않음)."),
        h("li", {}, "지금 작업 폴더(" + S.settings.root + ")의 자료는 지우거나 옮기지 않습니다.")), scL, plL),
      [{ label: "취소", value: false }, { label: "기본설정 하기", value: true, class: "primary" }]);
    if (!ok) return;
    await safe(async () => {
      toast("기본설정 중…");
      const r = await api("POST", "/setup/default", { shortcut: scC.checked, plugin: plC.checked });
      S.settings = r.settings;
      await loadSettings(); await Promise.all([loadStudents(), loadGuides()]); await loadSubmissions();
      if (inputs.data_root) inputs.data_root.value = S.settings.data_root || "";
      await modal("기본설정 " + (r.ok ? "완료" : "— 일부 실패"), h("div", { style: "max-width:600px" },
        r.steps.map((x) => h("div", { style: "margin:6px 0" }, (x.ok ? "✔ " : "✖ ") + x.step, h("div", { class: "muted small", style: "white-space:pre-wrap" }, x.output || "")))),
        [{ label: "닫기", value: true, class: "primary" }]);
    });
  }
  async function save() {
    await safe(async () => {
      const dv = Number(dpiSel.value || dpiNum.value);
      if (!(dv >= 72 && dv <= 600)) throw new Error("가볍게 해상도는 72~600 dpi 사이로 적으세요.");
      const kd = Number(keepDays.value);
      if (!(Number.isInteger(kd) && kd >= 0 && kd <= 3650)) throw new Error("보관 일수는 0(지우지 않음)~3650 사이의 정수로 적으세요.");
      S.settings = await api("PUT", "/settings", { ...Object.fromEntries(Object.entries(inputs).map(([k, el]) => [k, el.value.trim()])),
        print_dpi: dv, print_stamp: stampChk.checked, print_out_dir: outDir.value.trim(), print_keep_days: kd, print_footer: footTpl.value });
      await loadSettings(); await Promise.all([loadStudents(), loadGuides()]); await loadSubmissions();
      toast("저장했습니다.", "ok");
    });
  }
});

// ================================================================== 업데이트 (GitHub)
ACTIONS.update = async () => {
  const body = h("div", { style: "max-width:600px;white-space:pre-wrap" }, "GitHub 에서 최신 판을 확인하는 중…");
  let info = null;
  const p = modal("업데이트", body, [{ label: "닫기", value: null }, { label: "최신 판으로 갱신", class: "primary", onClick: async () => {
    if (!info?.ok) return false;
    if (info.method === "exe" && !info.has_asset) { await webExternal(info.repo + "/releases"); return false; }
    if (!info.newer && !(await confirmBox("이미 최신 판입니다. 그래도 다시 받을까요?", "다시 받기"))) return false;
    body.textContent = "받는 중… (작업 자료·설정·학생 기록은 건드리지 않습니다)" + (info.size_mb ? `\n약 ${info.size_mb}MB — 몇 분 걸릴 수 있습니다.` : "");
    try {
      const r = await api("POST", "/update/apply");
      const lines = ["✔ 갱신했습니다. " + (r.output || "")];
      if (r.backup) lines.push("바뀐 파일의 이전 판: " + r.backup);
      if (r.pip_ok === false) lines.push("⚠ 필요한 패키지 설치 실패 — 설치.bat 을 다시 실행하세요.\n" + (r.pip || ""));
      if (r.restart) {
        if (await confirmBox(lines.join("\n") + "\n\n프로그램을 다시 시작해야 새 판이 적용됩니다. 지금 다시 시작할까요?", "다시 시작")) {
          await api("POST", "/update/restart").catch(() => {});
          body.textContent = "다시 시작하는 중…";
          return false;
        }
      } else lines.push("바뀐 파일이 없습니다.");
      body.textContent = lines.join("\n");
    } catch (e) { body.textContent = "✖ " + e.message; }
    return false;
  } }]);
  try {
    info = await api("GET", "/update/check");
    if (!info.ok) body.textContent = "✖ " + info.error;
    else body.textContent = [
      `지금 판: ${info.version}` + (info.local_commit ? ` (${info.local_commit})` : ""),
      `GitHub 최신: ${info.remote_version || "?"}` + (info.remote_commit ? ` (${info.remote_commit})` : "") + ` ${info.date ? info.date.slice(0, 10) : ""}`,
      info.message ? `  └ ${info.message}` : "",
      "",
      info.newer ? "새 판이 있습니다." : "최신 판입니다.",
      info.method === "exe" ? (info.has_asset ? `GitHub 배포본(zip, 약 ${info.size_mb}MB)을 받아 둔 뒤, 프로그램을 끄고 프로그램 파일만 바꾸고 다시 띄웁니다.` : "GitHub 배포본에 zip 이 없습니다. 버튼을 누르면 GitHub 를 엽니다.")
        : info.method === "git" ? "git 저장소입니다: git pull 로 갱신합니다(고친 파일이 있으면 멈춥니다)."
        : "ZIP 으로 받은 폴더입니다: 코드 파일만 덮어쓰고, 바뀌는 파일은 _업데이트백업 에 남깁니다.",
      "작업 자료(" + S.settings.root + ")·설정·학생 기록은 그대로 둡니다.",
    ].filter((x, i) => x !== "" || i === 3).join("\n");
  } catch (e) { body.textContent = "✖ " + e.message; }
  return p;
};
