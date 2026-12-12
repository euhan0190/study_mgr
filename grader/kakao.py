"""카카오톡 PC 에서 친구 이름으로 대화창 열기 (보내기는 선생님이 직접).

카카오톡 PC 는 대화창을 여는 링크·명령이 없어서, 카카오톡 창의 친구 검색칸에 이름을 넣고
Enter 를 보내 대화창을 띄운다. 친구 목록에 그 이름(카카오톡에 저장된 이름)이 있어야 한다.
카카오톡 화면 구조가 바뀌면 동작하지 않을 수 있다 → 그때는 카카오톡만 연다.
"""
from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

EXE_CANDIDATES = [
    r"C:\Program Files\Kakao\KakaoTalk\KakaoTalk.exe",
    r"C:\Program Files (x86)\Kakao\KakaoTalk\KakaoTalk.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Kakao\KakaoTalk\KakaoTalk.exe"),
]
MAIN_TITLES = ("카카오톡", "KakaoTalk")


def find_exe(setting: str = "") -> str:
    for p in [setting, *EXE_CANDIDATES]:
        if p and Path(p).exists():
            return p
    return ""


def _w():
    import win32con
    import win32gui
    return win32gui, win32con


def _main_window() -> int:
    win32gui, _ = _w()
    for t in MAIN_TITLES:
        h = win32gui.FindWindow(None, t)
        if h:
            return h
    return 0


def _children(h: int) -> list[int]:
    win32gui, _ = _w()
    out: list[int] = []
    try:
        win32gui.EnumChildWindows(h, lambda c, _: out.append(c) or True, None)
    except Exception:  # noqa: BLE001
        pass
    return out


def _find_child(parent: int, cls: str, title_prefix: str) -> int:
    win32gui, _ = _w()
    c = win32gui.FindWindowEx(parent, 0, cls, None)
    while c:
        if win32gui.GetWindowText(c).startswith(title_prefix):
            return c
        c = win32gui.FindWindowEx(parent, c, cls, None)
    return 0


def _state(main: int) -> str:
    """online(로그인됨) · locked(잠금) · other(로그인 화면 등)"""
    win32gui, _ = _w()
    lock = _find_child(main, "EVA_ChildWindow_Dblclk", "LockModeView")
    if lock and win32gui.IsWindowVisible(lock):
        return "locked"
    return "online" if _find_child(main, "EVA_ChildWindow", "OnlineMainView") else "other"


def _search_edit(main: int) -> int:
    """친구 목록(ContactListView)의 검색칸만 쓴다. 로그인·잠금 화면의 입력칸에는 절대 쓰지 않는다."""
    win32gui, _ = _w()
    online = _find_child(main, "EVA_ChildWindow", "OnlineMainView")
    if not online:
        return 0
    contacts = _find_child(online, "EVA_Window", "ContactListView")
    if not contacts:
        return 0
    return win32gui.FindWindowEx(contacts, 0, "Edit", None)


def _eva_windows() -> dict[int, str]:
    win32gui, _ = _w()
    out = {}

    def cb(h, _):
        if win32gui.IsWindowVisible(h) and win32gui.GetClassName(h).startswith("EVA_"):
            out[h] = win32gui.GetWindowText(h)
        return True
    win32gui.EnumWindows(cb, None)
    return out


def _chat_window(name: str) -> int:
    win32gui, _ = _w()
    found = []

    def cb(h, _):
        if win32gui.IsWindowVisible(h) and win32gui.GetWindowText(h) == name and win32gui.GetClassName(h).startswith("EVA_"):
            found.append(h)
        return True
    win32gui.EnumWindows(cb, None)
    return found[0] if found else 0


def _front(h: int) -> None:
    win32gui, win32con = _w()
    try:
        if win32gui.IsIconic(h):
            win32gui.ShowWindow(h, win32con.SW_RESTORE)
        else:
            win32gui.ShowWindow(h, win32con.SW_SHOW)
        win32gui.SetForegroundWindow(h)
    except Exception:  # noqa: BLE001  (포커스 제한 등)
        pass


def open_chat(name: str, exe_setting: str = "") -> dict:
    """name 친구의 대화창을 연다. {"ok": bool, "message": 설명}"""
    win32gui, win32con = _w()
    name = (name or "").strip()
    main = _main_window()
    if not main:
        exe = find_exe(exe_setting)
        if not exe:
            return {"ok": False, "message": "카카오톡이 설치되어 있지 않습니다(설정의 '카카오톡 실행 파일' 확인)."}
        subprocess.Popen([exe])
        for _ in range(60):          # 최대 15초: 로그인돼 있으면 곧 뜬다
            time.sleep(0.25)
            main = _main_window()
            if main:
                break
        if not main:
            return {"ok": False, "message": "카카오톡 창을 찾지 못했습니다. 카카오톡에 로그인돼 있는지 확인하세요."}
    for _ in range(60):              # 자동 로그인 중이면 친구 목록이 뜰 때까지 (최대 15초)
        if _state(main) != "other":
            break
        time.sleep(0.25)
    st = _state(main)
    if st != "online":
        _front(main)
        return {"ok": False, "message": "카카오톡 잠금을 풀어 주세요." if st == "locked" else "카카오톡에 로그인한 뒤 다시 누르세요."}
    if not name:
        _front(main)
        return {"ok": False, "message": "카톡 이름이 없어 카카오톡만 열었습니다. 학생 정보에 '카톡이름' 을 넣으세요."}
    h = _chat_window(name)
    if h:                             # 이미 열린 대화창
        _front(h)
        return {"ok": True, "message": f"'{name}' 대화창을 열었습니다."}
    if not win32gui.IsWindowVisible(main) or win32gui.IsIconic(main):
        exe = find_exe(exe_setting)
        if exe:                       # 트레이에 숨어 있으면 다시 실행하면 창이 나온다
            subprocess.Popen([exe])
            time.sleep(0.8)
        _front(main)
    edit = _search_edit(main)
    if not edit:
        _front(main)
        return {"ok": False, "message": "카카오톡 검색칸을 찾지 못해 카카오톡만 열었습니다(카카오톡 화면이 바뀌었을 수 있음)."}
    before = set(_eva_windows())
    win32gui.SendMessage(edit, win32con.WM_SETTEXT, 0, name)
    time.sleep(1.0)                   # 검색 결과가 뜰 시간
    win32gui.PostMessage(edit, win32con.WM_KEYDOWN, win32con.VK_RETURN, 0)
    win32gui.PostMessage(edit, win32con.WM_KEYUP, win32con.VK_RETURN, 0)
    other = None
    for _ in range(20):               # 최대 3초
        time.sleep(0.15)
        h = _chat_window(name)
        if h:
            break
        new = {k: v for k, v in _eva_windows().items() if k not in before and k != main and v not in MAIN_TITLES}
        if new:                       # 검색 첫 결과가 다른 이름이면
            other = next(iter(new.items()))
            break
    win32gui.SendMessage(edit, win32con.WM_SETTEXT, 0, "")   # 검색칸 비우기
    if h:
        _front(h)
        return {"ok": True, "message": f"'{name}' 대화창을 열었습니다."}
    if other:
        _front(other[0])
        return {"ok": True, "warn": True, "message": f"'{name}' 로 찾아 '{other[1]}' 대화창이 열렸습니다. 맞는 분인지 확인하세요."}
    _front(main)
    return {"ok": False, "message": f"'{name}' 친구를 찾지 못했습니다. 카카오톡 친구 목록에 저장된 이름과 같은지 확인하세요."}
