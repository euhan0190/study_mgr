/* 화면 ↔ Claude(MCP 도구) 연결: 지금 화면 상태를 서버에 올리고, Claude 가 한 일을 화면에 반영 */
"use strict";
(() => {
  let seq = null, lastSent = "", lastAt = 0;
  function snapshot() {
    const t = currentTab();
    return {
      student: S.student, guide: S.guide, photo_folder: S.photoFolder, exam_folder: S.examFolder,
      exam_files: S.examFiles || [],
      active_tab: t ? { kind: t.kind, title: t.title } : null,
      open_tabs: S.tabs.map((x) => `${x.kind}: ${x.title}`),
    };
  }
  async function pushState() {
    const body = JSON.stringify(snapshot());
    if (body === lastSent && Date.now() - lastAt < 3000) return;
    lastSent = body; lastAt = Date.now();
    await fetch("/api/bridge/state", { method: "PUT", headers: { "Content-Type": "application/json" }, body });
  }
  async function apply(c) {
    if (c.op === "record_saved") {
      await loadStudents();
      if (c.student === S.student) await loadSubmissions();
      refreshTabs("결과"); refreshTabs("기록"); refreshTabs("검토");
      await loadReviewCount();
      openRecordTab(c.folder);
      const n = (S.reviewPending || []).find((x) => x.folder === c.folder)?.review.length;
      toast(c.msg || `${c.student} 채점 결과를 저장했습니다.` + (n ? ` 확인 필요 ${n}문항 — '🔎 검토' 에서 확인하세요.` : " 재시험지·보고서를 만들었습니다."), n ? "" : "ok");
    } else if (c.op === "guides_changed") {
      await loadGuides(); refreshTabs("지침");
      toast(`지침 '${c.name}' 을 저장했습니다.`, "ok");
    } else if (c.op === "show") {
      if (c.what === "record" && c.folder) openRecordTab(c.folder);
      else if (c.what === "history" && c.student) openHistoryTab(c.student);
      else if (c.what === "guide" && c.name) openGuideTab(c.name);
      else if (c.what === "action" && ACTIONS[c.act]) ACTIONS[c.act]();   // 예: {act: "sigma"}, "claude.toggle"
    }
  }
  async function poll() {
    try {
      const r = await (await fetch(`/api/bridge/commands?after=${seq ?? 1e12}`)).json();
      if (seq === null) seq = r.seq;            // 화면을 열기 전에 쌓인 일은 다시 하지 않는다
      else for (const c of r.commands) { seq = Math.max(seq, c.id); try { await apply(c); } catch (e) { toast(e.message, "err"); } }
      if (r.seq < seq) seq = r.seq;
      await pushState();
    } catch { /* 서버 재시작 중 */ }
    setTimeout(poll, 1000);
  }
  window.addEventListener("load", () => setTimeout(poll, 800));
})();
