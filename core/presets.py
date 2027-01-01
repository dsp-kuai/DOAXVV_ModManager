"""Mix-and-Match preset manager for DOAXVV CC Mod Manager.

Stores mix-and-match presets (combinations of slots, categories, and options)
in a JSON file, with optional screenshot attachments.

Presets can be activated via HotSwap key simulation — each item in the
preset is activated sequentially, building up the full mix-and-match look.
"""
import json
import sys
import uuid
import time
import base64
import re
from pathlib import Path
from typing import Optional
from dataclasses import dataclass, field, asdict


@dataclass
class PresetItem:
    """A single item in a mix-and-match preset."""
    slot_num: int
    category: int = 0
    option: int = 1
    label: str = ""       # User-defined label (e.g., "主服装", "配件1")


@dataclass
class Preset:
    """A complete mix-and-match preset."""
    id: str
    name: str
    body_type: int = 1            # 1=Common, 2=Honoka, 3=Marie
    items: list = field(default_factory=list)  # List of PresetItem dicts
    screenshot: str = ""          # Screenshot filename
    note: str = ""               # User notes
    created_at: str = ""
    updated_at: str = ""


class PresetManager:
    """Manages mix-and-match presets with JSON storage and screenshot support."""

    def __init__(self, cc_dir: str = None):
        if getattr(sys, "frozen", False):
            # PyInstaller onefile: _MEIPASS is a wiped temp dir —
            # keep user presets persistent next to the exe instead.
            self.data_dir = Path(sys.executable).parent / "presets_data"
        else:
            self.data_dir = Path(__file__).parent.parent / "presets_data"
        self.data_dir.mkdir(exist_ok=True)

        self.presets_file = self.data_dir / "presets.json"
        self.screenshots_dir = self.data_dir / "screenshots"
        self.screenshots_dir.mkdir(exist_ok=True)

        self._presets: list = []
        self._load()

    # ── Storage ──────────────────────────────────────────────────

    def _load(self):
        """Load presets from JSON file."""
        if self.presets_file.exists():
            try:
                data = json.loads(self.presets_file.read_text(encoding="utf-8"))
                self._presets = data.get("presets", [])
            except (json.JSONDecodeError, OSError):
                self._presets = []
        else:
            self._presets = []

    def _save(self):
        """Save presets to JSON file."""
        data = {"presets": self._presets}
        self.presets_file.write_text(
            json.dumps(data, indent=2, ensure_ascii=False),
            encoding="utf-8"
        )

    # ── CRUD ─────────────────────────────────────────────────────

    def list_presets(self) -> list:
        """Return all presets, sorted by updated_at descending."""
        return sorted(
            self._presets,
            key=lambda p: p.get("updated_at", ""),
            reverse=True
        )

    def get_preset(self, preset_id: str) -> Optional[dict]:
        """Get a single preset by ID."""
        for p in self._presets:
            if p["id"] == preset_id:
                return p
        return None

    def create_preset(self, name: str, body_type: int = 1,
                      items: list = None, note: str = "") -> dict:
        """Create a new preset.

        Args:
            name: Preset name
            body_type: 1=Common, 2=Honoka, 3=Marie
            items: List of {slot_num, category, option, label} dicts
            note: Optional user notes

        Returns:
            The created preset dict
        """
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        preset = {
            "id": str(uuid.uuid4())[:8],
            "name": name,
            "body_type": body_type,
            "items": items or [],
            "screenshot": "",
            "note": note,
            "created_at": now,
            "updated_at": now,
        }
        self._presets.append(preset)
        self._save()
        return preset

    def update_preset(self, preset_id: str, updates: dict) -> Optional[dict]:
        """Update a preset. Returns the updated preset or None if not found."""
        for i, p in enumerate(self._presets):
            if p["id"] == preset_id:
                # Merge updates
                for key, value in updates.items():
                    if key in ("name", "body_type", "items", "note", "screenshot"):
                        p[key] = value
                p["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
                self._presets[i] = p
                self._save()
                return p
        return None

    def delete_preset(self, preset_id: str) -> bool:
        """Delete a preset and its screenshot. Returns True if deleted."""
        for i, p in enumerate(self._presets):
            if p["id"] == preset_id:
                # Delete screenshot file if exists
                if p.get("screenshot"):
                    screenshot_path = self.screenshots_dir / p["screenshot"]
                    if screenshot_path.exists():
                        try:
                            screenshot_path.unlink()
                        except OSError:
                            pass
                self._presets.pop(i)
                self._save()
                return True
        return False

    # ── Screenshot ───────────────────────────────────────────────

    def save_screenshot(self, preset_id: str, image_data: str) -> Optional[dict]:
        """Save a base64-encoded screenshot for a preset.

        Args:
            preset_id: Preset ID
            image_data: Base64-encoded image data (with or without data URI prefix)

        Returns:
            Updated preset dict or None if preset not found
        """
        preset = self.get_preset(preset_id)
        if not preset:
            return None

        # Strip data URI prefix if present
        if "," in image_data and image_data.startswith("data:"):
            image_data = image_data.split(",", 1)[1]

        # Determine file extension from the data URI
        ext = "png"
        if "image/jpeg" in image_data[:50] or "image/jpg" in image_data[:50]:
            ext = "jpg"

        # Generate filename
        filename = f"{preset_id}_{int(time.time())}.{ext}"
        filepath = self.screenshots_dir / filename

        try:
            image_bytes = base64.b64decode(image_data)
            filepath.write_bytes(image_bytes)
        except Exception:
            return None

        # Delete old screenshot if exists
        if preset.get("screenshot"):
            old_path = self.screenshots_dir / preset["screenshot"]
            if old_path.exists():
                try:
                    old_path.unlink()
                except OSError:
                    pass

        return self.update_preset(preset_id, {"screenshot": filename})

    def get_screenshot_path(self, preset_id: str) -> Optional[Path]:
        """Get the file path for a preset's screenshot."""
        preset = self.get_preset(preset_id)
        if not preset or not preset.get("screenshot"):
            return None
        path = self.screenshots_dir / preset["screenshot"]
        return path if path.exists() else None

    # ── Activation ───────────────────────────────────────────────

    def build_activation_sequence(self, preset_id: str) -> Optional[dict]:
        """Build the key sequence for activating a preset.

        Returns a dict with:
            - body_type: int
            - sequence: list of {slot_num, category, option} items
            - total_keys: estimated number of key presses
        """
        preset = self.get_preset(preset_id)
        if not preset:
            return None

        items = preset.get("items", [])
        if not items:
            return None

        return {
            "body_type": preset.get("body_type", 1),
            "sequence": items,
            "total_keys": len(items) * 6 + 1,  # ~6 keys per item + 1 body type
            "preset_name": preset.get("name", ""),
        }

    def activate_preset(self, preset_id: str, hotswap_manager,
                        clear_first: bool = True) -> dict:
        """Activate a preset by sending key sequences via HotSwap.

        Args:
            preset_id: Preset ID
            hotswap_manager: HotSwapManager instance
            clear_first: If True, clear all categories before activation

        Returns:
            {success: bool, message: str, details: [...]}
        """
        preset = self.get_preset(preset_id)
        if not preset:
            return {"success": False, "message": "预设未找到"}

        items = preset.get("items", [])
        if not items:
            return {"success": False, "message": "预设中没有混搭项目"}

        if not hotswap_manager or not hotswap_manager.config or not hotswap_manager.config.valid:
            return {"success": False, "message": "HotSwap 未配置"}

        body_type = preset.get("body_type", 1)
        details = []
        all_success = True

        # Step 0: Clear all categories first (for clean mix-and-match)
        if clear_first:
            for cat_idx in range(11):
                if cat_idx in hotswap_manager.config.clear_category_keys:
                    hotswap_manager.clear_category(
                        category=cat_idx, body_type=body_type
                    )
            details.append({
                "index": 0,
                "label": "清除所有类别",
                "slot_num": 0,
                "category": -1,
                "option": 0,
                "success": True,
                "message": "已清除所有服装类别",
            })

        # Step 1-N: Activate each item sequentially
        for i, item in enumerate(items):
            slot_num = item.get("slot_num", 1)
            category = item.get("category", 0)
            option = item.get("option", 1)
            label = item.get("label", "")

            # Resolve category name
            cat_names = {
                0: "预设", 1: "上衣/连衣裙", 2: "胸罩", 3: "内裤",
                4: "裙子", 5: "手套", 6: "鞋袜",
                7: "配饰1", 8: "配饰2", 9: "配饰3", 10: "配饰4",
            }
            cat_name = cat_names.get(category, f"类别{category}")
            display_label = label or f"{cat_name}=#${slot_num}"

            result = hotswap_manager.activate_slot(
                slot_num=slot_num,
                body_type=body_type,
                category=category,
                option=option,
            )

            details.append({
                "index": i + 1,
                "label": display_label,
                "slot_num": slot_num,
                "category": category,
                "option": option,
                "success": result.get("success", False),
                "message": result.get("message", ""),
            })

            if not result.get("success"):
                all_success = False
                break  # Stop on first failure

        preset_name = preset.get("name", "未命名")
        total_steps = len(details)
        if all_success:
            return {
                "success": True,
                "message": f"混搭预设「{preset_name}」已激活 ({total_steps}步)",
                "details": details,
                "preset_name": preset_name,
            }
        else:
            failed = next((d for d in details if not d["success"]), None)
            return {
                "success": False,
                "message": f"激活失败: {failed['message'] if failed else '未知错误'}",
                "details": details,
                "preset_name": preset_name,
            }
