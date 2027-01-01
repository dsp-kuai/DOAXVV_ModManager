"""Mix-and-Match preset manager for DOAXVV CC Mod Manager.

Stores mix-and-match presets (combinations of slots, categories, and options)
in a JSON file, with optional screenshot attachments.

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
