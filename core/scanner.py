"""CC directory scanner - scans all slots and parses mod configurations.

Scans the CostumeCustomizer directory for all numeric slot folders,
parses CostumeCustomizerModConfig.xml for each installed mod, and
provides structured data via the Flask API.
"""
import hashlib
import os
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import List, Optional


def slot_folder_name(slot_num: int) -> str:
    """Convert slot number to folder name.

    Slots 1-99 are zero-padded to 2 digits (01, 02, ..., 99).
    Slots 100+ use natural string representation (100, 101, ..., 720).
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
    mod_id: str = ""
    model_types: List[str] = field(default_factory=list)
    icon_files: List[str] = field(default_factory=list)
    icon_url: str = ""  # populated when an icon file exists for this slot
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

        # Check body type subdirectories case-insensitively (fast, no walk).
        # Mod authors use inconsistent casing (Honoka, honoka, Bp, BP, ...).
        has_bp = False
        has_honoka = False
        has_marie = False
        try:
            for entry in slot_path.iterdir():
                if not entry.is_dir():
                    continue
                name_lc = entry.name.lower()
                if name_lc == "bp":
                    has_bp = True
                elif name_lc == "honoka":
                    has_honoka = True
                elif name_lc in ("marie", "marierose"):
                    has_marie = True
        except (OSError, PermissionError):
            pass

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
            # Resolve an icon URL for the left-list view. Only call
            # _find_icon_path if XML hints at one or icon.* lives in
            # the slot — avoids disk thrash for mods that ship none.
            if mod_info.icon_files or (slot_path / "icon.png").exists() or (slot_path / "Icon.png").exists():
                icon_rel = self._find_icon_path(slot_path, xml_path)
                if icon_rel:
                    mod_info.icon_url = f"/api/preview/{slot_num}?type=icon&body=common&v=1"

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
            mod_info.mod_id = (root.findtext("ModId") or root.findtext("ModID") or "").strip()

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

    def _find_icon_path(self, slot_path: Path, xml_path: Path) -> Optional[str]:
        """Find an icon file for the slot, returning relative path from cc_dir.

        Mirrors PreviewHandler._find_icon's fallback chain but inlined
        here so we can populate icon_url for the list endpoint without
        a separate handler instance.

        Returns path string like "05/icon.png" or None if no icon found.
        """
        if not slot_path.is_dir():
            return None
        slot_num_name = slot_path.name

        # 1. Parse <Item><Icon> body-specific icons
        item_icons = []
        icon_file = ""
        try:
            tree = ET.parse(xml_path)
            root = tree.getroot()
            model_config = root.find("ModelConfig")
            if model_config is not None:
                icon_file = (model_config.findtext("IconFile") or "").strip()
            for item in root.iter("Item"):
                icon_elem = item.find("Icon")
                if icon_elem is not None and icon_elem.text:
                    ip = icon_elem.text.strip()
                    if ip and ip not in item_icons:
                        item_icons.append(ip)
        except ET.ParseError:
            pass
        except Exception:
            pass

        # 2. Resolve from XML (prefer common, fallback to any Item icon)
        if icon_file:
            rel = icon_file.replace("/", os.sep).replace("\\", os.sep)
            p = slot_path / rel
            if p.exists():
                try:
                    return str(p.relative_to(self.cc_dir))
                except ValueError:
                    pass

        # 3. Try body-specific Item icons if their file exists
        for ip in item_icons:
            rel = ip.replace("/", os.sep).replace("\\", os.sep)
            p = slot_path / rel
            if p.exists():
                try:
                    return str(p.relative_to(self.cc_dir))
                except ValueError:
                    pass

        # 4. Common fallback filenames in slot root
        for name in ["icon.png", "Icon.png", "icon.jpg", "Icon.jpg", "icon.jpeg", "Icon.jpeg"]:
            p = slot_path / name
            if p.exists():
                return name  # within slot, will be served via /api/preview

        return None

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
        """Find empty slots for installation."""
        slots = self.scan()
        empty = [s.slot_num for s in slots if not s.installed and s.slot_num >= start_from]
        return empty[:count]

    def find_similar(self, mod_id: str = "", title: str = "") -> List[dict]:
        """Find installed mods that look like the same mod.

        Match priority:
          1. Exact mod_id match (most reliable)
          2. Exact title match (case-insensitive)

        Returns a list of {slot_num, title, mod_id, mod_version} dicts.
        """
        slots = self.scan()
        results = []
        mid = (mod_id or "").strip()
        t = (title or "").strip().lower()

        for s in slots:
            if not s.installed:
                continue
            # mod_id is the strongest signal
            if mid and s.mod_id and s.mod_id.strip() == mid:
                results.append({
                    "slot_num": s.slot_num,
                    "title": s.title,
                    "mod_id": s.mod_id,
                    "mod_version": s.mod_version,
                    "match": "mod_id",
                })
                continue
            # Fallback: title equality
            if t and s.title and s.title.strip().lower() == t:
                results.append({
                    "slot_num": s.slot_num,
                    "title": s.title,
                    "mod_id": s.mod_id,
                    "mod_version": s.mod_version,
                    "match": "title",
                })
        return results

    def find_duplicates(self) -> dict:
        """Find duplicate mod installations.

        Four categories of "duplicate-ness", ranked by signal strength:

        1. CONFIRMED — same normalized title, same preview MD5, AND
           the same set of file paths declared in the mod XML. The
           slots are the same mod installed twice. Red "重" badge.

        2. VARIANT (visual) — same normalized title, same preview
           MD5, BUT the XML-declared file paths differ. Modder
           shipped the same preview art for body variants (Honoka /
           Marie / Common / BP) that declare different mesh files.
           Surfaced in the popover under "变体（共享预览图）".
           No badge.

        3. POSSIBLE — same normalized title, different preview MD5s.
           Likely two genuinely different mods that happen to share
           a title (or mod updates). Surfaced in the popover under
           "可能重复" for the user to review. No badge.

        4. NO PREVIEW — same title, but at least one slot has no
           preview image. Slotted into the "variant" popover section
           with an explanatory hint. No badge.

        Returns:
            {
                "confirmed_groups": [...],
                "variant_groups": [...],      # shared preview, different files
                "possible_groups": [...],    # different previews
                "no_preview_groups": [...],  # title match, missing preview
                "confirmed_slot_count": int,
                "variant_slot_count": int,
                "possible_slot_count": int,
                "no_preview_slot_count": int,
            }
        """
        slots = self.scan()
        installed = [s for s in slots if s.installed and s.title]

        # ── 1. Group by normalized title ──
        title_clusters: dict[str, dict] = {}
        for s in installed:
            title_clean = self._normalize_title(s.title)
            if not title_clean:
                continue
            if title_clean not in title_clusters:
                title_clusters[title_clean] = {
                    "title": s.title,
                    "slots": [],
                    "slot_details": [],
                }
            tc = title_clusters[title_clean]
            tc["slots"].append(s.slot_num)
            tc["slot_details"].append({
                "slot_num": s.slot_num,
                "title": s.title,
                "mod_version": s.mod_version,
                "mod_id": getattr(s, "mod_id", ""),
                "body_subdirs": self._slot_body_key(s),
            })

        title_clusters = {
            k: v for k, v in title_clusters.items() if len(v["slots"]) >= 2
        }
        if not title_clusters:
            return self._empty_dup_response()

        # ── 2. Compute preview MD5 + XML-declared file set per slot ──
        md5_cache: dict[int, Optional[str]] = {}
        xml_paths_cache: dict[int, frozenset] = {}

        def md5_for(slot_num: int) -> Optional[str]:
            if slot_num in md5_cache:
                return md5_cache[slot_num]
            slot_path = self.get_slot_path(slot_num)
            xml_path = slot_path / "CostumeCustomizerModConfig.xml" if slot_path else None
            h = None
            if slot_path and xml_path:
                h = self._get_preview_md5(slot_path, xml_path)
            md5_cache[slot_num] = h
            return h

        def xml_paths_for(slot_num: int) -> frozenset:
            if slot_num in xml_paths_cache:
                return xml_paths_cache[slot_num]
            slot_path = self.get_slot_path(slot_num)
            if slot_path:
                xml_p = slot_path / "CostumeCustomizerModConfig.xml"
                xml_paths_cache[slot_num] = frozenset(self._extract_xml_paths(xml_p))
            else:
                xml_paths_cache[slot_num] = frozenset()
            return xml_paths_cache[slot_num]

        # ── 3. Classify each title cluster into the 4 buckets ──
        confirmed_groups = []
        variant_groups = []        # shared preview, different XML files
        possible_groups = []      # different previews
        no_preview_groups = []    # title match, no preview MD5

        for title_clean, tc in title_clusters.items():
            tc["slot_details"].sort(key=lambda x: x["slot_num"])
            tc["slots"].sort()

            slot_nums = tc["slots"]

            # Partition by preview MD5 (None buckets stay separate)
            md5_buckets: dict[Optional[str], list[int]] = {}
            for s in slot_nums:
                h = md5_for(s)
                md5_buckets.setdefault(h, []).append(s)

            # Slugs with NO preview at all → no_preview bucket
            no_preview_slots = md5_buckets.get(None, [])
            previewed_buckets = {h: ss for h, ss in md5_buckets.items() if h is not None}

            # Build CONFIRMED groups: ≥2 slots, same MD5, same XML file set
            #   (within the same MD5 bucket, group further by XML paths)
            confirmed_subs = []
            for md5_hash, slots_in_bucket in previewed_buckets.items():
                # Sub-group by XML file set
                xml_buckets: dict[frozenset, list[int]] = {}
                for s in slots_in_bucket:
                    p = xml_paths_for(s)
                    xml_buckets.setdefault(p, []).append(s)
                for paths, slots_within in xml_buckets.items():
                    if len(slots_within) >= 2:
                        confirmed_subs.append((md5_hash, paths, slots_within))

            for md5_hash, paths, slots_within in confirmed_subs:
                details = [d for d in tc["slot_details"] if d["slot_num"] in slots_within]
                confirmed_groups.append({
                    "title": tc["title"],
                    "title_clean": title_clean,
                    "slot_details": details,
                    "slots": slots_within,
                    "count": len(slots_within),
                    "preview_md5": md5_hash,
                    "xml_path_count": len(paths),
                    "reason": "预览图 MD5 + XML 声明文件完全一致",
                })

            # Build VARIANT groups: same MD5, but XML file sets differ
            #   across multiple sub-groups within one MD5 bucket
            consumed_by_confirmed: set[int] = set()
            for s in confirmed_subs:
                consumed_by_confirmed.update(s[2])

            for md5_hash, slots_in_bucket in previewed_buckets.items():
                remaining = [s for s in slots_in_bucket if s not in consumed_by_confirmed]
                if len(remaining) < 2:
                    continue
                xml_buckets: dict[frozenset, list[int]] = {}
                for s in remaining:
                    p = xml_paths_for(s)
                    xml_buckets.setdefault(p, []).append(s)
                if len(xml_buckets) >= 2:
                    # Different XML files but same preview → variant set
                    all_details = [d for d in tc["slot_details"] if d["slot_num"] in remaining]
                    variant_groups.append({
                        "title": tc["title"],
                        "title_clean": title_clean,
                        "slot_details": all_details,
                        "slots": remaining,
                        "count": len(remaining),
                        "preview_md5": md5_hash,
                        "xml_path_groups": len(xml_buckets),
                        "reason": "预览图相同但 XML 声明的网格文件不同 — 共享预览图的体型变体",
                    })

            # Build POSSIBLE groups: slots in different MD5 buckets
            #   (visually distinct previews, same title)
            if len(previewed_buckets) >= 2:
                all_previewed = [s for slots_in_bucket in previewed_buckets.values()
                                 for s in slots_in_bucket]
                all_previewed = [s for s in all_previewed if s not in consumed_by_confirmed]
                if len(all_previewed) >= 2:
                    details = [d for d in tc["slot_details"] if d["slot_num"] in all_previewed]
                    # Drop slots that landed in variant groups above
                    variant_slots = set()
                    for g in variant_groups:
                        if g["title_clean"] == title_clean:
                            variant_slots.update(g["slots"])
                    details = [d for d in details if d["slot_num"] not in variant_slots]
                    slots_left = [d["slot_num"] for d in details]
                    if len(slots_left) >= 2:
                        possible_groups.append({
                            "title": tc["title"],
                            "title_clean": title_clean,
                            "slot_details": details,
                            "slots": slots_left,
                            "count": len(slots_left),
                            "reason": "标题相同但预览图不同 — 请人工确认是否重复",
                        })

            # Build NO_PREVIEW groups: slots missing preview but matching title
            if len(no_preview_slots) >= 2:
                details = [d for d in tc["slot_details"] if d["slot_num"] in no_preview_slots]
                no_preview_groups.append({
                    "title": tc["title"],
                    "title_clean": title_clean,
                    "slot_details": details,
                    "slots": no_preview_slots,
                    "count": len(no_preview_slots),
                    "reason": "标题相同但缺少预览图 — 无法自动判定",
                })

        # Sort by count then title
        confirmed_groups.sort(key=lambda x: (-x["count"], x["title"].lower()))
        variant_groups.sort(key=lambda x: (-x["count"], x["title"].lower()))
        possible_groups.sort(key=lambda x: (-x["count"], x["title"].lower()))
        no_preview_groups.sort(key=lambda x: (-x["count"], x["title"].lower()))

        confirmed_slot_set: set[int] = set()
        for g in confirmed_groups:
            confirmed_slot_set.update(g["slots"])

        return {
            "confirmed_groups": confirmed_groups,
            "variant_groups": variant_groups,
            "possible_groups": possible_groups,
            "no_preview_groups": no_preview_groups,
            "confirmed_slot_count": len(confirmed_slot_set),
            "variant_slot_count": sum(len(g["slots"]) for g in variant_groups),
            "possible_slot_count": sum(len(g["slots"]) for g in possible_groups),
            "no_preview_slot_count": sum(len(g["slots"]) for g in no_preview_groups),
            # Legacy fields
            "real_duplicate_groups": confirmed_groups,
            "duplicates_by_files": [
                {"slots": g["slots"], "count": len(g["slots"]),
                 "title": g["title"], "file_count": g.get("xml_path_count", 0)}
                for g in confirmed_groups
            ],
            "total_real_duplicate_slots": len(confirmed_slot_set),
            "total_variant_slots": sum(len(g["slots"]) for g in variant_groups),
            "total_duplicate_slots": len(confirmed_slot_set),
            "total_duplicate_groups": (
                len(confirmed_groups) + len(variant_groups)
                + len(possible_groups) + len(no_preview_groups)
            ),
        }

    @staticmethod
    def _empty_dup_response() -> dict:
        return {
            "confirmed_groups": [],
            "variant_groups": [],
            "possible_groups": [],
            "no_preview_groups": [],
            "confirmed_slot_count": 0,
            "variant_slot_count": 0,
            "possible_slot_count": 0,
            "no_preview_slot_count": 0,
            "real_duplicate_groups": [],
            "duplicates_by_files": [],
            "total_real_duplicate_slots": 0,
            "total_variant_slots": 0,
            "total_duplicate_slots": 0,
            "total_duplicate_groups": 0,
        }

    @staticmethod
    def _normalize_title(title: str) -> str:
        """Strip body-type markers from a mod title for variant grouping.

        Removes trailing body-type tags in parentheses and common
        separators modders use to distinguish variants:
          • "(Common)" / "(Honoka)" / "(Marie)" / "(BP)" / "(Honoka Type)"
          • Trailing " - Common" / " - Honoka Type" / " | Honoka" etc.
          • Trailing whitespace and punctuation
        Returns a lowercase normalized string.
        """
        t = (title or "").strip()
        if not t:
            return ""

        # Body type markers (order matters: check longer patterns first)
        body_markers = [
            r"\(\s*honoka\s+type\s*\)",
            r"\(\s*marie\s+type\s*\)",
            r"\(\s*honoka\s*\)",
            r"\(\s*marie\s*\)",
            r"\(\s*marierose\s*\)",
            r"\(\s*common\s*\)",
            r"\(\s*bp\s*\)",
            r"\(\s*body\s*\)",
        ]

        # Iteratively strip body markers (e.g. "Mod (Honoka) (Marie)")
        for _ in range(3):
            before = t
            for marker in body_markers:
                t = re.sub(marker, "", t, flags=re.IGNORECASE)
            # Strip trailing separators left behind
            t = re.sub(r"\s*[|\-–—:]\s*$", "", t)
            t = re.sub(r"\s+\(\s*\)$", "", t)
            if t == before:
                break

        # Trailing "- Honoka Type" / "| Marie" etc. after the marker is gone
        t = re.sub(r"\s*[|\-–—]\s*(honoka|marie|marierose|common|bp)\s*(type)?\s*$",
                   "", t, flags=re.IGNORECASE)

        return t.strip().lower()

    @staticmethod
    def _slot_body_key(slot) -> str:
        """Build a body-variant fingerprint for a slot.

        Uses the actual body subdirectories that exist under the slot
        folder, plus any body marker that shows up in the mod version
        string (e.g. "1 - Honoka Type", "0.5 - Marie Type"). The
        version hint is given priority when present because that's the
        author's explicit declaration of which variant this slot is.

        Returns a sorted, lowercased comma-joined string, or 'common'
        if nothing indicates a body type.
        """
        dirs = []
        if getattr(slot, "has_bp", False):
            dirs.append("bp")
        if getattr(slot, "has_honoka", False):
            dirs.append("honoka")
        if getattr(slot, "has_marie", False):
            dirs.append("marie")

        # Honor the explicit version-string body marker first if present,
        # because the same slot folder often contains files for multiple
        # body types — the version tells us what THIS slot represents.
        ver = (getattr(slot, "mod_version", "") or "").lower()
        for body in ("honoka", "marie", "marierose", "common", "bp"):
            if re.search(r"\b" + body + r"(\s+type)?\b", ver):
                if body in ("marie", "marierose"):
                    body = "marie"
                return body

        if dirs:
            return ",".join(sorted(dirs))

        # Fall back to ModelType from XML
        mt = " ".join(getattr(slot, "model_types", [])).lower()
        if mt:
            cleaned = re.sub(r"[^a-z,]", "", mt).strip(",")
            return cleaned or "common"

        return "common"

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

    @staticmethod
    def _hash_file(path: Path, chunk_size: int = 1 << 16) -> Optional[str]:
        """Compute MD5 hash of a file, streaming in chunks.

        Returns None on any I/O error.
        """
        try:
            h = hashlib.md5()
            with open(path, "rb") as f:
                while True:
                    chunk = f.read(chunk_size)
                    if not chunk:
                        break
                    h.update(chunk)
            return h.hexdigest()
        except (OSError, PermissionError):
            return None

    def _get_preview_md5(self, slot_path: Path, xml_path: Path) -> Optional[str]:
        """Resolve the primary preview image for a slot and return its MD5.

        Uses the same priority chain as PreviewHandler._find_preview:
        1. XML <PreviewFile> for common body
        2. Common subdirectory fallbacks
        3. Generic prev.png / preview.png in slot root

        Returns the hex MD5 string or None if no preview image was
        found (or it couldn't be read).
        """
        if not slot_path.is_dir():
            return None

        preview_file = ""
        try:
            tree = ET.parse(xml_path)
            root = tree.getroot()
            model_config = root.find("ModelConfig")
            if model_config is not None:
                preview_file = (model_config.findtext("PreviewFile") or "").strip()
        except ET.ParseError:
            pass
        except Exception:
            pass

        # 1. XML-specified preview path
        if preview_file:
            rel = preview_file.replace("/", os.sep).replace("\\", os.sep)
            p = slot_path / rel
            if p.exists():
                h = self._hash_file(p)
                if h:
                    return h

        # 2. Body-specific directory fallbacks (Common/prev.png etc.)
        for sub in ("Common", "common"):
            for name in ("prev.png", "preview.png", "Prev.png", "Preview.png",
                          "prev.jpg", "preview.jpg"):
                p = slot_path / sub / name
                if p.exists():
                    h = self._hash_file(p)
                    if h:
                        return h

        # 3. Slot-root fallbacks
        for name in ("prev.png", "preview.png", "Prev.png", "Preview.png",
                      "prev.jpg", "preview.jpg"):
            p = slot_path / name
            if p.exists():
                h = self._hash_file(p)
                if h:
                    return h

        return None

    @staticmethod
    def _extract_xml_paths(xml_path: Path) -> set:
        """Extract the set of file paths declared in the mod XML.

        Catches every tag whose text content looks like a file path
        (ending in .dds / .png / .jpg / .jpeg / .ib / .vb / .tga / .bin
        / .xml). Variants of the same logical mod typically declare
        different mesh files, so this set is the canonical fingerprint
        of which core files the mod actually uses.

        Returns a set of normalized (lowercased, separator-normalized)
        path strings, or an empty set on parse error.
        """
        if not xml_path.exists():
            return set()

        file_re = re.compile(r"\.(dds|png|jpg|jpeg|ib|vb|tga|bin|xml)$", re.IGNORECASE)

        paths: set = set()
        try:
            tree = ET.parse(xml_path)
            root = tree.getroot()
            for elem in root.iter():
                text = (elem.text or "").strip()
                if not text or not file_re.search(text):
                    continue
                # Normalize separators + case for stable comparison
                norm = text.replace("/", "\\").lower()
                paths.add(norm)
        except ET.ParseError:
            pass
        except Exception:
            pass

        return paths
