"""Backend message localization for the English UI mode.

Only informational message fields of API responses are translated; mod titles,
file paths and character names are never altered.
"""
import json
import os
from pathlib import Path

EN = {
    "仓库不能放在游戏目录内部（含 Mods / Costumes），否则游戏会持续扫描导致变慢": "Vault cannot be inside the game folder (including Mods / Costumes), or the game will scan it continuously and slow down",
    "请把仓库放到游戏文件夹之外，例如：": "Please place the vault outside the game folder, e.g.:",
    "仓库已搬到游戏目录外：": "Vault moved outside the game folder:",
    "仓库已设置为": "Vault set to",
    "仓库未配置": "Vault not configured",
    "原仓库不存在，已改指向安全位置": "Original vault not found; redirected to safe location",
    "目标仍在游戏目录内，拒绝迁移": "Target is still inside the game folder; relocation refused",
    "目标位置与当前位置相同": "Target location is the same as the current one",
    "目标文件夹已存在，请手动合并:": "Target folder already exists; please merge manually:",
    "无法确定安全位置": "Cannot determine a safe location",
    "无法创建文件夹:": "Cannot create folder:",
    "无法创建目标父目录:": "Cannot create target parent directory:",
    "迁移失败:": "Relocation failed:",
    "路径不能为空": "Path cannot be empty",
    "路径不是文件夹": "Path is not a folder",
    "路径不存在": "Path does not exist",
    "请输入文件夹路径": "Enter a folder path",
    "目录不存在：": "Directory does not exist:",
    "目录未配置": "Directory not configured",
    "槽位号无效": "Invalid slot number",
    "槽位号无效:": "Invalid slot number:",
    "序号无效": "Invalid index",
    "槽位": "Slot",
    "模组不存在": "Mod not found",
    "预设未找到": "Preset not found",
    "预设未找到或图片保存失败": "Preset not found or screenshot save failed",
    "预设名称不能为空": "Preset name cannot be empty",
    "缺少参数": "Missing parameter",
    "缺少图片数据": "Missing image data",
    "缺少文件路径": "Missing file path",
    "缺少 source_path": "Missing source_path",
    "缺少角色": "Missing character",
    "没有选择文件": "No file selected",
    "未选择文件": "No file selected",
    "文件不存在:": "File does not exist:",
    "图片未找到": "Image not found",
    "不支持的文件格式": "Unsupported file format",
    "不支持的格式:": "Unsupported format:",
    "支持 .zip, .7z, .rar)": "supports .zip, .7z, .rar)",
    "不是 .dds / 压缩包": "Not a .dds / archive",
    "解压失败，请确认安装了 7-Zip": "Extraction failed; please make sure 7-Zip is installed",
    "解压失败": "Extraction failed",
    "解析失败:": "Parsing failed:",
    "导入失败:": "Import failed:",
    "已导入": "Imported",
    "到仓库": "to vault",
    "已删除": "Deleted",
    "已重建": "Rebuilt",
    "已安装": "Installed",
    "已清理临时文件": "Temporary files cleaned",
    "已清理所有临时文件": "All temporary files cleaned",
    "截图失败：": "Capture failed:",
    "截图模块不可用：": "Capture module unavailable:",
    "皮肤安装": "Skin install",
    "皮肤目录未设置（先选 HI-METAL 皮肤根目录，里面应有角色文件夹和哈希表.txt）": "Skin folder not set (select the HI-METAL skin root containing character folders and the hash table)",
    "皮肤目录未设置": "Skin folder not set",
    "请填写皮肤根目录": "Please enter the skin root folder",
    "已自动探测到皮肤目录，点": "Skin folder auto-detected; click",
    "使用此目录": "Use This Folder",
    "即可": "to use it",
    "这个目录里没有找到角色文件夹（需要含 .dds 的子目录": "No character folders found here (need subfolders with .dds",
    "哈希表.txt）": "and hash table.txt)",
    "没有这个角色目录：": "No such character folder:",
    "没有这个角色：": "No such character:",
    "没匹配到角色（各角色皮肤不通用，需把文件放进该角色目录或先选好角色）": "No matching character (skins are character-specific; put files in the character folder or select a character first)",
    "没找到 .dds 文件": "No .dds files found",
    "没有新增文件（同名同大小视为已安装）": "No new files (same name and size considered installed)",
    "的模组内容已清空（": "'s mod contents cleared (",
    "项移入回收站），槽位保留为空槽": "items moved to Recycle Bin; slot kept empty",
    "未找到 Mods 目录": "Mods directory not found",
    "未找到游戏 Mods 目录": "Game Mods directory not found",
    "未找到 CostumeCustomizerModConfig.xml": "CostumeCustomizerModConfig.xml not found",
    "此文件类型不支持预览，请右键选择其他软件打开": "Preview not supported for this file type; right-click to open with another app",
    "此文件扩展名为": "This file extension is",
    "但不是有效的图片文件，请右键用其他软件打开": "but it is not a valid image; right-click to open with another app",
    "纹理文件，浏览器无法预览，请右键用其他软件打开": "texture file; browser cannot preview it, right-click to open with another app",
    "这是": "This is",
    "非 Windows / 导入失败": "Non-Windows / import failed",
    "张（": " images (",
    "无": "none",
}

KEYS = sorted(EN.keys(), key=len, reverse=True)
MSG_FIELDS = {"message", "msg", "error", "detail", "hint", "warning", "reason", "info"}


def tr(text):
    if not isinstance(text, str) or not any("\u4e00" <= c <= "\u9fff" for c in text):
        return text
    if text in EN:
        return EN[text]
    out = text
    for k in KEYS:
        if k in out:
            out = out.replace(k, EN[k])
    return out


def localize(obj):
    if isinstance(obj, dict):
        return {
            k: (tr(v) if k in MSG_FIELDS and isinstance(v, str) else localize(v))
            for k, v in obj.items()
        }
    if isinstance(obj, list):
        return [localize(x) for x in obj]
    return obj


def localize_json_response(resp):
    """Translate message fields of a Flask JSON response when X-Lang: en."""
    try:
        from flask import request
        if request.headers.get("X-Lang") != "en":
            return resp
        if "json" not in (resp.mimetype or ""):
            return resp
        data = resp.get_json(silent=True)
        if data is None:
            return resp
        out = json.dumps(localize(data), ensure_ascii=False)
        resp.set_data(out)
    except Exception:
        pass
    return resp


# ── Persisted UI language preference ─────────────────────────────────
# WebView2 may use a fresh profile for a PyInstaller onefile exe, so
# localStorage alone is not reliable across restarts. Store the choice in
# a small JSON file under %APPDATA% (fallback: home directory).
def _lang_file() -> Path:
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) / "DOAXVV_ModManager" if appdata else Path.home() / ".doaxvv_mod_manager"
    return base / "lang.json"


def get_lang() -> str:
    """Return persisted language ('zh' or 'en'); first run defaults to 'zh'."""
    try:
        p = _lang_file()
        if p.is_file():
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("lang") in ("zh", "en"):
                return data["lang"]
    except Exception:
        pass
    return "zh"


def set_lang(lang: str) -> str:
    """Persist language choice and return it."""
    lang = lang if lang in ("zh", "en") else "zh"
    try:
        p = _lang_file()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"lang": lang}), encoding="utf-8")
    except Exception:
        pass
    return lang

