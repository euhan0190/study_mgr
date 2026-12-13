// 프로그램 안 웹 화면 (SIGMA). 사이트가 iframe 을 막으므로(X-Frame-Options) 프로그램(창)이
// 탭 영역 위에 WebView2 를 겹쳐 띄운다. 여기서는 그 위치·크기만 알려 준다.
const WEB = { tab: null, host: null, shown: false, timer: null, poll: null, embedded: null, started: false };

// 웹 화면 자리: 주소줄 아래 전체. SIGMA 탭이 보이는 동안은 왼쪽 학생 영역을 접어 웹 화면이 왼쪽 끝까지 온다.
function webRect() {
  const r = WEB.host.getBoundingClientRect(), d = window.devicePixelRatio || 1;
  return { x: r.left * d, y: r.top * d, w: r.width * d, h: r.height * d };
}
function webVisibleNow() {
  return WEB.tab && S.active === WEB.tab.id && !$("#modal-root").children.length && WEB.host.offsetWidth > 0;
}
async function webSync(url) {
  document.body.classList.toggle("web-full", !!(WEB.tab && S.active === WEB.tab.id && WEB.embedded !== false));
  if (!WEB.tab) return;
  if (!webVisibleNow()) {
    if (WEB.shown) { WEB.shown = false; await api("POST", "/web/hide", {}).catch(() => {}); }
    return;
  }
  const body = { rect: webRect() };
  if (url !== undefined) body.url = url;
  else if (!WEB.started) { body.url = WEB.firstUrl || ""; WEB.firstUrl = null; }   // 처음: 설정의 SIGMA 주소(또는 webOpen 주소)
  const r = await api("POST", "/web/show", body).catch((e) => ({ embedded: false, error: e.message }));
  WEB.embedded = r.embedded;
  if (!r.embedded) { webFallback(); return; }
  WEB.started = true; WEB.shown = true;
}
function webSyncSoon() { clearTimeout(WEB.timer); WEB.timer = setTimeout(() => webSync(), 60); }

function webFallback() {
  WEB.host.replaceChildren(h("div", { class: "web-fallback" },
    h("p", {}, "이 화면(브라우저로 연 개발용 화면)에서는 프로그램 안에 사이트를 띄울 수 없습니다."),
    h("button", { class: "primary", onclick: () => webExternal() }, "브라우저로 열기")));
}
function webExternal(url) { return safe(() => api("POST", "/web/external", { url: url || WEB.cur || "" })); }

/** 프로그램 안 SIGMA 화면에서 주소 열기 (Sigma 로그인·연결 승인 등). */
function webOpen(url) {
  if (WEB.tab && S.tabs.includes(WEB.tab)) {
    activate(WEB.tab.id);
    return safe(() => api("POST", "/web/nav", { act: "go", url }));
  }
  WEB.firstUrl = url;
  webOpenTab();
}
ACTIONS.sigma = () => {
  if ($("#sigma-newwin").checked) { webExternal(S.settings.sigma_url); return; }
  if (WEB.tab && S.tabs.includes(WEB.tab)) { activate(WEB.tab.id); return; }
  webOpenTab();
};
function webOpenTab() {
  openTab("web:sigma", "웹", "SIGMA", (t) => {
    WEB.tab = t; WEB.started = false; WEB.cur = "";
    const addr = h("input", { class: "web-addr", placeholder: "주소", onkeydown: (e) => {
      if (e.key === "Enter") { e.preventDefault(); safe(() => api("POST", "/web/nav", { act: "go", url: addr.value })); }
    } });
    const btn = (label, title, fn) => h("button", { title, onclick: fn }, label);
    const nav = (act) => () => api("POST", "/web/nav", { act }).catch(() => {});
    t.pane.append(h("div", { class: "toolbar web-bar" },
      btn("←", "뒤로", nav("back")), btn("→", "앞으로", nav("forward")), btn("↻", "새로 고침", nav("reload")),
      btn("⌂", "처음 화면 (SIGMA)", () => safe(() => api("POST", "/web/nav", { act: "go", url: S.settings.sigma_url }))),
      addr,
      btn("브라우저로 열기", "지금 화면을 기본 브라우저(새 창)로 엽니다", () => webExternal())));
    WEB.host = h("div", { class: "web-host" });
    t.pane.append(WEB.host);
    new ResizeObserver(webSyncSoon).observe(WEB.host);
    t.onShow = () => setTimeout(() => webSync(), 0);
    t.onHide = () => webSync();
    t.onClose = () => {
      clearInterval(WEB.poll); WEB.tab = null; WEB.shown = false; document.body.classList.remove("web-full");
      api("POST", "/web/close", {}).catch(() => {});
    };
    WEB.poll = setInterval(async () => {
      if (!WEB.shown) return;
      const st = await api("GET", "/web/state").catch(() => null);
      if (!st || !st.embedded) return;
      if (st.url && st.url !== WEB.cur) { WEB.cur = st.url; if (document.activeElement !== addr) addr.value = st.url; }
      if (st.title) setTabTitle(t, "SIGMA · " + st.title.slice(0, 30));
    }, 1000);
  });
}

// 대화상자(모달)가 열리면 웹 화면을 숨겼다가 닫히면 다시 보인다 (웹 화면이 HTML 위에 그려지므로).
new MutationObserver(() => webSync()).observe($("#modal-root"), { childList: true });
window.addEventListener("resize", webSyncSoon);

// "새 창" 체크 상태 기억
(() => {
  const cb = $("#sigma-newwin");
  cb.checked = localStorage.getItem("grader.sigma.newwin") === "1";
  cb.addEventListener("change", () => localStorage.setItem("grader.sigma.newwin", cb.checked ? "1" : "0"));
})();
