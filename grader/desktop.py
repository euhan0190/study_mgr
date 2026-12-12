"""데스크톱 실행: 로컬 서버 + WebView2 창. (exe 진입점)

  학습관리.exe              프로그램 실행
  학습관리.exe --selftest   설치 상태 점검 결과를 selftest.txt 에 쓰고 연다
  학습관리.exe --server     창 없이 서버만 (개발·점검용)
  학습관리.exe --tab=sigma  SIGMA 화면으로 바로 열기 (grade, history, guides 등도 가능)
"""
from __future__ import annotations

import logging
import os
import subprocess
import sys
import time
import traceback

from .config import APP_NAME, DATA_DIR, LOG_FILE, SERVER_FILE, STATIC_DIR, VERSION


def _setup_log():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=LOG_FILE, level=logging.INFO, encoding="utf-8",
                        format="%(asctime)s %(levelname)s %(message)s")


def _error_box(msg: str):
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, msg[-1800:], f"{APP_NAME} - 오류", 0x10)
    except Exception:
        pass


def selftest() -> str:
    from . import claude_runner, docloader  # noqa: F401
    from .config import load_settings
    s = load_settings()
    lines = [f"{APP_NAME} {VERSION}", f"설정·로그: {DATA_DIR}", f"작업 폴더: {s.root}", f"화면 파일: {STATIC_DIR} ({STATIC_DIR.exists()})"]
    for mod in ("pymupdf", "reportlab", "PIL", "docx", "olefile", "win32com.client", "webview", "pydantic"):
        try:
            __import__(mod)
            lines.append(f"[OK] {mod}")
        except Exception as e:
            lines.append(f"[X] {mod}: {e}")
    st = claude_runner.status(s, force=True)
    lines.append(f"Claude Code: {st['claude'] or '없음'} {st['version'] or st['error'] or ''}")
    lines.append(f"학습관리 플러그인: {st['plugin_installed']}")
    lines.append(f"MCP 서버: {' '.join(claude_runner.mcp_command())} ({st['mcp']})")
    for name, kind in (("Word", "Word.Application"), ("한글", "HWPFrame.HwpObject")):
        try:
            import winreg
            winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, kind).Close()
            lines.append(f"[OK] {name} 설치됨 (문서 → PDF 변환 가능)")
        except OSError:
            lines.append(f"[-] {name} 없음" + (" (hwp 는 텍스트만 읽음)" if name == "한글" else ""))
    return "\n".join(lines)


def main():
    _setup_log()
    args = sys.argv[1:]
    try:
        if "--selftest" in args:
            out = DATA_DIR / "selftest.txt"
            out.write_text(selftest(), encoding="utf-8")
            os.startfile(str(out))
            return
        from . import server
        url = server.start()
        logging.info("server %s", url)
        tab = next((a.split("=", 1)[1] for a in args if a.startswith("--tab=")), "")
        if tab:     # 예: 학습관리.exe --tab=sigma  (바로가기용)
            url += "/?tab=" + tab
        if "--server" in args:
            while True:
                time.sleep(3600)
        try:
            import webview
        except Exception:
            webview = None
        if webview is not None:
            win = webview.create_window(f"{APP_NAME} {VERSION}", url, width=1360, height=860,
                                        min_size=(1000, 640), text_select=True)
            from .embed import EmbeddedBrowser
            server.APP.embed = EmbeddedBrowser(win)
            webview.start(gui="edgechromium", private_mode=False,
                          storage_path=str(DATA_DIR / "webview"))
        else:   # WebView 를 못 쓰면 Edge 앱 창으로
            p = subprocess.Popen(["cmd", "/c", "start", "/wait", "msedge", f"--app={url}",
                                  f"--user-data-dir={DATA_DIR / 'edge'}"], creationflags=0x08000000)
            p.wait()
    except Exception:
        tb = traceback.format_exc()
        logging.error(tb)
        _error_box(f"{tb}\n\n로그: {LOG_FILE}")
    finally:
        try:
            if SERVER_FILE.exists() and "--selftest" not in args:
                SERVER_FILE.unlink()
        except OSError:
            pass


if __name__ == "__main__":
    main()
