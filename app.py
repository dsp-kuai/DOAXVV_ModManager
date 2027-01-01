"""DOAXVV CC Mod Manager - Flask Application.

Serves the mod manager web UI and provides REST API endpoints
for scanning, browsing, and managing CC mod slots.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

from flask import Flask, jsonify, request, render_template, send_file, abort, Response

# Ensure core modules are importable
sys.path.insert(0, str(Path(__file__).parent))

from core.config import ConfigManager
from core.scanner import CCScanner
from core.preview import PreviewHandler
from core.hotswap import HotSwapManager
from core.presets import PresetManager
from core.installer import ModInstaller
from core.vault import VaultManager
from core.modtree import ModTreeManager
from core.skins import SkinManager, normalize_char_name
from core.i18n import localize_json_response

# Resource base: normal source dir, or PyInstaller onefile extraction dir
if getattr(sys, "frozen", False):
    _BASE = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
else:
    _BASE = Path(__file__).parent

app = Flask(
    __name__,
    static_folder=str(_BASE / "static"),
    template_folder=str(_BASE / "templates"),
)
app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024 * 1024  # 1GB max upload


@app.after_request
def _no_cache(response):
    """Disable WebView2 caching so UI edits always show on next launch."""
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return localize_json_response(response)

# ── Initialize managers ──────────────────────────────────────────
config = ConfigManager()
scanner = CCScanner(config.cc_dir) if config.cc_dir else None
preview = PreviewHandler(config.cc_dir) if config.cc_dir else None
hotswap = HotSwapManager(str(config.cc_dir)) if config.cc_dir else None
presets = PresetManager()
installer = ModInstaller(str(config.cc_dir)) if config.cc_dir else None

# ── Vault helpers ────────────────────────────────────────────────
VAULT_DIR_KEY = "modVaultDir"


def get_vault_dir() -> str:
    try:
        return str(config.get_settings().get(VAULT_DIR_KEY, "") or "")
    except Exception:
        return ""


def get_vault() -> Optional[VaultManager]:
    if not config.cc_dir:
        return None
    return VaultManager(str(config.cc_dir), get_vault_dir())


def game_root_dir():
    """DOAX-VenusVacation install root (3 levels above CostumeCustomizer)."""
    if not config.cc_dir:
        return None
    try:
        cc = Path(config.cc_dir).resolve()
    except OSError:
        return None
    # cc = <game root>/Mods/Costumes/CostumeCustomizer
    if cc.name.lower() == "costumecustomizer":
        return cc.parent.parent.parent
    return cc.parent


def is_inside_game_dir(path: str) -> bool:
    """True if *path* sits anywhere inside the game install directory.

    The game / CC framework scans the Mods tree for slot folders, so a vault
    placed there would be scanned continuously and slow the game down.
    """
    gr = game_root_dir()
    if not gr or not path:
        return False
    try:
        Path(path).resolve().relative_to(gr.resolve())
        return True
    except (ValueError, OSError):
        return False


def suggest_vault_dir() -> str:
    """Default: a vault folder as a *sibling* of the game install root.

    Never inside the game directory, so the game never scans these mods.
    """
    gr = game_root_dir()
    if gr:
        return str(gr.parent / "DOAXVV_ModVault")
    if config.cc_dir:
        return str(Path(config.cc_dir).parent.parent / "DOAXVV_ModVault")
    return ""


# ── Mods tree (whole <game>/Mods, not just CC slots) ─────────────
_modtree_cache: Optional[ModTreeManager] = None


def get_modtree() -> Optional[ModTreeManager]:
    """Lazily build a manager over <game root>/Mods (cached across requests)."""
    global _modtree_cache
    gr = game_root_dir()
    if not gr:
        return None
    mods_root = Path(gr) / "Mods"
    if not mods_root.is_dir():
        return None
    if _modtree_cache is None or _modtree_cache.root != mods_root:
        _modtree_cache = ModTreeManager(str(mods_root))
    return _modtree_cache


# ── Page routes ──────────────────────────────────────────────────
@app.route("/")
def index():
    return render_template("index.html", cc_dir=str(config.cc_dir) if config.cc_dir else "")


# ── API: Statistics ──────────────────────────────────────────────
@app.route("/api/stats")
def api_stats():
    if not scanner:
        return jsonify({"error": "CC directory not found"}), 500
    return jsonify(scanner.get_stats())


# ── API: List all slots ──────────────────────────────────────────
@app.route("/api/slots")
def api_slots():
    if not scanner:
        return jsonify({"error": "CC directory not found"}), 500

    status = request.args.get("status", "all")      # all / installed / empty
    body = request.args.get("body", "all")           # all / common / honoka / marie
    search = request.args.get("search", "").lower()

    slots = scanner.scan()
    result = []

    for s in slots:
        d = s.to_dict()

        if status == "installed" and not s.installed:
            continue
        if status == "empty" and s.installed:
            continue
        if body == "common" and not s.installed:
            continue
        if body == "honoka" and not s.has_honoka:
            continue
        if body == "marie" and not s.has_marie:
            continue
        if search and search not in (s.title or "").lower() and search not in str(s.slot_num):
            continue

        result.append(d)

    return jsonify(result)


# ── API: Slot detail ─────────────────────────────────────────────
@app.route("/api/slots/<int:slot_num>")
def api_slot_detail(slot_num):
    if not scanner:
        return jsonify({"error": "CC directory not found"}), 500

    slot = scanner.get_slot(slot_num)
    if not slot:
        return jsonify({"error": f"Slot {slot_num} not found"}), 404

    result = slot.to_dict()
    result["file_tree"] = scanner.get_file_tree(slot_num)

    # Lazy file stats (only calculated on detail request)
    file_stats = scanner.get_file_stats(slot_num)
    result["file_count"] = file_stats["file_count"]
    result["total_size"] = file_stats["total_size"]
    result["total_size_mb"] = round(file_stats["total_size"] / (1024 * 1024), 1) if file_stats["total_size"] else 0

    if preview:
        result["images"] = preview.get_all_images(slot_num)

    # Slot path
    slot_path = scanner.get_slot_path(slot_num)
    result["slot_path"] = str(slot_path) if slot_path else None

    return jsonify(result)


# ── API: Preview images ──────────────────────────────────────────
@app.route("/api/preview/<int:slot_num>")
def api_preview(slot_num):
    if not preview:
        abort(500)

    img_type = request.args.get("type", "preview")
    body_type = request.args.get("body", "common")
    img_path = preview.get_image_path(slot_num, img_type, body_type)

    if not img_path or not img_path.exists():
        abort(404)

    # Use correct mimetype based on actual file extension
    ext = img_path.suffix.lower()
    mime_map = {
        ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
        ".gif": "image/gif", ".bmp": "image/bmp", ".webp": "image/webp",
    }
    mimetype = mime_map.get(ext, "image/png")
    return send_file(str(img_path), mimetype=mimetype)


# ── API: Settings ────────────────────────────────────────────────
@app.route("/api/settings")
def api_settings():
    return jsonify(config.get_settings())


@app.route("/api/settings", methods=["PUT"])
def api_update_settings():
    updates = request.json
    return jsonify(config.update_settings(updates))


# ── API: Fix paths ───────────────────────────────────────────────
@app.route("/api/fix-paths", methods=["POST"])
def api_fix_paths():
    changed, settings = config.fix_paths()
    return jsonify({"changed": changed, "settings": settings})


@app.route("/api/path-status")
def api_path_status():
    return jsonify(config.get_path_status())


# ── API: Rescan ──────────────────────────────────────────────────
@app.route("/api/scan", methods=["POST"])
def api_rescan():
    if not scanner:
        return jsonify({"error": "CC directory not found"}), 500
    slots = scanner.scan(force=True)
    return jsonify({"count": len(slots), "stats": scanner.get_stats()})


# ── API: Find empty slots ────────────────────────────────────────
@app.route("/api/empty-slots")
def api_empty_slots():
    if not scanner:
        return jsonify({"error": "CC directory not found"}), 500
    count = int(request.args.get("count", 10))
    start = int(request.args.get("start", 1))
    return jsonify(scanner.find_empty_slots(count, start))


# ═══════════════════════════════════════════════════════════════
# Mod Vault — offline storage + slot swapping
# ═══════════════════════════════════════════════════════════════
@app.route("/api/vault/config")
def api_vault_config():
    vdir = get_vault_dir()
    unsafe = is_inside_game_dir(vdir)
    return jsonify({
        "configured": bool(vdir),
        "vault_dir": vdir,
        "exists": bool(vdir) and Path(vdir).is_dir(),
        "suggested": suggest_vault_dir(),
        "in_game_dir": unsafe,
        "game_root": str(game_root_dir() or ""),
    })


@app.route("/api/vault/config", methods=["POST"])
def api_vault_set_config():
    """Set the vault folder path. Creates the folder if it doesn't exist."""
    vdir = (request.json.get("vault_dir") or "").strip()
    if not vdir:
        return jsonify({"success": False, "message": "路径不能为空"})
    p = Path(vdir)
    # Guard: vault must NOT be anywhere inside the game install tree — otherwise
    # CC scans it as extra mods and the game slows down. Check BEFORE creating.
    if is_inside_game_dir(str(p)):
        return jsonify({"success": False,
                        "message": "仓库不能放在游戏目录内部（含 Mods / Costumes），否则游戏会持续扫描导致变慢。请把仓库放到游戏文件夹之外，例如："
                                   + suggest_vault_dir()})
    try:
        p.mkdir(parents=True, exist_ok=True)
    except Exception as e:
        return jsonify({"success": False, "message": f"无法创建文件夹: {e}"})
    if not p.is_dir():
        return jsonify({"success": False, "message": "路径不是文件夹"})
    config.update_settings({VAULT_DIR_KEY: str(p)})
    return jsonify({"success": True, "vault_dir": str(p),
                    "message": f"仓库已设置为 {p}"})


@app.route("/api/vault/relocate", methods=["POST"])
def api_vault_relocate():
    """Move the current vault folder to a safe location outside the game tree.

    Used as a one-click fix when an old config points inside the game Mods dir.
    All files are moved (rename when possible) — nothing is deleted.
    """
    old = get_vault_dir()
    target = (request.json.get("target") or suggest_vault_dir()).strip()
    if not old:
        return jsonify({"success": False, "message": "仓库未配置"})
    if not target:
        return jsonify({"success": False, "message": "无法确定安全位置"})
    src, dst = Path(old), Path(target)
    if src.resolve() == dst.resolve():
        return jsonify({"success": False, "message": "目标位置与当前位置相同"})
    if is_inside_game_dir(str(dst)):
        return jsonify({"success": False, "message": "目标仍在游戏目录内，拒绝迁移"})
    if not src.is_dir():
        # Source missing — just update the setting to the safe path.
        config.update_settings({VAULT_DIR_KEY: str(dst)})
        try:
            dst.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
        return jsonify({"success": True, "vault_dir": str(dst), "moved": 0,
                        "message": f"原仓库不存在，已改指向安全位置 {dst}"})
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
    except Exception as e:
        return jsonify({"success": False, "message": f"无法创建目标父目录: {e}"})
    if dst.exists():
        return jsonify({"success": False,
                        "message": f"目标文件夹已存在，请手动合并: {dst}"})
    try:
        shutil.move(str(src), str(dst))
    except Exception as e:
        return jsonify({"success": False, "message": f"迁移失败: {e}"})
    config.update_settings({VAULT_DIR_KEY: str(dst)})
    return jsonify({"success": True, "vault_dir": str(dst), "moved": 1,
                    "message": f"仓库已搬到游戏目录外：{dst}"})


@app.route("/api/vault/mods")
def api_vault_mods():
    v = get_vault()
    if not v:
        return jsonify({"valid": False, "mods": [], "count": 0})
    return jsonify(v.list_mods())


@app.route("/api/vault/preview/<path:folder>")
def api_vault_preview(folder):
    v = get_vault()
    if not v or not v.valid():
        abort(404)
    mod_path = v._safe_folder(folder)
    if not mod_path:
        abort(404)
    image_type = request.args.get("type", "preview")
    body = request.args.get("body", "common")
    img = v._image_path(mod_path, image_type, body)
    if not img or not img.exists():
        abort(404)
    return send_file(str(img))


@app.route("/api/vault/swap", methods=["POST"])
def api_vault_swap():
    """Exchange an installed slot with a vault mod (core feature)."""
    global scanner
    data = request.json or {}
    try:
        slot_num = int(data.get("slot_num"))
    except (TypeError, ValueError):
        return jsonify({"success": False, "message": "槽位号无效"})
    folder = str(data.get("folder") or "")
    v = get_vault()
    if not v:
        return jsonify({"success": False, "message": "CC 目录未配置"})
    result = v.swap(slot_num, folder)
    if result.get("success") and scanner:
        scanner.scan(force=True)  # refresh cache after swap
    return jsonify(result)


@app.route("/api/vault/stash", methods=["POST"])
def api_vault_stash():
    """Move an installed slot mod into the vault, freeing the slot."""
    global scanner
    data = request.json or {}
    try:
        slot_num = int(data.get("slot_num"))
    except (TypeError, ValueError):
        return jsonify({"success": False, "message": "槽位号无效"})
    v = get_vault()
    if not v:
        return jsonify({"success": False, "message": "CC 目录未配置"})
    result = v.stash(slot_num)
    if result.get("success") and scanner:
        scanner.scan(force=True)
    return jsonify(result)


@app.route("/api/vault/unstash", methods=["POST"])
def api_vault_unstash():
    """Install a vault mod into an empty slot (no exchange)."""
    global scanner
    data = request.json or {}
    try:
        slot_num = int(data.get("slot_num"))
    except (TypeError, ValueError):
        return jsonify({"success": False, "message": "槽位号无效"})
    folder = str(data.get("folder") or "")
    v = get_vault()
    if not v:
        return jsonify({"success": False, "message": "CC 目录未配置"})
    result = v.unstash(folder, slot_num)
    if result.get("success") and scanner:
        scanner.scan(force=True)
    return jsonify(result)


@app.route("/api/vault/import", methods=["POST"])
def api_vault_import():
    """Import a mod (from archive or folder path) directly into the vault.

    Reuses the installer's extraction + mod-root detection, but copies the
    mod into the vault folder instead of a numbered slot.
    """
    data = request.json or {}
    source = str(data.get("source_path") or "").strip()
    if not source:
        return jsonify({"success": False, "message": "路径不能为空"})
    v = get_vault()
    if not v:
        return jsonify({"success": False, "message": "CC 目录未配置"})
    if not v.ensure_vault():
        return jsonify({"success": False, "message": "仓库未配置"})
    src = Path(source)
    if not src.exists():
        return jsonify({"success": False, "message": "路径不存在"})

    mod_root = None
    cleanup_temp = None
    try:
        if src.is_dir():
            mod_root = installer._find_mod_root(src)
        elif src.suffix.lower() in {".zip", ".7z", ".rar"}:
            import tempfile as _tmp
            temp_id = f"vault_{__import__('uuid').uuid4().hex[:8]}"
            temp_dir = installer.temp_base / temp_id
            temp_dir.mkdir(parents=True, exist_ok=True)
            if not installer._extract_archive(src, temp_dir):
                shutil.rmtree(str(temp_dir), ignore_errors=True)
                return jsonify({"success": False, "message": "解压失败，请确认安装了 7-Zip"})
            mod_root = installer._find_mod_root(temp_dir)
            cleanup_temp = temp_dir
        else:
            return jsonify({"success": False, "message": "不支持的文件格式"})
    except Exception as e:
        return jsonify({"success": False, "message": f"解析失败: {e}"})

    if not mod_root:
        if cleanup_temp:
            shutil.rmtree(str(cleanup_temp), ignore_errors=True)
        return jsonify({"success": False, "message": "未找到 CostumeCustomizerModConfig.xml"})

    meta = v._read_meta(mod_root)
    title = meta.get("title") or src.stem
    safe = "".join(c for c in title if c not in '<>:"/\\|?*').strip().strip(".")[:60] or "mod"
    dest = v.vault_dir / safe
    if dest.exists():
        dest = v.vault_dir / f"{safe}_{__import__('uuid').uuid4().hex[:6]}"
    try:
        shutil.copytree(str(mod_root), str(dest))
    except Exception as e:
        if cleanup_temp:
            shutil.rmtree(str(cleanup_temp), ignore_errors=True)
        return jsonify({"success": False, "message": f"导入失败: {e}"})
    if cleanup_temp:
        shutil.rmtree(str(cleanup_temp), ignore_errors=True)
    return jsonify({"success": True, "folder": dest.name, "title": title,
                    "message": f"已导入「{title}」到仓库"})


@app.route("/api/vault/open-root", methods=["POST"])
def api_vault_open_root():
    v = get_vault()
    if not v or not v.valid():
        return jsonify({"success": False, "message": "仓库未配置"})
    try:
        if sys.platform == "win32":
            os.startfile(str(v.vault_dir))
        else:
            subprocess.run(["open", str(v.vault_dir)])
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"success": False, "message": str(e)})


@app.route("/api/vault/open/<path:folder>", methods=["POST"])
def api_vault_open_folder(folder):
    v = get_vault()
    if not v or not v.valid():
        return jsonify({"success": False, "message": "仓库未配置"})
    mod_path = v._safe_folder(folder)
    if not mod_path:
        return jsonify({"success": False, "message": "模组不存在"})
    try:
        if sys.platform == "win32":
            os.startfile(str(mod_path))
        else:
            subprocess.run(["open", str(mod_path)])
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"success": False, "message": str(e)})


# ═══════════════════════════════════════════════════════════════
# Mods tree — 移植 VV_ModManager：目录树 / DISABLED 开关 / hash 冲突
# ═══════════════════════════════════════════════════════════════
@app.route("/api/modtree")
def api_modtree():
    mt = get_modtree()
    if not mt or not mt.valid():
        return jsonify({"valid": False, "tree": [], "summary": {},
                        "message": "未找到游戏 Mods 目录"})
    force = request.args.get("force") == "1"
    return jsonify(mt.scan(force=force))


@app.route("/api/modtree/info")
def api_modtree_info():
    mt = get_modtree()
    if not mt:
        return jsonify({"success": False, "message": "未找到 Mods 目录"})
    return jsonify(mt.info(request.args.get("path", "")))


@app.route("/api/modtree/toggle", methods=["POST"])
def api_modtree_toggle():
    mt = get_modtree()
    if not mt:
        return jsonify({"success": False, "message": "未找到 Mods 目录"})
    data = request.json or {}
    return jsonify(mt.toggle(str(data.get("path") or ""),
                             str(data.get("kind") or "dir")))


@app.route("/api/modtree/conflicts")
def api_modtree_conflicts():
    mt = get_modtree()
    if not mt:
        return jsonify({"success": False, "message": "未找到 Mods 目录"})
    include_cc = request.args.get("cc") == "1"
    return jsonify(mt.conflicts(include_cc=include_cc))


@app.route("/api/modtree/preview")
def api_modtree_preview():
    """模组预览图：which=mod 取模组自带图，which=official 取官方服装图。"""
    mt = get_modtree()
    if not mt:
        return ("", 404)
    rel = request.args.get("rel", "")
    which = request.args.get("which", "mod")
    try:
        r = mt.preview(rel)
    except Exception:  # noqa: BLE001
        return ("", 404)
    p = r.get("mod_image") if which == "mod" else r.get("official_image")
    if not p or not Path(p).is_file():
        return ("", 404)
    return send_file(p, max_age=0)


@app.route("/api/modtree/open", methods=["POST"])
def api_modtree_open():
    mt = get_modtree()
    if not mt:
        return jsonify({"success": False, "message": "未找到 Mods 目录"})
    p = mt._resolve(str((request.json or {}).get("path") or ""))
    if not p:
        return jsonify({"success": False, "message": "路径不存在"})
    try:
        if sys.platform == "win32":
            if p.is_file():
                subprocess.Popen(["explorer", "/select,", str(p)])
            else:
                os.startfile(str(p))
        else:
            subprocess.run(["open", str(p)])
        return jsonify({"success": True, "path": str(p)})
    except Exception as e:
        return jsonify({"success": False, "message": str(e)})


# ── API: Duplicate check ────────────────────────────────────────
@app.route("/api/duplicates")
def api_duplicates():
    if not scanner:
        return jsonify({"error": "CC directory not found"}), 500
    result = scanner.find_duplicates()

    # Enrich each slot with size / date / preview info so the user can
    # judge which duplicate to keep and which to remove.
    def _enrich_slot(d):
        n = d["slot_num"]
        sp = scanner.get_slot_path(n)
        if sp:
            try:
                st = sp.stat()
                d["installed_at"] = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")
            except OSError:
                d["installed_at"] = ""
        try:
            stats = scanner.get_file_stats(n)
            d["size_mb"] = round(stats.get("total_size", 0) / (1024 * 1024), 1)
            d["file_count"] = stats.get("file_count", 0)
        except Exception:
            d["size_mb"] = 0
            d["file_count"] = 0
        try:
            d["has_preview"] = preview.get_image_path(n, "preview", "common") is not None
        except Exception:
            d["has_preview"] = False

    for group in result.get("duplicates_by_title", []):
        for d in group.get("slot_details", []):
            _enrich_slot(d)
        for d in group.get("different_details", []):
            _enrich_slot(d)
    return jsonify(result)


# ── API: Clear (trash) a slot's mod content, keeping the slot folder ──
@app.route("/api/slot/<int:slot_num>/delete", methods=["POST"])
def api_delete_slot(slot_num):
    """Empty a slot's mod content into a trash folder, KEEPING the numbered slot folder.

    Previously this moved the whole slot folder away, which made the game lose
    that slot (720 -> 717). Now only the mod files/subfolders inside are moved
    to <Mods>/Costumes/ModManager_Trash/, and the empty slot folder is recreated
    so the slot still counts as a (now empty) slot. Nothing is permanently deleted.
    """
    global scanner
    if not scanner:
        return jsonify({"error": "CC directory not found"}), 500

    slot_path = scanner.get_slot_path(slot_num)
    if not slot_path or not slot_path.is_dir():
        return jsonify({"error": f"槽位 #{slot_num} 不存在"}), 404

    cc_root = Path(scanner.cc_dir)
    trash_root = cc_root.parent / "ModManager_Trash"
    trash_root.mkdir(parents=True, exist_ok=True)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = trash_root / f"slot{slot_num}_{ts}"
    dest.mkdir(parents=True, exist_ok=True)
    try:
        # Move only the CONTENT out, then recreate the empty slot folder.
        moved = 0
        for child in list(slot_path.iterdir()):
            shutil.move(str(child), str(dest / child.name))
            moved += 1
        # Ensure the numbered slot folder still exists (as an empty slot).
        slot_path.mkdir(parents=True, exist_ok=True)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

    # Refresh scan cache
    scanner.scan(force=True)
    return jsonify({
        "success": True,
        "slot_num": slot_num,
        "moved_to": str(dest),
        "moved_count": moved,
        "message": f"槽位 #{slot_num} 的模组内容已清空（{moved} 项移入回收站），槽位保留为空槽",
    })


# ── API: Open folder in Explorer ────────────────────────────────
@app.route("/api/open-folder/<int:slot_num>", methods=["POST"])
def api_open_folder(slot_num):
    if not scanner:
        return jsonify({"error": "CC directory not found"}), 500

    slot_path = scanner.get_slot_path(slot_num)
    if not slot_path:
        return jsonify({"error": f"Slot {slot_num} not found"}), 404

    try:
        # Open Windows Explorer at the slot folder
        if sys.platform == "win32":
            os.startfile(str(slot_path))
        else:
            subprocess.Popen(["xdg-open", str(slot_path)])
        return jsonify({"success": True, "path": str(slot_path)})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ── API: Open specific file ─────────────────────────────────────
@app.route("/api/open-file", methods=["POST"])
def api_open_file():
    if not scanner:
        return jsonify({"error": "CC directory not found"}), 500

    data = request.json or {}
    slot_num = data.get("slot_num")
    rel_path = data.get("path", "")

    if not slot_num or not rel_path:
        return jsonify({"error": "Missing slot_num or path"}), 400

    slot_path = scanner.get_slot_path(int(slot_num))
    if not slot_path:
        return jsonify({"error": "Slot not found"}), 404

    # Resolve and validate the file path is inside the slot
    file_path = (slot_path / rel_path).resolve()
    try:
        file_path.relative_to(slot_path.resolve())
    except ValueError:
        return jsonify({"error": "Path traversal detected"}), 403

    if not file_path.exists():
        return jsonify({"error": "File not found"}), 404

    try:
        if sys.platform == "win32":
            # os.startfile opens with the default associated application
            os.startfile(str(file_path))
        else:
            subprocess.Popen(["xdg-open", str(file_path)])
        return jsonify({"success": True, "path": str(file_path)})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ── API: Open "Open with" dialog ────────────────────────────────
@app.route("/api/open-with", methods=["POST"])
def api_open_with():
    if not scanner:
        return jsonify({"error": "CC directory not found"}), 500

    data = request.json or {}
    slot_num = data.get("slot_num")
    rel_path = data.get("path", "")

    if not slot_num or not rel_path:
        return jsonify({"error": "Missing slot_num or path"}), 400

    slot_path = scanner.get_slot_path(int(slot_num))
    if not slot_path:
        return jsonify({"error": "Slot not found"}), 404

    file_path = (slot_path / rel_path).resolve()
    try:
        file_path.relative_to(slot_path.resolve())
    except ValueError:
        return jsonify({"error": "Path traversal detected"}), 403

    if not file_path.exists():
        return jsonify({"error": "File not found"}), 404

    try:
        if sys.platform == "win32":
            # Use subprocess with list args (no shell=True, no CREATE_NO_WINDOW)
            # CREATE_NO_WINDOW was suppressing the "Open with" dialog
            subprocess.Popen(
                ["rundll32.exe", "shell32.dll,OpenAs_RunDLL", str(file_path)],
                creationflags=0x00000008  # DETACHED_PROCESS - don't block, don't hide window
            )
        else:
            subprocess.Popen(["xdg-open", str(file_path)])
        return jsonify({"success": True, "path": str(file_path)})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ── API: File content preview ───────────────────────────────────
@app.route("/api/file-preview")
def api_file_preview():
    """Serve file content for inline preview.

    Supports images (png, jpg, gif, bmp, webp, tga) and text files
    (xml, ini, txt, json, hlsl, fx, lua, py, log, cfg, csv, md).
    DDS/TGA texture files are identified but not previewable in browser.
    """
    if not scanner:
        return jsonify({"error": "CC directory not found"}), 500

    slot_num = request.args.get("slot_num", type=int)
    rel_path = request.args.get("path", "")

    if not slot_num or not rel_path:
        return jsonify({"error": "Missing slot_num or path"}), 400

    slot_path = scanner.get_slot_path(slot_num)
    if not slot_path:
        return jsonify({"error": "Slot not found"}), 404

    file_path = (slot_path / rel_path).resolve()
    try:
        file_path.relative_to(slot_path.resolve())
    except ValueError:
        return jsonify({"error": "Path traversal detected"}), 403

    if not file_path.exists():
        return jsonify({"error": "File not found"}), 404

    ext = file_path.suffix.lower()

    # ── Browser-displayable image formats ───────────────────────
    image_exts = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp"}
    # ── Text-based formats ──────────────────────────────────────
    text_exts = {".xml", ".ini", ".txt", ".json", ".hlsl", ".fx", ".lua", ".py", ".log", ".cfg", ".csv", ".md"}
    # ── Texture formats (not displayable in browser) ────────────
    texture_exts = {".dds", ".tga"}

    if ext in image_exts:
        # Verify the file is actually an image by checking magic bytes
        try:
            with open(file_path, "rb") as f:
                header = f.read(12)
        except (OSError, PermissionError):
            return jsonify({"error": "Cannot read file"}), 500

        # Check if the file actually has image magic bytes
        is_real_image = _is_image(header)
        if not is_real_image:
            # File has image extension but isn't actually an image
            return jsonify({
                "type": "unsupported",
                "filename": file_path.name,
                "ext": ext,
                "size": file_path.stat().st_size,
                "message": f"此文件扩展名为 {ext} 但不是有效的图片文件，请右键用其他软件打开"
            }), 200

        mime_map = {
            ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
            ".gif": "image/gif", ".bmp": "image/bmp", ".webp": "image/webp",
        }
        return send_file(str(file_path), mimetype=mime_map.get(ext, "application/octet-stream"))

    if ext in text_exts:
        try:
            with open(file_path, "r", encoding="utf-8", errors="replace") as f:
                content = f.read()
            return jsonify({
                "type": "text",
                "filename": file_path.name,
                "content": content,
                "size": file_path.stat().st_size,
            })
        except Exception as e:
            return jsonify({"error": str(e)}), 500

    if ext in texture_exts:
        return jsonify({
            "type": "unsupported",
            "filename": file_path.name,
            "ext": ext,
            "size": file_path.stat().st_size,
            "message": f"这是 {ext.upper()} 纹理文件，浏览器无法预览，请右键用其他软件打开"
        }), 200

    # Unsupported type
    return jsonify({
        "type": "unsupported",
        "filename": file_path.name,
        "ext": ext,
        "size": file_path.stat().st_size,
        "message": "此文件类型不支持预览，请右键选择其他软件打开"
    }), 200


# ── API: HotSwap ─────────────────────────────────────────────────

@app.route("/api/hotswap/config")
def api_hotswap_config():
    """Get HotSwap.ini configuration and status."""
    if not hotswap:
        return jsonify({"valid": False, "message": "CC directory not found"}), 500
    return jsonify(hotswap.get_config_info())


@app.route("/api/hotswap/activate", methods=["POST"])
def api_hotswap_activate():
    """Activate a mod slot via key simulation.

    Expects JSON: {slot_num, body_type, category, option}
    - slot_num: 1-720
    - body_type: 1=Common, 2=Honoka, 3=Marie (default: 1)
    - category: 0-10 (default: 0)
    - option: 1-20 (default: 1)
    """
    if not hotswap:
        return jsonify({"error": "CC directory not found"}), 500

    data = request.json or {}
    slot_num = data.get("slot_num")
    if not slot_num:
        return jsonify({"error": "Missing slot_num"}), 400

    body_type = int(data.get("body_type", 1))
    category = int(data.get("category", 0))
    option = int(data.get("option", 1))
    delay = float(data.get("delay", 0.08))

    result = hotswap.activate_slot(
        slot_num=int(slot_num),
        body_type=body_type,
        category=category,
        option=option,
        delay=delay,
    )
    return jsonify(result)


@app.route("/api/hotswap/clear", methods=["POST"])
def api_hotswap_clear():
    """Clear a costume category via Ctrl+key simulation.

    Expects JSON: {category, body_type}
    - category: 0-10
    - body_type: 1=Common, 2=Honoka, 3=Marie (default: 1)
    """
    if not hotswap:
        return jsonify({"error": "CC directory not found"}), 500

    data = request.json or {}
    category = int(data.get("category", 0))
    body_type = int(data.get("body_type", 1))

    result = hotswap.clear_category(category=category, body_type=body_type)
    return jsonify(result)


@app.route("/api/hotswap/expand", methods=["POST"])
def api_hotswap_expand():
    """Expand HotSwap.ini from 512 to 720 slots (8x9x10).

    Creates a backup before overwriting.
    """
    if not hotswap:
        return jsonify({"error": "CC directory not found"}), 500

    data = request.json or {}
    backup = data.get("backup", True)
    result = hotswap.expand_to_720(backup=backup)
    return jsonify(result)


@app.route("/api/hotswap/restore", methods=["POST"])
def api_hotswap_restore():
    """Restore HotSwap.ini from backup."""
    if not hotswap:
        return jsonify({"error": "CC directory not found"}), 500
    result = hotswap.restore_backup()
    return jsonify(result)


@app.route("/api/hotswap/remap-phantom", methods=["POST"])
def api_hotswap_remap_phantom():
    """Remap HotSwap.ini to use phantom (non-physical) scan codes.

    Converts all key bindings to scan codes in the 0xE2-0xFE and 0x5A-0x7C
    ranges that do NOT correspond to any physical keyboard key.

    This eliminates conflicts between HotSwap key simulation and the user's
    real keyboard input. 3Dmigoto still receives these codes via DirectInput,
    but the game's input system ignores them.

    Creates a backup (.ini.phantom_bak) before overwriting.
    """
    if not hotswap:
        return jsonify({"error": "CC directory not found"}), 500

    data = request.json or {}
    backup = data.get("backup", True)
    result = hotswap.remap_to_phantom(backup=backup)
    return jsonify(result)


@app.route("/api/hotswap/phantom-status")
def api_hotswap_phantom_status():
    """Check if HotSwap.ini uses phantom (conflict-free) scan codes."""
    if not hotswap:
        return jsonify({"error": "CC directory not found"}), 500
    return jsonify(hotswap.get_phantom_status())


# ── API: Mod Installation ───────────────────────────────────────

@app.route("/api/install/upload", methods=["POST"])
def api_install_upload():
    """Upload an archive file for preview before installation.

    Accepts multipart file upload. Extracts to temp dir and returns
    preview data including file tree, metadata, validation, and images.
    """
    if not installer:
        return jsonify({"error": "CC directory not found"}), 500

    if "file" not in request.files:
        return jsonify({"error": "未选择文件"}), 400

    file = request.files["file"]
    if not file.filename:
        return jsonify({"error": "未选择文件"}), 400

    # Save to temp
    import tempfile
    ext = Path(file.filename).suffix.lower()
    if ext not in (".zip", ".7z", ".rar"):
        return jsonify({"error": f"不支持的格式: {ext} (支持 .zip, .7z, .rar)"}), 400

    temp_file = Path(tempfile.gettempdir()) / f"doaxvv_upload_{file.filename}"
    file.save(str(temp_file))

    try:
        result = installer.preview_archive(str(temp_file))
        return jsonify(result)
    finally:
        temp_file.unlink(missing_ok=True)


@app.route("/api/install/preview-path", methods=["POST"])
def api_install_preview_path():
    """Preview a mod archive directly by its LOCAL path.

    The desktop app and the server run on the same machine, so the UI can
    pass a native file-dialog path — no upload, no double disk copy.
    """
    if not installer:
        return jsonify({"error": "CC directory not found"}), 500

    data = request.json or {}
    p = (data.get("path") or "").strip().strip('"')
    if not p:
        return jsonify({"error": "缺少文件路径"}), 400
    if not Path(p).exists():
        return jsonify({"error": f"文件不存在: {p}"}), 400

    ext = Path(p).suffix.lower()
    if ext not in (".zip", ".7z", ".rar"):
        return jsonify({"error": f"不支持的格式: {ext} (支持 .zip, .7z, .rar)"}), 400

    result = installer.preview_archive(p)
    return jsonify(result)


@app.route("/api/install/preview-folder", methods=["POST"])
def api_install_preview_folder():
    """Preview a mod from a folder path.

    Expects JSON: {folder_path}
    """
    if not installer:
        return jsonify({"error": "CC directory not found"}), 500

    data = request.json or {}
    folder_path = data.get("folder_path", "").strip()
    if not folder_path:
        return jsonify({"error": "请输入文件夹路径"}), 400

    result = installer.preview_folder(folder_path)
    return jsonify(result)


@app.route("/api/install", methods=["POST"])
def api_install():
    """Install a mod to a specific slot.

    Expects JSON: {source_path, slot_num, replace, temp_id}
    - source_path: mod root path (from preview)
    - slot_num: target slot (1-720)
    - replace: true to replace existing mod
    - temp_id: for archive installs (to cleanup after)
    """
    if not installer:
        return jsonify({"error": "CC directory not found"}), 500

    data = request.json or {}
    source_path = data.get("source_path", "")
    slot_num = int(data.get("slot_num", 0))
    replace = data.get("replace", False)
    temp_id = data.get("temp_id", "")

    if not source_path:
        return jsonify({"error": "缺少 source_path"}), 400
    if slot_num < 1 or slot_num > 720:
        return jsonify({"error": f"槽位号无效: {slot_num} (1-720)"}), 400

    result = installer.install(source_path, slot_num, replace=replace, backup=True)

    # Cleanup temp if install succeeded (or failed permanently)
    if temp_id and (result.get("success") or not result.get("needs_confirm")):
        installer.cleanup_temp(temp_id)

    # Force rescan if install succeeded
    if result.get("success") and scanner:
        scanner.scan(force=True)

    return jsonify(result)


@app.route("/api/install/preview-image")
def api_install_preview_image():
    """Get a preview image from a temp extraction.

    Query params: temp_id, path (relative image path)
    """
    if not installer:
        return jsonify({"error": "CC directory not found"}), 500

    temp_id = request.args.get("temp_id", "")
    image_path = request.args.get("path", "")

    if not temp_id or not image_path:
        return jsonify({"error": "缺少参数"}), 400

    img_path = installer.get_preview_image(temp_id, image_path)
    if not img_path:
        return jsonify({"error": "图片未找到"}), 404

    try:
        return send_file(str(img_path))
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/install/slots/empty")
def api_install_empty_slots():
    """Get list of empty slots for installation."""
    if not scanner:
        return jsonify({"error": "CC directory not found"}), 500

    count = int(request.args.get("count", 10))
    empty = scanner.find_empty_slots(count)
    return jsonify({"empty_slots": empty, "count": len(empty)})


@app.route("/api/install/slot-info/<int:slot_num>")
def api_install_slot_info(slot_num):
    """Get info about a specific slot (for install target selection)."""
    if not installer or not scanner:
        return jsonify({"error": "CC directory not found"}), 500

    info = installer.get_slot_info(scanner, slot_num)
    return jsonify(info)


@app.route("/api/install/cleanup", methods=["POST"])
def api_install_cleanup():
    """Cleanup temp files from preview."""
    if not installer:
        return jsonify({"error": "CC directory not found"}), 500

    data = request.json or {}
    temp_id = data.get("temp_id", "")
    if temp_id:
        installer.cleanup_temp(temp_id)
        return jsonify({"success": True, "message": "已清理临时文件"})
    else:
        installer.cleanup_all_temp()
        return jsonify({"success": True, "message": "已清理所有临时文件"})


# ── API: Mix-and-Match Presets ───────────────────────────────────

@app.route("/api/presets")
def api_presets_list():
    """List all mix-and-match presets."""
    return jsonify(presets.list_presets())


@app.route("/api/presets", methods=["POST"])
def api_presets_create():
    """Create a new preset.

    JSON: {name, body_type, items: [{slot_num, category, option, label}], note}
    """
    data = request.json or {}
    name = data.get("name", "").strip()
    if not name:
        return jsonify({"error": "预设名称不能为空"}), 400

    preset = presets.create_preset(
        name=name,
        body_type=int(data.get("body_type", 1)),
        items=data.get("items", []),
        note=data.get("note", ""),
    )
    return jsonify(preset), 201


@app.route("/api/presets/<preset_id>", methods=["PUT"])
def api_presets_update(preset_id):
    """Update a preset."""
    data = request.json or {}
    result = presets.update_preset(preset_id, data)
    if result is None:
        return jsonify({"error": "预设未找到"}), 404
    return jsonify(result)


@app.route("/api/presets/<preset_id>", methods=["DELETE"])
def api_presets_delete(preset_id):
    """Delete a preset."""
    if presets.delete_preset(preset_id):
        return jsonify({"success": True, "message": "已删除"})
    return jsonify({"error": "预设未找到"}), 404


@app.route("/api/presets/<preset_id>/screenshot", methods=["POST"])
def api_presets_screenshot(preset_id):
    """Upload a screenshot for a preset.

    JSON: {image: "base64_encoded_image_data"}
    """
    data = request.json or {}
    image_data = data.get("image", "")
    if not image_data:
        return jsonify({"error": "缺少图片数据"}), 400

    result = presets.save_screenshot(preset_id, image_data)
    if result is None:
        return jsonify({"error": "预设未找到或图片保存失败"}), 404
    return jsonify(result)


@app.route("/api/presets/<preset_id>/screenshot")
def api_presets_screenshot_get(preset_id):
    """Get the screenshot image for a preset."""
    path = presets.get_screenshot_path(preset_id)
    if not path:
        abort(404)

    ext = path.suffix.lower()
    mime_map = {
        ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
        ".gif": "image/gif", ".webp": "image/webp",
    }
    return send_file(str(path), mimetype=mime_map.get(ext, "image/png"))


@app.route("/api/presets/<preset_id>/activate", methods=["POST"])
def api_presets_activate(preset_id):
    """Activate a preset via HotSwap key simulation.

    JSON: {clear_first: bool} — whether to clear all categories before activation
    """
    if not hotswap:
        return jsonify({"error": "HotSwap not configured"}), 500

    data = request.json or {}
    clear_first = data.get("clear_first", True)

    result = presets.activate_preset(preset_id, hotswap, clear_first=clear_first)
    return jsonify(result)


def _is_image(header: bytes) -> bool:
    """Check if a file header matches known image format magic bytes."""
    if len(header) < 4:
        return False
    # PNG: 89 50 4E 47
    if header[:4] == b'\x89PNG':
        return True
    # JPEG: FF D8 FF
    if header[:3] == b'\xff\xd8\xff':
        return True
    # GIF: 47 49 46 38
    if header[:4] == b'GIF8':
        return True
    # BMP: 42 4D
    if header[:2] == b'BM':
        return True
    # WebP: 52 49 46 46 ... 57 45 42 50
    if header[:4] == b'RIFF' and len(header) >= 12 and header[8:12] == b'WEBP':
        return True
    return False


# ── HI-METAL 皮肤管理（第 4 个模块）────────────────────────────────
SKINS_DIR_KEY = "hiMetalSkinsDir"
SKINS_STATE_KEY = "hiMetalSkinIndices"
_skins_cache: Optional[SkinManager] = None
_skins_retired_once = False    # 遗留 SkinSwitch.ini 只在首次取到目录时清理一次
_skins_dir_override = ""      # 本进程内 set-dir 的结果，优先于配置（配置写入失败也不会退回旧目录）


def _skins_state() -> dict:
    try:
        d = config.get_settings().get(SKINS_STATE_KEY, {})
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _skins_state_save(mgr: SkinManager):
    try:
        config.update_settings({SKINS_STATE_KEY: dict(mgr.state)})
    except Exception:
        pass


def get_skins() -> Optional[SkinManager]:
    """皮肤管理器（惰性创建；目录未配置时自动探测）。"""
    global _skins_cache, _skins_retired_once
    d = _skins_dir_override
    if not d:
        try:
            d = str(config.get_settings().get(SKINS_DIR_KEY, "") or "").strip()
        except Exception:
            d = ""
    if not d:
        gr = game_root_dir()
        d = SkinManager.detect(str(gr) if gr else None)
    if not d or not Path(d).is_dir():
        return None
    if _skins_cache is None or str(_skins_cache.skins_dir) != d:
        _skins_cache = SkinManager(d, _skins_state())
        # 一次性清理：SkinSwitch.ini 靠跨文件给别的 ini 的资源赋值，
        # 3Dmigoto 只认本文件已声明的资源名，于是每行都被判 Unrecognised
        # entry（既不生效又把日志刷满）。发现就改名停用，各角色 ini 自带的
        # [KeySwitch] 才是真正能用的那一套。
        if not _skins_retired_once:
            _skins_retired_once = True
            try:
                if _skins_cache.ini_exists:
                    _skins_cache.retire_ini()
            except Exception:
                pass
    return _skins_cache


def _skins_or_error():
    mgr = get_skins()
    if not mgr:
        return None, (jsonify({
            "success": False,
            "valid": False,
            "message": "皮肤目录未设置（先选 HI-METAL 皮肤根目录，里面应有角色文件夹和哈希表.txt）",
        }), 200)
    return mgr, None


@app.route("/api/skins/status")
def api_skins_status():
    mgr = get_skins()
    if not mgr:
        gr = game_root_dir()
        hint = SkinManager.detect(str(gr) if gr else None)
        return jsonify({
            "valid": False,
            "skins_dir": "",
            "suggested": hint,
            "message": "皮肤目录未设置" if not hint else "已自动探测到皮肤目录，点「使用此目录」即可",
        })
    st = mgr.status()
    st["suggested"] = str(mgr.skins_dir)
    st["success"] = True
    return jsonify(st)


@app.route("/api/skins/set-dir", methods=["POST"])
def api_skins_set_dir():
    global _skins_cache, _skins_dir_override
    d = (request.json.get("dir") or "").strip().strip('"')
    if not d:
        return jsonify({"success": False, "message": "请填写皮肤根目录"}), 400
    p = Path(d)
    if not p.is_dir():
        return jsonify({"success": False, "message": f"目录不存在：{d}"}), 400
    mgr = SkinManager(str(p), _skins_state())
    n = len(mgr.scan())
    if n == 0:
        return jsonify({
            "success": False,
            "message": "这个目录里没有找到角色文件夹（需要含 .dds 的子目录 + 哈希表.txt）",
        }), 400
    config.update_settings({SKINS_DIR_KEY: str(p)})
    _skins_dir_override = str(p)
    _skins_cache = mgr
    return jsonify({"success": True, "skins_dir": str(p), "characters": n, "status": mgr.status()})


@app.route("/api/skins/characters")
def api_skins_characters():
    mgr, err = _skins_or_error()
    if err:
        return err
    return jsonify({"success": True, "characters": mgr.characters(), "status": mgr.status()})


@app.route("/api/skins/generate", methods=["POST"])
def api_skins_generate():
    mgr, err = _skins_or_error()
    if err:
        return err
    r = mgr.generate_ini(backup=(request.json or {}).get("backup", True))
    return jsonify(r)


@app.route("/api/skins/switch", methods=["POST"])
def api_skins_switch():
    mgr, err = _skins_or_error()
    if err:
        return err
    data = request.json or {}
    r = mgr.switch(data.get("char", ""), data.get("direction", "next"),
                   float(data.get("delay", 0.06)))
    _skins_state_save(mgr)
    return jsonify(r)


@app.route("/api/skins/switch-to", methods=["POST"])
def api_skins_switch_to():
    mgr, err = _skins_or_error()
    if err:
        return err
    data = request.json or {}
    try:
        target = int(data.get("idx", 0))
    except (TypeError, ValueError):
        return jsonify({"success": False, "message": "序号无效"}), 400
    r = mgr.switch_to(data.get("char", ""), target, float(data.get("delay", 0.05)))
    _skins_state_save(mgr)
    return jsonify(r)


@app.route("/api/skins/switch-all", methods=["POST"])
def api_skins_switch_all():
    mgr, err = _skins_or_error()
    if err:
        return err
    data = request.json or {}
    r = mgr.switch_all(data.get("direction", "next"), float(data.get("delay", 0.05)))
    _skins_state_save(mgr)
    return jsonify(r)


@app.route("/api/skins/reset", methods=["POST"])
def api_skins_reset():
    mgr, err = _skins_or_error()
    if err:
        return err
    r = mgr.reset_index((request.json or {}).get("char", ""))
    _skins_state_save(mgr)
    return jsonify(r)


@app.route("/api/skins/health", methods=["POST"])
def api_skins_health():
    mgr, err = _skins_or_error()
    if err:
        return err
    return jsonify(mgr.health())


@app.route("/api/skins/fix-duplicates", methods=["POST"])
def api_skins_fix_duplicates():
    mgr, err = _skins_or_error()
    if err:
        return err
    r = mgr.fix_duplicates()
    _skins_state_save(mgr)
    return jsonify(r)


@app.route("/api/skins/reset-user-ini", methods=["POST"])
def api_skins_reset_user_ini():
    mgr, err = _skins_or_error()
    if err:
        return err
    return jsonify(mgr.reset_user_ini())


@app.route("/api/skins/check-updates", methods=["POST"])
def api_skins_check_updates():
    mgr, err = _skins_or_error()
    if err:
        return err
    return jsonify({"success": True, **mgr.check_updates()})


@app.route("/api/skins/sync", methods=["POST"])
def api_skins_sync():
    mgr, err = _skins_or_error()
    if err:
        return err
    r = mgr.sync()
    _skins_state_save(mgr)
    return jsonify(r)


@app.route("/api/skins/rename", methods=["POST"])
def api_skins_rename():
    mgr, err = _skins_or_error()
    if err:
        return err
    data = request.json or {}
    try:
        idx = int(data.get("idx", -1))
    except (TypeError, ValueError):
        return jsonify({"success": False, "message": "序号无效"}), 400
    return jsonify(mgr.set_name(data.get("char", ""), idx, data.get("name", "")))


# ── 皮肤安装 ─────────────────────────────────────────────────────
SKIN_ARCHIVE_EXT = {".zip", ".7z", ".rar"}


def _collect_skin_dds(path: Path, out: list, depth: int = 0):
    """把 .dds 收集进 out（递归；压缩包解到临时目录后再调用）。"""
    if depth > 6 or not path.exists():
        return
    if path.is_file():
        if path.suffix.lower() == ".dds":
            out.append(path)
        return
    try:
        for p in path.iterdir():
            _collect_skin_dds(p, out, depth + 1)
    except OSError:
        pass


def _expand_skin_sources(sources, tmp_root: Path):
    """展开来源（文件/目录/压缩包）→ (dds 列表, 错误列表)。"""
    dds, errors = [], []
    for i, s in enumerate(sources):
        p = Path(str(s))
        if not p.exists():
            errors.append(f"{p.name}：路径不存在")
            continue
        if p.is_dir():
            _collect_skin_dds(p, dds)
        elif p.suffix.lower() in SKIN_ARCHIVE_EXT:
            dest = tmp_root / f"x{i}"
            dest.mkdir(parents=True, exist_ok=True)
            ok = False
            if installer is not None:
                try:
                    ok = installer._extract_archive(p, dest)
                except Exception:
                    ok = False
            if not ok:
                errors.append(f"{p.name}：解压失败")
                continue
            _collect_skin_dds(dest, dds)
        elif p.suffix.lower() == ".dds":
            dds.append(p)
        else:
            errors.append(f"{p.name}：不是 .dds / 压缩包")
    return dds, errors


def _match_skin_char(dds_path: Path, chars: dict):
    """按 dds 的上级目录名匹配现有角色（皮肤按角色专用）。"""
    for parent in list(dds_path.parents)[:4]:
        key = parent.name.strip().lower()
        if key in chars:
            return chars[key]
        for norm, name in chars.items():
            if normalize_char_name(parent.name).lower() == normalize_char_name(name).lower():
                return name
    return ""


@app.route("/api/skins/install", methods=["POST"])
def api_skins_install():
    """安装皮肤：dds / zip / 文件夹 → 对应角色目录，然后重建两份 ini。"""
    mgr, err = _skins_or_error()
    if err:
        return err
    data = request.get_json(silent=True) or {}
    sources = data.get("sources") or []
    target = str(data.get("char") or "").strip()
    force = bool(data.get("force_char"))
    if not sources:
        return jsonify({"success": False, "message": "没有选择文件"}), 400

    mgr.scan()
    chars = {c["name"].strip().lower(): c["name"] for c in mgr._chars}
    if target and target.lower() not in chars:
        return jsonify({"success": False, "message": f"没有这个角色：{target}"}), 400

    tmp_root = Path(tempfile.mkdtemp(prefix="skins_install_"))
    try:
        dds, errors = _expand_skin_sources(sources, tmp_root)
        if not dds:
            return jsonify({
                "success": False,
                "message": "没找到 .dds 文件" + ("；" + "；".join(errors) if errors else ""),
                "errors": errors,
            })

        groups: dict = {}
        unmatched = []
        for d in dds:
            if target and force:
                name = target
            else:
                name = _match_skin_char(d, chars) or target
            if not name:
                unmatched.append(d.name)
                continue
            groups.setdefault(name, []).append(str(d))

        if not groups:
            return jsonify({
                "success": False,
                "message": "没匹配到角色（各角色皮肤不通用，需把文件放进该角色目录或先选好角色）",
                "unmatched": unmatched[:30],
                "errors": errors,
            })

        per_char, added_total, skipped_all = {}, 0, []
        for name, files in groups.items():
            r = mgr.copy_in(name, files)
            added_total += len(r["added"])
            skipped_all.extend(r["skipped"])
            per_char[name] = len(r["added"])
            if r["added"]:
                mgr.regen_char_ini(name)

        switch_ini = mgr.generate_ini() if added_total else {}
        _skins_state_save(mgr)
        detail = "、".join(f"{k} +{v}" for k, v in per_char.items() if v) or "无"
        return jsonify({
            "success": bool(added_total),
            "message": (
                f"已安装 {added_total} 张（{detail}）；角色 ini + SkinSwitch.ini 已重建"
                if added_total
                else "没有新增文件（同名同大小视为已安装）"
            ),
            "per_char": per_char,
            "added": added_total,
            "skipped": skipped_all[:30],
            "unmatched": unmatched[:30],
            "errors": errors,
            "switch_ini": switch_ini,
        })
    finally:
        shutil.rmtree(str(tmp_root), ignore_errors=True)


@app.route("/api/skins/regen", methods=["POST"])
def api_skins_regen():
    """只重建某个角色的 ini（游戏内 F5/F6 手动循环用）。"""
    mgr, err = _skins_or_error()
    if err:
        return err
    data = request.json or {}
    name = str(data.get("char") or "").strip()
    if not name:
        return jsonify({"success": False, "message": "缺少角色"}), 400
    r = mgr.regen_char_ini(name)
    if r.get("success"):
        r["switch_ini"] = mgr.generate_ini()
    return jsonify(r)




@app.route("/api/skins/regen-all", methods=["POST"])
def api_skins_regen_all():
    """一次性把全部角色的 ini + readme_info.txt 对齐目录现状（dry_run 只预检）。"""
    mgr, err = _skins_or_error()
    if err:
        return err
    data = request.json or {}
    r = mgr.regen_all(dry_run=bool(data.get("dry_run")))
    return jsonify(r)


@app.route("/api/skins/preview/<path:char>/<int:idx>")
def api_skins_preview(char, idx):
    mgr, err = _skins_or_error()
    if err:
        return err
    p = mgr.preview_file(char, idx)
    if not p:
        return ("", 404)
    return send_file(str(p), max_age=0)


@app.route("/api/skins/capture-window")
def api_skins_capture_window():
    """截一张游戏窗口画面（客户区），前端拿到后让用户框选，再存成预览图。"""
    try:
        from core.capture import capture_game_png
    except Exception as e:                       # 非 Windows / 导入失败
        return jsonify({"success": False, "message": f"截图模块不可用：{e}"})
    try:
        return jsonify(capture_game_png())
    except Exception as e:
        return jsonify({"success": False, "message": f"截图失败：{e}"})


@app.route("/api/skins/screenshot", methods=["POST"])
def api_skins_screenshot_save():
    mgr, err = _skins_or_error()
    if err:
        return err
    data = request.json or {}
    try:
        idx = int(data.get("idx", -1))
    except (TypeError, ValueError):
        return jsonify({"success": False, "message": "序号无效"}), 400
    return jsonify(mgr.save_screenshot(data.get("char", ""), idx, data.get("image", "")))


@app.route("/api/skins/screenshot", methods=["DELETE"])
def api_skins_screenshot_delete():
    mgr, err = _skins_or_error()
    if err:
        return err
    data = request.json or {}
    try:
        idx = int(data.get("idx", -1))
    except (TypeError, ValueError):
        return jsonify({"success": False, "message": "序号无效"}), 400
    return jsonify(mgr.delete_screenshot(data.get("char", ""), idx))


@app.route("/api/skins/open", methods=["POST"])
def api_skins_open():
    """打开皮肤根目录；带 char 时打开该角色目录（用户自己往里放贴图）。"""
    mgr, err = _skins_or_error()
    if err:
        return err
    data = request.get_json(silent=True) or {}
    target = mgr.skins_dir
    name = str(data.get("char") or "").strip()
    if name:
        folder = Path(mgr.skins_dir) / name
        if not folder.is_dir():
            return jsonify({"success": False, "message": f"没有这个角色目录：{name}"}), 404
        target = folder
    try:
        os.startfile(str(target))
    except Exception as e:
        return jsonify({"success": False, "message": str(e)})
    return jsonify({"success": True, "path": str(target)})


# ── Entry point ──────────────────────────────────────────────────
if __name__ == "__main__":
    cc = config.cc_dir
    if cc:
        print(f"[Mod Manager] CC Directory: {cc}")
        print(f"[Mod Manager] Settings: {config.settings_path}")
        status = config.get_path_status()
        if not status["valid"]:
            print(f"[Mod Manager] WARNING: settings.json paths need fixing!")
            for issue in status.get("issues", []):
                print(f"  {issue['field']}: {issue['current']} -> {issue['expected']}")
    else:
        print("[Mod Manager] WARNING: CC directory not found!")

    print(f"[Mod Manager] Starting server at http://127.0.0.1:5566")
    app.run(host="127.0.0.1", port=5566, debug=True)
