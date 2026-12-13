/* Σ 학원관리 — Sigma 학원관리(edu.ptec.kr)를 로컬 Claude 로 조회·관리.
   연결은 sigma-academy 플러그인과 같은 OAuth(토큰 공유). 화면은 도구를 직접 부르고(조회 / 변경 준비→확인→실행),
   Claude 대화 패널도 같은 연결로 Sigma 도구를 쓴다(서버가 토큰을 붙여 전달). */
"use strict";

const SG = { tab: null, st: null, tools: [], sel: null, results: null };

ACTIONS["sigma.manage"] = () => openSigmaTab();

function openSigmaTab() {
  return openTab("sigma:manage", "학원", "Σ 학원관리", (t) => {
    SG.tab = t;
    const badge = h("span", { class: "badge" }, "확인 중…");
    const who = h("span", { class: "muted small" });
    const btnConn = h("button", { class: "primary", title: "Sigma 로그인 → 연결 허용 (프로그램 안 SIGMA 화면에서)", onclick: () => sgLogin() }, "🔑 로그인");
    const btnOff = h("button", { onclick: () => sgLogout() }, "로그아웃");
    const btnCheck = h("button", { title: "연결·도구 목록 다시 확인", onclick: () => sgRefresh(true) }, "↻");
    const write = h("input", { type: "checkbox", onchange: async () => {
      const r = await safe(() => api("PUT", "/sigma/write", { allow: write.checked }));
      if (r) toast(r.allow_write ? "변경 허용: 준비 → 확인 → 실행 순서로만 바뀝니다." : "조회만 합니다.", "ok"); else write.checked = !write.checked;
      sgRenderTools();
    } });
    const ask = h("input", { type: "search", placeholder: "Claude 에게 (예: 이번 달 미납 학생 반별로 정리해줘 · 홍길동 출결과 최근 채점 같이 보여줘)",
      style: "flex:1;min-width:260px", onkeydown: (e) => { if (e.key === "Enter" && ask.value.trim()) { sgAsk(ask.value.trim()); ask.value = ""; } } });
    const quick = h("div", { class: "sg-quick" });
    const toolQ = h("input", { type: "search", placeholder: "도구 찾기", style: "width:100%", oninput: () => sgRenderTools() });
    const toolList = h("ul", { class: "objlist small sg-tools" });
    const form = h("div", { class: "sg-form" });
    SG.results = h("div", { class: "sg-results" },
      h("div", { class: "empty-hint" }, h("p", {}, "왼쪽 ", h("b", {}, "빠른 조회"), " 나 도구를 고르면 결과가 여기에 쌓입니다."),
        h("p", { class: "muted" }, "Claude 에게 물으면 오른쪽 대화 패널에서 Sigma 와 학습관리 기록을 함께 찾아 정리합니다.")));
    Object.assign(SG, { badge, who, btnConn, btnOff, write, quick, toolQ, toolList, form });

    t.pane.append(
      h("div", { class: "toolbar" }, h("b", {}, "Sigma 학원관리"), badge, who, btnConn, btnOff, btnCheck, h("span", { class: "sep" }),
        h("label", { title: "켜면 Claude·화면에서 학생·반·출결 등 Sigma 데이터를 바꿀 수 있습니다. 항상 '준비 → 확인 → 실행' 순서입니다." }, write, " 변경 허용"),
        h("span", { class: "sep" }), ask, h("button", { onclick: () => ask.value.trim() && (sgAsk(ask.value.trim()), ask.value = "") }, "💬 묻기")),
      h("div", { class: "split2" },
        h("div", { class: "scroll sg-left" },
          h("h3", {}, "빠른 조회"), quick,
          h("h3", {}, "도구 ", h("span", { class: "muted small" }, "R 조회 · W 변경")), toolQ, toolList, form),
        h("div", { class: "scroll", style: "flex:1" }, SG.results)));
    t.refresh = () => sgRefresh(true);
    t.onClose = () => { clearInterval(SG.poll); SG.tab = null; };
    sgRefresh(true);
  });
}

async function sgRefresh(check) {
  let st;
  try { st = await api("GET", "/sigma/status?" + qs({ check: check ? "1" : "" })); }
  catch (e) { SG.badge.textContent = "오류"; toast(e.message, "err"); return; }
  SG.st = st;
  const waiting = st.login?.state === "waiting";
  SG.badge.className = "badge " + (st.connected && !st.error ? "ok" : waiting ? "warn" : "");
  SG.badge.textContent = waiting ? "승인 기다리는 중…" : st.connected ? (st.error ? "연결 오류" : "연결됨") : "연결 안 됨";
  SG.who.textContent = st.connected ? [st.url, st.tools != null ? `도구 ${st.tools}개` : "", st.write === false ? "조회 전용 연결" : ""].filter(Boolean).join(" · ") : "";
  if (st.error) SG.who.textContent += " — " + st.error;
  SG.btnConn.textContent = st.connected ? "🔑 다시 로그인" : "🔑 로그인";
  SG.btnConn.classList.toggle("primary", !st.connected);
  SG.btnOff.hidden = !st.connected;
  SG.write.checked = !!st.allow_write;
  if (st.connected && !st.error) {
    SG.tools = await api("GET", "/sigma/tools").catch(() => []);
  } else SG.tools = [];
  const hint = SG.results.querySelector(".sg-login");
  if (!st.connected && !waiting && !hint) SG.results.prepend(h("div", { class: "sg-login" },
    h("h3", {}, "Sigma 학원관리에 로그인하세요"),
    h("p", { class: "muted" }, "로그인하고 '연결 허용'을 누르면 학원 현황·학생·출결·미납을 여기와 💬 Claude 에서 볼 수 있습니다.", h("br"),
      "학생·반·출결 등을 바꾸려면 그 화면에서 '데이터 수정도 허용'도 체크하세요."),
    h("button", { class: "primary big", onclick: () => sgLogin() }, "🔑 Sigma 로그인")));
  else if ((st.connected || waiting) && hint) hint.remove();
  fill(SG.quick, st.quick.filter((q) => SG.tools.some((x) => x.name === q.name)).map((q) =>
    h("button", { onclick: () => sgRun(q.name, {}) }, q.label)));
  if (!SG.tools.length) SG.quick.append(h("div", { class: "muted small" }, st.connected ? "도구를 불러오지 못했습니다." : "먼저 🔑 로그인을 누르세요. Sigma 로그인 → 연결 허용."));
  sgRenderTools();
}

function sgRenderTools() {
  const q = SG.toolQ.value.trim().toLowerCase();
  const rows = SG.tools.filter((x) => x.name !== "sigma_login" && (!q || `${x.name} ${x.title} ${x.description}`.toLowerCase().includes(q)));
  fill(SG.toolList, rows.map((x) => h("li", { class: x === SG.sel ? "sel" : "", title: x.description, onclick: () => sgSelect(x) },
    h("span", { class: "badge " + (x.read_only ? "" : "warn") }, x.read_only ? "R" : "W"),
    h("span", { class: "nm" }, " " + (x.title || x.name)), h("span", { class: "meta" }, x.title ? x.name : ""))));
  if (SG.sel && !SG.tools.includes(SG.sel)) { SG.sel = null; SG.form.replaceChildren(); }
}

// 입력 스키마로 만든 간단한 입력란
function sgSelect(tool) {
  SG.sel = tool; sgRenderTools();
  const props = tool.schema?.properties || {}, req = new Set(tool.schema?.required || []);
  const inputs = {};
  const rows = Object.entries(props).map(([k, p]) => {
    let el;
    const typ = Array.isArray(p.type) ? p.type.find((x) => x !== "null") : p.type;
    if (p.enum) el = h("select", {}, h("option", { value: "" }, ""), p.enum.map((v) => h("option", { value: JSON.stringify(v) }, String(v))));
    else if (typ === "boolean") el = h("select", {}, ["", "true", "false"].map((v) => h("option", { value: v }, v)));
    else if (typ === "object" || typ === "array") el = h("textarea", { rows: 4, placeholder: "JSON", style: "width:100%;font-family:monospace" });
    else el = h("input", { type: typ === "integer" || typ === "number" ? "number" : "text", style: "width:100%", placeholder: p.default != null ? `기본 ${p.default}` : "" });
    inputs[k] = { el, typ, p };
    return h("div", { class: "sg-field" }, h("label", { title: p.description || "" }, k, req.has(k) ? h("b", { class: "req" }, " *") : null,
      p.description ? h("div", { class: "muted small" }, p.description) : null), el);
  });
  const ro = tool.read_only;
  const blocked = !ro && !SG.write.checked;
  const run = h("button", { class: "primary", disabled: blocked, onclick: () => {
    const args = {};
    for (const [k, { el, typ, p }] of Object.entries(inputs)) {
      const v = el.value.trim();
      if (!v) { if (req.has(k)) return toast(`'${k}' 를 입력하세요.`, "err"); continue; }
      try {
        if (p.enum) args[k] = JSON.parse(v);
        else if (typ === "boolean") args[k] = v === "true";
        else if (typ === "integer" || typ === "number") args[k] = Number(v);
        else if (typ === "object" || typ === "array") args[k] = JSON.parse(v);
        else args[k] = v;
      } catch { return toast(`'${k}' 는 JSON 이어야 합니다.`, "err"); }
    }
    if (tool.name === "apply_change") return sgApply(args.changeId, args);
    sgRun(tool.name, args);
  } }, ro ? "▶ 조회" : tool.name === "prepare_change" ? "▶ 변경 준비 (아직 안 바뀜)" : "▶ 실행");
  fill(SG.form, h("h3", {}, tool.title || tool.name), h("div", { class: "muted small", style: "white-space:pre-wrap" }, tool.description),
    rows, blocked ? h("div", { class: "muted small" }, "변경 도구입니다. 위 '변경 허용'을 켜야 쓸 수 있습니다.") : null,
    h("div", { class: "row", style: "margin-top:6px" }, run,
      h("button", { title: "이 도구로 할 일을 Claude 에게 맡기기", onclick: () => sgAsk(`Sigma ${tool.name} 도구로 `) }, "💬 Claude")));
}

// ------------------------------------------------------------------ 실행·결과
async function sgRun(name, args) {
  const card = sgCard(name, args);
  try {
    const r = await api("POST", "/sigma/call", { name, args });
    sgFillCard(card, name, args, r);
  } catch (e) { card.body.replaceChildren(h("div", { class: "cl-err" }, e.message)); }
}

async function sgApply(changeId, args) {
  if (!changeId) return toast("changeId 가 없습니다.", "err");
  if (!(await confirmBox(`준비한 변경(${changeId})을 Sigma 에 실제로 반영합니다.\n되돌리기 어려울 수 있습니다. 실행할까요?`, "실행"))) return;
  const card = sgCard("apply_change", args || { changeId });
  try {
    const r = await api("POST", "/sigma/call", { name: "apply_change", args: args || { changeId }, confirmed: true });
    sgFillCard(card, "apply_change", args, r);
    if (!r.error) toast("반영했습니다.", "ok");
  } catch (e) { card.body.replaceChildren(h("div", { class: "cl-err" }, e.message)); }
}

function sgCard(name, args) {
  SG.results.querySelector(".empty-hint")?.remove();
  const body = h("div", { class: "sg-body muted" }, "불러오는 중…");
  const a = Object.keys(args || {}).length ? JSON.stringify(args) : "";
  const el = h("section", { class: "sg-card" },
    h("div", { class: "sg-card-head" }, h("b", {}, name), h("span", { class: "muted small" }, " " + a.slice(0, 120)),
      h("span", { class: "spacer" }), h("span", { class: "muted small" }, new Date().toLocaleTimeString()),
      h("button", { class: "icon", title: "닫기", onclick: () => el.remove() }, "✕")),
    body);
  SG.results.prepend(el);
  return { el, body };
}

function sgFillCard(card, name, args, r) {
  const raw = h("pre", { class: "sg-raw", hidden: true }, r.text);
  const view = r.data != null && typeof r.data === "object" ? sgData(r.data) : h("div", { class: "cl-md" }, clMd(r.text));
  const changeId = r.data && typeof r.data === "object" ? sgFind(r.data, "changeId") : (r.text.match(/changeId["'\s:=]+([\w-]{6,})/) || [])[1];
  card.body.className = "sg-body";
  fill(card.body,
    r.error ? h("div", { class: "cl-err" }, "도구가 오류를 돌려주었습니다.") : null,
    view, raw,
    h("div", { class: "row sg-actions" },
      h("button", { onclick: () => { raw.hidden = !raw.hidden; view.hidden = !raw.hidden; } }, "원문/표"),
      h("button", { onclick: () => copyText(r.text).then(() => toast("복사했습니다.", "ok")) }, "복사"),
      h("button", { title: "이 결과를 Claude 가 정리·분석", onclick: () => sgAsk(`Sigma ${name}${Object.keys(args || {}).length ? " " + JSON.stringify(args) : ""} 결과를 정리해서 중요한 점을 알려줘.`) }, "💬 Claude 로 정리"),
      name === "prepare_change" && changeId && !r.error
        ? h("button", { class: "danger", onclick: () => sgApply(changeId) }, `▶ 이 변경 실행 (${changeId})`) : null));
}

function sgFind(o, key, depth = 0) {
  if (!o || typeof o !== "object" || depth > 4) return null;
  if (o[key] != null) return String(o[key]);
  for (const v of Object.values(o)) { const f = sgFind(v, key, depth + 1); if (f) return f; }
  return null;
}

// JSON → 표. 객체 배열은 표로, 객체는 항목·값 표로(안의 배열은 아래에 따로 표).
const sgCell = (v) => v == null ? "" : typeof v === "object" ? JSON.stringify(v) : typeof v === "number" ? v.toLocaleString("ko-KR") : String(v);
function sgData(d, depth = 0) {
  const box = h("div", { class: "sg-data" });
  if (Array.isArray(d)) {
    if (!d.length) { box.append(h("div", { class: "muted small" }, "(없음)")); return box; }
    if (d.every((x) => x && typeof x === "object" && !Array.isArray(x))) {
      const cols = [...new Set(d.slice(0, 200).flatMap((x) => Object.keys(x)))].slice(0, 40);
      box.append(h("div", { class: "muted small" }, `${d.length}건`),
        h("div", { class: "sg-tablewrap" }, h("table", { class: "grid" },
          h("thead", {}, h("tr", {}, cols.map((c) => h("th", {}, c)))),
          h("tbody", {}, d.slice(0, 1000).map((x) => h("tr", {}, cols.map((c) => h("td", { class: typeof x[c] === "number" ? "num" : "" }, sgCell(x[c])))))))));
    } else box.append(h("div", {}, d.map(sgCell).join(", ")));
    return box;
  }
  if (d && typeof d === "object") {
    const simple = [], nested = [];
    for (const [k, v] of Object.entries(d)) (v && typeof v === "object" && depth < 3 ? nested : simple).push([k, v]);
    if (simple.length) box.append(h("table", { class: "grid sg-kv" }, h("tbody", {}, simple.map(([k, v]) =>
      h("tr", {}, h("th", {}, k), h("td", { class: typeof v === "number" ? "num" : "" }, sgCell(v)))))));
    for (const [k, v] of nested) box.append(h("h4", {}, k), sgData(v, depth + 1));
    return box;
  }
  box.append(h("div", {}, sgCell(d)));
  return box;
}

// ------------------------------------------------------------------ 연결
async function sgLogin() {
  const web = await api("GET", "/web/state").catch(() => ({ embedded: false }));
  const r = await safe(() => api("POST", "/sigma/login", { embedded: !!web.embedded }));
  if (!r) return;
  if (r.state === "error") return toast(r.message, "err");
  if (r.embedded && r.auth_url) {
    webOpen(r.auth_url);                       // 프로그램 안 SIGMA 화면: 이미 로그인돼 있으면 '연결 허용'만
    toast("Sigma 에 로그인하고 '연결 허용'을 누르세요. 끝나면 학원관리로 돌아옵니다.");
  } else toast("브라우저에서 Sigma 에 로그인하고 '연결 허용'을 누르세요. 데이터를 바꾸려면 '데이터 수정도 허용'도 체크하세요.");
  await sgRefresh(false);
  if (r.auth_url) SG.who.replaceChildren(r.embedded ? "SIGMA 화면에서 승인하세요 · " : "브라우저가 열리지 않으면 ",
    h("a", { onclick: () => webExternal(r.auth_url) }, "브라우저로 열기"),
    " · ", h("a", { onclick: async () => { await api("POST", "/sigma/login/cancel", {}); sgRefresh(false); } }, "취소"));
  clearInterval(SG.poll);
  SG.poll = setInterval(async () => {
    const st = await api("GET", "/sigma/status").catch(() => null);
    if (!st || st.login?.state === "waiting") return;
    clearInterval(SG.poll);
    if (st.login?.state === "ok") {
      toast("Sigma 에 로그인했습니다.", "ok");
      if (r.embedded) api("POST", "/web/nav", { act: "go", url: S.settings.sigma_url }).catch(() => {});
      if (SG.tab && S.tabs.includes(SG.tab)) activate(SG.tab.id); else openSigmaTab();
    } else if (st.login?.state === "error") toast(st.login.message, "err");
    sgRefresh(true);
  }, 1500);
}

async function sgLogout() {
  if (!(await confirmBox("Sigma 에서 로그아웃(연결 해제)할까요?\n(이 PC 의 sigma-academy 플러그인 연결도 함께 해제됩니다)", "로그아웃"))) return;
  await safe(() => api("POST", "/sigma/logout", {}));
  toast("로그아웃했습니다.", "ok");
  sgRefresh(false);
}

function sgAsk(text) {
  if (!SG.st?.connected) toast("Sigma 에 연결되어 있지 않아 Claude 는 학습관리 도구만 씁니다. 먼저 🔑 로그인하세요.");
  if (text.endsWith(" ")) { clToggle(true); clInput.value = text; clInput.focus(); return; }
  clAsk(text);
}
