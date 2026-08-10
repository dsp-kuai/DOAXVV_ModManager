"""Settings manager for DOAXVV CC Mod Manager.

Handles reading/writing settings.json and fixing path issues.
"""
import json
import os
from pathlib import Path


# ── App-level settings location ───────────────────────────────────
# These are stored in %APPDATA%/DOAXVV_ModManager/config.json and persist
# independently of the user's CC directory selection.
APP_NAME = "DOAXVV_ModManager"


def _app_config_dir() -> Path:
    """Get the platform-appropriate app config directory."""
    if os.name == "nt":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    d = Path(base) / APP_NAME
    d.mkdir(parents=True, exist_ok=True)
    return d


def _app_config_path() -> Path:
    return _app_config_dir() / "config.json"


class ConfigManager:
    """Manages CC framework settings.json and mod manager configuration."""

    # Default CC directory detection candidates (used as last resort if user
    # hasn't picked a directory yet and the bundled app config is empty).
    _CC_CANDIDATES = [
        r"I:\DOAX-VenusVacation\Mods\Costumes\CostumeCustomizer",
        r"E:\SteamLibrary\steamapps\common\DOAX-VenusVacation\Mods\Costumes\CostumeCustomizer",
        r"C:\Program Files (x86)\Steam\steamapps\common\DOAX-VenusVacation\Mods\Costumes\CostumeCustomizer",
        r"D:\SteamLibrary\steamapps\common\DOAX-VenusVacation\Mods\Costumes\CostumeCustomizer",
    ]

    def __init__(self, cc_dir: str = None):
        self._cc_dir = cc_dir
        # If no cc_dir supplied, try loading from app config first.
        if not self._cc_dir:
            self._cc_dir = self._load_app_cc_dir()

    # ── App-level (user) configuration ───────────────────────────

    def _load_app_config(self) -> dict:
        path = _app_config_path()
        if not path.exists():
            return {}
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    def _save_app_config(self, cfg: dict) -> bool:
        try:
            with open(_app_config_path(), "w", encoding="utf-8") as f:
                json.dump(cfg, f, indent=2, ensure_ascii=False)
            return True
        except Exception:
            return False

    def _load_app_cc_dir(self) -> str:
        cfg = self._load_app_config()
        return cfg.get("cc_dir", "") or ""

    def get_app_config(self) -> dict:
        """Return the app-level configuration (cc_dir, first_run, etc.)."""
        cfg = self._load_app_config()
        # Make sure cc_dir matches the current cc_dir property if it's set
        if self._cc_dir:
            cfg["cc_dir"] = self._cc_dir
        return cfg

    def set_cc_dir(self, cc_dir: str) -> bool:
        """Set and persist the user-selected CC directory."""
        self._cc_dir = cc_dir
        cfg = self._load_app_config()
        cfg["cc_dir"] = cc_dir
        cfg["first_run"] = False
        return self._save_app_config(cfg)

    def clear_cc_dir(self) -> bool:
        """Clear the persisted cc_dir (used when path becomes invalid)."""
        self._cc_dir = None
        cfg = self._load_app_config()
        cfg.pop("cc_dir", None)
        cfg["first_run"] = True
        return self._save_app_config(cfg)

    def mark_first_run_complete(self) -> bool:
        cfg = self._load_app_config()
        cfg["first_run"] = False
        return self._save_app_config(cfg)

    # ── CC directory resolution ───────────────────────────────────

    @property
    def cc_dir(self) -> Path:
        if self._cc_dir:
            p = Path(self._cc_dir)
            if p.exists() and (p / "Common.ini").exists():
                return p
        # Fallback: scan candidates
        detected = self._detect_cc_dir()
        if detected:
            return detected
        # Last resort: return the configured path even if missing so the UI
        # can show a helpful "directory not found" state.
        if self._cc_dir:
            return Path(self._cc_dir)
        return None

    @property
    def cc_dir_valid(self) -> bool:
        """True if the current cc_dir exists and contains Common.ini."""
        if not self._cc_dir:
            return False
        p = Path(self._cc_dir)
        return p.exists() and (p / "Common.ini").exists()

    @cc_dir.setter
    def cc_dir(self, value: str):
        self._cc_dir = value

    def _detect_cc_dir(self) -> Path:
        for path in self._CC_CANDIDATES:
            p = Path(path)
            if p.exists() and (p / "Common.ini").exists():
                # Auto-persist detected directory
                if not self._cc_dir:
                    self._cc_dir = str(p)
                    self._save_app_config({"cc_dir": str(p), "first_run": False})
                return p
        return None

    # ── CC settings.json (inside CostumeCustomizer) ──────────────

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
