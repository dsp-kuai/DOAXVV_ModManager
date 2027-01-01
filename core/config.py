"""Settings manager for DOAXVV CC Mod Manager.

Handles reading/writing settings.json and fixing path issues.
"""
import json
from pathlib import Path


class ConfigManager:
    """Manages CC framework settings.json and mod manager configuration."""

    # Default CC directory detection candidates
    _CC_CANDIDATES = [
        r"F:\SteamLibrary\steamapps\common\DOAX-VenusVacation\Mods\Costumes\CostumeCustomizer",
        r"I:\DOAX-VenusVacation\Mods\Costumes\CostumeCustomizer",
        r"E:\SteamLibrary\steamapps\common\DOAX-VenusVacation\Mods\Costumes\CostumeCustomizer",
        r"C:\Program Files (x86)\Steam\steamapps\common\DOAX-VenusVacation\Mods\Costumes\CostumeCustomizer",
    ]

    def __init__(self, cc_dir: str = None):
        self._cc_dir = cc_dir

    @property
    def cc_dir(self) -> Path:
        if self._cc_dir:
            return Path(self._cc_dir)
        return self._detect_cc_dir()

    @cc_dir.setter
    def cc_dir(self, value: str):
        self._cc_dir = value

    def _detect_cc_dir(self) -> Path:
        for path in self._CC_CANDIDATES:
            p = Path(path)
            if p.exists() and (p / "Common.ini").exists():
                return p
        return None

    @property
    def settings_path(self) -> Path:
        d = self.cc_dir
        return d / "settings.json" if d else None

    def load_settings(self) -> dict:
        if not self.settings_path or not self.settings_path.exists():
            return {}
        with open(self.settings_path, "r", encoding="utf-8") as f:
            return json.load(f)

    def save_settings(self, settings: dict) -> bool:
        if not self.settings_path:
            return False
        with open(self.settings_path, "w", encoding="utf-8") as f:
            json.dump(settings, f, indent=4, ensure_ascii=False)
        return True

    def fix_paths(self) -> tuple:
        """Fix settings.json paths to match actual CC directory.

        Returns:
            (changed, settings) tuple.
        """
        settings = self.load_settings()
        changed = False

        cc = self.cc_dir
        if not cc:
            return False, settings

        cc_backslash = str(cc)
        cc_forward = str(cc).replace("\\", "/")
        mod_storage = cc_forward + "/CCMOD"

        if settings.get("ccDir") != cc_backslash:
            settings["ccDir"] = cc_backslash
            changed = True
        if settings.get("base_dir") != cc_forward:
            settings["base_dir"] = cc_forward
            changed = True
        if settings.get("mod_storage_dir") != mod_storage:
            settings["mod_storage_dir"] = mod_storage
            changed = True

        if changed:
            self.save_settings(settings)

        return changed, settings

    def get_settings(self) -> dict:
        return self.load_settings()

    def update_settings(self, updates: dict) -> dict:
        settings = self.load_settings()
        settings.update(updates)
        self.save_settings(settings)
        return settings

    def get_path_status(self) -> dict:
        """Check if settings.json paths match actual CC directory."""
        settings = self.load_settings()
        cc = self.cc_dir
        if not cc:
            return {"valid": False, "reason": "CC directory not found"}

        cc_backslash = str(cc)
        cc_forward = str(cc).replace("\\", "/")
        mod_storage = cc_forward + "/CCMOD"

        issues = []
        if settings.get("ccDir") != cc_backslash:
            issues.append({
                "field": "ccDir",
                "current": settings.get("ccDir", ""),
                "expected": cc_backslash,
            })
        if settings.get("base_dir") != cc_forward:
            issues.append({
                "field": "base_dir",
                "current": settings.get("base_dir", ""),
                "expected": cc_forward,
            })
        if settings.get("mod_storage_dir") != mod_storage:
            issues.append({
                "field": "mod_storage_dir",
                "current": settings.get("mod_storage_dir", ""),
                "expected": mod_storage,
            })

        return {
            "valid": len(issues) == 0,
            "issues": issues,
            "cc_dir": cc_backslash,
        }
