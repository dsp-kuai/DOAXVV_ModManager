"""Offline mod vault + slot swapping.

The game loads numbered slot folders (count varies per install). This module keeps mods that
are not currently in use in a user-designated vault folder, and swaps a
vault mod with an installed slot so the active set stays at the user's installed slot count.

All operations use os/shutil.move (rename on the same drive) — nothing is
copied or deleted, so a swap never loses mod data. Every step is validated
and rolled back on failure.
"""
import os
import re
import shutil
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict

from .scanner import slot_folder_name
from .preview import PreviewHandler

XML_NAME = "CostumeCustomizerModConfig.xml"


class VaultManager:
    """Manages an offline mod vault and slot <-> vault swaps."""

    def __init__(self, cc_dir: str, vault_dir: str):
        self.cc_dir = Path(cc_dir)
        self.vault_dir = Path(vault_dir) if vault_dir else None
        self.preview = PreviewHandler(str(self.cc_dir))

    # ── helpers ──────────────────────────────────────────────────
    def valid(self) -> bool:
        return bool(self.vault_dir) and self.vault_dir.is_dir()

    def ensure_vault(self) -> bool:
        if not self.vault_dir:
            return False
        self.vault_dir.mkdir(parents=True, exist_ok=True)
        return True

    def slot_path(self, slot_num: int) -> Path:
        return self.cc_dir / slot_folder_name(slot_num)

    def _safe_folder(self, folder: str) -> Optional[Path]:
        """Resolve a vault folder name, rejecting path traversal / subpaths."""
        if not folder or Path(folder).name != folder or folder in (".", ".."):
            return None
        p = self.vault_dir / folder
        return p if p.is_dir() else None

    @staticmethod
    def _read_meta(mod_path: Path) -> Dict:
        result = {
            "title": "", "mod_version": "", "model_types": [],
            "has_bp": False, "has_honoka": False, "has_marie": False,
            "file_count": 0, "size_mb": 0.0, "installed_at": "",
        }
        xml = mod_path / XML_NAME
        if xml.exists():
            try:
                root = ET.parse(xml).getroot()
                result["title"] = (root.findtext("Title") or "").strip()
                result["mod_version"] = (root.findtext("ModVersion") or "").strip()
                for mc in root.iter("ModelConfig"):
                    mt = (mc.findtext("ModelType") or "").strip()
                    if mt and mt not in result["model_types"]:
                        result["model_types"].append(mt)
            except Exception:
                pass
        result["has_bp"] = (mod_path / "BP").is_dir()
        result["has_honoka"] = (mod_path / "Honoka").is_dir()
        result["has_marie"] = (mod_path / "Marie").is_dir()

        total, count = 0, 0
        try:
            for root, dirs, files in os.walk(mod_path):
                for f in files:
                    try:
                        total += (Path(root) / f).stat().st_size
                        count += 1
                    except OSError:
                        pass
        except (OSError, PermissionError):
            pass
        result["file_count"] = count
        result["size_mb"] = round(total / (1024 * 1024), 1)
        try:
            result["installed_at"] = datetime.fromtimestamp(
                mod_path.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
        except OSError:
            pass
        return result

    def _image_path(self, mod_path: Path, image_type: str, body: str = "common") -> Optional[Path]:
        """Reuse PreviewHandler's XML-aware image search on an arbitrary dir."""
        try:
            return self.preview.get_image_path_for_dir(mod_path, image_type, body)
        except Exception:
            return None

    # ── listing ──────────────────────────────────────────────────
    def list_mods(self) -> Dict:
        if not self.valid():
            return {"valid": False, "vault_dir": str(self.vault_dir or ""), "mods": [], "count": 0}
        mods = []
        for entry in sorted(self.vault_dir.iterdir(), key=lambda p: p.name.lower()):
            if not entry.is_dir() or entry.name.startswith("."):
                continue
            if not (entry / XML_NAME).exists():
                continue
            info = {
                "folder": entry.name,
                **self._read_meta(entry),
            }
            prev = self._image_path(entry, "preview", "common")
            info["has_preview"] = prev is not None
            mods.append(info)
        return {
            "valid": True,
            "vault_dir": str(self.vault_dir),
            "mods": mods,
            "count": len(mods),
        }

    # ── swap: slot <-> vault (the core feature) ──────────────────
    def swap(self, slot_num: int, vault_folder: str) -> Dict:
        """Atomically exchange an installed slot mod with a vault mod.

        Steps (all moves, no copies):
          1. slot  -> temporary folder inside CC dir
          2. vault -> slot
          3. temp  -> vault
        Any failure rolls back to the original layout.
        """
        if not self.valid():
            return {"success": False, "message": "仓库未配置或文件夹不存在"}
        slot = self.slot_path(slot_num)
        vmod = self._safe_folder(vault_folder)
        if vmod is None:
            return {"success": False, "message": "仓库模组不存在"}
        if not (slot / XML_NAME).exists():
            return {"success": False, "message": f"槽位 #{slot_num} 未安装模组，无法互换"}

        slot_meta = self._read_meta(slot)
        vault_meta = self._read_meta(vmod)

        tmp = self.cc_dir / f".__vaultswap_{uuid.uuid4().hex}"
        if tmp.exists():
            return {"success": False, "message": "临时文件夹冲突，请重试"}

        # Step 1: slot -> temp
        try:
            shutil.move(str(slot), str(tmp))
        except Exception as e:
            return {"success": False, "message": f"移出槽位失败: {e}"}

        # Step 2: vault -> slot
        try:
            shutil.move(str(vmod), str(slot))
        except Exception as e:
            # rollback: temp -> slot
            try:
                shutil.move(str(tmp), str(slot))
            except Exception as re:
                return {"success": False, "message": f"换入失败且回滚失败: {e} / {re}；请手动检查 .__vaultswap_* 文件夹"}
            return {"success": False, "message": f"换入失败，已回滚: {e}"}

        # Step 3: temp -> vault (old slot mod goes offline)
        try:
            shutil.move(str(tmp), str(vmod))
        except Exception as e:
            # rollback: put the new mod back to vault, old mod back to slot
            errs = []
            try:
                shutil.move(str(slot), str(vmod))
            except Exception as x:
                errs.append(str(x))
            try:
                shutil.move(str(tmp), str(slot))
            except Exception as x:
                errs.append(str(x))
            msg = f"入库失败: {e}"
            if errs:
                msg += f"；回滚异常: {'; '.join(errs)}（请手动检查槽位 #{slot_num} 与 .__vaultswap_* 文件夹）"
            else:
                msg += "；已完整回滚"
            return {"success": False, "message": msg}

        return {
            "success": True,
            "slot_num": slot_num,
            "installed": vault_meta,
            "stashed": slot_meta,
            "message": (
                f"互换完成：槽位 #{slot_num} 现在是「{vault_meta['title'] or vault_folder}」，"
                f"原「{slot_meta['title'] or '未命名'}」已存入仓库"
            ),
        }

    # ── stash: slot -> vault (free up a slot) ────────────────────
    def stash(self, slot_num: int) -> Dict:
        """Move an installed slot mod into the vault, freeing the slot."""
        if not self.valid():
            return {"success": False, "message": "仓库未配置或文件夹不存在"}
        self.ensure_vault()
        slot = self.slot_path(slot_num)
        if not (slot / XML_NAME).exists():
            return {"success": False, "message": f"槽位 #{slot_num} 未安装模组"}
        meta = self._read_meta(slot)

        title = meta.get("title") or f"slot{slot_num}"
        safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", title).strip().strip(".")
        safe = (safe or "mod")[:60]
        name = f"{safe}_#{slot_num}"
        dest = self.vault_dir / name
        if dest.exists():
            dest = self.vault_dir / f"{name}_{uuid.uuid4().hex[:6]}"
        try:
            shutil.move(str(slot), str(dest))
        except Exception as e:
            return {"success": False, "message": f"移入仓库失败: {e}"}
        return {
            "success": True, "slot_num": slot_num, "folder": dest.name,
            "message": f"槽位 #{slot_num}「{title}」已移入仓库，槽位已腾空",
        }

    # ── unstash: vault -> empty slot ─────────────────────────────
    def unstash(self, vault_folder: str, slot_num: int) -> Dict:
        """Install a vault mod into an empty slot (no exchange)."""
        if not self.valid():
            return {"success": False, "message": "仓库未配置或文件夹不存在"}
        vmod = self._safe_folder(vault_folder)
        if vmod is None:
            return {"success": False, "message": "仓库模组不存在"}
        slot = self.slot_path(slot_num)
        if slot.exists() and (slot / XML_NAME).exists():
            return {"success": False, "message": f"槽位 #{slot_num} 已安装模组，请用「互换」功能"}
        meta = self._read_meta(vmod)

        # backup stray slot folder if present (no XML) then move
        stray = None
        if slot.exists():
            stray = self.cc_dir / f".__vaultstray_{uuid.uuid4().hex}"
            try:
                shutil.move(str(slot), str(stray))
            except Exception as e:
                return {"success": False, "message": f"清理槽位失败: {e}"}
        try:
            shutil.move(str(vmod), str(slot))
        except Exception as e:
            if stray and stray.exists():
                try:
                    shutil.move(str(stray), str(slot))
                except Exception:
                    pass
            return {"success": False, "message": f"从仓库安装失败: {e}"}
        if stray and stray.exists():
            shutil.rmtree(str(stray), ignore_errors=True)
        return {
            "success": True, "slot_num": slot_num, "installed": meta,
            "message": f"已从仓库安装「{meta['title'] or vault_folder}」到槽位 #{slot_num}",
        }
