"""프로그램 안 웹 화면 (SIGMA 등).

일부 사이트(edu.ptec.kr)는 X-Frame-Options/frame-ancestors 로 iframe 을 막기 때문에,
pywebview 창(WinForms Form) 안에 WebView2 컨트롤을 하나 더 만들어 탭 영역 위에 겹쳐 놓는다.
화면(JS)이 탭 영역의 위치·크기를 /api/web/* 로 알려 주면 여기서 컨트롤을 옮긴다.
로그인 쿠키는 %APPDATA%\\StudyGrader\\webview-web 에 남는다.
"""
from __future__ import annotations

import logging
import threading

from .config import DATA_DIR

log = logging.getLogger(__name__)


class EmbeddedBrowser:
    def __init__(self, window):
        self.window = window          # pywebview Window (window.native = WinForms Form)
        self.view = None
        self.ready = threading.Event()
        self.url = ""
        self.title = ""
        self.visible = False
        self._pending_url = ""

    # ------------------------------------------------------------ UI 스레드 실행
    def _ui(self, fn):
        from System import Func, Type  # noqa: F401  (pythonnet)
        form = self.window.native
        if form is None:
            raise RuntimeError("창이 아직 준비되지 않았습니다.")
        out = {}

        def run():
            try:
                out["v"] = fn()
            except Exception as e:  # noqa: BLE001
                out["e"] = e
        if form.InvokeRequired:
            form.Invoke(Func[Type](lambda: run()))
        else:
            run()
        if "e" in out:
            raise out["e"]
        return out.get("v")

    def _create(self):
        import clr  # noqa: F401
        from Microsoft.Web.WebView2.WinForms import CoreWebView2CreationProperties, WebView2

        form = self.window.native
        v = WebView2()
        props = CoreWebView2CreationProperties()
        props.UserDataFolder = str(DATA_DIR / "webview-web")
        v.CreationProperties = props
        form.Controls.Add(v)
        v.SendToBack()

        def on_ready(sender, args):
            if not args.IsSuccess:
                log.error("WebView2 초기화 실패: %s", args.InitializationException)
                return
            core = v.CoreWebView2
            core.Settings.IsStatusBarEnabled = True

            def on_new_window(s, e):      # target=_blank 등도 같은 화면에서
                e.Handled = True
                core.Navigate(e.Uri)
            core.NewWindowRequested += on_new_window
            core.DocumentTitleChanged += lambda s, e: setattr(self, "title", core.DocumentTitle)
            core.SourceChanged += lambda s, e: setattr(self, "url", core.Source)
            self.ready.set()
            if self._pending_url:
                core.Navigate(self._pending_url)
                self._pending_url = ""

        v.CoreWebView2InitializationCompleted += on_ready
        v.EnsureCoreWebView2Async(None)
        self.view = v

    # ------------------------------------------------------------ 공개 동작
    def show(self, rect: dict, url: str = ""):
        """rect: 탭 영역의 화면 픽셀 좌표 {x, y, w, h} (CSS px × devicePixelRatio)."""
        from System.Drawing import Rectangle

        def fn():
            if self.view is None:
                self._create()
            if url:
                if self.ready.is_set():
                    self.view.CoreWebView2.Navigate(url)
                else:
                    self._pending_url = url
            x, y, w, h = (int(round(rect.get(k, 0))) for k in ("x", "y", "w", "h"))
            self.view.Bounds = Rectangle(x, y, max(w, 1), max(h, 1))
            self.view.BringToFront()
            self.visible = True
        self._ui(fn)

    def hide(self):
        if self.view is None:
            return

        def fn():   # Visible=False 는 WebView2 가 프로세스를 끝내는 경우가 있어, 본 화면 뒤로 보낸다
            self.view.SendToBack()
            self.visible = False
        self._ui(fn)

    def nav(self, act: str, url: str = ""):
        if self.view is None or not self.ready.is_set():
            return

        def fn():
            core = self.view.CoreWebView2
            if act == "back" and core.CanGoBack:
                core.GoBack()
            elif act == "forward" and core.CanGoForward:
                core.GoForward()
            elif act == "reload":
                core.Reload()
            elif act == "go" and url:
                core.Navigate(url)
        self._ui(fn)

    def close(self):
        if self.view is None:
            return

        def fn():   # 컨트롤은 남겨 두고(다시 열 때 빠름) 뒤로 보내고 빈 화면으로
            self.view.SendToBack()
            if self.ready.is_set():
                self.view.CoreWebView2.Navigate("about:blank")
            self.visible = False
            self.url = self.title = ""
        self._ui(fn)

    def state(self) -> dict:
        return {"embedded": True, "url": self.url, "title": self.title, "visible": self.visible}
