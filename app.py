"""DOAXVV CC Mod Manager - Flask Application.

Serves the mod manager web UI and provides REST API endpoints
for scanning, browsing, and managing CC mod slots.
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from flask import Flask, jsonify, request, render_template, send_file, abort, Response

# Ensure core modules are importable
sys.path.insert(0, str(Path(__file__).parent))

from core.config import ConfigManager
from core.scanner import CCScanner
from core.preview import PreviewHandler
from core.hotswap import HotSwapManager
from core.presets import PresetManager
from core.installer import ModInstaller

app = Flask(__name__, static_folder="static", template_folder="templates")
app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024 * 1024  # 1GB max upload


# ── Initialize managers ──────────────────────────────────────────
# Module-level references are kept for backwards compatibility with the
# large body of route handlers below. The actual instances live in `state`
# so they can be swapped out when the user picks a new CC directory.
class _State:
    config: ConfigManager = None
    scanner = None
    preview = None
    hotswap = None
    presets: PresetManager = None
    installer = None


def _rebuild_managers():
    """Re-instantiate every CC-dir-dependent manager and rebind the
    module-level names so existing route handlers keep working."""
    global config, scanner, preview, hotswap, installer
    cc_dir = state.config.cc_dir
    cc_dir_str = str(cc_dir) if cc_dir else None
    config = state.config
    scanner = CCScanner(cc_dir) if cc_dir else None
    preview = PreviewHandler(cc_dir) if cc_dir else None
    hotswap = HotSwapManager(cc_dir_str) if cc_dir else None
    installer = ModInstaller(cc_dir_str) if cc_dir else None
    state.scanner = scanner
    state.preview = preview
    state.hotswap = hotswap
    state.installer = installer


state = _State()
state.config = ConfigManager()
state.presets = PresetManager()
config = state.config
scanner = None
preview = None
hotswap = None
presets = state.presets
installer = None
_rebuild_managers()


# ── Page routes ──────────────────────────────────────────────────
@app.route("/")
def index():
    # If no valid CC directory is configured, the front-end will show the
    # first-run setup modal — just pass the configured value (may be empty).
    return render_template(
        "index.html",
        cc_dir=str(state.config.cc_dir) if state.config.cc_dir else "",
        cc_dir_valid=state.config.cc_dir_valid,
    )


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


# ── API: Duplicate check ────────────────────────────────────────
@app.route("/api/duplicates")
def api_duplicates():
    if not scanner:
        return jsonify({"error": "CC directory not found"}), 500
    return jsonify(scanner.find_duplicates())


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


# ── Batch installation endpoints ────────────────────────────────

@app.route("/api/install/batch-upload", methods=["POST"])
def api_install_batch_upload():
    """Upload multiple mod archives at once for batch preview.

    Multipart form fields:
      - file (one or more): archive files (.zip/.7z/.rar)
      - folder_path (optional): alternative — scan a folder for archives
    """
    if not installer:
        return jsonify({"error": "CC 目录未配置"}), 500

    files = request.files.getlist("file")
    folder_path = (request.form.get("folder_path") or "").strip()

    archive_paths = []
    rejected = []

    # Save uploaded files to temp
    for f in files:
        if not f.filename:
            continue
        ext = Path(f.filename).suffix.lower()
        if ext not in (".zip", ".7z", ".rar"):
            rejected.append({"name": f.filename, "error": f"不支持的格式: {ext}"})
            continue
        safe_name = f"{os.getpid()}_{len(archive_paths)}_{Path(f.filename).name}"
        temp_path = Path(tempfile.gettempdir()) / f"doaxvv_batch_{safe_name}"
        f.save(str(temp_path))
        archive_paths.append(str(temp_path))

    # If a folder_path was given, scan it too
    if folder_path:
        scan_result = installer.scan_folder_for_archives(folder_path)
        for entry in scan_result:
            archive_paths.append(entry["path"])

    if not archive_paths:
        return jsonify({"error": "未提供任何压缩文件", "rejected": rejected}), 400

    previews = installer.batch_extract(archive_paths)

    # Decorate: for each preview, find similar installed mods
    for p in previews:
        if "error" not in p and scanner:
            try:
                p["similar_installed"] = scanner.find_similar(
                    mod_id=p.get("mod_id", ""),
                    title=p.get("title", ""),
                )
            except Exception:
                p["similar_installed"] = []

    # Clean up the uploaded temp files (we kept extracted temp_id copies)
    for p in archive_paths:
        try:
            if os.path.exists(p):
                os.unlink(p)
        except Exception:
            pass

    return jsonify({
        "previews": previews,
        "rejected": rejected,
        "total": len(previews),
    })


@app.route("/api/install/compare", methods=["POST"])
def api_install_compare():
    """Compare a queued mod (temp_id) with an installed slot.

    JSON body: {"temp_id": "...", "slot_num": 1}
    Returns diff info: same/new/missing/changed files.
    """
    if not installer:
        return jsonify({"error": "CC 目录未配置"}), 500
    data = request.json or {}
    temp_id = data.get("temp_id", "")
    slot_num = int(data.get("slot_num", 0))
    if not temp_id:
        return jsonify({"error": "缺少 temp_id"}), 400
    if slot_num < 1 or slot_num > 720:
        return jsonify({"error": f"槽位号无效: {slot_num}"}), 400
    return jsonify(installer.compare_with_slot(temp_id, slot_num))


@app.route("/api/install/batch-install", methods=["POST"])
def api_install_batch_install():
    """Install a list of previews, each with its own decision.

    JSON body: {
      "installs": [
        {
          "temp_id": "...",
          "decision": "skip" | "replace" | "next_empty",
          "target_slot": 5  # for "replace"; required when decision="replace"
        },
        ...
      ]
    }

    For "next_empty", the server picks the next empty slot automatically.
    For "skip", the mod is dropped (no install).
    For "replace", the existing mod at target_slot is replaced.

    Returns a results list with per-install outcome.
    """
    if not installer:
        return jsonify({"error": "CC 目录未配置"}), 500

    data = request.json or {}
    items = data.get("installs", [])
    if not isinstance(items, list) or not items:
        return jsonify({"error": "未提供任何安装项"}), 400

    results = []
    for item in items:
        temp_id = (item.get("temp_id") or "").strip()
        decision = (item.get("decision") or "").strip()
        target_slot = int(item.get("target_slot") or 0)

        preview = installer._previews.get(temp_id) if hasattr(installer, "_previews") else None
        if not preview:
            results.append({
                "temp_id": temp_id,
                "success": False,
                "skipped": True,
                "message": "预览已失效或不存在",
            })
            continue

        if decision == "skip":
            installer.cleanup_temp(temp_id)
            results.append({
                "temp_id": temp_id,
                "title": preview.title,
                "success": True,
                "skipped": True,
                "message": "已跳过",
            })
            continue

        if decision == "replace":
            slot = target_slot
        elif decision == "next_empty":
            if not scanner:
                results.append({
                    "temp_id": temp_id,
                    "title": preview.title,
                    "success": False,
                    "message": "scanner 未就绪",
                })
                continue
            empties = scanner.find_empty_slots(1)
            if not empties:
                results.append({
                    "temp_id": temp_id,
                    "title": preview.title,
                    "success": False,
                    "message": "没有空槽位",
                })
                continue
            slot = empties[0]
        else:
            results.append({
                "temp_id": temp_id,
                "title": preview.title,
                "success": False,
                "message": f"未知决策: {decision}",
            })
            continue

        # Perform install
        install_result = installer.install(
            preview.mod_root,
            slot,
            replace=(decision == "replace"),
            backup=True,
        )
        install_result["temp_id"] = temp_id
        install_result["title"] = preview.title
        install_result["slot_num"] = slot
        install_result["decision"] = decision

        # Cleanup temp regardless (success or skip of cleanup)
        try:
            installer.cleanup_temp(temp_id)
        except Exception:
            pass

        results.append(install_result)

    # Force rescan once at the end if any install succeeded
    if any(r.get("success") for r in results) and scanner:
        scanner.scan(force=True)

    succeeded = sum(1 for r in results if r.get("success") and not r.get("skipped"))
    skipped = sum(1 for r in results if r.get("skipped"))
    failed = sum(1 for r in results if not r.get("success") and not r.get("skipped"))

    return jsonify({
        "results": results,
        "summary": {
            "total": len(results),
            "succeeded": succeeded,
            "skipped": skipped,
            "failed": failed,
        },
    })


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


# ── API: Setup / Configuration ───────────────────────────────────

@app.route("/api/setup/status")
def api_setup_status():
    """Return whether the app is configured and ready to use."""
    app_cfg = state.config.get_app_config()
    return jsonify({
        "configured": state.config.cc_dir_valid,
        "cc_dir": str(state.config.cc_dir) if state.config.cc_dir else "",
        "first_run": app_cfg.get("first_run", True),
        "app_config_path": str(
            __import__("core.config", fromlist=["_app_config_path"])._app_config_path()
        ),
    })


@app.route("/api/setup/set-cc-dir", methods=["POST"])
def api_setup_set_cc_dir():
    """Set and persist the user's CC directory. Validates the path first."""
    data = request.json or {}
    cc_dir = (data.get("cc_dir") or "").strip()
    if not cc_dir:
        return jsonify({"error": "请提供 CC 目录路径"}), 400

    p = Path(cc_dir)
    if not p.exists() or not p.is_dir():
        return jsonify({"error": f"目录不存在: {cc_dir}"}), 400
    if not (p / "Common.ini").exists():
        return jsonify({
            "error": "该目录中未找到 Common.ini，请确认是 CostumeCustomizer 目录",
            "expected_file": str(p / "Common.ini"),
        }), 400

    state.config.set_cc_dir(str(p))
    _rebuild_managers()
    return jsonify({
        "success": True,
        "message": "CC 目录已保存",
        "cc_dir": str(p),
    })


@app.route("/api/setup/clear-cc-dir", methods=["POST"])
def api_setup_clear_cc_dir():
    """Clear the persisted CC directory (forces the setup wizard)."""
    state.config.clear_cc_dir()
    _rebuild_managers()
    return jsonify({"success": True, "message": "已重置 CC 目录"})


@app.route("/api/setup/auto-detect", methods=["POST"])
def api_setup_auto_detect():
    """Try to auto-detect the CC directory among well-known candidates."""
    detected = state.config._detect_cc_dir()
    if detected:
        state.config.set_cc_dir(str(detected))
        _rebuild_managers()
        return jsonify({"success": True, "cc_dir": str(detected)})
    return jsonify({"success": False, "error": "未自动检测到 CC 目录"})


@app.route("/api/setup/validate-path", methods=["POST"])
def api_setup_validate_path():
    """Validate a candidate CC directory without persisting it."""
    data = request.json or {}
    cc_dir = (data.get("cc_dir") or "").strip()
    if not cc_dir:
        return jsonify({"valid": False, "error": "请提供目录路径"}), 400

    p = Path(cc_dir)
    if not p.exists() or not p.is_dir():
        return jsonify({
            "valid": False,
            "error": "目录不存在",
            "exists": False,
            "cc_dir": cc_dir,
        })
    has_common = (p / "Common.ini").exists()
    if not has_common:
        return jsonify({
            "valid": False,
            "error": "未找到 Common.ini，请确认是 CostumeCustomizer 目录",
            "exists": True,
            "has_common_ini": False,
            "cc_dir": cc_dir,
        })
    return jsonify({
        "valid": True,
        "exists": True,
        "has_common_ini": True,
        "cc_dir": cc_dir,
        "slot_count": sum(
            1 for entry in p.iterdir()
            if entry.is_dir() and entry.name.isdigit()
        ),
    })


# ── API: Folder Picker ───────────────────────────────────────────
# Folder picking now happens through the desktop launcher
# (desktop.py → Api.pick_folder) which uses pywebview's native
# OS dialog. This endpoint is only kept as a no-op hint so any
# stale JS that still calls it doesn't error.

@app.route("/api/pick-folder", methods=["POST"])
def api_pick_folder():
    """Native folder picking is handled by desktop.py.

    When the app runs in the desktop launcher (pywebview), the JS
    calls window.pywebview.api.pick_folder() directly. This endpoint
    is kept for compatibility but simply returns a 'use desktop mode'
    hint.
    """
    return jsonify({
        "error": "请使用桌面模式 (python desktop.py) — 浏览器模式不支持文件夹选择对话框",
        "use_desktop_mode": True,
    }), 501


# ── API: Browser (open files / folders in OS) ────────────────────

@app.route("/api/open-folder-native", methods=["POST"])
def api_open_folder_native():
    """Open a folder using the OS file browser. Body: {"path": "..."}"""
    data = request.json or {}
    path = (data.get("path") or "").strip()
    if not path:
        return jsonify({"error": "缺少路径参数"}), 400
    p = Path(path)
    if not p.exists():
        return jsonify({"error": "路径不存在"}), 404
    try:
        if sys.platform == "win32":
            # /select highlights the target in Explorer
            subprocess.run(["explorer.exe", "/select,", str(p)])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(p)])
        else:
            subprocess.Popen(["xdg-open", str(p)])
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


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
