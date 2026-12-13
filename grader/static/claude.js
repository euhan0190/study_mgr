/* Claude 대화 패널 · 플러그인 창 (dbmgr 와 같은 방식).
   서버가 이 PC 의 Claude Code(claude -p)를 돌리고, Claude 는 학습관리 MCP 도구로 사진·문제지를 보고 채점한다. */
"use strict";

const CL = {
  open: false, run: null, after: 0, session: null, msgs: [], cur: null, timer: null,
  KEY: "grader.claude.chat", UI: "grader.claude.ui",
};

// ------------------------------------------------------------------ 패널 틀
const clPanel = h("aside", { id: "claude-panel", class: "claude-panel" });
const clSplit = h("div", { class: "claude-split", title: "끌어서 너비 조절" });
const clLog = h("div", { class: "cl-log" });
const clInput = h("textarea", { class: "cl-input", rows: 3, placeholder: "Claude 에게 요청 (Enter 보내기 · Shift+Enter 줄바꿈)\n예) 홍길동 수학_서술형 지침으로 채점해줘" });
const clSend = h("button", { class: "primary", onclick: () => clSendMsg() }, "보내기");
const clStop = h("button", { class: "danger hidden", onclick: () => clStopRun() }, "■ 중지");
const clModel = h("select", { title: "모델(비우면 Claude Code 기본)", onchange: async () => {
  try { await api("PUT", "/claude/model", { model: clModel.value }); toast("모델: " + (clModel.value || "기본"), "ok"); } catch (e) { toast(e.message, "err"); }
} }, [["", "모델: 기본"], ["opus", "Opus"], ["sonnet", "Sonnet"], ["haiku", "Haiku"]].map(([v, l]) => h("option", { value: v }, l)));
const clState = h("span", { class: "muted small cl-state" });
clPanel.append(
  h("div", { class: "cl-head" }, h("b", {}, "Claude"), clState, h("span", { class: "spacer" }), clModel,
    h("button", { title: "대화 지우고 새로 시작", onclick: () => clNew() }, "새 대화"),
    h("button", { title: "플러그인 설치·설치 안내", onclick: () => openPluginDialog() }, "플러그인"),
    h("button", { class: "icon", title: "패널 닫기 (Ctrl+Shift+K)", onclick: () => clToggle(false) }, "✕")),
  clLog,
  h("div", { class: "cl-foot" }, clInput, h("div", { class: "cl-btns" }, clSend, clStop)));
document.querySelector(".layout").append(clSplit, clPanel);

function clToggle(open = !CL.open) {
  CL.open = open;
  document.querySelector(".layout").classList.toggle("cl-open", open);
  clSaveUi();
  if (open) { clCheck(); setTimeout(() => clInput.focus(), 50); }
  window.dispatchEvent(new Event("resize"));
  }
function clSaveUi() { try { localStorage.setItem(CL.UI, JSON.stringify({ open: CL.open, w: clPanel.style.width })); } catch {} }
clSplit.addEventListener("mousedown", (e) => {
  e.preventDefault();
  const x0 = e.clientX, w0 = clPanel.getBoundingClientRect().width;
  const mv = (ev) => { clPanel.style.width = Math.min(Math.max(w0 + (x0 - ev.clientX), 300), window.innerWidth * 0.7) + "px"; };
  const up = () => { document.removeEventListener("mousemove", mv); document.removeEventListener("mouseup", up); clSaveUi(); };
  document.addEventListener("mousemove", mv); document.addEventListener("mouseup", up);
});
ACTIONS["claude.toggle"] = () => clToggle();
ACTIONS["plugin"] = () => openPluginDialog();
document.addEventListener("keydown", (e) => {
  if (e.ctrlKey && e.shiftKey && !e.altKey && (e.key === "K" || e.key === "k")) { e.preventDefault(); clToggle(); }
});
clInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); e.stopPropagation(); clSendMsg(); }
});

let clChecked = null;
async function clCheck(force) {
  if (clChecked && !force) return clChecked;
  clState.textContent = "확인 중…";
  try {
    clChecked = await api("GET", "/claude/status");
    clModel.value = clChecked.model || "";
    clState.textContent = clChecked.version ? clChecked.version.replace(" (Claude Code)", "") : "Claude Code 없음";
    if (!clChecked.claude && !CL.msgs.length) clNotice();
  } catch (e) { clState.textContent = ""; }
  return clChecked;
}
function clNotice() {
  clLog.append(h("div", { class: "cl-msg sys" },
    "이 PC 에서 Claude Code 를 찾지 못했습니다. 대화 패널은 Claude Code(로그인된 계정)로 동작합니다. ",
    h("a", { onclick: () => openPluginDialog() }, "설치 안내 보기")));
}

// ------------------------------------------------------------------ 대화 기록(이 PC 에 보관 — 다시 열어도 이어서)
function clSave() {
  const msgs = CL.msgs.slice(-80).map((m) => { const { el, ...rest } = m; return rest; });
  try { localStorage.setItem(CL.KEY, JSON.stringify({ session: CL.session, msgs, run: CL.run })); } catch {}
}
function clLoad() {
  try {
    const d = JSON.parse(localStorage.getItem(CL.KEY) || "null");
    if (d) { CL.session = d.session; CL.msgs = d.msgs || []; CL.resume = d.run || null; }
  } catch {}
  clLog.replaceChildren();
  const last = CL.msgs[CL.msgs.length - 1];
  CL.msgs.forEach((m) => { if (!(CL.resume && m === last && m.r === "claude")) clLog.append(clRender(m)); });
  if (!CL.msgs.length) clWelcome();
  clLog.scrollTop = clLog.scrollHeight;
  if (CL.resume) {    // 답하는 중에 화면을 다시 불러왔으면 서버에 남은 실행을 처음부터 다시 받아 이어 본다
    CL.run = CL.resume; CL.resume = null; CL.after = 0;
    if (last && last.r === "claude") { last.blocks = []; delete last.err; delete last.meta; CL.cur = last; }
    else { CL.cur = { r: "claude", blocks: [] }; CL.msgs.push(CL.cur); }
    clRerender(); clBusy(true); clPoll();
  }
}
function clWelcome() {
  clLog.append(h("div", { class: "cl-msg sys" },
    h("div", {}, h("b", {}, "Claude 가 답안 사진과 문제지를 보고 지침대로 채점합니다.")),
    h("ul", {},
      h("li", {}, "채점 탭의 “▶ Claude 로 채점” 또는 “홍길동 수학_서술형 지침으로 채점해줘”"),
      h("li", {}, "“홍길동 지난 시험 기록 보여줘” — 결과"),
      h("li", {}, "“영어 받아쓰기 지침 만들어줘. 철자 틀리면 오답” — 지침 저장"),
      h("li", {}, "Claude 는 학습관리 도구만 씁니다. 카톡은 선생님이 직접 보냅니다."))));
}
function clNew() {
  if (CL.run) return toast("답하는 중에는 새 대화를 시작할 수 없습니다.");
  CL.session = null; CL.msgs = []; clSave(); clLoad();
}

// ------------------------------------------------------------------ 표시
function clInline(s) {
  return esc(s)
    .replace(/`([^`\n]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*\n]+)\*\*/g, "<b>$1</b>")
    .replace(/(^|[^*])\*([^*\n]+)\*(?!\*)/g, "$1<i>$2</i>");
}
function clMdText(plain) {
  // 마크다운 글: 제목, 목록, 표, 구분선, 굵게·기울임·`인라인`, 줄바꿈
  const lines = plain.replace(/^\n+|\n+$/g, "").split("\n");
  const out = [];
  const cells = (l) => l.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
  for (let i = 0; i < lines.length; i++) {
    const l = lines[i];
    if (/^\s*\|.*\|\s*$/.test(l) && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1] || "")) {   // 표
      const head = cells(l); i += 2;
      const rows = [];
      while (i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i])) rows.push(cells(lines[i++]));
      i--;
      out.push("<table class='cl-table'><thead><tr>" + head.map((c) => `<th>${clInline(c)}</th>`).join("") + "</tr></thead><tbody>" +
        rows.map((r) => "<tr>" + r.map((c) => `<td>${clInline(c)}</td>`).join("") + "</tr>").join("") + "</tbody></table>");
    } else if (/^\s*([-*+]|\d+\.)\s+/.test(l)) {                                    // 목록
      const ol = /^\s*\d+\./.test(l);
      const items = [];
      while (i < lines.length && /^\s*([-*+]|\d+\.)\s+/.test(lines[i])) items.push(lines[i++].replace(/^\s*([-*+]|\d+\.)\s+/, ""));
      i--;
      out.push(`<${ol ? "ol" : "ul"}>` + items.map((x) => `<li>${clInline(x)}</li>`).join("") + `</${ol ? "ol" : "ul"}>`);
    } else if (/^#{1,4}\s+/.test(l)) out.push(`<div class="cl-h">${clInline(l.replace(/^#{1,4}\s+/, ""))}</div>`);
    else if (/^\s*(-{3,}|\*{3,})\s*$/.test(l)) out.push("<hr>");
    else if (!l.trim()) out.push("<div class='cl-gap'></div>");
    else out.push(`<div>${clInline(l)}</div>`);
  }
  return out.join("");
}
function clHtmlFrame(code) {
  // Claude 가 ```html 블록으로 준 화면을 그대로 그린다. 스크립트는 막은 iframe(sandbox) 안에서만.
  const dark = document.body.dataset.theme === "dark";
  const base = `<!DOCTYPE html><html><head><meta charset="utf-8"><base target="_blank"><style>
    html,body{margin:0;padding:6px 2px;background:transparent;color:${dark ? "#e5e7eb" : "#1f2328"};
      font:13px/1.55 "Malgun Gothic","맑은 고딕",sans-serif;word-break:break-word}
    table{border-collapse:collapse;margin:4px 0}th,td{border:1px solid ${dark ? "#343a42" : "#d9dde3"};padding:3px 7px;text-align:left;vertical-align:top}
    th{background:${dark ? "#23272d" : "#f3f4f6"}}img{max-width:100%}h1,h2,h3,h4{margin:.4em 0 .3em;line-height:1.3}
  </style></head><body>`;
  const doc = /<html[\s>]/i.test(code) ? code : base + code + "</body></html>";
  const fr = h("iframe", { class: "cl-frame", sandbox: "allow-same-origin allow-popups", srcdoc: doc });
  const fit = () => { try { const d = fr.contentDocument; if (d?.documentElement) fr.style.height = Math.min(d.documentElement.scrollHeight + 4, 2000) + "px"; } catch {} };
  fr.addEventListener("load", () => {
    fit(); setTimeout(fit, 200);
    try { fr.contentDocument.querySelectorAll("img").forEach((im) => im.addEventListener("load", fit)); } catch {}
  });
  return fr;
}
function clMd(text) {
  // ```html 블록은 HTML 로 그리고, 나머지 ``` 블록은 코드(복사 버튼), 글은 마크다운으로 표시
  const root = h("div", { class: "cl-md" });
  const parts = String(text || "").split(/```([\w-]*)\n?([\s\S]*?)(```|$)/g);
  for (let i = 0; i < parts.length; i += 4) {
    const plain = parts[i];
    if (plain && plain.trim()) root.append(h("div", { html: clMdText(plain) }));
    if (i + 3 < parts.length) {
      const lang = (parts[i + 1] || "").toLowerCase(), code = parts[i + 2].replace(/\n$/, ""), closed = parts[i + 3] === "```";
      if (lang === "html" && closed) {
        const src = h("pre", { class: "hidden" }, code);
        root.append(h("div", { class: "cl-html" },
          clHtmlFrame(code), src,
          h("div", { class: "cl-code-btns" },
            h("button", { onclick: () => navigator.clipboard.writeText(code).then(() => toast("복사했습니다.", "ok")) }, "HTML 복사"),
            h("button", { onclick: (e) => { src.classList.toggle("hidden"); e.target.textContent = src.classList.contains("hidden") ? "소스 보기" : "소스 숨기기"; } }, "소스 보기"))));
        continue;
      }
      if (lang === "html") { root.append(h("div", { class: "cl-code" }, h("pre", { class: "muted" }, "HTML 만드는 중…"))); continue; }
      root.append(h("div", { class: "cl-code" },
        h("pre", {}, code),
        h("div", { class: "cl-code-btns" },
          h("button", { onclick: () => navigator.clipboard.writeText(code).then(() => toast("복사했습니다.", "ok")) }, "복사"))));
    }
  }
  return root;
}
function clToolEl(tl) {
  return h("details", { class: "cl-tool" + (tl.error ? " err" : "") + (tl.result === undefined ? " run" : "") },
    h("summary", {}, (tl.result === undefined ? "⏳ " : tl.error ? "✖ " : "✔ ") + tl.name, h("span", { class: "muted" }, " " + clToolHint(tl))),
    h("div", { class: "muted small" }, "입력"), h("pre", {}, tl.input || ""),
    tl.result !== undefined ? [h("div", { class: "muted small" }, "결과"), h("pre", {}, tl.result)] : null);
}
function clToolHint(tl) {
  try { const i = JSON.parse(tl.input || "{}"); return (i.student || i.name || i.file || i.hint || (i.index ? "#" + i.index : "") || i.folder || "").toString().replace(/\s+/g, " ").slice(0, 60); }
  catch { return ""; }
}
function clRender(m) {
  if (m.r === "user") return h("div", { class: "cl-msg user" }, h("div", { class: "cl-md" }, m.text));
  const el = h("div", { class: "cl-msg claude" });
  for (const b of m.blocks || []) el.append(b.k === "tool" ? clToolEl(b) : clMd(b.text));
  if (m.err) el.append(h("div", { class: "cl-err" }, m.err));
  if (m.meta) el.append(h("div", { class: "muted small cl-meta" }, m.meta));
  return el;
}
function clRerender() {
  if (!CL.cur) return;
  const el = clRender(CL.cur);
  if (CL.cur.el && CL.cur.el.parentNode) CL.cur.el.replaceWith(el); else clLog.append(el);
  CL.cur.el = el;
  const nearBottom = clLog.scrollHeight - clLog.scrollTop - clLog.clientHeight < 160;
  if (nearBottom) clLog.scrollTop = clLog.scrollHeight;
}

// ------------------------------------------------------------------ 보내기·받기
async function clSendMsg() {
  const text = clInput.value.trim();
  if (!text || CL.run) return;
  const st = await clCheck();
  if (!st?.claude) { clNotice(); return; }
  clLog.querySelectorAll(".cl-msg.sys").forEach((x) => x.remove());
  const um = { r: "user", text };
  CL.msgs.push(um); clLog.append(clRender(um));
  clInput.value = "";
  CL.cur = { r: "claude", blocks: [] };
  CL.msgs.push(CL.cur);
  clRerender();
  clLog.scrollTop = clLog.scrollHeight;
  try {
    const r = await api("POST", "/claude/chat", { message: text, session: CL.session });
    CL.run = r.run; CL.after = 0;
    clSave(); clBusy(true);
    clPoll();
  } catch (e) {
    CL.cur.err = e.message; clRerender(); clFinish();
  }
}
function clBusy(b) {
  clSend.disabled = b; clStop.classList.toggle("hidden", !b);
  clState.textContent = b ? "답하는 중…" : (clChecked?.version || "").replace(" (Claude Code)", "");
}
async function clPoll() {
  if (!CL.run) return;
  let p;
  try { p = await api("GET", `/claude/chat/${CL.run}?after=${CL.after}`); }
  catch (e) {
    if (e.status === 404) CL.cur.err = "이 답은 받지 못했습니다(학습관리가 다시 시작됨).";
    else CL.cur.err = e.message;
    clRerender(); return clFinish();
  }
  CL.after = p.next;
  if (p.session) CL.session = p.session;
  const m = CL.cur;
  let changed = false;
  for (const e of p.events) {
    changed = true;
    if (e.t === "text") {
      const last = m.blocks[m.blocks.length - 1];
      if (last && last.k === "text") last.text += e.d; else m.blocks.push({ k: "text", text: e.d });
    } else if (e.t === "turn") {
      const last = m.blocks[m.blocks.length - 1];
      if (last && last.k === "text") last.text += "\n\n";
    } else if (e.t === "tool") {
      m.blocks.push({ k: "tool", id: e.id, name: e.name, input: e.input });
    } else if (e.t === "tool_result") {
      const tl = m.blocks.find((b) => b.k === "tool" && b.id === e.id);
      if (tl) { tl.result = e.text; tl.error = e.error; }
    } else if (e.t === "result") {
      if (!e.ok && e.text) m.err = e.text;
      const sec = e.ms ? (e.ms / 1000).toFixed(1) + "초" : "";
      m.meta = [sec, e.cost ? "$" + e.cost.toFixed(4) : ""].filter(Boolean).join(" · ");
    }
  }
  m.blocks.forEach((b) => { if (b.k === "text") b.text = b.text.replace(/^\n+/, ""); });
  if (changed) clRerender();
  if (p.done) return clFinish();
  CL.timer = setTimeout(clPoll, 350);
}
function clFinish() {
  clearTimeout(CL.timer);
  CL.run = null;
  if (CL.cur) { delete CL.cur.el; CL.cur.blocks = CL.cur.blocks.filter((b) => b.k !== "text" || b.text.trim()); }
  CL.cur = null;
  clBusy(false); clSave();
}
async function clStopRun() {
  if (!CL.run) return;
  try { await api("POST", `/claude/chat/${CL.run}/stop`); } catch (e) { toast(e.message, "err"); }
}

// ------------------------------------------------------------------ 플러그인 창(설치 버튼 + 설치 안내)
async function openPluginDialog() {
  const stBox = h("div", { class: "pl-status" }, "확인 중…");
  const out = h("pre", { class: "pl-out hidden" });
  const pathIn = h("input", { value: S.settings.claude_path || "", placeholder: "비우면 자동으로 찾음 (예: C:\\Users\\나\\.local\\bin\\claude.exe)", style: "width:100%" });
  const instBtn = h("button", { class: "primary", onclick: () => install() }, "플러그인 설치");
  const cmd = (c) => h("div", { class: "pl-cmd" }, h("code", {}, c), h("button", { onclick: () => navigator.clipboard.writeText(c).then(() => toast("복사했습니다.", "ok")) }, "복사"));
  const plugDir = h("code", {}, "…");
  const mkCmd = h("div", {});
  async function refresh() {
    stBox.textContent = "확인 중…";
    const s = await clCheck(true);
    if (!s) { stBox.textContent = "상태를 확인하지 못했습니다."; return; }
    plugDir.textContent = s.plugin_dir;
    mkCmd.replaceChildren(cmd(`claude plugin marketplace add "${s.plugin_dir}"`));
    const row = (k, v, ok) => h("div", {}, h("span", { class: "pl-k" }, k), h("b", { class: ok ? "ok" : ok === false ? "bad" : "" }, v));
    stBox.replaceChildren(
      row("Claude Code", s.version ? `${s.version} — ${s.claude}` : (s.claude ? `실행 실패 — ${s.error || ""}` : "설치되지 않음 (아래 1·2단계)"), !!s.version),
      row("학습관리 플러그인", s.plugin_installed ? "설치됨 (Claude Code 에서 학습관리 도구 사용 가능)" : s.plugin_installed === false ? "설치 안 됨 (선택)" : "-", s.plugin_installed),
      row("대화 패널", s.version && s.mcp ? "사용 가능 — 오른쪽 위 💬 Claude" : "Claude Code 설치 후 사용 가능", !!(s.version && s.mcp)));
    instBtn.textContent = s.plugin_installed ? "플러그인 다시 설치(업데이트)" : "플러그인 설치";
    instBtn.disabled = !s.version;
  }
  async function install() {
    instBtn.disabled = true; out.classList.remove("hidden"); out.textContent = "설치 중… (1분 정도 걸릴 수 있습니다)";
    try {
      const r = await api("POST", "/claude/install-plugin");
      out.textContent = r.steps.map((s) => `${s.ok ? "✔" : "✖"} ${s.step}\n${s.output}`).join("\n\n");
      toast(r.ok ? "플러그인을 설치했습니다. Claude Code 를 다시 시작하면 /mcp 에 grader 가 보입니다." : "설치하지 못했습니다. 아래 메시지를 확인하세요.", r.ok ? "ok" : "err");
    } catch (e) { out.textContent = e.message; toast(e.message, "err"); }
    await refresh();
  }
  async function savePath() {
    try { S.settings = await api("PUT", "/settings", { claude_path: pathIn.value }); toast("저장했습니다.", "ok"); await refresh(); }
    catch (e) { toast(e.message, "err"); }
  }
  const body = h("div", { class: "plugin-dlg" },
    h("h3", {}, "상태"), stBox,
    h("div", { class: "row", style: "margin-top:8px" }, instBtn, h("button", { onclick: () => refresh() }, "새로 고침"),
      h("button", { onclick: () => { clToggle(true); } }, "💬 대화 패널 열기")),
    out,
    h("h3", {}, "설치 안내"),
    h("ol", { class: "pl-steps" },
      h("li", {}, h("b", {}, "Claude Code 설치"), " — PowerShell 을 열고 실행:", cmd("irm https://claude.ai/install.ps1 | iex"),
        h("div", { class: "muted small" }, "Node.js 가 있으면 대신: "), cmd("npm install -g @anthropic-ai/claude-code")),
      h("li", {}, h("b", {}, "로그인"), " — 명령창에서 ", h("code", {}, "claude"), " 를 한 번 실행해 Claude 계정(Pro·Max·Team·Enterprise) 또는 API 키로 로그인합니다. 끝나면 ",
        h("code", {}, "/exit"), "."),
      h("li", {}, h("b", {}, "학습관리 다시 시작"), " — 새로 설치한 claude 를 찾도록 학습관리를 껐다 켭니다. 위 상태에 버전이 보이면 됩니다."),
      h("li", {}, h("b", {}, "대화 패널"), " — 오른쪽 위 ", h("b", {}, "💬 Claude"), " (Ctrl+Shift+K). 플러그인 설치 없이도 됩니다."),
      h("li", {}, h("b", {}, "(선택) 플러그인 설치"), " — 위 ", h("b", {}, "플러그인 설치"),
        " 버튼. 그러면 학습관리 밖의 Claude Code(터미널·VS Code)에서도 “지침대로 홍길동 채점해” 처럼 쓸 수 있습니다. 직접 하려면:",
        mkCmd, cmd("claude plugin install grader@grader-local"),
        h("div", { class: "muted small" }, "설치 후 Claude Code 를 다시 시작하고 /mcp 에 grader 가 보이는지 확인합니다. 학습관리가 켜져 있어야 동작합니다.")),
      h("li", {}, h("b", {}, "(선택) Claude Desktop 앱"), " — ", h("code", {}, "%APPDATA%\\Claude\\claude_desktop_config.json"), " 의 mcpServers 에 grader-mcp.exe 를 등록합니다. 위치: ", plugDir, h("code", {}, "\\grader\\bin\\grader-mcp.exe"))),
    h("h3", {}, "안전장치"),
    h("ul", { class: "small" },
      h("li", {}, "대화 패널의 Claude 는 학습관리 도구만 씁니다(다른 파일 읽기·명령 실행 불가)."),
      h("li", {}, "학생 사진·문제지는 채점할 때 Claude(로그인한 계정)로 보내집니다."),
      h("li", {}, "카톡은 자동으로 보내지 않습니다. 선생님이 직접 붙여넣어 보냅니다."),
      h("li", {}, "사용량·요금은 로그인한 Claude 계정 기준입니다(대화마다 시간·비용 표시).")),
    h("h3", {}, "Claude Code 위치 직접 지정"),
    h("div", { class: "row" }, pathIn, h("button", { onclick: savePath }, "저장")));
  refresh();
  await modal("플러그인 — Claude 연동", body, [{ label: "닫기", value: null }], { width: "760px" });
}

// ------------------------------------------------------------------ 시작
clLoad();
try { const u = JSON.parse(localStorage.getItem(CL.UI) || "null"); if (u?.w) clPanel.style.width = u.w; if (u?.open) clToggle(true); } catch {}

// ------------------------------------------------------------------ 다른 화면에서 Claude 에게 일 맡기기
async function clAsk(text) {
  clToggle(true);
  if (CL.run) return toast("Claude 가 답하는 중입니다. 끝난 뒤 다시 누르세요.");
  clInput.value = text;
  await clSendMsg();
}
async function clStatusbar() {
  const s = await clCheck().catch(() => null);
  $("#st-claude").textContent = s?.version ? "Claude Code " + s.version.replace(" (Claude Code)", "") : "Claude Code 없음 — 상단 '플러그인'";
}
window.addEventListener("load", () => setTimeout(clStatusbar, 500));
