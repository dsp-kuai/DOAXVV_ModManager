"""Mods 目录树管理 —— 移植 VV_ModManager v1.4 的核心能力。

三条能力（对应反编译分析报告第 2/3/4 节）：

1. **目录树**：扫描 <游戏根>/Mods 下所有「含 .ini」的模组文件夹与独立 .ini，
   按层级组成树。CostumeCustomizer 与备份目录（_id/_zip）不在本模块范围，
   槽位管理走原来的 720 槽视图。

2. **启用 / 关闭**：给文件夹或 ini 加 / 去 ``DISABLED `` 前缀（纯改名）。
   3Dmigoto 按 d3dx.ini 的路径加载 ini，改名后路径失效 → 游戏不加载该模组，
   内容不动、不额外占空间，是最轻量的开关。

3. **hash 冲突检测**：解析每个 ini 的 ``hash = xxxxxxxx``，同一个 hash 出现在
   两个不同模组 → 二者争抢同一张贴图/网格，后加载的会顶掉先加载的。
   本模块**只标记，绝不删除**，保留哪个由人决定。
"""
import os
import re
import time
from pathlib import Path
from typing import Dict, List, Optional

DISABLED_PREFIX = "DISABLED "
# 只在 Mods 根层/任意层跳过的目录名（小写比较）
SKIP_DIR_NAMES = {"costumecustomizer", "ccmod", "_id", "_zip", "modmanager_trash"}
# 冲突检测额外跳过：泳装替换包内部每个变体都共用同一批 hash，本身就只加载一个，
# 不是真正的冲突（VV_ModManager 同样跳过）。
CONFLICT_SKIP_NAMES = {"swimsuitswapper"}
MAX_DEPTH = 6
MAX_CONFLICT_GROUPS = 200

# hash = 1a2b3c4d / hash=1a2b3c4d（6~16 位十六进制，兼容部分 mod 的短 hash）
_HASH_RE = re.compile(r"(?im)^[ \t]*hash[ \t]*=[ \t]*([0-9a-f]{6,16})")
# 去掉名字里的 DISABLED 前缀：DISABLED / disabled_ / Disabled- 等
_DISABLED_RE = re.compile(r"^disabled[\s._\-]*", re.IGNORECASE)


def is_disabled_name(name: str) -> bool:
    """名字是否带关闭前缀（大小写不敏感）。"""
    return bool(_DISABLED_RE.match(name or ""))


def strip_disabled(name: str) -> str:
    """去掉关闭前缀，返回原始名字（去掉后为空则回退原名）。"""
    stripped = _DISABLED_RE.sub("", name or "", count=1).strip()
    return stripped or name


def _unique(path: Path) -> Path:
    """目标已存在时生成 "名字 (2)"、"名字 (3)" ……"""
    if not path.exists():
        return path
    stem = path.name
    for i in range(2, 100):
        cand = path.with_name(f"{stem} ({i})")
        if not cand.exists():
            return cand
    return path.with_name(f"{stem} ({int(time.time())})")


class ModTreeManager:
    """管理 <游戏>/Mods 目录树：扫描、开关、冲突检测。"""

    def __init__(self, mods_root: str):
        self.root = Path(mods_root) if mods_root else None
        self._cache: Optional[Dict] = None
        self._cache_time: float = 0.0

    # ── 基础 ─────────────────────────────────────────────────────
    def valid(self) -> bool:
        return bool(self.root) and self.root.is_dir()

    def _resolve(self, rel: str) -> Optional[Path]:
        """把相对路径安全地解析到 root 之内，拒绝越界。"""
        if not rel or not self.valid():
            return None
        norm = rel.replace("\\", "/").strip("/")
        if not norm or norm in (".", ".."):
            return None
        p = (self.root / norm)
        try:
            p.resolve().relative_to(self.root.resolve())
        except (ValueError, OSError):
            return None
        return p if p.exists() else None

    def _contains_cc(self, path: Path, depth: int = 3) -> bool:
        """目录内是否包含 CostumeCustomizer —— 开关它会把 720 槽一起关掉。"""
        if not path.is_dir():
            return False
        try:
            for entry in path.iterdir():
                if not entry.is_dir():
                    continue
                if entry.name.lower() == "costumecustomizer":
                    return True
                if depth > 1 and self._contains_cc(entry, depth - 1):
                    return True
        except OSError:
            pass
        return False

    # ── 树扫描 ───────────────────────────────────────────────────
    def scan(self, force: bool = False) -> Dict:
        if not force and self._cache and (time.time() - self._cache_time < 60):
            return self._cache

        start = time.time()
        tree: List[Dict] = []
        if self.valid():
            tree = self._build_dir(self.root, "", 0, True, True)

        flat = list(self._iter_nodes(tree))
        mod_nodes = [n for n in flat if n["ini_count"] > 0]
        summary = {
            "mods": len(mod_nodes),
            "enabled": sum(1 for n in mod_nodes if n["enabled"] and n["ini_enabled"] > 0),
            "disabled": sum(1 for n in mod_nodes if not n["enabled"] or n["ini_enabled"] == 0),
            "ini_files": sum(n["ini_count"] for n in mod_nodes),
            "root": str(self.root or ""),
        }
        result = {
            "valid": self.valid(),
            "tree": tree,
            "summary": summary,
            "scan_duration": round(time.time() - start, 2),
        }
        self._cache = result
        self._cache_time = time.time()
        return result

    def _build_dir(self, path: Path, rel: str, depth: int, parent_enabled: bool,
                   emit_files: bool = False) -> List[Dict]:
        """返回该层下的节点列表（目录节点 + 独立 ini 文件节点）。"""
        try:
            entries = list(path.iterdir())
        except OSError:
            return []

        dirs, files = [], []
        for e in entries:
            name = e.name
            if name.startswith("."):
                continue
            try:
                if e.is_dir():
                    if name.lower() in SKIP_DIR_NAMES:
                        continue
                    dirs.append(e)
                elif e.is_file() and e.suffix.lower() == ".ini":
                    files.append(e)
            except OSError:
                continue

        dirs.sort(key=lambda p: p.name.lower())
        files.sort(key=lambda p: p.name.lower())

        nodes: List[Dict] = []

        # 独立 ini：只有 Mods 根层的 .ini 才算独立模组；子目录里的 ini
        # 属于该目录这个模组，在详情面板里单独开关，不重复计入树节点。
        for f in (files if emit_files else []):
            frel = f"{rel}/{f.name}" if rel else f.name
            disabled = is_disabled_name(f.name)
            nodes.append({
                "rel": frel,
                "name": f.name,
                "kind": "file",
                "depth": depth,
                "disabled": disabled,
                "enabled": parent_enabled and not disabled,
                "ini_count": 1,
                "ini_enabled": 0 if (disabled or not parent_enabled) else 1,
                "hash_count": 0,
                "children": [],
            })

        for d in dirs:
            drel = f"{rel}/{d.name}" if rel else d.name
            disabled = is_disabled_name(d.name)
            enabled = parent_enabled and not disabled

            inis = []
            try:
                inis = [c for c in d.iterdir() if c.is_file() and c.suffix.lower() == ".ini"]
            except OSError:
                pass
            ini_count = len(inis)
            ini_enabled = 0
            if enabled:
                ini_enabled = sum(1 for c in inis if not is_disabled_name(c.name))

            children: List[Dict] = []
            if depth + 1 <= MAX_DEPTH:
                children = self._build_dir(d, drel, depth + 1, enabled, False)

            node = {
                "rel": drel,
                "name": d.name,
                "kind": "dir",
                "depth": depth,
                "disabled": disabled,
                "enabled": enabled,
                "ini_count": ini_count,
                "ini_enabled": ini_enabled,
                "hash_count": 0,
                "children": children,
            }
            # 纯分组目录（无 ini 且有子节点）保留；空目录丢弃
            if ini_count == 0 and not children:
                continue
            nodes.append(node)

        # 目录在前、文件在后的稳定顺序
        dir_nodes = [n for n in nodes if n["kind"] == "dir"]
        file_nodes = [n for n in nodes if n["kind"] == "file"]
        dir_nodes.sort(key=lambda n: n["name"].lower())
        return dir_nodes + file_nodes

    @staticmethod
    def _iter_nodes(nodes: List[Dict]):
        stack = list(nodes)
        while stack:
            n = stack.pop()
            yield n
            stack.extend(n.get("children") or [])

    def _find_node(self, rel: str) -> Optional[Dict]:
        for n in self._iter_nodes(self.scan().get("tree") or []):
            if n["rel"].replace("\\", "/") == rel.replace("\\", "/"):
                return n
        return None

    # ── 详情 ─────────────────────────────────────────────────────
    def info(self, rel: str) -> Dict:
        target = self._resolve(rel)
        if not target:
            return {"success": False, "message": "路径不存在"}
        if target.is_file():
            ini_files = [target]
            base = target.parent
        else:
            ini_files = sorted([c for c in target.iterdir()
                                if c.is_file() and c.suffix.lower() == ".ini"],
                               key=lambda p: p.name.lower())
            base = target

        total, count = 0, 0
        hash_total = 0
        ini_list = []
        for ini in ini_files:
            disabled = is_disabled_name(ini.name) or any(
                is_disabled_name(p) for p in Path(rel).parts[:-1])
            h = 0
            try:
                text = ini.read_text(encoding="utf-8", errors="ignore")
                h = len(_HASH_RE.findall(text))
            except OSError:
                pass
            hash_total += h
            ini_list.append({
                "name": ini.name,
                "disabled": disabled,
                "hash_count": h,
            })
        # 体积统计设上限：选中一个大分组（例如 161 个子项）时不要卡死请求
        capped = False
        try:
            for root, _dirs, files in os.walk(base):
                for f in files:
                    try:
                        total += (Path(root) / f).stat().st_size
                        count += 1
                    except OSError:
                        pass
                    if count >= 20000:
                        capped = True
                        break
                if capped:
                    break
        except OSError:
            pass

        pv = self.preview(rel)
        return {
            "success": True,
            "rel": rel.replace("\\", "/"),
            "name": target.name,
            "is_dir": target.is_dir(),
            "enabled": not any(is_disabled_name(p) for p in Path(rel).parts),
            "hash_count": hash_total,
            "ini_files": ini_list,
            "file_count": count,
            "size_mb": round(total / (1024 * 1024), 1),
            "size_capped": capped,
            "path": str(target),
            "preview": {
                "has_mod": bool(pv.get("mod_image")),
                "official_name": pv.get("official_name", ""),
                "has_official": bool(pv.get("official_image")),
            },
        }

    # ── 预览图 ───────────────────────────────────────────────────
    def preview(self, rel: str) -> Dict:
        """给一个模组找预览图：先看模组自带的图，再反查官方服装图。

        顺序（对齐原版 VV_ModManager 的 LoadPics）：
        1. 模组目录里 ``*<ini名>_pic.png/jpg``（作者给这张 ini 配的图）
        2. 目录里带 ``preview`` 的图
        3. 目录里任意一张图
        4. 用 ini 的 hash 反查官方服装库 → data/official/preview/<服装名>.png
        """
        target = self._resolve(rel)
        if not target:
            return {"success": False, "message": "路径不存在"}
        base = target if target.is_dir() else target.parent

        inis: List[Path] = []
        try:
            if target.is_file():
                inis = [target]
            else:
                inis = [p for p in base.glob("*.ini") if p.is_file()][:12]
                if not inis:      # 分组目录：ini 都在子目录里，取一层
                    for sub in list(base.iterdir())[:40]:
                        if sub.is_dir():
                            inis += [p for p in sub.glob("*.ini") if p.is_file()][:3]
                        if len(inis) >= 12:
                            break
        except OSError:
            pass

        mod_img = self._find_mod_image(base, inis)

        hashes: List[str] = []
        for ini in inis[:12]:
            try:
                hashes += [h.lower() for h in _HASH_RE.findall(
                    ini.read_text(encoding="utf-8", errors="ignore"))]
            except OSError:
                pass
        dedup: List[str] = []
        for h in hashes:
            if h not in dedup:
                dedup.append(h)
            if len(dedup) >= 400:
                break

        official: Dict = {}
        try:
            from .costumedb import get_db
            if dedup:
                official = get_db().lookup(dedup)
        except Exception:  # noqa: BLE001 — 官方库缺失不该影响预览主流程
            official = {}

        return {
            "success": True,
            "rel": rel.replace("\\", "/"),
            "mod_image": str(mod_img) if mod_img else "",
            "official_name": official.get("name", ""),
            "official_image": str(official.get("image") or ""),
            "official_hash": official.get("hash", ""),
            "hashes": len(dedup),
        }

    def _find_mod_image(self, base: Path, inis: List[Path]) -> Optional[Path]:
        exts = ("png", "jpg", "jpeg", "webp")
        try:
            images = [p for p in base.iterdir()
                      if p.is_file() and p.suffix.lower().lstrip(".") in exts]
        except OSError:
            images = []
        if not images:
            return None

        # 1. 与某个 ini 同名的 _pic 图
        stems = [p.stem.lower() for p in inis]
        for img in images:
            low = img.stem.lower()
            for st in stems:
                if st and (st in low and ("pic" in low or "preview" in low)):
                    return img

        # 2. 名字里带 preview / pic
        for img in images:
            low = img.stem.lower()
            if "preview" in low or low.endswith("_pic") or low.endswith("pic"):
                return img

        # 3. 任意一张图
        images.sort(key=lambda p: (len(p.name), p.name.lower()))
        return images[0] if images else None

    # ── 启用 / 关闭（改名） ──────────────────────────────────────
    def toggle(self, rel: str, kind: str = "dir") -> Dict:
        """给文件夹 / ini 加或去 ``DISABLED `` 前缀。"""
        target = self._resolve(rel)
        if not target:
            return {"success": False, "message": "路径不存在"}

        # 安全护栏：不允许开关 Mods 根、也不允许把含 CC 的目录关掉
        if target.resolve() == self.root.resolve():
            return {"success": False, "message": "不能关闭 Mods 根目录"}
        if target.is_dir() and self._contains_cc(target):
            return {"success": False,
                    "message": "该目录包含 CostumeCustomizer，关闭它会导致 720 个槽位全部失效。"
                               "请到「模组」页单独管理槽位。"}

        old_name = target.name
        if is_disabled_name(old_name):
            new_name = strip_disabled(old_name)
            action = "enabled"
        else:
            new_name = DISABLED_PREFIX + old_name
            action = "disabled"

        dest = target.parent / new_name
        dest = _unique(dest)
        try:
            target.rename(dest)
        except OSError as e:
            return {"success": False, "message": f"改名失败：{e}（文件可能被游戏占用）"}

        self._cache = None
        new_rel = str(Path(rel).with_name(dest.name)).replace("\\", "/")
        return {
            "success": True,
            "action": action,
            "rel": new_rel,
            "name": dest.name,
            "message": ("已启用「%s」" % strip_disabled(dest.name))
                       if action == "enabled" else
                       ("已关闭「%s」（加 DISABLED 前缀，内容未改动）" % old_name),
        }

    # ── hash 冲突检测 ────────────────────────────────────────────
    def conflicts(self, include_cc: bool = False) -> Dict:
        """扫描所有启用的 ini，找同一 hash 被多个模组争抢的情况。

        只统计**启用**的 ini：
        - 文件名带 DISABLED 前缀 → 跳过
        - 路径中任一层带 DISABLED 前缀 → 跳过
        """
        if not self.valid():
            return {"success": False, "message": "Mods 目录不存在"}

        start = time.time()
        cc_dir = (self.root / "Costumes" / "CostumeCustomizer")

        hash_map: Dict[str, Dict[str, Dict]] = {}
        scanned = 0
        hash_lines = 0
        skipped_disabled = 0

        def _consume(ini_path: Path, rel: str, root_rel: str = ""):
            nonlocal scanned, hash_lines
            scanned += 1
            try:
                text = ini_path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                return
            found = _HASH_RE.findall(text)
            if not found:
                return
            hash_lines += len(found)
            mod_rel = str(Path(rel).parent).replace("\\", "/")
            if mod_rel in (".", "") or mod_rel == root_rel:
                # 根层 ini 本身就是模组单位
                mod_rel = f"{root_rel}/{ini_path.name}" if mod_rel == root_rel else ini_path.name
            for h in found:
                h = h.lower()
                slot = hash_map.setdefault(h, {})
                entry = slot.setdefault(mod_rel, {"rel": mod_rel, "enabled": True, "inis": []})
                if ini_path.name not in entry["inis"]:
                    entry["inis"].append(ini_path.name)

        for ini in self.root.rglob("*.ini"):
            try:
                rel_parts = ini.relative_to(self.root).parts
            except ValueError:
                continue
            low = [p.lower() for p in rel_parts]
            if "costumecustomizer" in low:
                continue
            if any(p.lower() in SKIP_DIR_NAMES for p in rel_parts[:-1]):
                continue
            if any(p.lower() in CONFLICT_SKIP_NAMES for p in rel_parts):
                continue
            if any(is_disabled_name(p) for p in rel_parts):
                # 自己被关，或上层目录被关（游戏根本不加载）→ 不算冲突
                skipped_disabled += 1
                continue
            _consume(ini, str(Path(*rel_parts)))

        cc_slots = 0
        if include_cc and cc_dir.is_dir():
            try:
                cc_prefix = str(cc_dir.relative_to(self.root)).replace("\\", "/")
            except ValueError:
                cc_prefix = "Costumes/CostumeCustomizer"
            for ini in cc_dir.rglob("*.ini"):
                try:
                    rel = ini.relative_to(cc_dir)
                except ValueError:
                    continue
                if any(is_disabled_name(p) for p in rel.parts):
                    skipped_disabled += 1
                    continue
                # 只收槽位目录里的 ini；CC 框架自身的 Common/Honoka/Marie/Menu.ini
                # 天然共用同一批 hash，算进来全是假冲突。
                if not (rel.parts and rel.parts[0].isdigit()):
                    continue
                cc_slots += 1
                _consume(ini, cc_prefix + "/" + str(rel).replace("\\", "/"), cc_prefix)

        groups = []
        mod_conflict_count: Dict[str, int] = {}
        for h, mods in hash_map.items():
            if len(mods) < 2:
                continue
            entries = sorted(mods.values(), key=lambda m: m["rel"].lower())
            for m in entries:
                mod_conflict_count[m["rel"]] = mod_conflict_count.get(m["rel"], 0) + 1
            groups.append({
                "hash": h,
                "count": len(entries),
                "mods": entries,
            })

        groups.sort(key=lambda g: (-g["count"], g["hash"]))
        total_groups = len(groups)
        truncated = total_groups > MAX_CONFLICT_GROUPS
        groups = groups[:MAX_CONFLICT_GROUPS]

        return {
            "success": True,
            "scanned_ini": scanned,
            "skipped_disabled": skipped_disabled,
            "cc_slots": cc_slots,
            "total_hashes": len(hash_map),
            "hash_lines": hash_lines,
            "conflicts": groups,
            "total_conflicts": total_groups,
            "truncated": truncated,
            "mod_conflicts": mod_conflict_count,
            "duration": round(time.time() - start, 2),
        }
