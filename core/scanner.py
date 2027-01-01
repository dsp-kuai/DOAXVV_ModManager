"""CC directory scanner - scans all slots and parses mod configurations.

Scans the CostumeCustomizer directory for all numeric slot folders,
parses CostumeCustomizerModConfig.xml for each installed mod, and
provides structured data via the Flask API.
"""
import os
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import List, Optional


def slot_folder_name(slot_num: int) -> str:
    """Convert slot number to folder name.

    Slots 1-99 are zero-padded to 2 digits (01, 02, ..., 99).
    Slots 100+ use natural string representation (100, 101, ...).
    """
    if slot_num < 100:
        return f"{slot_num:02d}"
    return str(slot_num)


@dataclass
class ModInfo:
    """Metadata for a single CC mod slot."""
    slot_num: int
    slot_name: str
    installed: bool
    title: str = ""
    mod_version: str = ""
    model_types: List[str] = field(default_factory=list)
    icon_files: List[str] = field(default_factory=list)
    preview_file: str = ""
    preset_count: int = 0
    categories: List[str] = field(default_factory=list)
    max_option: int = 0
    has_bp: bool = False
    has_honoka: bool = False
    has_marie: bool = False
    file_count: int = 0
    total_size: int = 0

    def to_dict(self) -> dict:
        d = asdict(self)
        d["total_size_mb"] = round(self.total_size / (1024 * 1024), 1) if self.total_size else 0
        return d


class CCScanner:
    """Scans the CC directory and caches results."""

    def __init__(self, cc_dir: str):
        self.cc_dir = Path(cc_dir)
        self._cache: Optional[List[ModInfo]] = None
        self._cache_time: float = 0
        self._scan_duration: float = 0
        self._scan_progress: float = 0

    @property
    def scan_progress(self) -> float:
        return self._scan_progress

    def scan(self, force: bool = False) -> List[ModInfo]:
        """Scan all slots in CC directory. Results are cached for 5 minutes."""
        if self._cache and not force and (time.time() - self._cache_time < 300):
            return self._cache

        start = time.time()
        slots = []

        # Find all numeric directories
        numeric_dirs = []
        for entry in self.cc_dir.iterdir():
            if entry.is_dir() and entry.name.isdigit():
                numeric_dirs.append(entry)

        # Sort by numeric value
        numeric_dirs.sort(key=lambda p: int(p.name))
        total = len(numeric_dirs)

        for i, dir_path in enumerate(numeric_dirs):
            slot_num = int(dir_path.name)
            mod_info = self._scan_slot(dir_path, slot_num)
            slots.append(mod_info)
            self._scan_progress = (i + 1) / total

        # Slot range is derived from what the user actually has installed,
        # never a fixed 720. Empty placeholders cover gaps within 1..max_slot
        # plus a small tail of spare slots so the empty-slot filter and
        # "install to empty slot" still work for 240-slot or 1000-slot setups.
        existing = {int(p.name) for p in numeric_dirs}
        max_slot = max(existing, default=0)
        spare_tail = 20
        for n in range(1, max_slot + spare_tail + 1):
            if n in existing:
                continue
            slots.append(ModInfo(
                slot_num=n,
                slot_name=slot_folder_name(n),
                installed=False,
            ))
        slots.sort(key=lambda s: s.slot_num)

        self._cache = slots
        self._cache_time = time.time()
        self._scan_duration = time.time() - start
        self._scan_progress = 1.0
        return slots

    def _scan_slot(self, slot_path: Path, slot_num: int) -> ModInfo:
        """Scan a single slot directory (fast — no recursive file counting).

        File count and total size are calculated on demand via get_file_stats().
        """
        xml_path = slot_path / "CostumeCustomizerModConfig.xml"

        # Check body type subdirectories (fast, no walk)
        has_bp = (slot_path / "BP").is_dir()
        has_honoka = (slot_path / "Honoka").is_dir()
        has_marie = (slot_path / "Marie").is_dir()

        mod_info = ModInfo(
            slot_num=slot_num,
            slot_name=slot_path.name,
            installed=xml_path.exists(),
            has_bp=has_bp,
            has_honoka=has_honoka,
            has_marie=has_marie,
            file_count=0,
            total_size=0,
        )

        if xml_path.exists():
            self._parse_xml(xml_path, mod_info)

        return mod_info

    def get_file_stats(self, slot_num: int) -> dict:
        """Calculate file count and total size for a slot (on demand)."""
        slot_path = self.get_slot_path(slot_num)
        if not slot_path:
            return {"file_count": 0, "total_size": 0}

        file_count = 0
        total_size = 0
        try:
            for root, dirs, files in os.walk(slot_path):
                for f in files:
                    try:
                        total_size += os.path.getsize(os.path.join(root, f))
                        file_count += 1
                    except (OSError, PermissionError):
                        pass
        except (OSError, PermissionError):
            pass

        return {"file_count": file_count, "total_size": total_size}

    def _parse_xml(self, xml_path: Path, mod_info: ModInfo):
        """Parse CostumeCustomizerModConfig.xml."""
        try:
            tree = ET.parse(xml_path)
            root = tree.getroot()

            mod_info.title = (root.findtext("Title") or "").strip()
            mod_info.mod_version = (root.findtext("ModVersion") or "").strip()

            model_config = root.find("ModelConfig")
            if model_config is not None:
                mt = (model_config.findtext("ModelType") or "").strip()
                mod_info.model_types = mt.split() if mt else []

                icon = (model_config.findtext("IconFile") or "").strip()
                mod_info.icon_files = icon.split() if icon else []

                mod_info.preview_file = (model_config.findtext("PreviewFile") or "").strip()

                presets = model_config.find("Presets")
                if presets is not None:
                    preset_list = presets.findall("Preset")
                    mod_info.preset_count = len(preset_list)

                    cats = set()
                    max_opt = 0
                    for preset in preset_list:
                        for opt in preset.findall("PresetOption"):
                            cat = opt.get("Category", "")
                            o = int(opt.get("Option", "0"))
                            cats.add(cat)
                            if o > max_opt:
                                max_opt = o
                    mod_info.categories = sorted(cats)
                    mod_info.max_option = max_opt

        except ET.ParseError:
            mod_info.title = "(XML解析错误)"
        except Exception as e:
            mod_info.title = f"(解析失败: {e})"

    def get_slot(self, slot_num: int) -> Optional[ModInfo]:
        """Get info for a specific slot by number."""
        slots = self.scan()
        for s in slots:
            if s.slot_num == slot_num:
                return s
        return None

    def get_slot_path(self, slot_num: int) -> Optional[Path]:
        """Get the Path for a slot folder."""
        folder = slot_folder_name(slot_num)
        path = self.cc_dir / folder
        if path.is_dir():
            return path
        # Fallback: try both formats
        for name in [f"{slot_num:02d}", f"{slot_num:03d}", str(slot_num)]:
            p = self.cc_dir / name
            if p.is_dir():
                return p
        return None

    def get_stats(self) -> dict:
        """Get overview statistics."""
        slots = self.scan()
        total = len(slots)
        installed = sum(1 for s in slots if s.installed)
        empty = total - installed

        common = sum(1 for s in slots if s.installed)
        honoka = sum(1 for s in slots if s.has_honoka)
        marie = sum(1 for s in slots if s.has_marie)
        bp_count = sum(1 for s in slots if s.has_bp)

        # total_size not available in quick scan mode (calculated on demand per slot)
        total_size = sum(s.total_size for s in slots)

        return {
            "total_slots": total,
            "installed": installed,
            "empty": empty,
            "common_count": common,
            "honoka_count": honoka,
            "marie_count": marie,
            "bp_count": bp_count,
            "total_size_gb": round(total_size / (1024**3), 2),
            "scan_duration": round(self._scan_duration, 2),
        }

    def get_file_tree(self, slot_num: int, max_depth: int = 3) -> Optional[dict]:
        """Get file structure tree for a slot."""
        slot_path = self.get_slot_path(slot_num)
        if not slot_path:
            return None
        return self._build_tree(slot_path, slot_path, max_depth, 0)

    def _build_tree(self, path: Path, root: Path, max_depth: int, depth: int) -> dict:
        """Recursively build a file tree structure."""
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
            node["children"] = None  # Indicate truncated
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
                if child["type"] == "file":
                    dir_size += child.get("size", 0)
                else:
                    dir_size += child.get("size", 0)
        node["size"] = dir_size
        return node

    def find_empty_slots(self, count: int = 1, start_from: int = 1) -> List[int]:
        """Find empty slots for installation (unbounded by any fixed 720 cap)."""
        slots = self.scan()
        empty = [s.slot_num for s in slots if not s.installed and s.slot_num >= start_from]
        if len(empty) >= count:
            return empty[:count]
        used = {s.slot_num for s in slots if s.installed}
        n = max((s.slot_num for s in slots), default=0) + 1
        while len(empty) < count:
            if n not in used and n >= start_from and n not in empty:
                empty.append(n)
            n += 1
        return empty[:count]

    def find_duplicates(self) -> dict:
        """Find duplicate mod installations by title.

        Groups installed mods by title and returns groups with >1 slot.
        Also checks for duplicate file structures by comparing the set
        of files in each slot.

        Returns:
            {
                "duplicates_by_title": [
                    {"title": "...", "slots": [1, 5, 10], "count": 3},
                    ...
                ],
                "duplicates_by_files": [
                    {"slots": [3, 7], "file_count": 42, "count": 2},
                    ...
                ],
                "total_duplicate_groups": int,
                "total_duplicate_slots": int,
            }
        """
        slots = self.scan()
        installed = [s for s in slots if s.installed and s.title]

        # ── Group by title ──────────────────────────────────────
        title_groups: dict[str, list[int]] = {}
        for s in installed:
            title_key = s.title.strip().lower()
            if not title_key:
                continue
            if title_key not in title_groups:
                title_groups[title_key] = []
            title_groups[title_key].append({
                "slot_num": s.slot_num,
                "title": s.title,
                "mod_version": s.mod_version,
            })

        # ── Group by title, then verify by content similarity ───
        # Same title is NOT enough: many unrelated mods share a name
        # (e.g. "Asari" v1 vs v0.1 are totally different packs).
        # Cluster slots whose core content files (textures/meshes: path+size)
        # are essentially identical (Jaccard >= 0.98). Texture-resolution
        # variants or re-worked meshes fall below this and are not flagged.
        SIM_THRESHOLD = 0.98
        duplicates_by_title = []
        for title_key, entries in title_groups.items():
            if len(entries) < 2:
                continue

            fps: dict[int, frozenset] = {}
            for e in entries:
                fp = self._get_content_fingerprint(e["slot_num"])
                if fp is not None:
                    fps[e["slot_num"]] = fp

            # Union-find clustering by pairwise similarity
            parent: dict[int, int] = {e["slot_num"]: e["slot_num"] for e in entries}

            def _find(x: int) -> int:
                while parent[x] != x:
                    parent[x] = parent[parent[x]]
                    x = parent[x]
                return x

            nums = [e["slot_num"] for e in entries]
            for i in range(len(nums)):
                for j in range(i + 1, len(nums)):
                    a, b = nums[i], nums[j]
                    fa, fb = fps.get(a), fps.get(b)
                    if not fa or not fb:
                        continue
                    inter = len(fa & fb)
                    union_sz = len(fa | fb)
                    if union_sz and inter / union_sz >= SIM_THRESHOLD:
                        ra, rb = _find(a), _find(b)
                        if ra != rb:
                            parent[rb] = ra

            clusters: dict[int, list[dict]] = {}
            for e in entries:
                clusters.setdefault(_find(e["slot_num"]), []).append(e)

            ident_clusters = [v for v in clusters.values() if len(v) > 1]
            if not ident_clusters:
                # Same title but contents unrelated → not duplicates
                continue

            diff_entries = [v[0] for v in clusters.values() if len(v) == 1]

            for cluster in ident_clusters:
                record = {
                    "title": cluster[0]["title"],
                    "slots": sorted(e["slot_num"] for e in cluster),
                    "slot_details": [{**e, "identical": True} for e in sorted(cluster, key=lambda x: x["slot_num"])],
                    "count": len(cluster),
                }
                if diff_entries:
                    record["different_details"] = [
                        {**e, "identical": False} for e in sorted(diff_entries, key=lambda x: x["slot_num"])
                    ]
                duplicates_by_title.append(record)

        # Sort by count descending, then by title
        duplicates_by_title.sort(key=lambda x: (-x["count"], x["title"].lower()))

        # ── Group by file structure (deep check) ────────────────
        # Compare relative file paths between slots
        # Only check slots that share the same title to keep it fast
        duplicates_by_files = []
        checked_pairs: set[tuple[int, int]] = set()

        for group in duplicates_by_title:
            slot_list = group["slots"]
            for i in range(len(slot_list)):
                for j in range(i + 1, len(slot_list)):
                    s1, s2 = slot_list[i], slot_list[j]
                    pair_key = (min(s1, s2), max(s1, s2))
                    if pair_key in checked_pairs:
                        continue
                    checked_pairs.add(pair_key)

                    files1 = self._get_relative_file_set(s1)
                    files2 = self._get_relative_file_set(s2)

                    if files1 and files2 and files1 == files2:
                        duplicates_by_files.append({
                            "slots": [s1, s2],
                            "file_count": len(files1),
                            "count": 2,
                        })

        total_dup_slots = sum(g["count"] for g in duplicates_by_title)

        return {
            "duplicates_by_title": duplicates_by_title,
            "duplicates_by_files": duplicates_by_files,
            "total_duplicate_groups": len(duplicates_by_title),
            "total_duplicate_slots": total_dup_slots,
        }

    def _get_relative_file_set(self, slot_num: int) -> set:
        """Get a set of relative file paths for a slot (for comparison)."""
        slot_path = self.get_slot_path(slot_num)
        if not slot_path:
            return set()

        files = set()
        try:
            for root, dirs, filenames in os.walk(slot_path):
                for f in filenames:
                    full = Path(root) / f
                    try:
                        rel = full.relative_to(slot_path)
                        files.add(str(rel).lower())
                    except ValueError:
                        pass
        except (OSError, PermissionError):
            pass
        return files

    # Extensions that carry the actual outfit payload. Framework files
    # (ini/xml/buf) often differ trivially between re-packaged copies of
    # the same mod and are ignored; texture-resolution variants differ
    # in .dds size and must NOT count as duplicates.
    CONTENT_EXTS = {".dds", ".tex", ".vb"}

    def _get_content_fingerprint(self, slot_num: int) -> Optional[frozenset]:
        """Fingerprint a slot by (relative path, size) of its content files.

        Slots with near-identical fingerprints carry the same textures and
        meshes — practically the same mod. Returns None if the folder is
        missing.
        """
        slot_path = self.get_slot_path(slot_num)
        if not slot_path:
            return None

        items = []
        try:
            for root, dirs, filenames in os.walk(slot_path):
                for f in filenames:
                    full = Path(root) / f
                    if full.suffix.lower() not in self.CONTENT_EXTS:
                        continue
                    try:
                        rel = str(full.relative_to(slot_path)).lower()
                        sz = full.stat().st_size
                    except (ValueError, OSError):
                        continue
                    items.append((rel, sz))
        except (OSError, PermissionError):
            pass
        return frozenset(items) if items else None
