/* 학습관리 화면 — Vanilla JS. 공통 도구 · 상태 · 탭 · 왼쪽 패널 */
"use strict";

// ------------------------------------------------------------------ 공통
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "html") el.innerHTML = v;
    else if (k === "class") el.className = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) if (c != null && c !== false) el.append(c instanceof Node ? c : document.createTextNode(c));
  return el;
}
const svg = (tag, attrs = {}) => { const e = document.createElementNS("http://www.w3.org/2000/svg", tag); for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); return e; };

class ApiError extends Error {
  constructor(status, data) { super(data.message || `HTTP ${status}`); this.status = status; this.code = data.code; this.data = data; }
}
async function api(method, path, body) {
  const opt = { method, headers: {} };
  if (body !== undefined) { opt.headers["Content-Type"] = "application/json"; opt.body = JSON.stringify(body); }
  const r = await fetch("/api" + path, opt);
  const ct = r.headers.get("content-type") || "";
  const data = ct.includes("json") ? await r.json() : await r.text();
  if (!r.ok) throw new ApiError(r.status, typeof data === "object" ? data : { message: data });
  return data;
}
const qs = (o) => new URLSearchParams(Object.entries(o).filter(([, v]) => v != null && v !== "")).toString();

function toast(msg, kind = "") {
  const t = h("div", { class: "toast " + kind }, msg);
  $("#toast-root").append(t);
  setTimeout(() => t.remove(), kind === "err" ? 8000 : 3500);
}
function status(msg) { $("#st-msg").textContent = msg || ""; }
async function safe(fn) { try { return await fn(); } catch (e) { toast(e.message, "err"); } }
async function copyText(text) {
  try { await navigator.clipboard.writeText(text); return true; }
  catch { const ta = h("textarea", {}, text); document.body.append(ta); ta.select(); const ok = document.execCommand("copy"); ta.remove(); return ok; }
}
async function openPath(path) { await safe(() => api("POST", "/open", { path })); }

// ------------------------------------------------------------------ 모달
function modal(title, body, buttons = [], opts = {}) {
  return new Promise((resolve) => {
    const back = h("div", { class: "modal-back" });
    const close = (v) => { back.remove(); document.removeEventListener("keydown", onKey, true); resolve(v); };
    const footer = h("footer", {}, buttons.map((b) => h("button", { class: b.class || "", onclick: async () => {
      if (b.onClick) { const r = await b.onClick(); if (r === false) return; close(r === undefined ? b.value : r); } else close(b.value);
    } }, b.label)));
    const box = h("div", { class: "modal" }, h("header", {}, title, h("span", { class: "x", onclick: () => close(null) }, "✕")),
      h("div", { class: "body" }, body), buttons.length ? footer : null);
    if (opts.width) box.style.width = opts.width;
    back.append(box);
    back.addEventListener("mousedown", (e) => { if (e.target === back && opts.backdropClose) close(null); });
    const onKey = (e) => {
      if (e.key === "Escape") { e.stopPropagation(); close(null); }
      if (e.key === "Enter" && opts.enterValue !== undefined && e.target.tagName !== "TEXTAREA") { e.preventDefault(); e.stopPropagation(); footer.querySelector("button.primary")?.click(); }
    };
    document.addEventListener("keydown", onKey, true);
    $("#modal-root").append(back);
    setTimeout(() => (box.querySelector("[autofocus]") || box.querySelector("input,select,textarea"))?.focus(), 30);
  });
}
async function confirmBox(msg, okLabel = "확인") {
  return modal("확인", h("div", { style: "white-space:pre-wrap;max-width:520px" }, msg),
    [{ label: "취소", value: false }, { label: okLabel, value: true, class: "primary" }], { enterValue: true });
}
async function promptBox(title, label, value = "") {
  const inp = h("input", { value, autofocus: true, style: "width:100%" });
  return modal(title, h("div", {}, h("div", { class: "muted", style: "margin-bottom:6px;white-space:pre-wrap" }, label), inp),
    [{ label: "취소", value: null }, { label: "확인", class: "primary", onClick: () => inp.value.trim() || null }], { enterValue: true });
}
function viewImage(path, caption) {
  modal(caption || "사진", h("div", { class: "viewer" }, h("img", { src: "/api/thumb?" + qs({ path, side: 2000 }) })), [], { backdropClose: true });
}

// ------------------------------------------------------------------ 상태
const S = {
  settings: null, students: [], guides: [], student: null, guide: null,
  photoFolder: null, examFolder: null, examFiles: [], tabs: [], active: null, seq: 0,
};

async function loadSettings() {
  S.settings = await api("GET", "/settings");
  document.body.dataset.theme = S.settings.theme || "light";
  $("#st-root").textContent = "작업 폴더: " + S.settings.root;
}

// ------------------------------------------------------------------ 탭
// 탭 종류 → 색(k-*)과 상단 버튼. 지금 보는 화면의 상단 버튼이 그 색으로 채워진다.
const KINDS = { 채점: ["grade", "grade"], 결과: ["result", "history"], 기록: ["result", "history"], 지침: ["guide", "guides"],
  문제은행: ["exam", "exams"], 학생: ["student", "student"], 설정: ["settings", "settings"], 웹: ["sigma", "sigma"], 학원: ["sigma", "sigma.manage"],
  검토: ["review", "review"], 출력: ["exam", "exams"] };
function openTab(key, kind, title, build) {
  const old = S.tabs.find((t) => t.key === key);
  if (old) { activate(old.id); old.refresh?.(); return old; }
  const id = ++S.seq;
  const pane = h("div", { class: "tabpane" });
  const t = { id, key, kind, title, pane };
  const kc = "k-" + (KINDS[kind]?.[0] || "settings");
  pane.classList.add(kc);
  const el = h("div", { class: "tab " + kc, title, onmousedown: (e) => { if (e.button === 1) { e.preventDefault(); closeTab(id); } } },
    h("span", { class: "k" }, kind), h("span", { class: "title" }, title),
    h("span", { class: "x", title: "닫기", onclick: (e) => { e.stopPropagation(); closeTab(id); } }, "✕"));
  el.addEventListener("click", () => activate(id));
  t.el = el;
  S.tabs.push(t);
  $("#tabbar").append(el);
  $(".empty-hint")?.remove();
  $("#tabbody").append(pane);
  build(t);
  activate(id);
  return t;
}
function setTabTitle(t, title) { t.title = title; t.el.querySelector(".title").textContent = title; t.el.title = title; }
function activate(id) {
  const prev = currentTab();
  S.active = id;
  if (prev && prev.id !== id) prev.onHide?.();
  for (const t of S.tabs) { const on = t.id === id; t.el.classList.toggle("active", on); t.pane.classList.toggle("active", on); }
  const t = currentTab(); if (t) t.onShow?.();
  markNav();
}
function markNav() {
  const act = KINDS[currentTab()?.kind]?.[1];
  document.querySelectorAll(".topbar [data-act]").forEach((b) => b.classList.toggle("on", !!act && b.dataset.act === act));
}
function currentTab() { return S.tabs.find((t) => t.id === S.active) || null; }
function closeTab(id) {
  const i = S.tabs.findIndex((t) => t.id === id);
  if (i < 0) return;
  const [t] = S.tabs.splice(i, 1);
  if ((t.dirty || t.isDirty?.()) && !confirm(`'${t.title}' 의 바뀐 내용을 저장하지 않고 닫을까요?`)) { S.tabs.splice(i, 0, t); return; }
  t.el.remove(); t.pane.remove(); t.onClose?.();
  if (S.active === id) { const n = S.tabs[Math.min(i, S.tabs.length - 1)]; if (n) activate(n.id); else { S.active = null; markNav(); } }
}
function refreshTabs(kind, key) { S.tabs.filter((t) => (!kind || t.kind === kind) && (!key || t.key === key)).forEach((t) => t.refresh?.()); }

// ------------------------------------------------------------------ 왼쪽: 학생 · 제출 사진 · 지침
async function loadStudents() {
  S.students = await api("GET", "/students");
  renderStudents();
}
function renderStudents() {
  const q = $("#stu-q").value.trim();
  const list = $("#stu-list");
  list.replaceChildren();
  const rows = S.students.filter((s) => !q || [s.name, s.info?.학년, s.info?.학교, s.info?.반].some((v) => (v || "").includes(q)));
  $("#st-count").textContent = S.students.length ? `${S.students.length}명` : "";
  if (!rows.length) list.append(h("li", { class: "empty" }, S.students.length ? "검색 결과 없음" : "＋ 학생 버튼으로 추가하세요"));
  for (const s of rows) {
    const inactive = s.info?.상태 && s.info.상태 !== "재원";
    const li = h("li", { class: (s.name === S.student ? "sel" : "") + (inactive ? " inactive" : ""),
      title: [s.info?.학년, s.info?.학교, s.info?.상태, s.last ? `최근 채점 ${s.last}` : "채점 기록 없음"].filter(Boolean).join(" · "),
      onclick: () => selectStudent(s.name), ondblclick: () => ACTIONS.grade() },
      h("span", { class: "nm" }, s.name, s.info?.학년 ? h("span", { class: "meta" }, " " + s.info.학년) : null),
      s.new_photos ? h("span", { class: "new", title: "가장 최근 제출 폴더" }, s.new_photos.replace(/^\d{4}-/, "")) : null,
      h("span", { class: "meta" }, s.last_score != null ? Math.round(s.last_score) + "점" : ""));
    list.append(li);
  }
}
async function selectStudent(name) {
  S.student = name; S.photoFolder = null;
  renderStudents();
  await loadSubmissions();
  refreshTabs("채점");
}
async function loadSubmissions() {
  const list = $("#sub-list");
  list.replaceChildren();
  $("#sub-who").textContent = S.student || "";
  if (!S.student) { list.append(h("li", { class: "empty" }, "학생을 고르세요")); return; }
  const st = await api("GET", "/students/" + encodeURIComponent(S.student));
  S.submissions = st.submissions;
  if (!S.photoFolder && st.submissions.length) S.photoFolder = st.submissions[0].folder;
  if (!st.submissions.length) list.append(h("li", { class: "empty" }, "제출 사진 없음"));
  for (const sub of st.submissions) {
    list.append(h("li", { class: sub.folder === S.photoFolder ? "sel" : "", title: sub.folder,
      onclick: () => { S.photoFolder = sub.folder; loadSubmissions(); refreshTabs("채점"); },
      ondblclick: () => openPath(sub.folder) },
      h("span", { class: "nm" }, sub.name), h("span", { class: "meta" }, `${sub.photos.length}장`)));
  }
}
async function loadGuides() {
  S.guides = await api("GET", "/guides");
  const sel = $("#guide-sel");
  const keep = S.guide || localStorage.getItem("grader.guide");
  sel.replaceChildren(...S.guides.map((g) => h("option", { value: g.name }, g.name + (g.subject ? ` (${g.subject})` : ""))));
  if (S.guides.some((g) => g.name === keep)) sel.value = keep;
  S.guide = sel.value || null;
}

// ------------------------------------------------------------------ 동작
const ACTIONS = {
  "theme.toggle": async () => { S.settings = await api("PUT", "/settings", { theme: S.settings.theme === "dark" ? "light" : "dark" }); document.body.dataset.theme = S.settings.theme; },
};
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-act]");
  if (b && ACTIONS[b.dataset.act]) { e.preventDefault(); ACTIONS[b.dataset.act](); }
});
document.addEventListener("keydown", (e) => {
  if ($("#modal-root").children.length) return;
  if (e.ctrlKey && !e.shiftKey && (e.key === "g" || e.key === "G")) { e.preventDefault(); ACTIONS.grade(); }
  if (e.ctrlKey && (e.key === "w" || e.key === "W") && S.active) { e.preventDefault(); closeTab(S.active); }
});

$("#stu-q").addEventListener("input", renderStudents);
$("#stu-add").addEventListener("click", async () => {
  const name = await promptBox("새 학생", "학생 이름");
  if (!name) return;
  await safe(async () => { await api("POST", "/students", { name }); await loadStudents(); await selectStudent(name); toast(`${name} 학생을 추가했습니다.`, "ok"); });
});
$("#stu-import").addEventListener("click", () => $("#stu-file").click());
$("#stu-file").addEventListener("change", async (e) => {
  const f = e.target.files[0]; e.target.value = "";
  if (!f) return;
  const b64 = await new Promise((res) => { const fr = new FileReader(); fr.onload = () => res(String(fr.result).split(",")[1] || ""); fr.readAsDataURL(f); });
  const r = await safe(() => api("POST", "/students/import", { b64 }));
  if (!r) return;
  await loadStudents();
  modal("학생 가져오기 결과", h("div", { style: "max-width:560px;line-height:1.7" },
    h("div", {}, h("b", {}, `새로 추가 ${r.added.length}명`), ` · 정보 바뀜 ${r.updated.length}명 · 그대로 ${r.unchanged}명` + (r.skipped ? ` · 이름 없어 건너뜀 ${r.skipped}줄` : "")),
    r.added.length ? h("div", { class: "muted small" }, "추가: " + r.added.join(", ")) : null,
    r.updated.length ? h("div", { class: "muted small" }, "바뀜: " + r.updated.join(", ")) : null,
    h("div", { class: "muted small", style: "margin-top:6px" }, "가져온 칸: " + r.columns.join(", ") + (r.ignored_columns.length ? " · 쓰지 않은 칸: " + r.ignored_columns.join(", ") : ""))),
    [{ label: "닫기", value: null, class: "primary" }]);
});
$("#sub-new").addEventListener("click", async () => {
  if (!S.student) return toast("학생을 먼저 고르세요.");
  await safe(async () => { const r = await api("POST", `/students/${encodeURIComponent(S.student)}/inbox`, {}); status("사진을 넣을 폴더: " + r.folder); });
});
$("#sub-refresh").addEventListener("click", () => safe(async () => { await loadStudents(); await loadSubmissions(); refreshTabs("채점"); }));
$("#guide-sel").addEventListener("change", (e) => { S.guide = e.target.value; localStorage.setItem("grader.guide", S.guide); refreshTabs("채점"); });
$("#guide-edit").addEventListener("click", () => S.guide && openGuideTab(S.guide));

window.addEventListener("load", async () => {
  await safe(async () => {
    await loadSettings();
    await Promise.all([loadStudents(), loadGuides()]);
    const last = localStorage.getItem("grader.student");
    if (last && S.students.some((s) => s.name === last)) await selectStudent(last);
    else await loadSubmissions();
  });
});
window.addEventListener("beforeunload", () => { if (S.student) localStorage.setItem("grader.student", S.student); });

// 주소로 바로 열기(점검·바로가기용): /?student=이름&tab=grade|history|review|guides|exams|settings&record=폴더&review=폴더
window.addEventListener("load", () => setTimeout(async () => {
  const p = new URLSearchParams(location.search);
  if (p.get("student")) await selectStudent(p.get("student"));
  const tab = p.get("tab");
  if (tab && ACTIONS[tab]) ACTIONS[tab]();
  if (p.get("record")) openRecordTab(p.get("record"));
  if (p.get("review")) openReviewTab(p.get("review"));
  if (p.get("claude") === "1") clToggle(true);
}, 300));
