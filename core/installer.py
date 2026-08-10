"""CC mod installer for DOAXVV CC Mod Manager.

Handles parsing, previewing, validating, and installing mods from:
  - Archive files (.zip, .7z, .rar)
  - Folder paths

A valid CC mod contains at minimum:
  - CostumeCustomizerModConfig.xml  (mod metadata)
  - Common.ini                       (costume configuration)

Optional but common:
  - Honoka.ini / Marie.ini          (body-specific configs)
  - icon.png / prev.png             (preview images)
  - .fmt / .ib / .vb files          (3D mesh data)
  - .dds files in subfolders         (textures)
  - BP / Honoka / Marie subfolders   (body type variants)
"""
import os
import shutil
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, List, Dict
from uuid import uuid4


# ── Supported archive extensions ─────────────────────────────────
ARCHIVE_EXTS = {".zip", ".7z", ".rar"}

# ── Required files for a valid CC mod ────────────────────────────
REQUIRED_FILES = ["CostumeCustomizerModConfig.xml"]
CORE_FILES = ["Common.ini"]

# ── Common mod file patterns ─────────────────────────────────────
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}
MESH_EXTS = {".fmt", ".ib", ".vb"}
TEXTURE_EXTS = {".dds"}
CONFIG_EXTS = {".ini", ".xml"}
BUFFER_EXTS = {".buf"}


@dataclass
class ModPreview:
    """Preview data for a mod before installation."""
    source_type: str = ""          # "archive" or "folder"
    source_path: str = ""
    mod_root: str = ""             # Path to the directory containing the mod
    temp_id: str = ""              # ID for temp extraction (archives only)

    # Metadata from XML
    title: str = ""
    mod_version: str = ""
    mod_id: str = ""               # Unique mod ID (if present in XML)
    model_types: List[str] = field(default_factory=list)
    preset_count: int = 0
    categories: List[str] = field(default_factory=list)
    max_option: int = 0

    # File info
    file_count: int = 0
    total_size: int = 0
    file_tree: dict = field(default_factory=dict)

    # Preview images (relative paths from mod_root)
    icon_file: str = ""
    preview_file: str = ""
    all_images: List[dict] = field(default_factory=list)

    # Body type support
    has_bp: bool = False
    has_honoka: bool = False
    has_marie: bool = False

    # Validation
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    is_valid: bool = False

    # File breakdown
    mesh_count: int = 0
    texture_count: int = 0
    config_count: int = 0
    buffer_count: int = 0

    # File fingerprint (list of {rel_path, size} for fast comparison)
    file_fingerprint: List[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        d = {
            "source_type": self.source_type,
            "source_path": self.source_path,
            "mod_root": self.mod_root,
            "temp_id": self.temp_id,
            "title": self.title,
            "mod_version": self.mod_version,
            "mod_id": self.mod_id,
            "model_types": self.model_types,
            "preset_count": self.preset_count,
            "categories": self.categories,
            "max_option": self.max_option,
            "file_count": self.file_count,
            "total_size": self.total_size,
            "total_size_mb": round(self.total_size / (1024 * 1024), 1) if self.total_size else 0,
            "file_tree": self.file_tree,
            "icon_file": self.icon_file,
            "preview_file": self.preview_file,
            "all_images": self.all_images,
            "has_bp": self.has_bp,
            "has_honoka": self.has_honoka,
            "has_marie": self.has_marie,
            "errors": self.errors,
            "warnings": self.warnings,
            "is_valid": self.is_valid,
            "mesh_count": self.mesh_count,
            "texture_count": self.texture_count,
            "config_count": self.config_count,
            "buffer_count": self.buffer_count,
            "file_fingerprint": self.file_fingerprint,
        }
        return d


class ModInstaller:
    """Handles mod installation from archives and folders."""

    def __init__(self, cc_dir: str):
        self.cc_dir = Path(cc_dir) if cc_dir else None
        self.temp_base = Path(tempfile.gettempdir()) / "doaxvv_installer"
        self.temp_base.mkdir(parents=True, exist_ok=True)
        self._previews: Dict[str, ModPreview] = {}  # temp_id -> ModPreview

    # ── Archive extraction ───────────────────────────────────────

    def _extract_archive(self, archive_path: Path, dest: Path) -> bool:
        """Extract an archive to a destination directory.

        Supports .zip (built-in), .7z and .rar (via 7z.exe or py7zr).
        """
        ext = archive_path.suffix.lower()

        if ext == ".zip":
            return self._extract_zip(archive_path, dest)
        elif ext == ".7z":
            return self._extract_7z(archive_path, dest)
        elif ext == ".rar":
            return self._extract_rar(archive_path, dest)
        else:
            return False

    def _extract_zip(self, archive_path: Path, dest: Path) -> bool:
        """Extract .zip using built-in zipfile."""
        try:
            with zipfile.ZipFile(str(archive_path), "r") as zf:
                zf.extractall(str(dest))
            return True
        except Exception:
            return False

    def _extract_7z(self, archive_path: Path, dest: Path) -> bool:
        """Extract .7z using py7zr or 7z.exe."""
        # Try py7zr first
        try:
            import py7zr
            with py7zr.SevenZipFile(str(archive_path), mode="r") as sz:
                sz.extractall(str(dest))
            return True
        except ImportError:
            pass
        except Exception:
            pass

        # Fallback: 7z.exe
        return self._extract_with_7z_exe(archive_path, dest)

    def _extract_rar(self, archive_path: Path, dest: Path) -> bool:
        """Extract .rar using rarfile or unrar.exe."""
        # Try rarfile
        try:
            import rarfile
            rarfile.UNRAR_TOOL = self._find_unrar()
            with rarfile.RarFile(str(archive_path)) as rf:
                rf.extractall(str(dest))
            return True
        except ImportError:
            pass
        except Exception:
            pass

        # Fallback: 7z.exe (can handle .rar)
        return self._extract_with_7z_exe(archive_path, dest)

    def _extract_with_7z_exe(self, archive_path: Path, dest: Path) -> bool:
        """Extract using 7z.exe command line."""
        import subprocess
        exe = self._find_7z()
        if not exe:
            return False
        try:
            result = subprocess.run(
                [exe, "x", str(archive_path), f"-o{dest}", "-y"],
                capture_output=True, text=True, timeout=120,
                creationflags=0x08000000  # CREATE_NO_WINDOW
            )
            return result.returncode == 0
        except Exception:
            return False

    def _find_7z(self) -> Optional[str]:
        """Find 7z.exe on the system."""
        candidates = [
            r"C:\Program Files\7-Zip\7z.exe",
            r"C:\Program Files (x86)\7-Zip\7z.exe",
            r"C:\7-Zip\7z.exe",
        ]
        for c in candidates:
            if Path(c).exists():
                return c
        # Try PATH
        import shutil as sh
        return sh.which("7z") or sh.which("7z.exe")

    def _find_unrar(self) -> Optional[str]:
        """Find unrar.exe on the system."""
        candidates = [
            r"C:\Program Files\WinRAR\UnRAR.exe",
            r"C:\Program Files (x86)\WinRAR\UnRAR.exe",
            r"C:\Program Files\7-Zip\7z.exe",  # 7z can also extract rar
        ]
        for c in candidates:
            if Path(c).exists():
                return c
        return None

    # ── Mod root detection ───────────────────────────────────────

    def _find_mod_root(self, base: Path) -> Optional[Path]:
        """Find the directory containing CostumeCustomizerModConfig.xml.

        Searches recursively up to 3 levels deep.
        """
        # Check root level
        if (base / "CostumeCustomizerModConfig.xml").exists():
            return base

        # Search subdirectories (up to 3 levels)
        for depth in range(1, 4):
            for entry in base.rglob("CostumeCustomizerModConfig.xml"):
                # Make sure it's not too deep
                rel = entry.relative_to(base)
                if len(rel.parts) <= depth:
                    return entry.parent

        return None

    # ── Preview ──────────────────────────────────────────────────

    def preview_archive(self, archive_path: str) -> dict:
        """Preview a mod from an archive file.

        Extracts to temp dir, analyzes, and returns preview data.
        The temp dir is kept until install or cleanup.
        """
        src = Path(archive_path)
        if not src.exists():
            return {"error": f"文件不存在: {archive_path}"}

        ext = src.suffix.lower()
        if ext not in ARCHIVE_EXTS:
            return {"error": f"不支持的文件格式: {ext} (支持 .zip, .7z, .rar)"}

        # Create temp dir for extraction
        temp_id = str(uuid4())[:8]
        temp_dir = self.temp_base / temp_id
        temp_dir.mkdir(parents=True, exist_ok=True)

        # Extract
        if not self._extract_archive(src, temp_dir):
            # Cleanup on failure
            shutil.rmtree(str(temp_dir), ignore_errors=True)
            return {"error": f"解压失败: {archive_path}。请确保已安装 7-Zip 或 py7zr。"}

        # Find mod root
        mod_root = self._find_mod_root(temp_dir)
        if not mod_root:
            shutil.rmtree(str(temp_dir), ignore_errors=True)
            return {"error": "未找到 CostumeCustomizerModConfig.xml，不是有效的 CC 模组"}

        # Build preview
        preview = self._build_preview(mod_root, "archive", str(src))
        preview.temp_id = temp_id
        self._previews[temp_id] = preview

        return preview.to_dict()

    def preview_folder(self, folder_path: str) -> dict:
        """Preview a mod from a folder path."""
        src = Path(folder_path)
        if not src.exists():
            return {"error": f"文件夹不存在: {folder_path}"}
        if not src.is_dir():
            return {"error": f"路径不是文件夹: {folder_path}"}

        # Find mod root
        mod_root = self._find_mod_root(src)
        if not mod_root:
            return {"error": "未找到 CostumeCustomizerModConfig.xml，不是有效的 CC 模组"}

        # Build preview
        preview = self._build_preview(mod_root, "folder", str(src))
        self._previews[preview.temp_id] = preview

        return preview.to_dict()

    # ── Batch installation ───────────────────────────────────────

    def scan_folder_for_archives(self, folder_path: str) -> List[dict]:
        """Scan a folder for mod archive files.

        Returns a list of {path, name, size, valid, error?} entries.
        Does not extract — only enumerates files.
        """
        folder = Path(folder_path)
        if not folder.exists() or not folder.is_dir():
            return []

        results = []
        # Recurse one level deep (avoid deep scans)
        for entry in folder.iterdir():
            if entry.is_file() and entry.suffix.lower() in ARCHIVE_EXTS:
                results.append({
                    "path": str(entry),
                    "name": entry.name,
                    "size": entry.stat().st_size,
                })
        # Sort by name
        results.sort(key=lambda r: r["name"].lower())
        return results

    def batch_extract(self, archive_paths: List[str]) -> List[dict]:
        """Extract multiple archives and build previews.

        Returns a list of preview dicts (one per input archive, in order).
        Invalid archives get an `error` key.
        """
        results = []
        for path_str in archive_paths:
            path = Path(path_str)
            if not path.exists():
                results.append({"source_path": path_str, "error": "文件不存在"})
                continue
            ext = path.suffix.lower()
            if ext not in ARCHIVE_EXTS:
                results.append({
                    "source_path": path_str,
                    "name": path.name,
                    "error": f"不支持的格式: {ext}",
                })
                continue

            temp_id = str(uuid4())[:8]
            temp_dir = self.temp_base / temp_id
            temp_dir.mkdir(parents=True, exist_ok=True)

            if not self._extract_archive(path, temp_dir):
                shutil.rmtree(str(temp_dir), ignore_errors=True)
                results.append({
                    "source_path": path_str,
                    "name": path.name,
                    "error": "解压失败 (请确保已安装 7-Zip 或 py7zr)",
                })
                continue

            mod_root = self._find_mod_root(temp_dir)
            if not mod_root:
                shutil.rmtree(str(temp_dir), ignore_errors=True)
                results.append({
                    "source_path": path_str,
                    "name": path.name,
                    "error": "未找到 CostumeCustomizerModConfig.xml",
                })
                continue

            preview = self._build_preview(mod_root, "archive", str(path))
            preview.temp_id = temp_id
            self._previews[temp_id] = preview
            results.append(preview.to_dict())

        return results

    def _build_preview(self, mod_root: Path, source_type: str, source_path: str) -> ModPreview:
        """Build a ModPreview from a mod root directory."""
        preview = ModPreview(
            source_type=source_type,
            source_path=source_path,
            mod_root=str(mod_root),
            temp_id=str(uuid4())[:8],
        )

        # Parse XML
        xml_path = mod_root / "CostumeCustomizerModConfig.xml"
        if xml_path.exists():
            self._parse_xml(xml_path, preview)

        # Scan files
        self._scan_files(mod_root, preview)

        # Build file tree
        preview.file_tree = self._build_tree(mod_root, mod_root, max_depth=3, depth=0)

        # Check body type support
        preview.has_bp = (mod_root / "BP").is_dir()
        preview.has_honoka = (mod_root / "Honoka").is_dir()
        preview.has_marie = (mod_root / "Marie").is_dir()

        # Validate
        self._validate(mod_root, preview)

        return preview

    def _parse_xml(self, xml_path: Path, preview: ModPreview):
        """Parse CostumeCustomizerModConfig.xml."""
        try:
            tree = ET.parse(xml_path)
            root = tree.getroot()

            preview.title = (root.findtext("Title") or "").strip()
            preview.mod_version = (root.findtext("ModVersion") or "").strip()
            # ModId is optional and not present in all mods. Falls back
            # to title for fuzzy matching if absent.
            preview.mod_id = (root.findtext("ModId") or root.findtext("ModID") or "").strip()

            model_config = root.find("ModelConfig")
            if model_config is not None:
                mt = (model_config.findtext("ModelType") or "").strip()
                preview.model_types = mt.split() if mt else []

                icon = (model_config.findtext("IconFile") or "").strip()
                preview.icon_file = icon

                preview.preview_file = (model_config.findtext("PreviewFile") or "").strip()

                presets = model_config.find("Presets")
                if presets is not None:
                    preset_list = presets.findall("Preset")
                    preview.preset_count = len(preset_list)

                    cats = set()
                    max_opt = 0
                    for preset in preset_list:
                        for opt in preset.findall("PresetOption"):
                            cat = opt.get("Category", "")
                            o = int(opt.get("Option", "0"))
                            cats.add(cat)
                            if o > max_opt:
                                max_opt = o
                    preview.categories = sorted(cats)
                    preview.max_option = max_opt

        except ET.ParseError:
            preview.errors.append("CostumeCustomizerModConfig.xml 格式错误 (XML 解析失败)")
        except Exception as e:
            preview.errors.append(f"XML 解析异常: {e}")

    def _scan_files(self, mod_root: Path, preview: ModPreview):
        """Scan all files in the mod root."""
        preview.file_count = 0
        preview.total_size = 0
        preview.mesh_count = 0
        preview.texture_count = 0
        preview.config_count = 0
        preview.buffer_count = 0
        preview.all_images = []

        try:
            for root, dirs, files in os.walk(mod_root):
                for f in files:
                    full = Path(root) / f
                    try:
                        size = full.stat().st_size
                    except (OSError, PermissionError):
                        size = 0

                    preview.file_count += 1
                    preview.total_size += size

                    ext = Path(f).suffix.lower()
                    rel_path = str(full.relative_to(mod_root))

                    if ext in MESH_EXTS:
                        preview.mesh_count += 1
                    elif ext in TEXTURE_EXTS:
                        preview.texture_count += 1
                    elif ext in CONFIG_EXTS:
                        preview.config_count += 1
                    elif ext in BUFFER_EXTS:
                        preview.buffer_count += 1
                    elif ext in IMAGE_EXTS:
                        preview.all_images.append({
                            "path": rel_path,
                            "name": f,
                            "size": size,
                            "size_kb": round(size / 1024, 0),
                        })

                    # Add to fingerprint for duplicate detection
                    preview.file_fingerprint.append({
                        "path": rel_path,
                        "size": size,
                    })

        except (OSError, PermissionError) as e:
            preview.warnings.append(f"文件扫描部分失败: {e}")

    def _build_tree(self, path: Path, root: Path, max_depth: int, depth: int) -> dict:
        """Build a file tree structure (same format as scanner)."""
        node = {
            "name": path.name,
            "path": str(path.relative_to(root)) if path != root else ".",
            "type": "dir" if path.is_dir() else "file",
            "size": 0,
            "children": [],
        }

        if path.is_file():
            try:
                node["size"] = path.stat().st_size
            except (OSError, PermissionError):
                pass
            return node

        if depth >= max_depth:
            node["children"] = None
            return node

        try:
            entries = sorted(path.iterdir(), key=lambda x: (x.is_file(), x.name.lower()))
        except (OSError, PermissionError):
            return node

        dir_size = 0
        for entry in entries:
            child = self._build_tree(entry, root, max_depth, depth + 1)
            if child:
                node["children"].append(child)
                dir_size += child.get("size", 0)
        node["size"] = dir_size
        return node

    def _validate(self, mod_root: Path, preview: ModPreview):
        """Validate the mod and populate errors/warnings."""
        # Check required files
        for req in REQUIRED_FILES:
            if not (mod_root / req).exists():
                preview.errors.append(f"缺少必需文件: {req}")

        # Check core files
        has_ini = False
        for ini in ["Common.ini", "Honoka.ini", "Marie.ini"]:
            if (mod_root / ini).exists():
                has_ini = True
                break
        if not has_ini:
            preview.warnings.append("未找到 Common.ini/Honoka.ini/Marie.ini 配置文件")

        # Check preview images
        if not preview.icon_file and not (mod_root / "icon.png").exists():
            preview.warnings.append("缺少 icon.png 预览图标")
        if not preview.preview_file and not (mod_root / "prev.png").exists():
            preview.warnings.append("缺少 prev.png 预览图")

        # Check for mesh files
        if preview.mesh_count == 0:
            preview.warnings.append("未找到 3D 网格文件 (.fmt/.ib/.vb)")

        # Check for texture files
        if preview.texture_count == 0:
            preview.warnings.append("未找到纹理文件 (.dds)")

        # Size warning (> 500MB)
        if preview.total_size > 500 * 1024 * 1024:
            preview.warnings.append(
                f"模组体积较大 ({preview.total_size / (1024*1024):.0f}MB)，安装可能需要较长时间"
            )

        # Check for suspicious files
        suspicious_exts = {".exe", ".bat", ".cmd", ".ps1", ".dll", ".sys"}
        for root, dirs, files in os.walk(mod_root):
            for f in files:
                if Path(f).suffix.lower() in suspicious_exts:
                    preview.errors.append(f"发现可疑可执行文件: {f}")
                    break

        # Set validity
        preview.is_valid = len(preview.errors) == 0

    # ── Install ──────────────────────────────────────────────────

    def install(self, source_path: str, slot_num: int, replace: bool = False,
                backup: bool = True) -> dict:
        """Install a mod to a specific slot.

        Args:
            source_path: Path to the mod root directory (or temp extraction dir)
            slot_num: Target slot number (1-720)
            replace: If True, replace existing mod in the slot
            backup: If True, backup existing mod before replacing

        Returns:
            {success, message, slot_num, backup_path, ...}
        """
        if not self.cc_dir:
            return {"success": False, "message": "CC 目录未配置"}

        src = Path(source_path)
        if not src.exists() or not src.is_dir():
            return {"success": False, "message": f"源路径无效: {source_path}"}

        # Verify mod root
        mod_root = self._find_mod_root(src)
        if not mod_root:
            return {"success": False, "message": "未找到 CostumeCustomizerModConfig.xml"}

        # Get slot path
        from core.scanner import slot_folder_name
        slot_folder = slot_folder_name(slot_num)
        slot_path = self.cc_dir / slot_folder

        # Check if slot is occupied
        slot_occupied = slot_path.exists() and (slot_path / "CostumeCustomizerModConfig.xml").exists()

        if slot_occupied and not replace:
            # Get current mod info
            current_title = ""
            try:
                tree = ET.parse(slot_path / "CostumeCustomizerModConfig.xml")
                current_title = (tree.getroot().findtext("Title") or "").strip()
            except Exception:
                pass

            return {
                "success": False,
                "needs_confirm": True,
                "message": f"槽位 #{slot_num} 已安装模组: {current_title or '未知'}",
                "current_title": current_title,
                "slot_num": slot_num,
            }

        # Backup if occupied
        backup_path = None
        if slot_occupied and backup:
            backup_path = slot_path.with_suffix(f".slot{slot_num}.bak")
            if backup_path.exists():
                shutil.rmtree(str(backup_path), ignore_errors=True)
            try:
                shutil.copytree(str(slot_path), str(backup_path))
            except Exception as e:
                return {"success": False, "message": f"备份失败: {e}"}

        # Clear slot
        if slot_path.exists():
            try:
                shutil.rmtree(str(slot_path))
            except Exception as e:
                return {"success": False, "message": f"清除旧文件失败: {e}"}

        # Create slot directory
        slot_path.mkdir(parents=True, exist_ok=True)

        # Copy mod files
        try:
            self._copy_mod(mod_root, slot_path)
        except Exception as e:
            # Restore backup if copy failed
            if backup_path and backup_path.exists():
                shutil.rmtree(str(slot_path), ignore_errors=True)
                shutil.copytree(str(backup_path), str(slot_path))
            return {"success": False, "message": f"安装失败: {e}"}

        # Verify installation
        if not (slot_path / "CostumeCustomizerModConfig.xml").exists():
            # Restore backup
            if backup_path and backup_path.exists():
                shutil.rmtree(str(slot_path), ignore_errors=True)
                shutil.copytree(str(backup_path), str(slot_path))
            return {"success": False, "message": "安装验证失败: CostumeCustomizerModConfig.xml 未找到"}

        # Get installed mod info
        installed_title = ""
        try:
            tree = ET.parse(slot_path / "CostumeCustomizerModConfig.xml")
            installed_title = (tree.getroot().findtext("Title") or "").strip()
        except Exception:
            pass

        # Count files
        file_count = 0
        total_size = 0
        for root, dirs, files in os.walk(slot_path):
            for f in files:
                try:
                    total_size += os.path.getsize(os.path.join(root, f))
                    file_count += 1
                except (OSError, PermissionError):
                    pass

        return {
            "success": True,
            "message": f"成功安装到槽位 #{slot_num}: {installed_title or '未知模组'}",
            "slot_num": slot_num,
            "title": installed_title,
            "file_count": file_count,
            "total_size_mb": round(total_size / (1024 * 1024), 1),
            "backup_path": str(backup_path) if backup_path else None,
            "replaced": slot_occupied,
        }

    def _copy_mod(self, src: Path, dest: Path):
        """Copy mod files from source to destination, preserving structure."""
        for item in src.iterdir():
            target = dest / item.name
            if item.is_dir():
                shutil.copytree(str(item), str(target), dirs_exist_ok=True)
            else:
                shutil.copy2(str(item), str(target))

    # ── Preview image access ─────────────────────────────────────

    def get_preview_image(self, temp_id: str, image_path: str) -> Optional[Path]:
        """Get the full path to a preview image from a temp extraction."""
        preview = self._previews.get(temp_id)
        if not preview:
            return None

        mod_root = Path(preview.mod_root)
        img_path = mod_root / image_path

        if img_path.exists() and img_path.is_file():
            ext = img_path.suffix.lower()
            if ext in IMAGE_EXTS:
                return img_path

        return None

    # ── Slot management ──────────────────────────────────────────

    def find_empty_slots(self, scanner, count: int = 5) -> list:
        """Find empty slots using the scanner."""
        if scanner:
            return scanner.find_empty_slots(count)
        return []

    def get_slot_info(self, scanner, slot_num: int) -> dict:
        """Get info about a slot (occupied or not)."""
        if not scanner:
            return {"occupied": False}

        mod = scanner.get_slot(slot_num)
        if mod and mod.installed:
            return {
                "occupied": True,
                "title": mod.title,
                "mod_version": mod.mod_version,
                "has_bp": mod.has_bp,
                "has_honoka": mod.has_honoka,
                "has_marie": mod.has_marie,
            }
        return {"occupied": False}

    # ── Duplicate / conflict detection ────────────────────────────

    def compare_with_slot(self, temp_id: str, slot_num: int) -> dict:
        """Compare a queued mod (from preview) with an installed slot.

        Returns a diff dict:
            {
              "same_file_count": int,
              "same_size_bytes": int,
              "new_files": [{path, size}, ...],   # in new but not in old
              "missing_files": [{path, size}, ...], # in old but not in new
              "size_changed": [{path, old_size, new_size}, ...],
              "identical": bool,                   # True if 100% match (size-only)
            }
        Also returns "preview" with basic metadata of both sides.
        """
        preview = self._previews.get(temp_id)
        if not preview:
            return {"error": "预览已失效，请重新选择模组"}

        from core.scanner import slot_folder_name
        slot_folder = slot_folder_name(slot_num)
        slot_path = self.cc_dir / slot_folder
        if not slot_path.exists() or not (slot_path / "CostumeCustomizerModConfig.xml").exists():
            return {"error": f"槽位 #{slot_num} 当前未安装模组"}

        # Build fingerprint of the installed slot
        installed_fp = []
        installed_title = ""
        installed_version = ""
        try:
            for root, _dirs, files in os.walk(slot_path):
                for f in files:
                    full = Path(root) / f
                    try:
                        sz = full.stat().st_size
                    except OSError:
                        sz = 0
                    rel = str(full.relative_to(slot_path))
                    installed_fp.append({"path": rel, "size": sz})

            # Parse installed XML for title
            tree = ET.parse(slot_path / "CostumeCustomizerModConfig.xml")
            root = tree.getroot()
            installed_title = (root.findtext("Title") or "").strip()
            installed_version = (root.findtext("ModVersion") or "").strip()
        except Exception as e:
            return {"error": f"读取已安装模组失败: {e}"}

        # Build maps keyed by path
        new_map = {fp["path"]: fp["size"] for fp in preview.file_fingerprint}
        old_map = {fp["path"]: fp["size"] for fp in installed_fp}

        new_files = []
        missing_files = []
        size_changed = []
        same_bytes = 0
        same_count = 0

        all_paths = set(new_map.keys()) | set(old_map.keys())
        for p in all_paths:
            n = new_map.get(p)
            o = old_map.get(p)
            if n is None:
                missing_files.append({"path": p, "size": o})
            elif o is None:
                new_files.append({"path": p, "size": n})
            elif n == o:
                same_count += 1
                same_bytes += n
            else:
                size_changed.append({"path": p, "old_size": o, "new_size": n})

        identical = (len(new_files) == 0 and len(missing_files) == 0 and len(size_changed) == 0)

        # Sort each list for stable display
        new_files.sort(key=lambda x: x["path"].lower())
        missing_files.sort(key=lambda x: x["path"].lower())
        size_changed.sort(key=lambda x: x["path"].lower())

        return {
            "new_preview": {
                "title": preview.title,
                "mod_id": preview.mod_id,
                "mod_version": preview.mod_version,
                "file_count": preview.file_count,
                "total_size": preview.total_size,
            },
            "installed": {
                "slot_num": slot_num,
                "title": installed_title,
                "mod_version": installed_version,
                "file_count": len(installed_fp),
                "total_size": sum(fp["size"] for fp in installed_fp),
            },
            "same_file_count": same_count,
            "same_size_bytes": same_bytes,
            "new_files": new_files[:200],         # cap to keep payload small
            "missing_files": missing_files[:200],
            "size_changed": size_changed[:200],
            "new_files_truncated": len(new_files) > 200,
            "missing_files_truncated": len(missing_files) > 200,
            "size_changed_truncated": len(size_changed) > 200,
            "identical": identical,
        }

    # ── Cleanup ──────────────────────────────────────────────────

    def cleanup_temp(self, temp_id: str):
        """Clean up temp extraction directory."""
        preview = self._previews.get(temp_id)
        if preview and preview.source_type == "archive":
            temp_dir = self.temp_base / temp_id
            if temp_dir.exists():
                shutil.rmtree(str(temp_dir), ignore_errors=True)
        self._previews.pop(temp_id, None)

    def cleanup_all_temp(self):
        """Clean up all temp directories."""
        if self.temp_base.exists():
            shutil.rmtree(str(self.temp_base), ignore_errors=True)
            self.temp_base.mkdir(parents=True, exist_ok=True)
        self._previews.clear()
