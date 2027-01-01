"""官方服装对照表：hash → 服装名 → 官方预览图。

数据来自原版 VV_ModManager（随本仓库一起分发的静态资源）：

    data/official/db/<角色>.dat   每个 .dat 里是若干块，格式为
                                  第一行 = 服装名，其后每行 ``ib|vb0|texture: a,b,c``
    data/official/preview/<服装名>.png  官方立绘（430 张）

用途：拿 mod 的 ini 里写的 hash 反查「它改的是哪一件官方服装」，从而显示
官方预览图 —— 就是原版管理器「原版那套服装也有预览」的那套兜底。
"""
import re
import sys
from pathlib import Path
from typing import Dict, Iterable, List, Optional

_BLOCK_SPLIT = re.compile(r"\r?\n\s*\r?\n")


def _candidates() -> List[Path]:
    """候选数据目录，按优先级：

    1. exe 同级 ``data/official``（外置覆盖，方便你自己替换数据库）
    2. 打包内 ``sys._MEIPASS/data/official``（onefile 解包目录，默认走这个）
    3. 源码目录 ``<repo>/data/official``
    """
    out: List[Path] = []
    if getattr(sys, "frozen", False):
        out.append(Path(sys.executable).parent / "data" / "official")
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            out.append(Path(meipass) / "data" / "official")
    else:
        out.append(Path(__file__).resolve().parent.parent / "data" / "official")
    return out


def data_dir() -> Path:
    """官方数据目录（优先外置，其次打包内，最后源码目录）。"""
    cands = _candidates()
    for p in cands:
        if (p / "db").is_dir():
            return p
    return cands[0]


class CostumeDB:
    def __init__(self, base: Optional[Path] = None):
        self.base = Path(base) if base else data_dir()
        self._hash_index: Optional[Dict[str, str]] = None   # hash -> 服装名
        self._images: Optional[Dict[str, Path]] = None      # 服装名 -> png

    # ── 加载 ─────────────────────────────────────────────────────
    def _load_db(self) -> Dict[str, str]:
        idx: Dict[str, str] = {}
        db_dir = self.base / "db"
        if db_dir.is_dir():
            for dat in sorted(db_dir.glob("*.dat")):
                try:
                    txt = dat.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                for block in _BLOCK_SPLIT.split(txt):
                    lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
                    if len(lines) < 2:
                        continue
                    name = lines[0]
                    for ln in lines[1:]:
                        _, _, val = ln.partition(":")
                        for h in val.split(","):
                            h = h.strip().lower()
                            if h and h not in idx:
                                idx[h] = name
        return idx

    def _load_images(self) -> Dict[str, Path]:
        out: Dict[str, Path] = {}
        pv = self.base / "preview"
        if pv.is_dir():
            for p in pv.glob("*.png"):
                out.setdefault(p.stem.lower(), p)
        return out

    @property
    def hash_index(self) -> Dict[str, str]:
        if self._hash_index is None:
            self._hash_index = self._load_db()
        return self._hash_index

    @property
    def images(self) -> Dict[str, Path]:
        if self._images is None:
            self._images = self._load_images()
        return self._images

    # ── 查询 ─────────────────────────────────────────────────────
    def name_of(self, h: str) -> str:
        return self.hash_index.get((h or "").lower(), "")

    def lookup(self, hashes: Iterable[str]) -> Dict:
        """按 hash 列表找最可能对应的官方服装（命中第一个就返回）。"""
        for h in hashes:
            name = self.name_of(h)
            if name:
                return {"name": name, "hash": h.lower(), "image": self.image_for(name)}
        return {}

    def image_for(self, name: str) -> Optional[Path]:
        """按服装名找官方预览图；「A or B」「A, B or C」这类名字逐个试。"""
        if not name:
            return None
        imgs = self.images
        cands: List[str] = [name]
        for sep in (" or ", " OR ", " / "):
            if sep in name:
                cands += [p.strip() for p in name.split(sep)]
        for c in cands:
            p = imgs.get(c.lower())
            if p:
                return p
        return None

    def names(self) -> List[str]:
        return sorted({v for v in self.hash_index.values()})


_db: Optional[CostumeDB] = None


def get_db() -> CostumeDB:
    global _db
    if _db is None:
        _db = CostumeDB()
    return _db
