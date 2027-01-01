"""HI-METAL 皮肤管理器（移植自 H 盘的 "DOAXVV Skins" 方案）。

HI-METAL 皮肤包的结构：
    <Skins 根>/
        哈希表.txt  或  hash_table.json     # 角色 → 身体贴图 hash
        键盘位表.txt                       # 角色 → (下一个键, 上一个键)，各角色 ini 自用
        Fiona/
            Fiona.ini        # [TextureOverrideFiona] hash=... ps-t0=ResourceFiona unless_null
                             # [ResourceFiona] filename = 0.dds
                             # [KeySwitch] Key/Back/type=cycle   ← 游戏内 F5/F6 手动循环
            Fiona.dds  2.dds  4K_Fiona.dds ...              # 一堆 4096×4096 肤色贴图
        其他角色目录 ...

角色自带的 ini 只能靠 F5/F6 手动循环，而且所有角色共用同一组键位（谁在前台就切谁）。

「直达某一张」的做法（P3 三码组合）：
每张皮肤分配一个**全局唯一的三码组合**，写在**该角色自己的 ini** 里：

    [KeySS_Reika_01]
    Key = 0x7c 0xc8 0xe5
    run = CommandListSS_Reika_01

    [CommandListSS_Reika_01]
    ResourceReika = Resource01
    $ss_reika_cur = 0

赋值左右都在同一个文件里声明，不产生 Unrecognised entry。
程序按下这 3 个「假键码」80ms，3Dmigoto 逐帧轮询到 3 键同时按住，直接绑定目标贴图
——1 次按键到位，不依赖当前位置，不会像连按那样中途漏帧就跑偏。

码池 35 个，C(35,3)=6545 种组合，装 676 张皮肤余 9 倍，且**完全避开 HotSwap.ini
占用的 70 个码**（0x07/0x0a/0x0b/0x0e/0x0f/0x5e/0x88-0x8f/0x97-0x9f/0xb8/0xb9/
0xc1-0xc7/0xd3-0xda/0xe0/0xe1-0xf5/0xfc/0x3a-0x40），也避开所有物理键。
"""
import base64
import ctypes
import itertools
import json
import re
import shutil
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

IS_WIN = sys.platform == "win32"

INI_NAME = "SkinSwitch.ini"
NAMES_NAME = "skin_names.json"
README_NAME = "readme_info.txt"   # 每个角色目录里记录手动切换键位的那份说明
MODIFIER = "VK_SHIFT"          # 与原版 HI-METAL SkinSwitch.ini 一致
VK_MODIFIER = 0x10             # VK_SHIFT
VK_CONTROL = 0x11              # 保留：CC HotSwap 用 Control，本模块不再使用
KEYEVENTF_KEYUP = 0x0002
INPUT_KEYBOARD = 1

# ── 键位池（顺序即分配顺序，与原版 SkinSwitch.ini 完全一致）──────────
# 这些 VK 码在标准键盘上没有对应物理键：只能用 SendInput 发，人按不出来。
_KEY_TOKENS: List[str] = [
    "0x07", "0x0a", "0x0b", "0x5e",
    "0x88", "0x89", "0x8a", "0x8b", "0x8c", "0x8d", "0x8e", "0x8f",
    "0xb8", "0xb9",
    "0xc1", "0xc2", "0xc3", "0xc4", "0xc5", "0xc6", "0xc7", "0xc8",
    "0xc9", "0xca", "0xcb", "0xcc", "0xcd", "0xce", "0xcf", "0xd0",
    "0xd1", "0xd2", "0xd3", "0xd4", "0xd5", "0xd6", "0xd7", "0xd8",
    "0xd9", "0xda", "0xe0", "0xfc",
    "0x0e", "0x0f", "0x97", "0x98", "0x99", "0x9a", "0x9b", "0x9c",
    "0x9d", "0x9e", "0x9f", "0xe8",
    "0x3a", "0x3b", "0x3c", "0x3d", "0x3e", "0x3f", "0x40", "0xe1",
]

# ── P3 直达码池（三码组合）────────────────────────────────────────
# 只取「物理键盘上按不出来」且「HotSwap.ini 没占用」的 VK 码：
#   0x7C-0x87 = F13-F24（标准定义，104 键盘上没有）
#   0xC8-0xD2 = 未分配（HotSwap 用相邻的 0xC1-0xC7 与 0xD3-0xDA）
#   0xF6-0xFB / 0xFD-0xFF = 未分配（HotSwap 只用了 0xFC；0xFA 是 OEM_CLEAR，排除）
# 共 31 个 → C(31,3) = 4495 种唯一组合，装 676 张余 6.6 倍。
# 注意：0x88-0x8F / 0x97-0x9F / 0xB8-0xB9 / 0xE0-0xF5 全被 HotSwap 占了，不能碰。
SS_CHORD_POOL: List[int] = [
    0x7C, 0x7D, 0x7E, 0x7F, 0x80, 0x81, 0x82, 0x83,
    0x84, 0x85, 0x86, 0x87,
    0xC8, 0xC9, 0xCA, 0xCB, 0xCC, 0xCD, 0xCE, 0xCF, 0xD0, 0xD1, 0xD2,
    0xF6, 0xF7, 0xF8, 0xF9, 0xFB,
    0xFD, 0xFE, 0xFF,
]

# HotSwap.ini 实际占用的码（从文件里逐行提取过），池子与它求交必须为空
HOTSWAP_TAKEN = {
    0x07, 0x0A, 0x0B, 0x0E, 0x0F, 0x5E,
    0x3A, 0x3B, 0x3C, 0x3D, 0x3E, 0x3F, 0x40,
    0x88, 0x89, 0x8A, 0x8B, 0x8C, 0x8D, 0x8E, 0x8F,
    0x97, 0x98, 0x99, 0x9A, 0x9B, 0x9C, 0x9D, 0x9E, 0x9F,
    0xB8, 0xB9, 0xC1, 0xC2, 0xC3, 0xC4, 0xC5, 0xC6, 0xC7,
    0xD3, 0xD4, 0xD5, 0xD6, 0xD7, 0xD8, 0xD9, 0xDA,
    0xE0, 0xE1, 0xE2, 0xE3, 0xE4, 0xE5, 0xE6, 0xE7,
    0xE8, 0xE9, 0xEA, 0xEB, 0xEC, 0xED, 0xEE, 0xEF,
    0xF0, 0xF1, 0xF2, 0xF3, 0xF4, 0xF5, 0xFC,
}
assert not (set(SS_CHORD_POOL) & HOTSWAP_TAKEN), "直达码池与 HotSwap 冲突"

CHORD_MAP_NAME = "ss_chord_map.json"   # 角色/序号 → 三码组合 的稳定分配表


# 3Dmigoto 的 Key 行里会用到的 VK 名字（角色 ini 的 [KeySwitch] 里实际出现的）
_VK_NAMES = {
    "VK_PRIOR": 0x21, "VK_NEXT": 0x22, "VK_END": 0x23, "VK_HOME": 0x24,
    "VK_LEFT": 0x25, "VK_UP": 0x26, "VK_RIGHT": 0x27, "VK_DOWN": 0x28,
    "VK_INSERT": 0x2D, "VK_DELETE": 0x2E,
    "VK_SHIFT": 0x10, "VK_CONTROL": 0x11, "VK_MENU": 0x12,
    "VK_LSHIFT": 0xA0, "VK_RSHIFT": 0xA1,
    "VK_LCONTROL": 0xA2, "VK_RCONTROL": 0xA3,
    "VK_LMENU": 0xA4, "VK_RMENU": 0xA5,
    "VK_SPACE": 0x20, "VK_TAB": 0x09, "VK_RETURN": 0x0D, "VK_ESCAPE": 0x1B,
    "VK_LBRACKET": 0xDB, "VK_RBRACKET": 0xDD, "VK_SEMICOLON": 0xBA,
    "VK_APOSTROPHE": 0xDE, "VK_COMMA": 0xBC, "VK_PERIOD": 0xBE,
    "VK_SLASH": 0xBF, "VK_BACKSLASH": 0xDC, "VK_MINUS": 0xBD, "VK_EQUALS": 0xBB,
    "VK_GRAVE": 0xC0,
}


def _token_vk(token: str) -> int:
    """'A' → 0x41, '0x7c' → 0x7c, '3' → 0x33, 'VK_NEXT' → 0x22"""
    t = (token or "").strip()
    low = t.lower()
    if low.startswith("0x"):
        try:
            return int(t, 16)
        except ValueError:
            return 0
    up = t.upper()
    if up in _VK_NAMES:
        return _VK_NAMES[up]
    if up.startswith("VK_") and len(up) == 4:      # VK_F5 / VK_A 之类
        return ord(up[3])
    if up.startswith("VK_F") and up[4:].isdigit():
        return 0x6F + int(up[4:])
    if len(up) == 1:
        return ord(up)
    return 0


def _key_pair(index: int):
    """第 index 个角色分到的 (下一个, 上一个) 键位 token。"""
    pool = len(_KEY_TOKENS)
    a = _KEY_TOKENS[(index * 2) % pool]
    b = _KEY_TOKENS[(index * 2 + 1) % pool]
    return a, b


# ── 角色名规范化（须与角色 ini 的节名一致）─────────────────────────
def normalize_char_name(folder_name: str) -> str:
    """'Kasumi & Misaki' → 'KasumiMisaki'；去掉 4K_ 前后缀与空格。"""
    n = folder_name
    if n.startswith("4K_"):
        n = n[3:]
    if n.endswith("_4K_sa"):
        n = n[:-6]
    elif n.endswith("_4K"):
        n = n[:-3]
    return n.replace("&", "").replace(" ", "")


def var_prefix(norm: str) -> str:
    return "ss_" + norm.lower()


# ini 里的键名 → 键盘上真实印着的名字（readme / 界面给人看的时候用）
VK_PHYS_NAME = {
    "VK_NEXT": "PageDown",
    "VK_PRIOR": "PageUp",
    "VK_TAB": "Tab",
    "VK_SPACE": "空格",
    "VK_INSERT": "Insert",
    "VK_DELETE": "Delete",
    "VK_HOME": "Home",
    "VK_END": "End",
    "VK_CAPITAL": "CapsLock",
    "VK_OEM_3": "`",
}


def physical_key(tok: str) -> str:
    """单个 token → 物理键名：'VK_NEXT' → 'PageDown'，'z' → 'Z'，'2' → '2'。"""
    t = str(tok or "").strip()
    if not t:
        return ""
    if len(t) == 1:
        return t.upper()
    return VK_PHYS_NAME.get(t.upper(), t)


def chord_physical(text: str) -> str:
    """'Z 1 VK_NEXT' → '按住 Z + 1，再点 PageDown'。"""
    toks = [t for t in str(text or "").replace(",", " ").split() if t]
    if not toks:
        return ""
    last = physical_key(toks[-1])
    pre = [physical_key(t) for t in toks[:-1]]
    if pre:
        return f"按住 {' + '.join(pre)} 不放，再点 {last}"
    return f"点 {last}"


def list_dds(folder: Path) -> List[str]:
    """角色文件夹里的 .dds 文件名（排序，顺序即循环顺序）。"""
    if not folder.is_dir():
        return []
    files = [f.name for f in folder.iterdir() if f.is_file() and f.suffix.lower() == ".dds"]
    return sorted(files)


# ── 哈希表读取 / 从角色 ini 生成 ────────────────────────────────────
# 顺序很重要：键位按角色出现顺序分配，优先沿用「哈希表.txt」的行序。
# 不是每个人都带哈希表文件，但只要有角色 ini，[TextureOverride<Char>]
# 里就有真实的 `hash = xxxxxxxx`，所以以角色 ini 为权威来源补齐/生成。
_HASH_LINE = re.compile(r"(?m)^\s*hash\s*=\s*([0-9a-fA-F]{6,16})\s*$")


def _hash_from_ini(ini_path: Path) -> str:
    """Extract the body texture hash declared in a character ini."""
    try:
        txt = ini_path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ""
    section = ""
    fallback = ""
    for line in txt.splitlines():
        s = line.strip()
        m = _CHAR_INI_SECTION.match(line)
        if m:
            section = m.group(1).strip()
            continue
        if s.startswith(";"):
            continue
        hm = _HASH_LINE.match(line)
        if hm:
            val = hm.group(1).lower()
            if section.lower().startswith("textureoverride"):
                return val
            if not fallback:
                fallback = val
    return fallback


def read_hash_table(skins_dir: Path) -> Dict[str, str]:
    values: Dict[str, str] = {}
    order: List[str] = []

    txt_names = ("哈希表.txt", "哈希表.TXT", "hash_table.txt")
    for name in txt_names:
        p = skins_dir / name
        if not p.is_file():
            continue
        try:
            for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = line.strip()
                if not line or line.startswith("[") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k, v = k.strip(), v.strip().lower()
                if k and re.fullmatch(r"[0-9a-fA-F]{6,16}", v):
                    order.append(k)
                    values.setdefault(k, v)
        except OSError:
            pass
        break

    j = skins_dir / "hash_table.json"
    json_found = j.is_file()
    if json_found:
        try:
            data = json.loads(j.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                for k, v in data.items():
                    if isinstance(v, str) and re.fullmatch(r"[0-9a-fA-F]{6,16}", v.strip()):
                        key = str(k).strip()
                        values[key] = v.strip().lower()   # json 更新，覆盖 txt
                        if key not in order:
                            order.append(key)
        except Exception:
            pass

    # 权威来源：从每个角色自己的 ini 提取 hash（无哈希表时据此生成一份）。
    ini_hashes: Dict[str, str] = {}
    try:
        for d in sorted(skins_dir.iterdir(), key=lambda p: p.name.lower()):
            if not d.is_dir() or d.name.startswith("."):
                continue
            ini = d / f"{d.name}.ini"
            if not ini.is_file():
                cands = sorted(d.glob("*.ini"))
                ini = cands[0] if cands else None
            if not ini:
                continue
            h = _hash_from_ini(ini)
            if h:
                ini_hashes[d.name] = h
    except OSError:
        pass

    for name, h in ini_hashes.items():
        if name not in values or values[name] != h:
            values[name] = h
        if name not in order:
            order.append(name)

    result = {k: values[k] for k in order}

    # 没有哈希表文件，或 ini 里的 hash 与现有文件不一致时，生成/同步一份
    # hash_table.json，供用户和其他工具直接查看使用。
    if result:
        try:
            old = json.loads(j.read_text(encoding="utf-8")) if json_found else None
        except Exception:
            old = None
        if old != result:
            try:
                j.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            except OSError:
                pass

    return result


# ── 手动切换键：一律以各角色 ini 的 [KeySwitch] 为准 ─────────────────
# 包里的「键盘位表.txt」是原作者旧脚本的产物，现在全是 VK_F5/VK_F6，
# 而真实 ini 早就改成各角色不同的组合（如 Reika 是 `L 0 VK_NEXT`）。
# 所以这里不再读那份 txt，只解析 ini 本身。
_CHAR_INI_SECTION = re.compile(r"^\s*\[(.+?)\]\s*$")


def parse_keyswitch(txt: str) -> tuple:
    """从角色 ini 文本里取 [KeySwitch] 的 Key / Back，原样返回。

    3Dmigoto 的 Key 可以带修饰前缀（`L 0 VK_NEXT` = 按住 L 和 0 再按 PageDown），
    这里不做任何改写，直接整串透传，写回时才能一字不差。
    """
    key = back = ""
    sec = ""
    for raw in txt.splitlines():
        line = raw.split(";", 1)[0].strip()
        if not line:
            continue
        m = _CHAR_INI_SECTION.match(line)
        if m:
            sec = m.group(1).strip().lower()
            continue
        if sec != "keyswitch" or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip().lower()
        if k == "key" and not key:
            key = v.strip()
        elif k == "back" and not back:
            back = v.strip()
    return key, back


_AUDIT_SKIP_LHS = {"run", "key", "back", "type", "hash", "filter_index", "match_priority"}


def audit_char_ini(txt: str) -> List[str]:
    """找出角色 ini 里「赋值左边在本文件没声明」的行（跨文件裸名）。

    3Dmigoto 的 `A = B` 里 A 必须是**当前文件**已注册的名字。写别处 ini
    声明的资源名，会被逐行判 Unrecognised entry，赋值也不生效。这正是
    SkinSwitch.ini 全盘失效的原因，顺手也能体检每个角色 ini。
    """
    secs: Dict[str, List[str]] = {}
    cur = ""
    for raw in (txt or "").splitlines():
        line = raw.split(";", 1)[0].strip()
        if not line:
            continue
        m = _CHAR_INI_SECTION.match(line)
        if m:
            cur = m.group(1).strip().lower()
            secs.setdefault(cur, [])
            continue
        if cur:
            secs[cur].append(line)

    bad: List[str] = []
    for name, lines in secs.items():
        if not name.startswith("commandlist"):
            continue
        for ln in lines:
            if "=" not in ln:
                continue
            low_ln = ln.lower()
            if low_ln.startswith(("if ", "if(", "else", "endif", "elif")):
                continue          # 条件语句，不是资源赋值
            lhs = ln.split("=", 1)[0].strip()
            if not lhs or lhs.startswith("$"):
                continue
            low = lhs.lower()
            if low in _AUDIT_SKIP_LHS or "-" in lhs or "\\" in lhs:
                continue          # 内置键 / 纹理槽 ps-t0 / 跨文件全路径写法
            if low not in secs:
                bad.append(lhs)
    return bad


def _text_same(a: str, b: str) -> bool:
    """比较两份 ini 文本，忽略行尾空白与 CRLF/LF 差异。"""

    def norm(t: str) -> str:
        t = (t or "").replace("\r\n", "\n").replace("\r", "\n")
        return "\n".join(ln.rstrip() for ln in t.split("\n")).strip("\n")

    return norm(a) == norm(b)


# ── SendInput（VK 模式，与 HotSwap 相同的发送方式）──────────────────
if IS_WIN:
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _ULONG_PTR = ctypes.c_ulonglong if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_ulong

    # INPUT 的联合体必须装得下最大的成员 MOUSEINPUT（32 字节），
    # 否则 sizeof(INPUT) 会算成 32 而不是 40，SendInput 直接返回 0
    # （GetLastError = 87 ERROR_INVALID_PARAMETER）—— 按键一个都发不出去，
    # 而且不会报错，表现就是"点了没反应"。
    class _MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", ctypes.c_long),
            ("dy", ctypes.c_long),
            ("mouseData", ctypes.c_ulong),
            ("dwFlags", ctypes.c_ulong),
            ("time", ctypes.c_ulong),
            ("dwExtraInfo", _ULONG_PTR),
        ]

    class _KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", ctypes.c_ushort),
            ("wScan", ctypes.c_ushort),
            ("dwFlags", ctypes.c_ulong),
            ("time", ctypes.c_ulong),
            ("dwExtraInfo", _ULONG_PTR),
        ]

    class _HARDWAREINPUT(ctypes.Structure):
        _fields_ = [
            ("uMsg", ctypes.c_ulong),
            ("wParamL", ctypes.c_ushort),
            ("wParamH", ctypes.c_ushort),
        ]

    class _INPUTUNION(ctypes.Union):
        _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT), ("hi", _HARDWAREINPUT)]

    class _INPUT(ctypes.Structure):
        _fields_ = [("type", ctypes.c_ulong), ("ii", _INPUTUNION)]

    _user32.SendInput.argtypes = [ctypes.c_uint, ctypes.POINTER(_INPUT), ctypes.c_int]
    _user32.SendInput.restype = ctypes.c_uint
    _user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    _user32.GetAsyncKeyState.restype = ctypes.c_short
    _user32.GetForegroundWindow.restype = ctypes.c_void_p
    _user32.GetFocus.restype = ctypes.c_void_p


def _send_vk(vk: int, key_up: bool = False) -> int:
    """发一次键盘事件，返回成功写入的事件数（1 = 成功，0 = 被系统拒绝）。"""
    if not IS_WIN:
        return 0
    inp = _INPUT()
    inp.type = INPUT_KEYBOARD
    inp.ii.ki.wVk = vk & 0xFF
    inp.ii.ki.wScan = 0
    inp.ii.ki.dwFlags = KEYEVENTF_KEYUP if key_up else 0
    inp.ii.ki.time = 0
    inp.ii.ki.dwExtraInfo = 0
    n = _user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(_INPUT))
    if not n:
        err = ctypes.get_last_error()
        _INPUT_STATE["last_error"] = (
            f"SendInput 被系统拒绝（错误码 {err}）"
            if err
            else "SendInput 没有写入任何事件（可能被 UIPI 拦截：游戏以管理员身份运行时，本程序也要用管理员身份启动）"
        )
    return int(n)


def _press_mod_key(vk: int, delay: float = 0.12):
    """Shift + vk 和弦：按住全部 → 保持 → 反向释放。

    3Dmigoto 是靠**逐帧轮询** GetAsyncKeyState 判断按键的，一次 20ms 的
    脉冲在 30~60fps 下很容易刚好错过一帧（表现就是"点了没反应"）。
    这里固定按住 120ms（≥7 帧）+ 发送后回读，确认真的按下去了。

    返回值 = 回读确认「键确实被按下去了」；同时把 SendInput 是否写入成功
    记在 _INPUT_STATE["last_sent"]，供上层区分「系统层没发出去」和
    「发出去了但游戏没收到」。
    """
    if not IS_WIN:
        return False
    sent = _send_vk(VK_MODIFIER, False) > 0
    time.sleep(0.018)
    down = False
    for _ in range(3):
        if _send_vk(vk, False):
            sent = True
        time.sleep(0.012)
        if _is_key_down(vk):
            down = True
            break
    time.sleep(max(delay, 0.12))
    _send_vk(vk, True)
    _send_vk(VK_MODIFIER, True)
    _INPUT_STATE["last_sent"] = sent
    time.sleep(0.02)
    return down


def _press_chord(tokens: List[str], delay: float = 0.12):
    """按角色 ini 里 [KeySwitch] 的原样写法发一次和弦。

    `Key = L 0 VK_NEXT` → 按住 L 和 0，再按一下 PageDown，然后反向松开。
    这样发出去的键，就是游戏里玩家自己会按的那一下，走角色 ini 自带的
    cycle 逻辑，不需要任何跨文件赋值。
    """
    if not IS_WIN:
        return False, ""
    keys = []
    for t in tokens:
        t = (t or "").strip()
        if not t or t.lower() in ("no_modifiers", "no_modifier"):
            continue
        vk = _token_vk(t)
        if vk:
            keys.append((t, vk))
    if not keys:
        return False, ""

    held, (_, main_vk) = keys[:-1], keys[-1]
    sent = False
    for _tok, vk in held:
        if _send_vk(vk, False):
            sent = True
        time.sleep(0.018)

    down = False
    for _ in range(3):
        if _send_vk(main_vk, False):
            sent = True
        time.sleep(0.012)
        if _is_key_down(main_vk):
            down = True
            break
    time.sleep(max(delay, 0.12))

    _send_vk(main_vk, True)
    for _tok, vk in reversed(held):
        _send_vk(vk, True)

    _INPUT_STATE["last_sent"] = sent
    time.sleep(0.02)
    return down, " + ".join(t for t, _ in keys)


def _release_pool(extra: Optional[List[int]] = None) -> int:
    """把码池里**当前仍处于按下状态**的假码挨个松开，返回松开了几个。

    直达到用的全是假码（F13-F24 之类），人手按不出来，所以补发 keyup
    不会影响玩家。但反过来：只要有一次 keyup 丢了，那组码就会在系统
    键表里一直保持按下，对应的 `[KeySS_*]` 段每帧都在跑，把皮肤死死按
    在那一张上——表现正是「切到某一张之后，怎么点都是这一张，手动切走
    也会被按回去」。

    所以每次发码前后都过一遍这个复位，让粘键在下一击自愈。
    """
    if not IS_WIN:
        return 0
    pool = set(int(v) & 0xFF for v in SS_CHORD_POOL)
    pool.update(int(v) & 0xFF for v in (extra or []))
    stuck = [vk for vk in pool if _is_key_down(vk)]
    for vk in stuck:
        _send_vk(vk, True)
        time.sleep(0.010)
    return len(stuck)


def _send_vk_chord(codes: List[int], hold: float = 0.15) -> bool:
    """同时按下多个假键码 → 保持 → 反向松开，并**逐键回读确认**。

    3Dmigoto 逐帧轮询 GetAsyncKeyState，必须让 3 个码在**同一帧**都处于
    按下状态才会命中 `Key = 0xAA 0xBB 0xCC`。所以这里做三件事：

      1. 发码前先复位（`_release_pool`）：任何残留的 down 都会让旧段
         持续触发，是「切到某张就再也切不走」的直接原因
      2. 逐键按下 + 每键回读：系统不收的码记进 `_INPUT_STATE["missing"]`，
         不再像以前那样默默失败
      3. 保持 150ms（60fps ≈ 9 帧、30fps ≈ 4 帧）再反序松开，收尾再复位一次
    """
    if not IS_WIN:
        return False
    codes = [int(c) & 0xFF for c in codes]
    sent = False

    _release_pool(codes)
    time.sleep(0.02)

    for vk in codes:
        for _ in range(2):
            if _send_vk(vk, False):
                sent = True
            time.sleep(0.012)
            if _is_key_down(vk):
                break
    missing = [vk for vk in codes if not _is_key_down(vk)]

    time.sleep(max(hold, 0.15))

    for vk in reversed(codes):
        if _send_vk(vk, True):
            sent = True
        time.sleep(0.010)
    _release_pool(codes)

    _INPUT_STATE["last_sent"] = sent
    _INPUT_STATE["missing"] = missing
    return sent


def _is_key_down(vk: int) -> bool:
    """看系统异步键表里这个键是否处于按下状态（3Dmigoto 用的同一份状态）。"""
    if not IS_WIN:
        return False
    try:
        return bool(_user32.GetAsyncKeyState(int(vk) & 0xFF) & 0x8000)
    except Exception:
        return False


def _analyze_log(p: Path) -> dict:
    """粗读 3Dmigoto 的 d3d11_log.txt：统计警告来源，判断钩的是哪个进程。"""
    out = {"path": str(p), "unrecognised": 0, "top": {}, "errors": 0, "game_path": ""}
    try:
        txt = p.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return out
    m = re.search(r"(?m)^Game path:\s*(.+)$", txt)
    if m:
        out["game_path"] = m.group(1).strip()
    out["unrecognised"] = len(re.findall(r"Unrecognised entry in ", txt))
    out["errors"] = len(re.findall(r"(?m)^(?:ERROR|.*\*\*\* ERROR)", txt))
    counts: Dict[str, int] = {}
    for mm in re.finditer(r"Unrecognised entry in (.+?):\s", txt):
        f = mm.group(1).strip()
        counts[f] = counts.get(f, 0) + 1
    out["top"] = dict(sorted(counts.items(), key=lambda kv: -kv[1])[:5])
    return out


# 兼容旧名（外部若引用过）
_press_ctrl_key = _press_mod_key


# ── 游戏窗口查找与焦点路由 ─────────────────────────────────────────
_WNDENUMPROC = ctypes.WINFUNCTYPE(
    ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p
) if IS_WIN else None

_SELF_HINTS = ("mod manager", "modmanager")
_GAME_EXE_HINTS = ("doax_vv", "doax-venusvacation", "doaxvv")


def _window_process_name(hwnd: int) -> str:
    """取窗口所属进程的可执行文件名（小写），失败返回空串。"""
    try:
        pid = ctypes.c_ulong(0)
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value:
            return ""
        # PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        h = _kernel32.OpenProcess(0x1000, False, pid.value)
        if not h:
            return ""
        try:
            buf = ctypes.create_unicode_buffer(512)
            size = ctypes.c_ulong(512)
            if _kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                return Path(buf.value).name.lower()
        finally:
            _kernel32.CloseHandle(h)
    except Exception:
        pass
    return ""


def find_game_window() -> Optional[int]:
    """找 DOAXVV **游戏本体**窗口（排除启动器、本管理器、资源管理器等）。

    仅靠标题不够：'DOAX VenusVacation Launcher' 也带 doax，
    所以再用进程名 doax_vv.exe 做一次确认；确认不到才退回标题匹配。
    """
    if not IS_WIN:
        return None
    cands: List[tuple] = []

    def _cb(hwnd, _lparam):
        if not _user32.IsWindowVisible(hwnd):
            return True
        n = _user32.GetWindowTextLengthW(hwnd)
        if n <= 0:
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        _user32.GetWindowTextW(hwnd, buf, n + 1)
        title = buf.value.strip()
        low = title.lower()
        if not low:
            return True
        if any(h in low for h in _SELF_HINTS):
            return True
        if "launcher" in low or "启动器" in title:
            return True
        if "doax" in low or "venusvacation" in low or "venus vacation" in low:
            cands.append((int(hwnd), title))
        return True

    try:
        _user32.EnumWindows(_WNDENUMPROC(_cb), 0)
    except Exception:
        return None
    if not cands:
        return None

    # 优先进程名匹配游戏本体
    for hwnd, _title in cands:
        exe = _window_process_name(hwnd)
        if "launcher" in exe:
            continue
        if any(h in exe for h in _GAME_EXE_HINTS):
            return hwnd
    # 只有一个候选且标题明确是游戏（非 launcher）→ 接受
    real = [(h, t) for h, t in cands if "venusvacation" in t.lower().replace(" ", "")]
    if len(real) == 1:
        return real[0][0]
    return None


def _attach(hwnd: int) -> bool:
    """把当前线程的输入队列临时挂到目标窗口线程上，这样 SetFocus 才有效。"""
    try:
        fg = _user32.GetForegroundWindow()
        cur = _kernel32.GetCurrentThreadId()
        fg_t = _user32.GetWindowThreadProcessId(fg, None) if fg else 0
        tgt_t = _user32.GetWindowThreadProcessId(hwnd, None)
        if fg_t and fg_t != cur:
            _user32.AttachThreadInput(cur, fg_t, True)
        if tgt_t and tgt_t != cur:
            _user32.AttachThreadInput(cur, tgt_t, True)
        _user32.SetFocus(hwnd)
        # 游戏在后台时 3Dmigoto 可能直接忽略按键，顺手把它抬到前台
        if _user32.GetForegroundWindow() != hwnd:
            try:
                _user32.ShowWindow(hwnd, 9)  # SW_RESTORE
                _user32.BringWindowToTop(hwnd)
                _user32.SetForegroundWindow(hwnd)
            except Exception:
                pass
        return True
    except Exception:
        return False


def _detach():
    try:
        fg = _user32.GetForegroundWindow()
        cur = _kernel32.GetCurrentThreadId()
        fg_t = _user32.GetWindowThreadProcessId(fg, None) if fg else 0
        if fg_t and fg_t != cur:
            _user32.AttachThreadInput(cur, fg_t, False)
    except Exception:
        pass


_INPUT_STATE = {"hwnd": 0, "foreground": False, "last_sent": None, "missing": []}


def _open_input_session():
    """把键盘焦点重定向到游戏窗口，并**确认**真的拿到了。

    返回 (hwnd, err)。拿不到焦点就返回错误而不是硬发——否则 Ctrl+字母
    会打到前台任意程序（Ctrl+A = 全选）。
    """
    if not IS_WIN:
        return None, "仅支持 Windows"
    hwnd = find_game_window()
    if not hwnd:
        return None, "没找到游戏窗口（游戏还没进到可操作的画面？）"
    if not _attach(hwnd):
        return None, "重定向键盘焦点失败（游戏可能已最小化）"
    _INPUT_STATE["hwnd"] = int(hwnd)
    _INPUT_STATE["foreground"] = bool(_user32.GetForegroundWindow() == hwnd)
    # GetFocus 返回的是目标线程队列里的焦点窗口，游戏往往把焦点给子窗口，
    # 所以用 GA_ROOT(2) 折算回顶层窗口再比，否则会误判成"没拿到焦点"。
    focus = _user32.GetFocus() or 0
    try:
        _user32.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        _user32.GetAncestor.restype = ctypes.c_void_p
        focus_root = _user32.GetAncestor(focus, 2) if focus else 0
    except Exception:
        focus_root = focus
    if focus and focus != hwnd and focus_root != hwnd:
        _detach()
        return None, "游戏窗口没拿到键盘焦点，已取消发送（点一下游戏窗口再试）"
    return hwnd, None


class SkinManager:
    """一个 HI-METAL 皮肤根目录的管理器。"""

    def __init__(self, skins_dir: Optional[str] = None, state: Optional[dict] = None):
        self.skins_dir: Optional[Path] = Path(skins_dir) if skins_dir else None
        self.state: Dict[str, int] = dict(state or {})
        self._chars: List[dict] = []
        self._hash: Dict[str, str] = {}
        self._hash_source: str = ""
        self._names: Dict[str, Dict[str, str]] = {}
        self._chords: Optional[Dict[str, Dict[str, List[int]]]] = None
        self._scanned = False

    # ── 目录与状态 ────────────────────────────────────────────────
    def valid(self) -> bool:
        return bool(self.skins_dir and self.skins_dir.is_dir())

    @property
    def ini_path(self) -> Optional[Path]:
        return self.skins_dir / INI_NAME if self.skins_dir else None

    @property
    def ini_exists(self) -> bool:
        p = self.ini_path
        return bool(p and p.is_file())

    def _names_path(self) -> Optional[Path]:
        return self.skins_dir / NAMES_NAME if self.skins_dir else None

    # ── P3 直达码：角色/序号 → 三码组合 ────────────────────────────
    def _chord_map_path(self) -> Optional[Path]:
        return self.skins_dir / CHORD_MAP_NAME if self.skins_dir else None

    def _load_chord_map(self) -> Dict[str, Dict[str, List[int]]]:
        p = self._chord_map_path()
        if not p or not p.is_file():
            return {}
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            m = data.get("map") if isinstance(data, dict) else None
            return m if isinstance(m, dict) else {}
        except Exception:
            return {}

    def save_chords(self, force: bool = False) -> bool:
        p = self._chord_map_path()
        if not p:
            return False
        m = self.chords(force=force)
        try:
            p.write_text(
                json.dumps(
                    {"version": 2, "key": "filename", "pool": SS_CHORD_POOL, "map": m},
                    ensure_ascii=False, indent=1,
                ),
                encoding="utf-8",
            )
            return True
        except OSError:
            return False

    def chords(self, force: bool = False) -> Dict[str, Dict[str, List[int]]]:
        """全量分配表：{角色norm: {"序号": [c1,c2,c3]}}，稳定且全局唯一。"""
        if self._chords is not None and not force:
            return self._chords
        self._chords = self._assign_chords()
        return self._chords

    def _assign_chords(self) -> Dict[str, Dict[str, List[int]]]:
        """{角色norm: {dds文件名: [c1,c2,c3]}}，稳定且全局唯一。

        key 用**文件名**而不是序号：删掉一张贴图时，剩下的每一张仍然握着自己
        原来那组码，不会因为序号前移而集体错位。新增的文件才会分配新组合。
        """
        self._ensure()
        old = self._load_chord_map()
        pool = list(SS_CHORD_POOL)
        poolset = set(pool)
        used: set = set()
        out: Dict[str, Dict[str, List[int]]] = {}

        for c in self._chars:
            norm = c["norm"]
            prev = old.get(norm) if isinstance(old.get(norm), dict) else {}
            for fname in c["dds"]:
                trio = prev.get(fname)
                if not (isinstance(trio, list) and len(trio) == 3):
                    continue
                try:
                    vals = sorted({int(v) for v in trio})
                except (TypeError, ValueError):
                    continue
                if len(vals) != 3 or any(v not in poolset for v in vals):
                    continue
                t = tuple(vals)
                if t in used:
                    continue
                used.add(t)
                out.setdefault(norm, {})[fname] = list(t)

        gen = (t for t in itertools.combinations(pool, 3) if t not in used)
        for c in self._chars:
            norm = c["norm"]
            got = out.setdefault(norm, {})
            for fname in c["dds"]:
                if fname in got:
                    continue
                try:
                    t = next(gen)
                except StopIteration:
                    return out          # 组合耗尽（4495 张封顶），后面不再分配
                used.add(t)
                got[fname] = list(t)
        return out

    def chord_for(self, name: str, idx: int) -> Optional[List[int]]:
        """该角色第 idx 张皮肤的直达组合；没分配过返回 None。"""
        c = self._char(name)
        if not c:
            return None
        idx = int(idx)
        if idx < 0 or idx >= c["count"]:
            return None
        trio = (self.chords().get(c["norm"]) or {}).get(c["dds"][idx])
        return list(trio) if trio else None

    def ini_chord_set(self, name: str) -> set:
        """角色 ini 里**实际写入**了哪些直达段，返回 1-based 序号集合。

        分配表里有组合 ≠ ini 里已经写进去。没点过「全部更新 ini」时，
        表是内存里现算的，ini 还是老的，发码不会有任何反应，所以要先核对。
        """
        ini = self._char_ini_path(name)
        if not ini or not Path(ini).is_file():
            return set()
        try:
            txt = Path(ini).read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return set()
        norm = normalize_char_name(name)
        pat = rf"(?im)^\s*\[KeySS_{re.escape(norm)}_(\d+)\]\s*$"
        return {int(m) for m in re.findall(pat, txt)}

    def chord_stats(self) -> dict:
        """组合池容量与用量（前端/体检用）。"""
        total = 1
        n = len(SS_CHORD_POOL)
        if n >= 3:
            total = n * (n - 1) * (n - 2) // 6
        m = self.chords()
        used = sum(len(v) for v in m.values())
        return {
            "pool": n,
            "capacity": total,
            "assigned": used,
            "free": max(total - used, 0),
        }

    # ── 回读：3Dmigoto 的 d3dx_user.ini ─────────────────────────────
    # 索引变量带 persist，3Dmigoto 每次变化都会写进 <游戏目录>\d3dx_user.ini，
    # 管理器读回来就能判断"刚才那下按键游戏到底收到没有"。
    def _game_root(self) -> Optional[Path]:
        if not self.skins_dir:
            return None
        try:
            root = Path(self.skins_dir).parents[2]
        except IndexError:
            return None
        # d3dx.ini 一定在；d3dx_user.ini 可能还没生成（第一次跑或刚清理过）
        if (root / "d3dx.ini").is_file() or (root / "d3dx_user.ini").is_file():
            return root
        return None

    def _persist_var(self, name: str) -> Optional[str]:
        root = self._game_root()
        ini = self.ini_path
        if not root or not ini:
            return None
        try:
            rel = ini.relative_to(root)
        except ValueError:
            return None
        c = self._char(name)
        if not c:
            return None
        var = f"{var_prefix(c['norm'])}_idx"
        return "$" + str(rel).replace("/", "\\").lower() + "\\" + var.lower()

    def _read_game_var(self, name: str) -> Tuple[bool, Optional[int]]:
        """读 `$ss_<角色>_cur`，返回 (变量是否存在, 值)。

        P3 直达块在**角色自己的 ini** 里声明 `global persist $ss_<角色>_cur`，
        3Dmigoto 写出来的行形如
        `$\\mods\\skins\\hi-metal v4\\reika\\reika.ini\\ss_reika_cur = 3`。
        变量名里已经带了角色，所以按「行以该变量结尾」匹配就够，不必拼路径。

        注意：3Dmigoto 只在**退出游戏**时把 persist 变量写进 d3dx_user.ini。
        游戏运行期间这个文件里通常还没有该变量 —— 所以「变量不存在」和
        「存在但读不出值」必须分开，否则界面会把「暂时查不到」说成「没切换」。
        """
        root = self._game_root()
        c = self._char(name)
        if not root or not c:
            return (False, None)
        var = f"{var_prefix(c['norm'])}_cur".lower()
        try:
            txt = (root / "d3dx_user.ini").read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return (False, None)
        for raw in txt.splitlines():
            low = raw.strip().lower()
            if not low.startswith("$") or var not in low:
                continue
            left, sep, right = low.partition("=")
            if not sep or not left.rstrip().endswith(var):
                continue
            try:
                return (True, int(float(right.strip())))
            except ValueError:
                return (True, None)
        return (False, None)

    def read_game_index(self, name: str) -> Optional[int]:
        """该角色上次被 3Dmigoto 记录下来的索引；查不到返回 None。"""
        return self._read_game_var(name)[1]

    def _wait_game_index(self, name: str, old: Optional[int], timeout: float = 1.2) -> Optional[int]:
        """等 3Dmigoto 把新索引写盘，返回它写下的值（超时返回 None）。

        先探一次：如果文件里根本没有这个变量（游戏运行中最常见，因为
        3Dmigoto 只在退出时落盘），再等也是白等，直接返回，避免点一下要
        卡一两秒才弹提示。
        """
        present, cur = self._read_game_var(name)
        if not present:
            return None
        deadline = time.time() + timeout
        while time.time() < deadline:
            if cur is not None and cur != old:
                return cur
            time.sleep(0.08)
            present, cur = self._read_game_var(name)
            if not present:
                return None
        return None

    def _load_names(self):
        self._names = {}
        p = self._names_path()
        if p and p.is_file():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    self._names = {
                        str(k): {str(i): str(v) for i, v in (d or {}).items()}
                        for k, d in data.items()
                        if isinstance(d, dict)
                    }
            except Exception:
                self._names = {}

    def _save_names(self) -> bool:
        p = self._names_path()
        if not p:
            return False
        try:
            p.write_text(
                json.dumps(self._names, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            return True
        except OSError:
            return False

    # ── 扫描 ─────────────────────────────────────────────────────
    def scan(self) -> List[dict]:
        self._scanned = True
        self._chars = []
        if not self.valid():
            return self._chars

        had_table = (self.skins_dir / "hash_table.json").is_file() or any(
            (self.skins_dir / n).is_file()
            for n in ("哈希表.txt", "哈希表.TXT", "hash_table.txt")
        )
        self._hash = read_hash_table(self.skins_dir)
        self._hash_source = (
            ("hash_table.json" if (self.skins_dir / "hash_table.json").is_file() else "哈希表.txt")
            if had_table else "角色 ini 自动生成"
        )
        self._load_names()

        # 角色顺序：优先哈希表顺序（与已生成的 ini 一致），缺失的按目录名补在后面
        order = list(self._hash.keys())
        try:
            for d in sorted(self.skins_dir.iterdir(), key=lambda p: p.name.lower()):
                if not d.is_dir() or d.name.startswith("."):
                    continue
                if d.name in order:
                    continue
                if d.name.lower() in ("doaxvv_modmanager", "_zip", "__pycache__"):
                    continue
                if list_dds(d):
                    order.append(d.name)
        except OSError:
            pass

        for idx, name in enumerate(order):
            folder = self.skins_dir / name
            if not folder.is_dir():
                continue
            dds = list_dds(folder)
            if not dds:
                continue
            norm = normalize_char_name(name)
            next_tok, prev_tok = _key_pair(idx)
            ini = folder / f"{name}.ini"
            if not ini.is_file():
                cands = sorted(folder.glob("*.ini"))
                ini = cands[0] if cands else None
            ini_ok = False
            manual_key = manual_back = ""
            if ini:
                try:
                    txt = ini.read_text(encoding="utf-8", errors="ignore")
                    ini_ok = f"[Resource{norm}]" in txt or f"[TextureOverride{norm}]" in txt
                    manual_key, manual_back = parse_keyswitch(txt)
                except OSError:
                    ini_ok = False
            self._chars.append(
                {
                    "name": name,
                    "norm": norm,
                    "folder": str(folder),
                    "hash": self._hash.get(name, ""),
                    "dds": dds,
                    "count": len(dds),
                    "ini": str(ini) if ini else "",
                    "ini_ok": ini_ok,
                    "manual_key": manual_key,
                    "manual_back": manual_back,
                    "readme": self._read_readme(folder, name),
                    "next_key": next_tok,
                    "prev_key": prev_tok,
                    "next_vk": _token_vk(next_tok),
                    "prev_vk": _token_vk(prev_tok),
                    "idx": min(int(self.state.get(name, 0) or 0), max(len(dds) - 1, 0)),
                }
            )
        # 以游戏里真实的索引为准（ini 带 persist，3Dmigoto 会写回 d3dx_user.ini）
        for c in self._chars:
            v = self.read_game_index(c["name"])
            if v is not None:
                c["idx"] = min(max(v, 0), max(c["count"] - 1, 0))
                c["idx_from_game"] = True
        return self._chars

    def _ensure(self):
        if not self._scanned:
            self.scan()

    def _char(self, name: str) -> Optional[dict]:
        self._ensure()
        low = (name or "").lower()
        for c in self._chars:
            if c["name"].lower() == low or c["norm"].lower() == low:
                return c
        return None

    def _shot_file(self, char: dict, idx: int) -> Optional[Path]:
        if idx < 0 or idx >= char["count"]:
            return None
        stem = Path(char["dds"][idx]).stem
        folder = Path(char["folder"])
        for ext in (".png", ".jpg", ".jpeg", ".webp", ".PNG", ".JPG"):
            p = folder / (stem + ext)
            if p.is_file():
                return p
        return None

    def _portrait_file(self, char: dict) -> Optional[Path]:
        folder = Path(char["folder"])
        for name in ("preview.jpg", "preview.png", "Preview.jpg", "preview.jpeg", "Preview.JPG"):
            p = folder / name
            if p.is_file():
                return p
        return None

    def characters(self) -> List[dict]:
        """给前端的角色列表（含每张皮肤的备注名/是否有截图/直达码）。"""
        self._ensure()
        all_chords = self.chords()
        out = []
        for c in self._chars:
            names = self._names.get(c["norm"], {})
            tm = all_chords.get(c["norm"]) or {}
            written = self.ini_chord_set(c["name"])
            skins = []
            for i, f in enumerate(c["dds"]):
                skins.append(
                    {
                        "idx": i,
                        "file": f,
                        "name": names.get(str(i), ""),
                        "shot": self._shot_file(c, i) is not None,
                        "current": i == c["idx"],
                        "chord": (tm.get(f) or []) if (i + 1) in written else [],
                    }
                )
            out.append(
                {
                    "name": c["name"],
                    "norm": c["norm"],
                    "folder": c.get("folder", ""),
                    "hash": c["hash"],
                    "count": c["count"],
                    "idx": c["idx"],
                    "next_key": c["next_key"],
                    "prev_key": c["prev_key"],
                    "manual_key": c.get("manual_key", ""),
                    "manual_back": c.get("manual_back", ""),
                    "readme": c.get("readme", ""),
                    "ini_ok": c["ini_ok"],
                    "has_portrait": self._portrait_file(c) is not None,
                    "skins": skins,
                }
            )
        return out

    def status(self) -> dict:
        self._ensure()
        keyed = sum(1 for c in self._chars if (c.get("manual_key") or c.get("manual_back")))
        try:
            ch = self.chord_stats()
        except Exception:
            ch = {"pool": len(SS_CHORD_POOL), "capacity": 0, "assigned": 0, "free": 0}
        return {
            "valid": self.valid(),
            "skins_dir": str(self.skins_dir) if self.skins_dir else "",
            # True = 遗留的 SkinSwitch.ini 还在（会刷 Unrecognised entry，该清掉）
            "ini_exists": self.ini_exists,
            "ini_path": str(self.ini_path) if self.ini_path else "",
            "characters": len(self._chars),
            "skins": sum(c["count"] for c in self._chars),
            "ini_ok": sum(1 for c in self._chars if c["ini_ok"]),
            "key_pool": len(_KEY_TOKENS),
            "key_used": len(self._chars) * 2,
            "keyed": keyed,
            "chord_pool": ch["pool"],
            "chord_capacity": ch["capacity"],
            "chord_assigned": ch["assigned"],
            "chord_free": ch["free"],
            "chord_map": str(self._chord_map_path() or ""),
            "hash_source": self._hash_source or (
                "hash_table.json" if (self.skins_dir and (self.skins_dir / "hash_table.json").is_file()) else "角色 ini 自动生成"
            ),
        }


    # ── SkinSwitch.ini：停用（历史遗留，不再生成）───────────────────
    def _purge_user_ini(self) -> int:
        """清掉 d3dx_user.ini 里 SkinSwitch.ini 留下的持久变量。"""
        root = self._game_root()
        if not root:
            return 0
        p = root / "d3dx_user.ini"
        try:
            raw = p.read_bytes()
        except OSError:
            return 0
        txt = raw.decode("utf-8", errors="surrogateescape")
        keep, dropped = [], 0
        for ln in txt.splitlines(True):
            low = ln.strip().lower()
            if low.startswith("$") and "skinswitch.ini\\" in low:
                dropped += 1
                continue
            keep.append(ln)
        if dropped:
            try:
                p.write_bytes("".join(keep).encode("utf-8", errors="surrogateescape"))
            except OSError:
                return 0
        return dropped

    def retire_ini(self) -> dict:
        """把 SkinSwitch.ini 改名停用，并清掉它在 d3dx_user.ini 里的残留变量。

        这份文件的设计是 `Resource<角色> = ResourceSS_<角色>_NN`：跨文件给
        别的 ini 里声明的资源赋值。3Dmigoto 的赋值左边必须是**当前文件已注册**
        的资源名，SkinSwitch.ini 自己一个 `[ResourceReika]` 都没声明，于是
        1352 行赋值逐条被判 Unrecognised entry —— 既不生效，又把游戏日志刷满。
        停用后，各角色 ini 自带的 [KeySwitch]（同文件声明 + 同文件赋值）是唯一
        一套切换逻辑，本来就能用。
        """
        ini = self.ini_path
        moved = ""
        if ini and ini.is_file():
            dst = ini.with_name(INI_NAME + ".by-manager-off")
            try:
                if dst.exists():
                    dst.unlink()
                ini.rename(dst)
                moved = str(dst)
            except OSError as e:
                return {"success": False, "message": f"停用 SkinSwitch.ini 失败：{e}"}

        purged = self._purge_user_ini()
        warn = [c["name"] for c in self._chars if not (c.get("manual_key") or c.get("manual_back"))]
        total = len(self._chars)
        msg = (
            f"已停用 SkinSwitch.ini（{total - len(warn)} 个角色改由各自 ini 的 [KeySwitch] 切换）"
            if moved else
            f"SkinSwitch.ini 已不存在（{total - len(warn)} 个角色用各自 ini 的 [KeySwitch] 切换）"
        )
        return {
            "success": True,
            "message": msg,
            "retired": moved,
            "purged_vars": purged,
            "characters": total,
            "skins": sum(c["count"] for c in self._chars),
            "missing_ini": warn,
            "size_kb": 0,
        }

    def generate_ini(self, backup: bool = True) -> dict:
        """兼容旧接口：现在"生成"等于"确认各角色 ini 可用 + 停用 SkinSwitch.ini"。"""
        self._ensure()
        if not self.valid():
            return {"success": False, "message": "皮肤目录未设置或不存在"}
        if not self._chars:
            return {"success": False, "message": "没有找到任何角色（目录里没有 .dds）"}
        return self.retire_ini()

    # ── 角色 ini（游戏内 F5/F6 手动循环那一份）───────────────────────
    def _char_ini_path(self, name: str) -> Optional[Path]:
        if not self.skins_dir:
            return None
        folder = self.skins_dir / name
        p = folder / f"{name}.ini"
        if p.is_file():
            return p
        try:
            cands = sorted(folder.glob("*.ini"))
        except OSError:
            cands = []
        return cands[0] if cands else p

    # ── readme_info.txt（原作者用它记录手动切换键位）─────────────────
    def _readme_path(self, folder: Path) -> Path:
        for n in (README_NAME, "readme_info.TXT", "Readme_info.txt"):
            p = folder / n
            if p.is_file():
                return p
        return folder / README_NAME

    def _read_readme(self, folder: Path, name: str = "") -> str:
        p = self._readme_path(folder)
        try:
            return p.read_text(encoding="utf-8", errors="ignore").strip() if p.is_file() else ""
        except OSError:
            return ""

    def render_readme(self, name: str) -> str:
        """按当前真实状态重写 readme_info.txt 的内容（键位取自 ini 的 [KeySwitch]）。"""
        c = self._char(name)
        if not c:
            return ""
        folder = Path(c["folder"])
        norm = c["norm"]
        info = self.read_char_ini_info(c["name"])
        key = info["key"] or c.get("manual_key") or "VK_F5"
        back = info["back"] or c.get("manual_back") or "VK_F6"
        h = info["hash"] or c["hash"] or "未知"
        n = len(list_dds(folder))
        lines = [
            f"角色: {c['name']}",
            f"规范化名称: {norm}",
            f"哈希值: {h}",
            f"皮肤切换键位: 下一张 → {chord_physical(key)}；上一张 → {chord_physical(back)}",
            f"（ini 里的原始写法: Key = {key} / Back = {back}；VK_NEXT 就是 PageDown，VK_PRIOR 就是 PageUp）",
            f"包含 {n} 个皮肤文件。",
            f"备注: 上面的键在游戏里自己按也一样，管理器「上一个/下一个」按钮发的就是这同一组键。",
            f"直达: 这个 ini 里每张皮肤还带一个三码组合（[KeySS_{norm}_NN]），"
            f"由管理器点图时直接发送，一次按键到位、不连按；这些码在物理键盘上按不出来。",
            f"更新时间: {time.strftime('%Y-%m-%d %H:%M')}",
        ]
        return "\n".join(lines) + "\n"

    def write_readme(self, name: str) -> dict:
        c = self._char(name)
        if not c:
            return {"success": False, "message": f"找不到角色：{name}"}
        folder = Path(c["folder"])
        text = self.render_readme(c["name"])
        if not text:
            return {"success": False, "message": "内容为空"}
        p = self._readme_path(folder)
        try:
            p.write_text(text, encoding="utf-8")
        except OSError as e:
            return {"success": False, "message": f"写入 readme_info.txt 失败：{e}"}
        c["readme"] = text.strip()
        return {"success": True, "path": str(p), "text": c["readme"]}

    def read_char_ini_info(self, name: str) -> dict:
        """取现有角色 ini 里的 hash / [KeySwitch] 键位 / 默认贴图。

        安装新皮肤时必须保留这些值：hash 决定替换哪块身体贴图，
        Key/Back 是游戏内手动切换键，不能因为加了几张图就变。
        """
        info = {"hash": "", "key": "", "back": "", "filename": ""}
        p = self._char_ini_path(name)
        if not p or not p.is_file():
            return info
        norm = normalize_char_name(name)
        try:
            txt = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return info
        sec = ""
        for raw in txt.splitlines():
            line = raw.split(";", 1)[0].strip()
            if not line:
                continue
            m = _CHAR_INI_SECTION.match(line)
            if m:
                sec = m.group(1).strip()
                continue
            if "=" not in line:
                continue
            k, v = line.split("=", 1)
            k, v = k.strip().lower(), v.strip()
            if sec == f"TextureOverride{norm}" and k == "hash" and not info["hash"]:
                info["hash"] = v
            elif sec == "KeySwitch":
                if k == "key" and not info["key"]:
                    info["key"] = v
                elif k == "back" and not info["back"]:
                    info["back"] = v
            elif sec == f"Resource{norm}" and k == "filename" and not info["filename"]:
                info["filename"] = v
        k2, b2 = parse_keyswitch(txt)
        if k2:
            info["key"] = k2
        if b2:
            info["back"] = b2
        return info

    def render_char_ini(self, name: str) -> str:
        """按目录里现有的 dds 全量重排角色 ini（等价原版 更新mod.py）。

        除了原本的 [KeySwitch] 循环，还会写入 P3 直达块：
        [Constants] 声明 persist 索引变量，然后每张皮肤一个
        `[KeySS_*]`（三码组合）+ `[CommandListSS_*]`（绑定该贴图并记下序号）。
        赋值左右都在本文件内声明，不会产生跨文件裸名。
        """
        folder = self.skins_dir / name
        dds = list_dds(folder)
        norm = normalize_char_name(name)
        var = var_prefix(norm)
        chords = self.chords().get(norm) or {}
        old = self.read_char_ini_info(name)
        if not self._hash:
            self._hash = read_hash_table(self.skins_dir)
        hash_val = old["hash"] or self._hash.get(name, "") or "00000000"
        if old["key"]:
            key, back = old["key"], old["back"] or "VK_F6"
        else:
            # ini 里本来就没有 [KeySwitch]（新角色），才用 F5/F6 兜底。
            # 不再读「键盘位表.txt」—— 那份是旧脚本产物，键位早就不对了。
            key, back = "VK_F5", "VK_F6"
        default = old["filename"] if old["filename"] in dds else (dds[0] if dds else "0.dds")

        L: List[str] = []
        L.append("[Constants]")
        L.append(f"global persist ${var}_cur = 0")
        L.append("")
        L.append(f"[TextureOverride{norm}]")
        L.append(f"hash = {hash_val}")
        L.append(f"ps-t0 = Resource{norm} unless_null")
        L.append("")
        L.append(f"[Resource{norm}]")
        L.append(f"filename = {default}")
        L.append("")
        L.append("[KeySwitch]")
        L.append(f"Key = {key}")
        L.append(f"Back = {back}")
        L.append("type = cycle")
        L.append("")
        L.append("run = " + ",".join(f"CommandList{i + 1}" for i in range(len(dds))))
        L.append("")
        for i in range(len(dds)):
            L.append(f"[CommandList{i + 1}]")
            L.append(f"Resource{norm} = Resource{i + 1:02d}")
        L.append("")
        for i, f in enumerate(dds):
            L.append(f"[Resource{i + 1:02d}]")
            L.append(f"filename = {f}")

        # ── P3 直达：一张皮肤一个三码组合 ──────────────────────────
        for i in range(len(dds)):
            trio = chords.get(dds[i])
            if not trio:
                continue
            tag = f"{norm}_{i + 1:02d}"
            L.append("")
            L.append(f"[KeySS_{tag}]")
            # ⚠️ `no_modifiers` 不能省！3Dmigoto 的 RegisterKeyBinding() 会先把
            # 整行当成**单个键名**解析（VKInputButton），而 ParseVKey() 里
            # `if (!wcsncmp(name, L"0x", 2)) { swscanf_s(name, L"%x", &vkey); }`
            # 对 "0x7c 0x80 0xfb" 只读到 0x7c 就成功返回，后两码被静默丢弃
            # → 该段变成"只按 F13 就触发"，一次发码会让同首个码的所有段同时跑，
            # 最后一段（最后一张皮肤）覆盖一切。加上 no_modifiers 会让单键解析
            # 失败，从而正确回落到 InputButtonList 的按空格切分组合。
            L.append("Key = no_modifiers " + " ".join(f"0x{c:02x}" for c in trio))
            L.append(f"run = CommandListSS_{tag}")
            L.append("")
            L.append(f"[CommandListSS_{tag}]")
            L.append(f"Resource{norm} = Resource{i + 1:02d}")
            L.append(f"${var}_cur = {i}")
        return "\n".join(L) + "\n"

    def regen_char_ini(self, name: str, backup: bool = True) -> dict:
        """重建单个 <角色>/<角色>.ini，让游戏内 F5/F6 也能循环到新装的贴图。"""
        self._ensure()
        c = self._char(name)
        if not c:
            return {"success": False, "message": f"找不到角色：{name}"}
        folder = self.skins_dir / c["name"]
        dds = list_dds(folder)
        if not dds:
            return {"success": False, "message": "该角色目录里没有 .dds"}
        self._chords = None
        self.chords(force=True)
        text = self.render_char_ini(c["name"])
        self.save_chords()
        ini = self._char_ini_path(c["name"])
        if not ini:
            return {"success": False, "message": "角色目录不可写"}
        bak = None
        if backup and ini.is_file():
            bp = ini.with_suffix(".ini.bak")
            try:
                if not bp.exists():
                    shutil.copy2(str(ini), str(bp))
                    bak = str(bp)
            except OSError:
                bak = None
        try:
            ini.write_text(text, encoding="utf-8")
        except OSError as e:
            return {"success": False, "message": f"写入失败：{e}"}
        self.scan()
        info = self.read_char_ini_info(c["name"])
        rd = self.write_readme(c["name"])
        msg = (
            f"{c['name']} 已更新：{len(dds)} 张贴图"
            f"（游戏内手动键 {info['key'] or '未设置'} / {info['back'] or '未设置'}）"
        )
        msg += "；readme_info.txt 已同步" if rd.get("success") else "；readme_info.txt 写入失败"
        return {
            "success": True,
            "message": msg,
            "ini_path": str(ini),
            "backup_path": bak,
            "count": len(dds),
            "hash": info["hash"],
            "key": info["key"],
            "back": info["back"],
            "readme_updated": bool(rd.get("success")),
            "readme": rd.get("text", ""),
        }

    def regen_all(self, dry_run: bool = False, backup: bool = True) -> dict:
        """一次性把全部角色的 ini + readme_info.txt 对齐目录现状。

        dry_run=True 只比对、不写盘，用来先看「哪些角色的 ini 已经过期」。
        真正写入时每个角色的 ini 只备份成 <角色>.ini.bak 一次（已存在就不覆盖），
        写完后整体重生成一遍 SkinSwitch.ini。
        """
        self.scan()
        chars = [c for c in self._chars if c["count"]]
        if not chars:
            return {"success": False, "message": "没有带贴图的角色"}

        # 先把直达组合表补齐（复用旧分配、只补新增），再统一写 ini，
        # 保证所有角色共用同一套不重复的组合。
        self._chords = None
        self.chords(force=True)
        if not dry_run:
            self.save_chords()

        items: List[dict] = []
        n_changed = n_same = n_failed = n_readme = 0

        for c in chars:
            name = c["name"]
            row = {
                "name": name,
                "count": c["count"],
                "changed": False,
                "readme_changed": False,
                "key": c.get("manual_key", ""),
                "back": c.get("manual_back", ""),
            }
            try:
                text = self.render_char_ini(name)
            except Exception as e:  # noqa: BLE001 — 单个角色出错不该中断整批
                row["error"] = f"生成失败：{e}"
                n_failed += 1
                items.append(row)
                continue

            ini = self._char_ini_path(name)
            old = ""
            if ini and Path(ini).is_file():
                try:
                    old = Path(ini).read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    old = ""
            same = _text_same(old, text)
            row["changed"] = not same
            if same:
                n_same += 1
            else:
                n_changed += 1

            if dry_run:
                items.append(row)
                continue

            if not same:
                if backup and ini and Path(ini).is_file():
                    bp = Path(str(ini) + ".bak")
                    if not bp.exists():
                        try:
                            shutil.copy2(str(ini), str(bp))
                            row["backup"] = str(bp)
                        except OSError:
                            pass
                try:
                    Path(ini).write_text(text, encoding="utf-8")
                except OSError as e:
                    row["error"] = f"写入失败：{e}"
                    n_failed += 1
                    items.append(row)
                    continue
            # ini 没变也要刷 readme（可能上次没写、或键位说明过期）
            rd = self.write_readme(name)
            row["readme_changed"] = bool(rd.get("success"))
            if rd.get("success"):
                n_readme += 1
            items.append(row)

        if dry_run:
            msg = f"预检：{len(chars)} 个角色，{n_changed} 个 ini 已过期，{n_same} 个是最新"
            if n_failed:
                msg += f"，{n_failed} 个读取失败"
            return {
                "success": True,
                "dry_run": True,
                "message": msg,
                "total": len(chars),
                "changed": n_changed,
                "same": n_same,
                "failed": n_failed,
                "items": items,
            }

        self.scan()
        sw = self.generate_ini()
        msg = (
            f"已更新 {n_changed} 个角色的 ini（{n_same} 个本来就最新），"
            f"readme_info.txt 写回 {n_readme} 个"
        )
        if n_failed:
            msg += f"，{n_failed} 个失败"
        return {
            "success": n_failed == 0,
            "message": msg,
            "total": len(chars),
            "changed": n_changed,
            "same": n_same,
            "failed": n_failed,
            "readme": n_readme,
            "switch_ini": sw,
            "items": items,
        }

    # ── 皮肤安装 ─────────────────────────────────────────────────
    def copy_in(self, name: str, sources: List[str]) -> dict:
        """只把 .dds 复制进角色目录，不重建 ini（批量装完再统一重建）。"""
        self._ensure()
        c = self._char(name)
        if not c:
            return {"success": False, "message": f"没有这个角色：{name}", "added": [], "skipped": []}
        folder = self.skins_dir / c["name"]
        added: List[str] = []
        skipped: List[str] = []
        for src in sources:
            sp = Path(src)
            if not sp.is_file() or sp.suffix.lower() != ".dds":
                skipped.append(sp.name)
                continue
            try:
                size = sp.stat().st_size
            except OSError:
                skipped.append(sp.name)
                continue
            dst = folder / sp.name
            n = 2
            dup = False
            while dst.exists():
                try:
                    if dst.stat().st_size == size:
                        dup = True
                        break
                except OSError:
                    pass
                dst = folder / f"{sp.stem} ({n}){sp.suffix}"
                n += 1
            if dup:
                skipped.append(sp.name)
                continue
            try:
                shutil.copy2(str(sp), str(dst))
                added.append(dst.name)
            except OSError as e:
                skipped.append(f"{sp.name}（{e}）")
        return {"success": bool(added), "added": added, "skipped": skipped,
                "folder": str(folder), "count": len(list_dds(folder))}

    def install(self, name: str, sources: List[str], regen: bool = True) -> dict:
        """把 .dds 装进 <skins_dir>/<角色>/。

        各角色皮肤互不通用，所以必须先确定角色；装完重建该角色 ini
        （游戏内 F5/F6 手动循环）和 SkinSwitch.ini（管理器点按切换）。
        """
        self._ensure()
        c = self._char(name)
        if not c:
            return {
                "success": False,
                "message": f"没有这个角色：{name}（皮肤按角色专用，不能跨角色安装）",
                "added": [],
                "skipped": list(sources),
            }
        r = self.copy_in(c["name"], sources)
        if not r["added"]:
            return {
                "success": False,
                "message": "没有新增文件（同名同大小视为已安装）",
                "added": [],
                "skipped": r["skipped"],
            }

        self.scan()
        char_ini = self.regen_char_ini(c["name"]) if regen else {}
        switch_ini = self.generate_ini() if regen else {}
        return {
            "success": True,
            "message": (
                f"{c['name']} 装上 {len(r['added'])} 张，共 {r['count']} 张；"
                f"角色 ini + SkinSwitch.ini 已重建"
            )
            if regen
            else f"{c['name']} 装上 {len(r['added'])} 张（未重建 ini）",
            "added": r["added"],
            "skipped": r["skipped"],
            "count": r["count"],
            "char_ini": char_ini,
            "switch_ini": switch_ini,
        }

    # ── 切换 ─────────────────────────────────────────────────────
    def _send_char_key(self, char: dict, direction: str, delay: float = 0.12) -> dict:
        """发一次「角色 ini 里 [KeySwitch] 本来就写着」的那套组合键。

        不再走 SkinSwitch.ini 的跨文件赋值：`Resource<角色> = ResourceSS_<角色>_NN`
        的左边在 SkinSwitch.ini 里根本没有声明，3Dmigoto 每条都判 Unrecognised
        entry，赋值也不生效（这就是游戏里切不动、日志刷屏的根因）。
        角色 ini 自带的 [KeySwitch] + [CommandListN] + [ResourceNN] 全在同一个
        文件里，语法本来就合法，一直可用。
        """
        name = char["name"]
        keys = char.get("manual_back" if direction == "prev" else "manual_key")
        if not keys:
            keys = char.get("manual_key") or char.get("manual_back") or ""
        if not keys:
            return {
                "success": False,
                "message": f"{name} 的 ini 里没有 [KeySwitch]，无法切换",
                "char": name,
            }

        before = self.read_game_index(name)
        hwnd, err = _open_input_session()
        if err:
            return {"success": False, "message": err}
        down, chord = False, ""
        try:
            down, chord = _press_chord(keys.split(), delay=delay)
        except Exception as e:
            return {"success": False, "message": f"按键发送失败：{e}"}
        finally:
            _detach()
        chord = chord or keys

        # 系统层就没发出去（SendInput 返回 0）时，别再让"游戏没收到"背锅
        if _INPUT_STATE.get("last_sent") is False:
            return {
                "success": False,
                "verified": False,
                "injected": False,
                "message": (
                    f"按键没发出去：{_INPUT_STATE.get('last_error') or 'SendInput 未生效'}"
                    f"。{name} 还是 #{char['idx'] + 1}，游戏没有收到 {chord}"
                ),
                "char": name,
                "idx": char["idx"],
                "count": char["count"],
                "key": chord,
                "key_down": False,
            }

        if direction == "next":
            guess = (char["idx"] + 1) % max(char["count"], 1)
        else:
            guess = (char["idx"] - 1) % max(char["count"], 1)

        # 角色 ini 的 cycle 计数只在 3Dmigoto 内存里；`$ss_<角色>_cur` 那一行
        # 只有走直达码才会被写，游戏运行中也不会立刻落盘，所以这里只做尽力回读。
        after = self._wait_game_index(name, before, timeout=0.35)
        if after is not None:
            guess = after

        char["idx"] = guess
        self.state[name] = guess
        hint = ""
        if not down:
            hint = (
                "（发送后读不到按键按下状态：多半是权限不一致，"
                "游戏以管理员身份运行时要同样用管理员身份启动本程序）"
            )
        return {
            "success": True,
            "verified": after is not None,
            "message": (
                f"{name} → #{guess + 1}/{char['count']}"
                f"（已向游戏发送 {chord}，角色 ini 自己循环）{hint}"
            ),
            "char": name,
            "idx": guess,
            "count": char["count"],
            "key": chord,
            "key_down": bool(down),
        }

    def switch(self, name: str, direction: str, delay: float = 0.12) -> dict:
        c = self._char(name)
        if not c:
            return {"success": False, "message": f"找不到角色：{name}"}
        return self._send_char_key(c, "prev" if direction == "prev" else "next", delay)

    def switch_to(self, name: str, target: int, delay: float = 0.1) -> dict:
        """P3 直达：发一次三码组合，直接把该贴图绑上去。

        只按 1 次、不依赖「现在停在第几张」，所以不存在连按中途漏帧越走越偏
        的问题；发完回读 `$ss_<角色>_cur` 判断是否真的到了目标。
        """
        c = self._char(name)
        if not c:
            return {"success": False, "message": f"找不到角色：{name}"}
        n = c["count"]
        if n <= 1:
            return {"success": False, "message": "该角色只有一张皮肤"}
        target = int(target) % n
        trio = self.chord_for(c["name"], target)
        if not trio or (target + 1) not in self.ini_chord_set(c["name"]):
            return {
                "success": False,
                "needs_regen": True,
                "message": (
                    f"{c['name']} 的第 {target + 1} 张还没有写进 ini 的直达码，"
                    "请先点「⟳ 全部更新 ini」，再重启游戏"
                ),
            }
        combo = "+".join(f"0x{v:02x}" for v in trio)

        present, before = self._read_game_var(c["name"])
        # 只有「确实没粘键」时才能信 before == target：如果码池里有按键卡在
        # down，旧的 [KeySS_*] 段会每帧把皮肤按回去，落盘的索引和画面对不上。
        stuck = _release_pool() if IS_WIN else 0
        if present and before == target and not stuck:
            c["idx"] = target
            self.state[c["name"]] = target
            return {
                "success": True,
                "verified": True,
                "aligned": True,
                "message": f"{c['name']} 已经是 #{target + 1}/{n}",
                "idx": target,
                "count": n,
                "presses": 0,
                "chord": trio,
            }

        hwnd, err = _open_input_session()
        if err:
            return {"success": False, "message": err}
        try:
            _send_vk_chord(trio, hold=max(delay, 0.15))
        except Exception as e:
            return {"success": False, "message": f"发送直达码失败：{e}"}
        finally:
            _detach()

        miss = _INPUT_STATE.get("missing") or []
        if miss:
            return {
                "success": False,
                "verified": False,
                "injected": False,
                "missing": miss,
                "message": (
                    "这组码里有键系统没接受："
                    + "、".join(f"0x{v:02x}" for v in miss)
                    + f"（组合 {combo}）。三码凑不齐就永远不会命中，"
                    "把这条消息发我，我把这些码从码池剔除后重新生成 ini。"
                ),
                "idx": before if before is not None else c["idx"],
                "count": n,
                "presses": 1,
                "chord": trio,
            }

        if _INPUT_STATE.get("last_sent") is False:
            return {
                "success": False,
                "verified": False,
                "injected": False,
                "message": (
                    f"直达码没发出去：{_INPUT_STATE.get('last_error') or 'SendInput 未生效'}"
                    f"（组合 {combo}）"
                ),
                "idx": before if before is not None else c["idx"],
                "count": n,
                "presses": 1,
                "chord": trio,
            }

        # 三码是「一次触发」：触发了就一定绑到 target，没触发就完全没反应，
        # 不存在连按累积误差。所以读不到索引只说明「这一局还没落盘」，
        # 不能当成「没切换」报红——那是把机制限制说成失败。
        after = self._wait_game_index(c["name"], before, timeout=0.35)

        if after is None:
            # 读不到新值有两种原因：变量这一局还没落盘（正常），或者按键没生效。
            # 两者在游戏运行期间无法区分，所以这里只如实说「已发送」，
            # 不谎报「已确认」，也不谎报「失败」。
            c["idx"] = target
            self.state[c["name"]] = target
            return {
                "success": True,
                "verified": None,
                "aligned": None,
                "message": f"{c['name']} → #{target + 1}/{n}（直达码已发送）",
                "idx": target,
                "count": n,
                "presses": 1,
                "chord": trio,
            }

        hit = (after == target)
        c["idx"] = after
        self.state[c["name"]] = after
        return {
            "success": True,
            "verified": True,
            "aligned": hit,
            "message": (
                f"{c['name']} → #{after + 1}/{n}（直达码 {combo}，游戏已记录）"
                if hit
                else f"{c['name']} 被游戏记到了 #{after + 1}/{n}，目标是 #{target + 1}"
            ),
            "idx": after,
            "count": n,
            "presses": 1,
            "chord": trio,
        }

    def switch_all(self, direction: str = "next", delay: float = 0.1) -> dict:
        self._ensure()
        hwnd, err = _open_input_session()
        if err:
            return {"success": False, "message": err}
        before = {c["name"]: self.read_game_index(c["name"]) for c in self._chars}
        ok, fails = 0, []
        try:
            for c in self._chars:
                keys = c.get("manual_key") if direction != "prev" else c.get("manual_back")
                keys = keys or c.get("manual_key") or ""
                if not keys:
                    fails.append(c["name"])
                    continue
                try:
                    _press_chord(keys.split(), delay=delay)
                    if direction == "prev":
                        c["idx"] = (c["idx"] - 1) % max(c["count"], 1)
                    else:
                        c["idx"] = (c["idx"] + 1) % max(c["count"], 1)
                    self.state[c["name"]] = c["idx"]
                    ok += 1
                except Exception:
                    fails.append(c["name"])
                time.sleep(0.02)
        finally:
            _detach()
        time.sleep(0.4)
        confirmed = 0
        for c in self._chars:
            v = self.read_game_index(c["name"])
            if v is not None:
                if before.get(c["name"]) is not None and v != before[c["name"]]:
                    confirmed += 1
                c["idx"] = v
                self.state[c["name"]] = v
        return {
            "success": ok > 0,
            "verified": confirmed if before else None,
            "message": f"已切换 {ok}/{len(self._chars)} 个角色（{'上一个' if direction == 'prev' else '下一个'}）"
                       + (f"，游戏确认 {confirmed} 个" if confirmed else "")
                       + (f"，失败：{', '.join(fails[:5])}" if fails else ""),
            "ok": ok,
            "total": len(self._chars),
        }

    def reset_index(self, name: str = "") -> dict:
        self._ensure()
        if not name:
            for c in self._chars:
                c["idx"] = 0
            self.state.clear()
            return {"success": True, "message": f"已重置 {len(self._chars)} 个角色的序号（仅影响界面显示）"}
        c = self._char(name)
        if not c:
            return {"success": False, "message": f"找不到角色：{name}"}
        c["idx"] = 0
        self.state.pop(c["name"], None)
        return {"success": True, "message": f"{c['name']} 序号已重置为 0"}

    # ── 体检 / 修复 ──────────────────────────────────────────────
    def health(self) -> dict:
        """查皮肤包自身与环境里的硬伤（多个 ini、循环数不符、日志报错）。"""
        self._ensure()
        dups: List[dict] = []
        stale: List[dict] = []
        no_hash: List[str] = []
        no_ini: List[str] = []

        for c in self._chars:
            folder = Path(c["folder"])
            try:
                inis = sorted(p.name for p in folder.glob("*.ini"))
            except OSError:
                inis = []
            if len(inis) > 1:
                keep = Path(c["ini"]).name if c["ini"] else inis[0]
                dups.append(
                    {
                        "char": c["name"],
                        "keep": keep,
                        "extra": [n for n in inis if n != keep],
                    }
                )
            if not c["ini"] or not Path(c["ini"]).is_file():
                no_ini.append(c["name"])
                continue
            try:
                txt = Path(c["ini"]).read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            n_res = len(re.findall(r"(?m)^\s*\[Resource\d+\]\s*$", txt))
            if n_res != c["count"]:
                stale.append(
                    {"char": c["name"], "ini": n_res, "disk": c["count"]}
                )
            if not c["hash"]:
                no_hash.append(c["name"])

        items: List[dict] = []
        for d in dups:
            items.append(
                {
                    "level": "error",
                    "title": f"{d['char']} 有多个角色 ini（{d['keep']} + {'、'.join(d['extra'])}）",
                    "detail": "同一个角色被定义两遍：hash / Resource / KeySwitch 全重复，"
                    "3Dmigoto 只能保留一份，皮肤很容易整块不生效。建议只留一个。",
                }
            )
        for s in stale:
            items.append(
                {
                    "level": "warn",
                    "title": f"{s['char']}：ini 里 {s['ini']} 个循环项，磁盘上 {s['disk']} 张图",
                    "detail": "多出来的图游戏内 F5/F6 切不到，点「重建角色 ini」补上即可。",
                }
            )
        if no_hash:
            items.append(
                {
                    "level": "warn",
                    "title": f"{len(no_hash)} 个角色没有 hash：{'、'.join(no_hash[:6])}",
                    "detail": "没有 hash 就挂不上贴图，需要在哈希表里补真实 hash。",
                }
            )
        if no_ini:
            items.append(
                {
                    "level": "error",
                    "title": f"{len(no_ini)} 个角色缺 ini：{'、'.join(no_ini[:6])}",
                    "detail": "点「重建角色 ini」生成。",
                }
            )

        # 角色 ini 的切换链路自检：赋值左边必须在本文件里有 [同名] 声明
        broken = []
        for c in self._chars:
            p = self._char_ini_path(c["name"])
            if not p or not p.is_file():
                continue
            try:
                un = audit_char_ini(p.read_text(encoding="utf-8", errors="ignore"))
            except OSError:
                continue
            if un:
                broken.append((c["name"], un))
        if broken:
            items.append(
                {
                    "level": "error",
                    "title": f"{len(broken)} 个角色 ini 有跨文件裸名赋值（游戏里切不动）",
                    "detail": "；".join(
                        f"{n}（{len(u)} 行，如 {u[0]}）" for n, u in broken[:4]
                    ) + "。点「重建角色 ini」按同文件声明重写。",
                }
            )

        # SkinSwitch.ini 自检：现在它**不该存在**
        if self.ini_exists:
            items.append(
                {
                    "level": "warn",
                    "title": "SkinSwitch.ini 还在，会刷 Unrecognised entry",
                    "detail": "这个文件靠跨文件赋值换贴图，3Dmigoto 解析不到左边的资源名，"
                    "1352 行全部无效。点「清理 SkinSwitch」把它改名停用。",
                }
            )
        else:
            no_key = [c["name"] for c in self._chars if not (c.get("manual_key") or c.get("manual_back"))]
            if no_key:
                items.append(
                    {
                        "level": "warn",
                        "title": f"{len(no_key)} 个角色 ini 里没有 [KeySwitch]：{'、'.join(no_key[:6])}",
                        "detail": "这些角色在游戏里没有切换键，`重建角色 ini` 会给它们补上。",
                    }
                )

        # 上次启动的游戏日志
        log = None
        root = self._game_root()
        if root:
            lp = root / "d3d11_log.txt"
            if lp.is_file():
                # 日志比 d3dx.ini 还旧 = 它是上一份配置下产生的，拿来判断当前
                # 状态只会误报（例如 d3dx.ini 读取失败那一次，几千条全是假警报）
                stale = False
                try:
                    main_ini = root / "d3dx.ini"
                    stale = main_ini.is_file() and main_ini.stat().st_mtime > lp.stat().st_mtime
                except OSError:
                    stale = False
                log = _analyze_log(lp)
                if stale:
                    items.append(
                        {
                            "level": "info",
                            "title": "d3d11_log.txt 比 d3dx.ini 还旧，是过期日志，不作参考",
                            "detail": "想看当前状态，正常退出一次游戏后再点体检。",
                        }
                    )
                elif log and log["unrecognised"]:
                    items.append(
                        {
                            "level": "warn",
                            "title": f"上次启动日志里有 {log['unrecognised']} 条 Unrecognised 警告",
                            "detail": "最多的来源：" + "；".join(
                                f"{Path(k).name or k}（{v} 条）" for k, v in list(log["top"].items())[:3]
                            ),
                        }
                    )
                if not stale and log and any("d3dx_user" in k.lower() for k in log["top"]):
                    items.append(
                        {
                            "level": "warn",
                            "title": "d3dx_user.ini 里堆了大量失效变量（每次启动都会刷一屏红字）",
                            "detail": "这是 3Dmigoto 记录模组持久化设置的缓存，删掉会由它自动重建，不影响任何模组文件。",
                            "action": "reset-user-ini",
                        }
                    )
        # ── P3 直达码覆盖 ───────────────────────────────────────────
        try:
            total_skins = sum(c["count"] for c in self._chars)
            written = sum(len(self.ini_chord_set(c["name"])) for c in self._chars)
            st = self.chord_stats()
            if written < total_skins:
                items.append(
                    {
                        "level": "warn",
                        "title": f"{total_skins - written} 张皮肤还没写进 ini（点图不会生效）",
                        "detail": (
                            "点「全部更新 ini」把三码组合写进各角色 ini，然后重启游戏。"
                            f"组合池 {st['pool']} 个码 → {st['capacity']} 种，够 {total_skins} 张。"
                        ),
                    }
                )
            else:
                items.append(
                    {
                        "level": "ok",
                        "title": f"直达码齐全：{total_skins} 张皮肤，全部写进 ini",
                        "detail": (
                            f"码池 {st['pool']} 个未分配码 → {st['capacity']} 种组合，"
                            f"已用 {written}，余 {st['free']}。一次按键直达，不连按。"
                        ),
                    }
                )
        except Exception:
            pass

        keyed = sum(1 for c in self._chars if (c.get("manual_key") or c.get("manual_back")))
        return {
            "success": True,
            "items": items,
            "dups": dups,
            "stale": stale,
            "skin_ini": {
                "exists": self.ini_exists,          # True = 遗留文件还在，需要清理
                "legacy": True,
                "keys": keyed,                      # 有多少角色靠自己的 [KeySwitch] 切换
                "size_kb": 0,
            },
            "log": log,
            "characters": len(self._chars),
            "skins": sum(c["count"] for c in self._chars),
        }

    def fix_duplicates(self) -> dict:
        """把多余的角色 ini 改名成 .ini.disabled（不删，随时能改回来）。"""
        h = self.health()
        fixed: List[str] = []
        errs: List[str] = []
        for d in h["dups"]:
            c = self._char(d["char"])
            if not c:
                continue
            folder = Path(c["folder"])
            for n in d["extra"]:
                src = folder / n
                dst = folder / (n + ".disabled")
                i = 2
                while dst.exists():
                    dst = folder / f"{n}.disabled{i}"
                    i += 1
                try:
                    src.rename(dst)
                    fixed.append(f"{d['char']}/{n} → {dst.name}")
                except OSError as e:
                    errs.append(f"{d['char']}/{n}：{e}")
        if fixed:
            self.scan()
            self.generate_ini()
        return {
            "success": bool(fixed) or not errs,
            "message": (
                f"已停用 {len(fixed)} 个重复的角色 ini，并重新生成 SkinSwitch.ini"
                if fixed
                else "没有需要处理的重复 ini"
            )
            + (f"；失败 {len(errs)} 个" if errs else ""),
            "fixed": fixed,
            "errors": errs,
        }

    def reset_user_ini(self) -> dict:
        """备份后删掉 d3dx_user.ini（3Dmigoto 下次启动自动重建）。"""
        root = self._game_root()
        if not root:
            return {"success": False, "message": "找不到游戏目录里的 d3dx_user.ini"}
        u = root / "d3dx_user.ini"
        bak = u.with_name(f"d3dx_user.ini.bak-{time.strftime('%Y%m%d-%H%M%S')}")
        try:
            shutil.copy2(str(u), str(bak))
            u.unlink()
        except OSError as e:
            return {"success": False, "message": f"清理失败：{e}"}
        return {
            "success": True,
            "message": f"已清理 d3dx_user.ini（备份 {bak.name}），下次启动游戏会自动重建",
            "backup": str(bak),
        }

    # ── 备注名 / 截图 ────────────────────────────────────────────
    def set_name(self, name: str, idx: int, new_name: str) -> dict:
        c = self._char(name)
        if not c:
            return {"success": False, "message": "找不到角色"}
        if idx < 0 or idx >= c["count"]:
            return {"success": False, "message": "皮肤序号越界"}
        key, val = c["norm"], new_name.strip()
        bucket = self._names.setdefault(key, {})
        if val:
            bucket[str(idx)] = val
        else:
            bucket.pop(str(idx), None)
            if not bucket:
                self._names.pop(key, None)
        ok = self._save_names()
        return {
            "success": ok,
            "message": "" if ok else "skin_names.json 写入失败",
            "name": val,
        }

    def preview_file(self, name: str, idx: int) -> Optional[Path]:
        c = self._char(name)
        if not c:
            return None
        return self._shot_file(c, idx) or self._portrait_file(c)

    def save_screenshot(self, name: str, idx: int, data_uri: str) -> dict:
        c = self._char(name)
        if not c:
            return {"success": False, "message": "找不到角色"}
        if idx < 0 or idx >= c["count"]:
            return {"success": False, "message": "皮肤序号越界"}
        raw = data_uri
        ext = "png"
        if raw.startswith("data:"):
            head, _, raw = raw.partition(",")
            if "jpeg" in head or "jpg" in head:
                ext = "jpg"
            elif "webp" in head:
                ext = "webp"
        try:
            blob = base64.b64decode(raw)
        except Exception as e:
            return {"success": False, "message": f"图片数据无效：{e}"}
        stem = Path(c["dds"][idx]).stem
        folder = Path(c["folder"])
        for old in (".png", ".jpg", ".jpeg", ".webp", ".PNG", ".JPG"):
            p = folder / (stem + old)
            if p.suffix.lower() != f".{ext}" and p.is_file():
                try:
                    p.unlink()
                except OSError:
                    pass
        out = folder / f"{stem}.{ext}"
        try:
            out.write_bytes(blob)
        except OSError as e:
            return {"success": False, "message": f"写入失败：{e}"}
        return {"success": True, "message": f"已保存截图 {out.name}", "path": str(out)}

    def delete_screenshot(self, name: str, idx: int) -> dict:
        c = self._char(name)
        if not c:
            return {"success": False, "message": "找不到角色"}
        p = self._shot_file(c, idx)
        if not p:
            return {"success": False, "message": "这张皮肤还没有截图"}
        try:
            p.unlink()
        except OSError as e:
            return {"success": False, "message": f"删除失败：{e}"}
        return {"success": True, "message": f"已删除 {p.name}"}

    # ── 变化检测 / 同步 ──────────────────────────────────────────
    def check_updates(self) -> dict:
        old = {c["name"]: dict(c) for c in self._chars}
        self._scanned = False
        self.scan()
        new = {c["name"]: c for c in self._chars}
        changes = {
            "added": [{"name": n, "count": new[n]["count"]} for n in new if n not in old],
            "removed": [{"name": n, "count": old[n]["count"]} for n in old if n not in new],
            "skin_delta": [
                {
                    "name": n,
                    "old": old[n]["count"],
                    "new": new[n]["count"],
                    "diff": new[n]["count"] - old[n]["count"],
                }
                for n in new
                if n in old and old[n]["count"] != new[n]["count"]
            ],
            "hash_changed": [
                {"name": n, "old": old[n]["hash"], "new": new[n]["hash"]}
                for n in new
                if n in old and old[n]["hash"] != new[n]["hash"]
            ],
            # 现在没有"SkinSwitch.ini 缺失"这回事了，改成看角色 ini 有没有 [KeySwitch]
            "ini_missing": any(
                not (c.get("manual_key") or c.get("manual_back")) for c in self._chars
            ),
        }
        changes["has_changes"] = any(
            [changes["added"], changes["removed"], changes["skin_delta"], changes["hash_changed"]]
        )
        changes["summary"] = {
            "characters": len(self._chars),
            "skins": sum(c["count"] for c in self._chars),
        }
        return changes

    def sync(self) -> dict:
        """重新扫描 + 重生成 ini（序号尽量保留）。"""
        old_idx = {c["name"]: c["idx"] for c in self._chars}
        self._scanned = False
        self.scan()
        clamped = 0
        for c in self._chars:
            want = old_idx.get(c["name"], 0)
            if want >= c["count"]:
                clamped += 1
                want = max(c["count"] - 1, 0)
            c["idx"] = want
        r = self.generate_ini(backup=True)
        r["message"] = (r.get("message") or "") + (
            f"（已同步 {len(self._chars)} 个角色，序号回落 {clamped} 个）" if clamped else ""
        )
        return r

    # ── 目录探测 ─────────────────────────────────────────────────
    @staticmethod
    def detect(game_root: Optional[str]) -> str:
        """在 <游戏>/Mods/Skins 下找带哈希表的目录。"""
        if not game_root:
            return ""
        root = Path(game_root) / "Mods" / "Skins"
        if not root.is_dir():
            return ""
        cands = []
        try:
            for d in root.iterdir():
                if not d.is_dir():
                    continue
                if (d / "hash_table.json").is_file() or (d / "哈希表.txt").is_file():
                    cands.append(d)
        except OSError:
            return ""
        if not cands:
            return ""
        cands.sort(key=lambda p: (p.name.lower().startswith("disabled"), -len(p.name)))
        return str(cands[0])
