"""抓游戏窗口画面（Windows，纯 ctypes + 标准库，不依赖 Pillow）。

给皮肤页用：点「📷」直接截一张游戏画面，前端再让用户拖一个框，
框住哪里就存哪里，省掉「先截图 → 存文件 → 再选文件」这一串。

要点：
- 抓的是**客户区**（不含标题栏、边框），坐标 0,0 起；
- 用 PrintWindow + PW_RENDERFULLCONTENT，窗口被管理器挡住也能抓到；
- PrintWindow 拿到全黑时回落 BitBlt（需要窗口可见、没被完全遮住）；
- 输出 PNG（zlib 手写），避免给打包体积加 Pillow。
"""

from __future__ import annotations

import base64
import ctypes
import struct
import time
import zlib
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

PW_CLIENTONLY = 0x00000001
PW_RENDERFULLCONTENT = 0x00000002
SRCCOPY = 0x00CC0020
BI_RGB = 0
DIB_RGB_COLORS = 0

# 游戏主程序可能的名字（Steam 版叫 DOAX_VV.exe）
GAME_EXES = {"doax_vv.exe", "doax-venusvacation.exe", "doaxvv.exe"}
GAME_TITLE_HINTS = ("doax", "venus vacation", "dead or alive")


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]


# 64 位下句柄是指针，必须显式声明 argtypes，否则会被截成 32 位
user32.EnumWindows.argtypes = [
    ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM),
    wintypes.LPARAM,
]
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsIconic.argtypes = [wintypes.HWND]
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
user32.GetDC.argtypes = [wintypes.HWND]
user32.GetDC.restype = wintypes.HDC
user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
user32.GetForegroundWindow.restype = wintypes.HWND
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int, wintypes.UINT]
user32.BringWindowToTop.argtypes = [wintypes.HWND]
kernel32.GetCurrentThreadId.restype = wintypes.DWORD

gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
gdi32.CreateCompatibleDC.restype = wintypes.HDC
gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
gdi32.SelectObject.restype = wintypes.HGDIOBJ
gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
gdi32.DeleteDC.argtypes = [wintypes.HDC]
gdi32.GetDIBits.argtypes = [
    wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT,
    ctypes.c_void_p, ctypes.POINTER(BITMAPINFO), wintypes.UINT,
]
gdi32.BitBlt.argtypes = [
    wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    wintypes.HDC, ctypes.c_int, ctypes.c_int, wintypes.DWORD,
]

kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD),
]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

_dpi_done = False


def _ensure_dpi_aware() -> None:
    """不开 DPI 感知，截出来会是被缩放后的模糊图。"""
    global _dpi_done
    if _dpi_done:
        return
    _dpi_done = True
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PER_MONITOR_AWARE
    except Exception:
        try:
            user32.SetProcessDPIAware()
        except Exception:
            pass


def _proc_name(pid: int) -> str:
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return buf.value.rsplit("\\", 1)[-1].lower()
    finally:
        kernel32.CloseHandle(h)
    return ""


def find_game_window() -> dict | None:
    """找游戏的顶层窗口，优先按进程名，找不到再按标题关键字。"""
    hits: list[dict] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def _cb(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        exe = _proc_name(pid.value)
        if exe in GAME_EXES:
            hits.append({"hwnd": hwnd, "exe": exe, "title": "", "by": "exe"})
            return True
        buf = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(hwnd, buf, 256)
        title = buf.value.strip()
        if title and any(h in title.lower() for h in GAME_TITLE_HINTS):
            hits.append({"hwnd": hwnd, "exe": exe, "title": title, "by": "title"})
        return True

    user32.EnumWindows(_cb, 0)
    if not hits:
        return None
    hits.sort(key=lambda h: 0 if h["by"] == "exe" else 1)
    return hits[0]


def _client_origin(hwnd: int) -> tuple[int, int]:
    pt = wintypes.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    return pt.x, pt.y


def _grab(hwnd: int, client_only: bool, from_screen: bool = False) -> tuple[int, int, bytes] | None:
    rect = wintypes.RECT()
    if client_only:
        if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
            return None
        w, h = rect.right - rect.left, rect.bottom - rect.top
        src_x, src_y = _client_origin(hwnd) if from_screen else (0, 0)
    else:
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        w, h = rect.right - rect.left, rect.bottom - rect.top
        src_x, src_y = (rect.left, rect.top) if from_screen else (0, 0)
    if w <= 0 or h <= 0 or w > 10000 or h > 10000:
        return None

    hdc_src = user32.GetDC(None if from_screen else hwnd)
    if not hdc_src:
        return None
    hdc_mem = gdi32.CreateCompatibleDC(hdc_src)
    hbmp = gdi32.CreateCompatibleBitmap(hdc_src, w, h)
    old = gdi32.SelectObject(hdc_mem, hbmp)
    try:
        if from_screen:
            ok = gdi32.BitBlt(hdc_mem, 0, 0, w, h, hdc_src, src_x, src_y, SRCCOPY)
        else:
            flags = PW_RENDERFULLCONTENT | (PW_CLIENTONLY if client_only else 0)
            ok = user32.PrintWindow(hwnd, hdc_mem, flags)
        if not ok and not from_screen:
            return None

        bi = BITMAPINFO()
        bi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bi.bmiHeader.biWidth = w
        bi.bmiHeader.biHeight = -h          # 负数 = 自上而下，省得再翻转
        bi.bmiHeader.biPlanes = 1
        bi.bmiHeader.biBitCount = 32
        bi.bmiHeader.biCompression = BI_RGB
        buf = ctypes.create_string_buffer(w * h * 4)
        got = gdi32.GetDIBits(hdc_mem, hbmp, 0, h, buf, ctypes.byref(bi), DIB_RGB_COLORS)
        if not got:
            return None
        return w, h, buf.raw
    finally:
        gdi32.SelectObject(hdc_mem, old)
        gdi32.DeleteObject(hbmp)
        gdi32.DeleteDC(hdc_mem)
        user32.ReleaseDC(None if from_screen else hwnd, hdc_src)


def _is_flat(bgra: bytes, w: int, h: int) -> bool:
    """抽样 200 来个点：全黑、或者几乎是同一个颜色的纯色块，都算「没抓到真画面」。

    D3D11 的独立翻转交换链用 PrintWindow 经常返回一整块灰或黑，
    只看「是不是黑」会漏掉，所以这里看颜色集中度。
    """
    if not bgra or w <= 0 or h <= 0:
        return True
    stride = w * 4
    buckets: dict[int, int] = {}
    total = 0
    for i in range(20):
        y = min(h - 1, int(h * (i + 0.5) / 20))
        for j in range(10):
            x = min(w - 1, int(w * (j + 0.5) / 10))
            off = y * stride + x * 4
            key = (bgra[off] >> 3) << 10 | (bgra[off + 1] >> 3) << 5 | (bgra[off + 2] >> 3)
            buckets[key] = buckets.get(key, 0) + 1
            total += 1
    if not total:
        return True
    return max(buckets.values()) / total >= 0.97


def _chunk(tag: bytes, data: bytes) -> bytes:
    return (struct.pack(">I", len(data)) + tag + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))


def _png(w: int, h: int, bgra: bytes) -> bytes:
    stride = w * 4
    raw = bytearray()
    for y in range(h):
        row = bgra[y * stride:(y + 1) * stride]
        line = bytearray(row)
        line[0::4] = row[2::4]          # B → R
        line[2::4] = row[0::4]          # R → B
        line[3::4] = b"\xff" * w        # 统一不透明
        raw.append(0)                    # filter: none
        raw += line
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr)
            + _chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + _chunk(b"IEND", b""))


def _force_foreground(hwnd: int, timeout: float = 0.8) -> bool:
    """把窗口切到前台，成不成都要有个明确结论（Windows 有前台锁）。"""
    if user32.GetForegroundWindow() == hwnd:
        return True
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)              # SW_RESTORE
    user32.SetForegroundWindow(hwnd)
    deadline = time.time() + timeout
    while time.time() < deadline:
        if user32.GetForegroundWindow() == hwnd:
            return True
        time.sleep(0.02)
    # 被前台锁挡住时：把当前前台窗口的输入队列临时挂到本线程，再抢一次
    fg = user32.GetForegroundWindow()
    if fg:
        fg_tid = user32.GetWindowThreadProcessId(fg, None)
        my_tid = kernel32.GetCurrentThreadId()
        user32.AttachThreadInput(fg_tid, my_tid, True)
        try:
            user32.SetForegroundWindow(hwnd)
            time.sleep(0.15)
        finally:
            user32.AttachThreadInput(fg_tid, my_tid, False)
    return user32.GetForegroundWindow() == hwnd


def _foreground_grab(hwnd: int, wait: float = 0.25) -> tuple[int, int, bytes] | None:
    """把游戏临时切到前台，从屏幕 DC 抓客户区，抓完把焦点还给原来的窗口。

    D3D11 的独立翻转（independent flip）交换链用 PrintWindow 通常只能拿到
    一整块纯色，唯一稳的办法是真的让它显示在屏幕上再 BitBlt。
    """
    prev = user32.GetForegroundWindow()
    try:
        if _force_foreground(hwnd):
            time.sleep(wait)
        else:
            # 前台锁抢不到（比如管理器本身不在前台）：至少把它顶到 Z 序最上面，
            # 屏幕抓取照样能拍到画面，只是不抢键盘焦点
            user32.BringWindowToTop(hwnd)
            user32.SetWindowPos(hwnd, None, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
            time.sleep(max(wait, 0.3))
        return _grab(hwnd, client_only=True, from_screen=True)
    finally:
        if prev and prev != hwnd:
            try:
                user32.SetForegroundWindow(prev)
            except Exception:
                pass


def capture_game_png() -> dict:
    """截游戏客户区 → {'success', 'image': 'data:image/png;base64,...', 'width', 'height', 'title'}"""
    _ensure_dpi_aware()
    win = find_game_window()
    if not win:
        return {"success": False,
                "message": "没找到游戏窗口（DOAX_VV）。先把游戏开起来，或确认它不是最小化状态。"}
    hwnd = win["hwnd"]
    if user32.IsIconic(hwnd):
        return {"success": False, "message": "游戏窗口最小化了，先切回游戏再点截图。"}

    def _flat(g):
        return (not g) or _is_flat(g[2], g[0], g[1])

    # ① 游戏本来就在最前面：直接从屏幕抓，最快也不闪
    if user32.GetForegroundWindow() == hwnd:
        grab = _grab(hwnd, client_only=True, from_screen=True)
    else:
        # ② 被挡住时先试 PrintWindow（不闪、不抢焦点）
        grab = _grab(hwnd, client_only=True)
        if _flat(grab):
            grab = _grab(hwnd, client_only=False)
    # ③ D3D 独立翻转链抓不到（D3D11 常见）：临时把游戏切到前台，抓完还焦点
    if _flat(grab):
        grab = _foreground_grab(hwnd)
    if not grab:
        return {"success": False, "message": "抓取游戏窗口失败，试试把游戏切到前台再截。"}

    w, h, bgra = grab
    if _is_flat(bgra, w, h):
        return {"success": False,
                "message": "抓到的是纯色/黑屏（游戏可能处在独占全屏）。"
                           "把游戏改成「无边框窗口」或窗口模式再截，或者直接用「从文件选择」。"}

    data = _png(w, h, bgra)
    return {
        "success": True,
        "image": "data:image/png;base64," + base64.b64encode(data).decode("ascii"),
        "width": w,
        "height": h,
        "title": win.get("title") or win.get("exe") or "",
        "bytes": len(data),
    }


if __name__ == "__main__":       # 手动跑一下：python -m core.capture
    r = capture_game_png()
    if r.get("success"):
        path = "capture_test.png"
        with open(path, "wb") as f:
            f.write(base64.b64decode(r["image"].split(",", 1)[1]))
        print(f"OK {r['width']}x{r['height']} → {path}")
    else:
        print("FAIL:", r.get("message"))
