"""HotSwap manager for DOAXVV CC Mod Manager.

Parses HotSwap.ini, calculates page values for slot activation,
and simulates key presses via Windows SendInput API to trigger
3Dmigoto key bindings without F10 reload.

Also supports expanding HotSwap.ini from 512 slots (8x8x8) to
720 slots (8x9x10) by generating new page sections and if-else
branches in CommandListSetOption.
"""
import ctypes
import re
import time
import shutil
from pathlib import Path
from typing import Optional
from dataclasses import dataclass, field


# ── Windows SendInput constants ──────────────────────────────────
INPUT_KEYBOARD = 1
KEYEVENTF_SCANCODE = 0x0008
KEYEVENTF_KEYUP = 0x0002

# ── C structures for SendInput ───────────────────────────────────
class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", ctypes.c_ushort),
        ("wScan", ctypes.c_ushort),
        ("dwFlags", ctypes.c_ulong),
        ("time", ctypes.c_ulong),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class INPUT(ctypes.Structure):
    class _INPUT(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT)]

    _fields_ = [("type", ctypes.c_ulong), ("ii", _INPUT)]


user32 = ctypes.windll.user32


def _send_scan_code(scan_code: int, key_up: bool = False):
    """Send a single key via SendInput.

    VK 模式（Potter SEND_KEYS 兼容布局）：HotSwap.ini 中记录的是
    非标准 VK 码，3Dmigoto 通过 GetAsyncKeyState(vk) 检测。
    因此发送方式为 wVk=<code>, wScan=0, dwFlags=0（按下）/ KEYEVENTF_KEYUP（释放）。
    """
    inp = INPUT()
    inp.type = INPUT_KEYBOARD
    inp.ii.ki.wVk = scan_code
    inp.ii.ki.wScan = 0
    flags = 0
    if key_up:
        flags |= KEYEVENTF_KEYUP
    inp.ii.ki.dwFlags = flags
    inp.ii.ki.time = 0
    inp.ii.ki.dwExtraInfo = ctypes.pointer(ctypes.c_ulong(0))
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def _press_key(scan_code: int, delay: float = 0.05):
    """Press and release a key with a small delay."""
    _send_scan_code(scan_code, key_up=False)
    time.sleep(delay)
    _send_scan_code(scan_code, key_up=True)
    time.sleep(delay)


def _press_ctrl_key(scan_code: int, delay: float = 0.05):
    """Press Ctrl + key combination."""
    # VK 模式：Ctrl 用 VK_CONTROL (0x11)
    _send_scan_code(0x11, key_up=False)
    time.sleep(0.02)
    _send_scan_code(scan_code, key_up=False)
    time.sleep(delay)
    _send_scan_code(scan_code, key_up=True)
    time.sleep(delay)
    _send_scan_code(0x1D, key_up=True)
    time.sleep(delay)


# ── Data classes ─────────────────────────────────────────────────
@dataclass
class HotSwapConfig:
    """Parsed HotSwap.ini configuration."""
    # Page dimensions
    page_a_size: int = 8
    page_b_size: int = 8
    page_c_size: int = 8
    max_slots: int = 512

    # Key scan codes
    body_type_keys: dict = field(default_factory=dict)   # {1: 0x3c, 2: 0x3d, 3: 0x3e}
    page_a_keys: dict = field(default_factory=dict)      # {0: 0xd3, 1: 0xd4, ...}
    page_b_keys: dict = field(default_factory=dict)
    page_c_keys: dict = field(default_factory=dict)
    category_keys: dict = field(default_factory=dict)    # {0: 0xC7, 1: 0xC8, ...}
    option_keys: dict = field(default_factory=dict)      # {1: 0x07, 2: 0x0A, ...}
    clear_category_keys: dict = field(default_factory=dict)  # {0: 0x07, ...} with Ctrl

    # Whether config was successfully parsed
    valid: bool = False
    ini_path: str = ""


class HotSwapManager:
    """Manages HotSwap configuration and key simulation."""

    # ══ Phantom scan codes ════════════════════════════════════════
    # These DIK scan codes do NOT correspond to any standard physical
    # keyboard key. 3Dmigoto still receives them via DirectInput, but
    # the game's input system ignores them — eliminating conflicts
    # with the user's real key presses.
    #
    # Range 0xE2-0xFE: unassigned in the DIK table
    # Range 0x5A-0x7C: OEM-specific / F13-F24 (not on standard keyboards)

    PHANTOM_BODY_KEYS = {1: 0xE2, 2: 0xE3, 3: 0xE4}

    PHANTOM_PAGE_A_KEYS = {i: 0xE5 + i for i in range(8)}          # 0xE5-0xEC

    PHANTOM_PAGE_B_512 = {i: 0xED + i for i in range(8)}           # 0xED-0xF4
    PHANTOM_PAGE_B_720 = {**PHANTOM_PAGE_B_512, 8: 0xF5}           # +0xF5

    PHANTOM_PAGE_C_512 = {i: 0xF6 + i for i in range(8)}           # 0xF6-0xFD
    PHANTOM_PAGE_C_720 = {**PHANTOM_PAGE_C_512, 8: 0xFE, 9: 0x5A}  # +0xFE, 0x5A

    PHANTOM_CATEGORY_KEYS = {i: 0x5E + i for i in range(11)}       # 0x5E-0x68

    PHANTOM_OPTION_KEYS = {i + 1: 0x69 + i for i in range(20)}     # 0x69-0x7C

    # Clear category uses its own phantom codes — NO Ctrl modifier needed
    # Range 0xD4-0xDE: between Delete (0xD3) and body phantom codes (0xE2)
    PHANTOM_CLEAR_KEYS = {i: 0xD4 + i for i in range(11)}          # 0xD4-0xDE

    def __init__(self, cc_dir: str):
        self.cc_dir = Path(cc_dir) if cc_dir else None
        self.ini_path: Optional[Path] = None
        self.config: Optional[HotSwapConfig] = None

        if self.cc_dir:
            self.ini_path = self.cc_dir / "HotSwap.ini"
            self.config = self._parse_ini()

    # ── INI Parsing ──────────────────────────────────────────────

    def _parse_ini(self) -> HotSwapConfig:
        """Parse HotSwap.ini to extract key mappings and page dimensions."""
        cfg = HotSwapConfig()
        if not self.ini_path or not self.ini_path.exists():
            return cfg

        cfg.ini_path = str(self.ini_path)

        try:
            text = self.ini_path.read_text(encoding="utf-8", errors="replace")
        except (OSError, PermissionError):
            return cfg

        # Parse sections
        sections = self._split_sections(text)

        # Determine page sizes by counting sections
        page_a_indices = set()
        page_b_indices = set()
        page_c_indices = set()

        for sec_name, sec_text in sections.items():
            # Body type keys
            if match := re.match(r"KeySetBodyType(\d+)", sec_name):
                idx = int(match.group(1))
                sc = self._extract_scan_code(sec_text)
                if sc is not None:
                    cfg.body_type_keys[idx] = sc

            # Page keys
            elif match := re.match(r"KeySetPageA(\d+)", sec_name):
                idx = int(match.group(1))
                sc = self._extract_scan_code(sec_text)
                if sc is not None:
                    cfg.page_a_keys[idx] = sc
                    page_a_indices.add(idx)

            elif match := re.match(r"KeySetPageB(\d+)", sec_name):
                idx = int(match.group(1))
                sc = self._extract_scan_code(sec_text)
                if sc is not None:
                    cfg.page_b_keys[idx] = sc
                    page_b_indices.add(idx)

            elif match := re.match(r"KeySetPageC(\d+)", sec_name):
                idx = int(match.group(1))
                sc = self._extract_scan_code(sec_text)
                if sc is not None:
                    cfg.page_c_keys[idx] = sc
                    page_c_indices.add(idx)

            # Category keys
            elif match := re.match(r"KeySetCategory(\d+)", sec_name):
                idx = int(match.group(1))
                sc = self._extract_scan_code(sec_text)
                if sc is not None:
                    cfg.category_keys[idx] = sc

            # Option keys
            elif match := re.match(r"KeySetOption(\d+)", sec_name):
                idx = int(match.group(1))
                sc = self._extract_scan_code(sec_text)
                if sc is not None:
                    cfg.option_keys[idx] = sc

            # Clear category keys (Ctrl + key)
            elif match := re.match(r"KeyClearCategory(\d+)", sec_name):
                idx = int(match.group(1))
                sc = self._extract_scan_code(sec_text)
                if sc is not None:
                    cfg.clear_category_keys[idx] = sc

        # Determine page sizes
        if page_a_indices:
            cfg.page_a_size = max(page_a_indices) + 1
        if page_b_indices:
            cfg.page_b_size = max(page_b_indices) + 1
        if page_c_indices:
            cfg.page_c_size = max(page_c_indices) + 1

        cfg.max_slots = cfg.page_a_size * cfg.page_b_size * cfg.page_c_size
        cfg.valid = bool(cfg.body_type_keys and cfg.page_a_keys and cfg.option_keys)

        return cfg

    def _split_sections(self, text: str) -> dict:
        """Split INI text into {section_name: section_text}."""
        sections = {}
        current_name = None
        current_lines = []

        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("[") and stripped.endswith("]"):
                if current_name:
                    sections[current_name] = "\n".join(current_lines)
                current_name = stripped[1:-1]
                current_lines = [line]
            else:
                current_lines.append(line)

        if current_name:
            sections[current_name] = "\n".join(current_lines)

        return sections

    def _extract_scan_code(self, section_text: str) -> Optional[int]:
        """Extract scan code from a Key section's Key = line."""
        # Match: Key = no_modifiers 0xXX  or  Key = VK_CONTROL 0xXX
        match = re.search(r"Key\s*=\s*\S+\s+(0x[0-9A-Fa-f]+)", section_text)
        if match:
            return int(match.group(1), 16)
        return None

    # ── Slot calculation ─────────────────────────────────────────

    def _calc_pages(self, slot_num: int) -> dict:
        """Calculate pageA, pageB, pageC for a given slot number.

        Formula: costumeNum = pageA * pageB_size * pageC_size + pageB * pageC_size + pageC + 1
        So: slot - 1 = pageA * (B*C) + pageB * C + pageC
        """
        if not self.config:
            return {}

        b_size = self.config.page_b_size
        c_size = self.config.page_c_size

        remainder = slot_num - 1
        page_a = remainder // (b_size * c_size)
        remainder %= (b_size * c_size)
        page_b = remainder // c_size
        page_c = remainder % c_size

        return {"page_a": page_a, "page_b": page_b, "page_c": page_c}

    # ── Key simulation ───────────────────────────────────────────

    def activate_slot(self, slot_num: int, body_type: int = 1,
                      category: int = 0, option: int = 1,
                      delay: float = 0.08) -> dict:
        """Activate a mod slot by sending key sequence.

        Args:
            slot_num: Slot number (1-720)
            body_type: 1=Common, 2=Honoka, 3=Marie
            category: Category index (0-10)
            option: Option index (1-20)
            delay: Delay between key presses in seconds

        Returns:
            {success: bool, message: str, keys_sent: [...]}
        """
        if not self.config or not self.config.valid:
            return {"success": False, "message": "HotSwap.ini 未找到或配置无效"}

        if slot_num < 1 or slot_num > self.config.max_slots:
            return {"success": False,
                    "message": f"槽位号超出范围 (1-{self.config.max_slots})，当前 HotSwap.ini 支持 {self.config.max_slots} 槽位"}

        if body_type not in self.config.body_type_keys:
            return {"success": False, "message": f"无效的体型类型: {body_type}"}

        # ══ SAFETY LOCK: refuse to send physical key codes ══
        if not self.is_phantom():
            status = self.get_phantom_status()
            conflicts = status.get("conflicting_count", 0)
            return {
                "success": False,
                "message": f"安全锁: HotSwap.ini 仍在使用 {conflicts} 个物理按键扫描码，"
                           f"发送将冲突你的键盘操作。请先点击「幽灵重映射」转换为非物理扫描码。",
                "needs_remap": True,
                "conflicting_count": conflicts,
            }

        # Calculate pages
        pages = self._calc_pages(slot_num)
        page_a, page_b, page_c = pages["page_a"], pages["page_b"], pages["page_c"]

        keys_sent = []

        try:
            # 1. Set body type
            sc = self.config.body_type_keys[body_type]
            _press_key(sc, delay)
            keys_sent.append(f"BodyType={body_type}(0x{sc:02x})")

            # 2. Set page A
            if page_a in self.config.page_a_keys:
                sc = self.config.page_a_keys[page_a]
                _press_key(sc, delay)
                keys_sent.append(f"PageA={page_a}(0x{sc:02x})")

            # 3. Set page B
            if page_b in self.config.page_b_keys:
                sc = self.config.page_b_keys[page_b]
                _press_key(sc, delay)
                keys_sent.append(f"PageB={page_b}(0x{sc:02x})")

            # 4. Set page C
            if page_c in self.config.page_c_keys:
                sc = self.config.page_c_keys[page_c]
                _press_key(sc, delay)
                keys_sent.append(f"PageC={page_c}(0x{sc:02x})")

            # 5. Set category
            if category in self.config.category_keys:
                sc = self.config.category_keys[category]
                _press_key(sc, delay)
                keys_sent.append(f"Category={category}(0x{sc:02x})")

            # 6. Set option (triggers CommandListSetOption)
            if option in self.config.option_keys:
                sc = self.config.option_keys[option]
                _press_key(sc, delay * 1.5)  # Slightly longer for command list execution
                keys_sent.append(f"Option={option}(0x{sc:02x})")

            body_name = {1: "Common", 2: "Honoka", 3: "Marie"}.get(body_type, str(body_type))
            return {
                "success": True,
                "message": f"已发送激活指令: 槽位 #{slot_num} / {body_name} / 类别{category} / 组合{option}",
                "keys_sent": keys_sent,
                "pages": pages,
            }

        except Exception as e:
            return {"success": False, "message": f"按键模拟失败: {e}"}

    def clear_category(self, category: int, body_type: int = 1,
                       delay: float = 0.08) -> dict:
        """Clear a costume category (Ctrl + key).

        Args:
            category: Category index (0-10)
            body_type: 1=Common, 2=Honoka, 3=Marie
        """
        if not self.config or not self.config.valid:
            return {"success": False, "message": "HotSwap.ini 未找到或配置无效"}

        if category not in self.config.clear_category_keys:
            return {"success": False, "message": f"无效的类别: {category}"}

        # ══ SAFETY LOCK: refuse to send physical key codes ══
        if not self.is_phantom():
            status = self.get_phantom_status()
            conflicts = status.get("conflicting_count", 0)
            return {
                "success": False,
                "message": f"安全锁: HotSwap.ini 仍在使用 {conflicts} 个物理按键扫描码，"
                           f"发送将冲突你的键盘操作。请先点击「幽灵重映射」转换为非物理扫描码。",
                "needs_remap": True,
                "conflicting_count": conflicts,
            }

        # First set body type, then clear category
        keys_sent = []
        try:
            if body_type in self.config.body_type_keys:
                sc = self.config.body_type_keys[body_type]
                _press_key(sc, delay)
                keys_sent.append(f"BodyType={body_type}(0x{sc:02x})")

            sc = self.config.clear_category_keys[category]
            _press_key(sc, delay)
            keys_sent.append(f"ClearCategory={category}(0x{sc:02x})")

            return {
                "success": True,
                "message": f"已清除类别 {category}",
                "keys_sent": keys_sent,
            }
        except Exception as e:
            return {"success": False, "message": f"按键模拟失败: {e}"}

    # ── Phantom detection ────────────────────────────────────────

    # Physical key scan code ranges that conflict with user input.
    # These are ranges where standard keyboards have actual physical keys.
    # Codes OUTSIDE these ranges (0x59-0x9B, 0xD4-0xFE) are safe phantom codes.
    PHYSICAL_RANGES = [
        (0x01, 0x58),   # ESC, digits, letters, symbols, Space, F1-F12
        (0x9C, 0xD3),   # NumPadEnter, RCtrl, RAlt, Home, arrows, PgUp/Dn, End, Insert, Delete
    ]

    def _is_physical_code(self, scan_code: int) -> bool:
        """Check if a code would trigger a real physical key when sent as VK.

        VK 模式判定：Potter SEND_KEYS 兼容布局使用的码表全部落在
        Windows 未分配 / 保留的 VK 区间，SendInput 不会触发任何真实按键。
        仅以下 VK 对应真实物理键，需要避开：
        - 0x59-0x5D (Y/Z/Win/菜单键)
        - 0x60-0x87 (小键盘、F1-F24)
        - 0x90-0x91 (NumLock/ScrollLock)
        - 0xBA-0xC0 (标点 OEM 键)
        - 0xDB-0xDE (OEM_4-7 标点键)、0xE2 (OEM_102)
        """
        if scan_code in (0x07, 0x0A, 0x0B, 0x0E, 0x0F, 0x5E, 0x5F):
            return False
        if 0x3A <= scan_code <= 0x40:
            return False
        if 0x88 <= scan_code <= 0x9F:
            return False
        if scan_code in (0xB8, 0xB9):
            return False
        if 0xC1 <= scan_code <= 0xFE and scan_code not in (0xDB, 0xDC, 0xDD, 0xDE, 0xE2):
            return False
        # 其余码值按传统扫描码物理范围判断
        for lo, hi in self.PHYSICAL_RANGES:
            if lo <= scan_code <= hi:
                return True
        return False

    def is_phantom(self) -> bool:
        """Check if the current INI uses phantom (non-physical) scan codes.

        Returns True only if ALL key scan codes are in the phantom ranges
        (0xE2-0xFE, 0x5A excluding standard keys, or other non-physical codes).
        """
        if not self.config or not self.config.valid:
            return False

        all_codes = []
        all_codes.extend(self.config.body_type_keys.values())
        all_codes.extend(self.config.page_a_keys.values())
        all_codes.extend(self.config.page_b_keys.values())
        all_codes.extend(self.config.page_c_keys.values())
        all_codes.extend(self.config.category_keys.values())
        all_codes.extend(self.config.option_keys.values())
        # Clear keys use Ctrl modifier — the key itself should still be phantom
        all_codes.extend(self.config.clear_category_keys.values())

        if not all_codes:
            return False

        for sc in all_codes:
            if self._is_physical_code(sc):
                return False

        return True

    def get_phantom_status(self) -> dict:
        """Return detailed phantom status for API."""
        if not self.config or not self.config.valid:
            return {"phantom": False, "reason": "配置无效"}

        conflicting = []
        for group_name, keys in [
            ("BodyType", self.config.body_type_keys),
            ("PageA", self.config.page_a_keys),
            ("PageB", self.config.page_b_keys),
            ("PageC", self.config.page_c_keys),
            ("Category", self.config.category_keys),
            ("Option", self.config.option_keys),
            ("ClearCategory", self.config.clear_category_keys),
        ]:
            for idx, sc in keys.items():
                if self._is_physical_code(sc):
                    key_name = self._scan_code_name(sc)
                    conflicting.append({
                        "group": group_name,
                        "index": idx,
                        "scan_code": f"0x{sc:02x}",
                        "key_name": key_name,
                    })

        return {
            "phantom": len(conflicting) == 0,
            "conflicting_count": len(conflicting),
            "conflicting_keys": conflicting[:20],  # First 20 for display
        }

    # Physical key names for common scan codes
    _SCAN_CODE_NAMES = {
        0x01: "ESC", 0x02: "1", 0x03: "2", 0x04: "3", 0x05: "4",
        0x06: "5", 0x07: "6", 0x08: "7", 0x09: "8", 0x0A: "9",
        0x0B: "0", 0x0C: "-", 0x0D: "=", 0x0E: "Backspace", 0x0F: "Tab",
        0x10: "Q", 0x11: "W", 0x12: "E", 0x13: "R", 0x14: "T",
        0x15: "Y", 0x16: "U", 0x17: "I", 0x18: "O", 0x19: "P",
        0x1A: "[", 0x1B: "]", 0x1C: "Enter", 0x1D: "Ctrl",
        0x1E: "A", 0x1F: "S", 0x20: "D", 0x21: "F", 0x22: "G",
        0x23: "H", 0x24: "J", 0x25: "K", 0x26: "L", 0x27: ";",
        0x28: "'", 0x29: "`", 0x2A: "LShift", 0x2B: "\\", 0x2C: "Z",
        0x2D: "X", 0x2E: "C", 0x2F: "V", 0x30: "B", 0x31: "N",
        0x32: "M", 0x33: ",", 0x34: ".", 0x35: "/", 0x36: "RShift",
        0x37: "*", 0x38: "Alt", 0x39: "Space", 0x3A: "CapsLock",
        0x3B: "F1", 0x3C: "F2", 0x3D: "F3", 0x3E: "F4", 0x3F: "F5",
        0x40: "F6", 0x41: "F7", 0x42: "F8", 0x43: "F9", 0x44: "F10",
        0x45: "NumLock", 0x46: "ScrollLock",
        0x47: "NumPad7", 0x48: "NumPad8", 0x49: "NumPad9",
        0x4A: "NumPad-", 0x4B: "NumPad4", 0x4C: "NumPad5",
        0x4D: "NumPad6", 0x4E: "NumPad+", 0x4F: "NumPad1",
        0x50: "NumPad2", 0x51: "NumPad3", 0x52: "NumPad0", 0x53: "NumPad.",
        0x57: "F11", 0x58: "F12",
        0x9C: "NumPadEnter", 0x9D: "RCtrl", 0xB5: "RAlt",
        0xC7: "Home", 0xC8: "Up", 0xC9: "PageUp",
        0xCB: "Left", 0xCD: "Right", 0xCF: "End",
        0xD0: "Down", 0xD1: "PageDown", 0xD2: "Insert", 0xD3: "Delete",
        0xE0: "LWin/OEM", 0xE1: "OEM",
    }

    def _scan_code_name(self, sc: int) -> str:
        """Get human-readable name for a scan code."""
        return self._SCAN_CODE_NAMES.get(sc, f"0x{sc:02x}")

    # ── Config info ──────────────────────────────────────────────

    def get_config_info(self) -> dict:
        """Return current HotSwap configuration for API."""
        if not self.config:
            return {
                "valid": False,
                "ini_exists": self.ini_path.exists() if self.ini_path else False,
                "max_slots": 0,
                "message": "HotSwap.ini 未找到",
                "phantom": False,
            }

        phantom_status = self.get_phantom_status()

        return {
            "valid": self.config.valid,
            "ini_exists": True,
            "ini_path": str(self.ini_path),
            "max_slots": self.config.max_slots,
            "page_a_size": self.config.page_a_size,
            "page_b_size": self.config.page_b_size,
            "page_c_size": self.config.page_c_size,
            "body_types": {
                "1": "Common",
                "2": "Honoka",
                "3": "Marie",
            },
            "category_count": len(self.config.category_keys),
            "option_count": len(self.config.option_keys),
            "needs_expansion": self.config.max_slots < 720,
            "body_type_keys": {str(k): f"0x{v:02x}" for k, v in self.config.body_type_keys.items()},
            "phantom": phantom_status["phantom"],
            "phantom_conflicts": phantom_status.get("conflicting_count", 0),
            "phantom_conflicting_keys": phantom_status.get("conflicting_keys", []),
        }

    # ── Expand HotSwap.ini ───────────────────────────────────────

    def expand_to_720(self, backup: bool = True) -> dict:
        """Expand HotSwap.ini from 512 slots to 720 slots (8x9x10).

        Uses phantom scan codes to avoid conflicts with physical keys.
        """
        if not self.ini_path or not self.ini_path.exists():
            return {"success": False, "message": "HotSwap.ini 未找到"}

        if self.config and self.config.max_slots >= 720:
            return {"success": False, "message": f"HotSwap.ini 已支持 {self.config.max_slots} 槽位，无需扩展"}

        # 保护 VK (Potter SEND_KEYS 兼容) 布局，禁止重写为幽灵扫描码
        return {"success": False, "message": "当前 HotSwap.ini 为 VK (Potter SEND_KEYS 兼容) 格式，无需扩展/重映射"}

        backup_path = None
        if backup:
            backup_path = self.ini_path.with_suffix(".ini.bak")
            if not backup_path.exists():
                shutil.copy2(str(self.ini_path), str(backup_path))

        try:
            new_content = self._generate_phantom_ini(720)
            self.ini_path.write_text(new_content, encoding="utf-8")
            self.config = self._parse_ini()

            return {
                "success": True,
                "message": f"HotSwap.ini 已扩展到 720 槽位 (幽灵扫描码, 8x9x10)",
                "backup_path": str(backup_path) if backup_path else None,
                "max_slots": self.config.max_slots if self.config else 720,
                "phantom": True,
            }
        except Exception as e:
            if backup_path and backup_path.exists():
                shutil.copy2(str(backup_path), str(self.ini_path))
                self.config = self._parse_ini()
            return {"success": False, "message": f"扩展失败: {e}"}

    def remap_to_phantom(self, backup: bool = True) -> dict:
        """Remap HotSwap.ini to use phantom scan codes.

        Detects current slot count (512 or 720) and regenerates the INI
        with phantom scan codes that don't conflict with physical keys.
        """
        if not self.ini_path or not self.ini_path.exists():
            return {"success": False, "message": "HotSwap.ini 未找到"}

        if not self.config or not self.config.valid:
            return {"success": False, "message": "HotSwap.ini 配置无效，无法重映射"}

        # 保护 VK (Potter SEND_KEYS 兼容) 布局，禁止重写为幽灵扫描码
        return {"success": False, "message": "当前 HotSwap.ini 为 VK (Potter SEND_KEYS 兼容) 格式，无需幽灵重映射"}

        slot_count = self.config.max_slots
        if slot_count not in (512, 720):
            return {"success": False, "message": f"不支持的槽位数: {slot_count}，仅支持 512 或 720"}

        backup_path = None
        if backup:
            backup_path = self.ini_path.with_suffix(".ini.phantom_bak")
            if not backup_path.exists():
                shutil.copy2(str(self.ini_path), str(backup_path))

        try:
            new_content = self._generate_phantom_ini(slot_count)
            self.ini_path.write_text(new_content, encoding="utf-8")
            self.config = self._parse_ini()

            return {
                "success": True,
                "message": f"已重映射为幽灵扫描码 ({slot_count}槽位) — 不再与物理按键冲突",
                "backup_path": str(backup_path) if backup_path else None,
                "max_slots": self.config.max_slots if self.config else slot_count,
                "phantom": True,
            }
        except Exception as e:
            if backup_path and backup_path.exists():
                shutil.copy2(str(backup_path), str(self.ini_path))
                self.config = self._parse_ini()
            return {"success": False, "message": f"重映射失败: {e}"}

    def _generate_phantom_ini(self, slot_count: int = 720) -> str:
        """Generate a HotSwap.ini with phantom scan codes.

        Args:
            slot_count: 512 (8x8x8) or 720 (8x9x10)

        Uses scan codes in the 0xE2-0xFE and 0x5A-0x7C ranges that do
        NOT correspond to any standard physical keyboard key.
        """
        if slot_count == 720:
            page_b_keys = self.PHANTOM_PAGE_B_720
            page_c_keys = self.PHANTOM_PAGE_C_720
            page_b_size = 9
            page_c_size = 10
        else:
            page_b_keys = self.PHANTOM_PAGE_B_512
            page_c_keys = self.PHANTOM_PAGE_C_512
            page_b_size = 8
            page_c_size = 8

        page_a_keys = self.PHANTOM_PAGE_A_KEYS
        body_keys = self.PHANTOM_BODY_KEYS
        category_keys = self.PHANTOM_CATEGORY_KEYS
        option_keys = self.PHANTOM_OPTION_KEYS
        clear_keys = self.PHANTOM_CLEAR_KEYS

        lines = []
        lines.append("; HotSwap.ini — Phantom Scan Codes (no physical key conflict)")
        lines.append(f"; Auto-generated by DOAXVV Mod Manager — {slot_count} slots")
        if slot_count == 720:
            lines.append("; Page system: PageA(0-7) x PageB(0-8) x PageC(0-9) = 720")
            lines.append("; costumeNum = pageA * 90 + pageB * 10 + pageC + 1")
        else:
            lines.append("; Page system: PageA(0-7) x PageB(0-7) x PageC(0-7) = 512")
            lines.append("; costumeNum = pageA * 64 + pageB * 8 + pageC + 1")
        lines.append(";")
        lines.append("; IMPORTANT: All scan codes are phantom codes (0xE2-0xFE, 0x5A-0x7C)")
        lines.append("; that do NOT correspond to any physical keyboard key.")
        lines.append("; 3Dmigoto receives them via DirectInput, but the game ignores them.")
        lines.append("")

        # ── Constants ──────────────────────────────────────────
        lines.append("[Constants]")
        lines.append("global $costumeNum = 0")
        lines.append("global $bodyType = 1")
        lines.append("global $currentCategoryM = 0")
        lines.append("global $currentOptionM = -1")
        lines.append("global $pageA = 0")
        lines.append("global $pageB = 0")
        lines.append("global $pageC = 0")
        lines.append("global $currentCategoryTemp = 0")
        lines.append("")

        # ── Body Type ──────────────────────────────────────────
        body_names = {1: "Common", 2: "Honoka", 3: "Marie"}
        lines.append("; 體型設定 (phantom codes)")
        for bt in [1, 2, 3]:
            lines.append(f"[KeySetBodyType{bt}]")
            lines.append(f"; {body_names[bt]}")
            lines.append(f"Key = no_modifiers 0x{body_keys[bt]:02x}")
            lines.append(f"$bodyType = {bt}")
            lines.append("")

        # ── Page A (0-7) ───────────────────────────────────────
        lines.append(f"; PageA: 0-7 (phantom codes 0x{page_a_keys[0]:02x}-0x{page_a_keys[7]:02x})")
        for i in range(8):
            lines.append(f"[KeySetPageA{i}]")
            lines.append(f"Key = no_modifiers 0x{page_a_keys[i]:02x}")
            lines.append(f"$pageA = {i}")
            lines.append("")

        # ── Page B ─────────────────────────────────────────────
        lines.append(f"; PageB: 0-{page_b_size-1}")
        for i in range(page_b_size):
            lines.append(f"[KeySetPageB{i}]")
            lines.append(f"Key = no_modifiers 0x{page_b_keys[i]:02x}")
            lines.append(f"$pageB = {i}")
            lines.append("")

        # ── Page C ─────────────────────────────────────────────
        lines.append(f"; PageC: 0-{page_c_size-1}")
        for i in range(page_c_size):
            lines.append(f"[KeySetPageC{i}]")
            lines.append(f"Key = no_modifiers 0x{page_c_keys[i]:02x}")
            lines.append(f"$pageC = {i}")
            lines.append("")

        # ── Category (0-10) ────────────────────────────────────
        lines.append("; 服裝類別 0-10 (phantom codes)")
        for i in range(11):
            lines.append(f"[KeySetCategory{i:02d}]")
            lines.append(f"Key = no_modifiers 0x{category_keys[i]:02X}")
            lines.append(f"$currentCategoryM = {i}")
            lines.append("")

        # ── Option (1-20) ──────────────────────────────────────
        lines.append("; 服裝組合 1-20 (phantom codes)")
        for i in range(1, 21):
            lines.append(f"[KeySetOption{i:02d}]")
            lines.append(f"Key = no_modifiers 0x{option_keys[i]:02x}")
            lines.append(f"run = CommandListSetOption{i:02d}")
            lines.append(f"[CommandListSetOption{i:02d}]")
            lines.append(f"$currentOptionM = {i}")
            lines.append(f"run = CommandListSetOption")
            lines.append("")

        # ── CommandListSetOption ───────────────────────────────
        lines.append("[CommandListSetOption]")
        lines.append("if $currentCategoryM == -1")
        lines.append("  $currentCategoryM = 0")
        lines.append("endif")
        lines.append("if $currentOptionM == -1")
        lines.append("  $currentOptionM = 1")
        lines.append("endif")
        lines.append("")

        if slot_count == 720:
            lines.append("$costumeNum = $pageA * 9 * 10 + $pageB * 10 + $pageC + 1")
        else:
            lines.append("$costumeNum = $pageA * 8 * 8 + $pageB * 8 + $pageC + 1")
        lines.append("")

        # Generate if-else for each body type and slot
        ini_names = {1: "Common.ini", 2: "Honoka.ini", 3: "Marie.ini"}
        base_paths = {
            1: r"$\Mods\Costumes\CostumeCustomizer\Common.ini",
            2: r"$\Mods\Costumes\CostumeCustomizer\Honoka.ini",
            3: r"$\Mods\Costumes\CostumeCustomizer\Marie.ini",
        }

        for bt in [1, 2, 3]:
            ini_name = ini_names[bt]
            base_path = base_paths[bt]

            if bt == 1:
                lines.append(f"if $bodyType == {bt}")
            else:
                lines.append(f"else if $bodyType == {bt}")

            lines.append(f"  {base_path}\\currentCategory = $currentCategoryM")
            lines.append(f"  {base_path}\\currentOption = $currentOptionM")
            lines.append(f"  run = CommandList{base_path}\\Reset")

            for slot in range(1, slot_count + 1):
                folder = f"{slot:02d}" if slot < 100 else str(slot)
                slot_path = rf"CommandList\Mods\Costumes\CostumeCustomizer\{folder}\{ini_name}\Select"

                if slot == 1:
                    lines.append(f"  if $costumeNum == {slot}")
                else:
                    lines.append(f"  else if $costumeNum == {slot}")
                lines.append(f"    run = {slot_path}")

            lines.append("  endif")
            lines.append("")

        lines.append("endif")
        lines.append("")

        # ── Clear Category (phantom key, NO Ctrl needed) ─────────
        lines.append("; 清除服裝類別 (phantom key, no Ctrl needed)")
        for i in range(11):
            lines.append(f"[KeyClearCategory{i:02d}]")
            lines.append(f"Key = no_modifiers 0x{clear_keys[i]:02x}")
            lines.append(f"run = CommandListClearOption{i:02d}")
            lines.append(f"[CommandListClearOption{i:02d}]")
            lines.append(f"$currentCategoryTemp = $currentCategoryM")
            lines.append(f"$currentCategoryM = {i}")
            lines.append(f"run = CommandListClearOption")
            lines.append("")

        lines.append("[CommandListClearOption]")
        for bt in [1, 2, 3]:
            base_path = base_paths[bt]
            if bt == 1:
                lines.append(f"if $bodyType == {bt}")
            else:
                lines.append(f"else if $bodyType == {bt}")
            lines.append(f"  {base_path}\\currentCategory = $currentCategoryM")
            lines.append(f"  run = CommandList{base_path}\\Reset")
            lines.append(f"  {base_path}\\currentCategory = $currentCategoryTemp")
            lines.append(f"  $currentCategoryM = $currentCategoryTemp")

        lines.append("endif")
        lines.append("")

        return "\n".join(lines)

    def restore_backup(self) -> dict:
        """Restore HotSwap.ini from backup."""
        if not self.ini_path:
            return {"success": False, "message": "HotSwap.ini 路径未设置"}

        backup_path = self.ini_path.with_suffix(".ini.bak")
        if not backup_path.exists():
            return {"success": False, "message": "备份文件不存在"}

        try:
            shutil.copy2(str(backup_path), str(self.ini_path))
            self.config = self._parse_ini()
            return {
                "success": True,
                "message": "已从备份恢复 HotSwap.ini",
                "max_slots": self.config.max_slots if self.config else 512,
            }
        except Exception as e:
            return {"success": False, "message": f"恢复失败: {e}"}
