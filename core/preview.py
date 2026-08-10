"""Preview image handler for CC mod slots.

Serves preview and icon images from slot directories, using paths
specified in CostumeCustomizerModConfig.xml.
"""
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Optional

from .scanner import slot_folder_name


class PreviewHandler:
    """Handles preview image lookups for CC mod slots.

    Reads CostumeCustomizerModConfig.xml to find the PreviewFile and
    IconFile paths specified by the mod author. Falls back to common
    filenames if the XML is missing or paths don't exist.
    """

    def __init__(self, cc_dir: str):
        self.cc_dir = Path(cc_dir)

    def _slot_path(self, slot_num: int) -> Optional[Path]:
        """Get the directory path for a slot number."""
        folder = slot_folder_name(slot_num)
        path = self.cc_dir / folder
        if path.is_dir():
            return path
        # Fallback
        for name in [f"{slot_num:02d}", str(slot_num)]:
            p = self.cc_dir / name
            if p.is_dir():
                return p
        return None

    def _parse_xml_config(self, slot_path: Path) -> dict:
        """Parse CostumeCustomizerModConfig.xml for image paths.

        Returns a dict with:
            preview_file: str  — path from <PreviewFile>
            icon_file: str     — path from <IconFile>
            item_icons: list   — body-specific icon paths from <Item><Icon>
        """
        xml_path = slot_path / "CostumeCustomizerModConfig.xml"
        result = {"preview_file": "", "icon_file": "", "item_icons": []}

        if not xml_path.exists():
            return result

        try:
            tree = ET.parse(xml_path)
            root = tree.getroot()

            model_config = root.find("ModelConfig")
            if model_config is not None:
                result["preview_file"] = (model_config.findtext("PreviewFile") or "").strip()
                result["icon_file"] = (model_config.findtext("IconFile") or "").strip()

            # Collect body-specific icons from <Item><Icon>
            for item in root.iter("Item"):
                icon_elem = item.find("Icon")
                if icon_elem is not None and icon_elem.text:
                    icon_path = icon_elem.text.strip()
                    if icon_path and icon_path not in result["item_icons"]:
                        result["item_icons"].append(icon_path)

        except (ET.ParseError, Exception):
            pass

        return result

    def _resolve_path(self, slot_path: Path, relative: str) -> Optional[Path]:
        """Resolve a relative path from XML against the slot directory.

        Handles both forward-slash and backslash separators.
        """
        if not relative:
            return None
        # Normalize separators
        normalized = relative.replace("/", "\\")
        full = slot_path / normalized
        if full.exists():
            return full
        return None

    def get_image_path(
        self, slot_num: int, image_type: str = "preview", body_type: str = "common"
    ) -> Optional[Path]:
        """Get the path to a preview or icon image.

        Uses CostumeCustomizerModConfig.xml to find the correct path.
        Falls back to common filenames if XML doesn't specify or file missing.

        Args:
            slot_num: Slot number (1-720+)
            image_type: 'preview' or 'icon'
            body_type: 'common', 'honoka', or 'marie' for body-specific icons

        Returns:
            Path to the image file, or None if not found.
        """
        slot_path = self._slot_path(slot_num)
        if not slot_path:
            return None

        xml_config = self._parse_xml_config(slot_path)

        if image_type == "preview":
            return self._find_preview(slot_path, body_type, xml_config)

        if image_type == "icon":
            return self._find_icon(slot_path, body_type, xml_config)

        return None

    def _find_preview(self, slot_path: Path, body_type: str, xml_config: dict) -> Optional[Path]:
        """Find preview image using XML-specified path, with fallbacks.

        Priority:
        1. Body-specific preview (Honoka/prev.png, Marie/prev.png) if body type requested
        2. XML <PreviewFile> path
        3. Common filenames (prev.png, preview.png, Preview.png, prev.jpg, etc.)
        4. Any .png/.jpg/.jpeg/.webp file in the slot root directory
        """
        # Body-specific preview first
        bt = body_type.lower()
        if bt == "honoka":
            for name in ["prev.png", "preview.png", "Preview.png", "prev.jpg", "preview.jpg"]:
                p = slot_path / "Honoka" / name
                if p.exists():
                    return p
        elif bt in ("marie", "marierose"):
            for name in ["prev.png", "preview.png", "Preview.png", "prev.jpg", "preview.jpg"]:
                p = slot_path / "Marie" / name
                if p.exists():
                    return p

        # XML-specified preview file
        xml_preview = xml_config.get("preview_file", "")
        if xml_preview:
            resolved = self._resolve_path(slot_path, xml_preview)
            if resolved:
                return resolved

        # Common fallback filenames
        for name in ["prev.png", "preview.png", "Preview.png",
                      "prev.jpg", "preview.jpg", "Preview.jpg",
                      "prev.jpeg", "preview.jpeg"]:
            p = slot_path / name
            if p.exists():
                return p

        # Last resort: find any image file in the slot root
        image_exts = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
        try:
            for entry in slot_path.iterdir():
                if entry.is_file() and entry.suffix.lower() in image_exts:
                    # Skip icon files (they're usually small)
                    if "icon" not in entry.name.lower():
                        return entry
        except (OSError, PermissionError):
            pass

        return None

    def _find_icon(self, slot_path: Path, body_type: str, xml_config: dict) -> Optional[Path]:
        """Find icon image using XML-specified path, with fallbacks.

        Priority:
        1. Body-specific icon from <Item><Icon> (e.g. Honoka\\icon.png, Marie\\icon.png)
        2. XML <IconFile> path
        3. Body-specific directory fallback (Honoka/icon.png, Marie/icon.png)
        4. Common filenames (icon.png, Icon.png, icon.jpg, etc.)
        """
        bt = body_type.lower()

        # 1. Check Item/Icon elements for body-specific icons
        item_icons = xml_config.get("item_icons", [])
        if bt == "honoka":
            for icon_rel in item_icons:
                if "honoka" in icon_rel.lower():
                    resolved = self._resolve_path(slot_path, icon_rel)
                    if resolved:
                        return resolved
        elif bt in ("marie", "marierose"):
            for icon_rel in item_icons:
                if "marie" in icon_rel.lower():
                    resolved = self._resolve_path(slot_path, icon_rel)
                    if resolved:
                        return resolved

        # 2. XML <IconFile> path (only for common, or if body-specific not found)
        xml_icon = xml_config.get("icon_file", "")
        if xml_icon and bt == "common":
            resolved = self._resolve_path(slot_path, xml_icon)
            if resolved:
                return resolved

        # 3. Body-specific directory fallback
        if bt == "honoka":
            for name in ["icon.png", "Icon.png", "icon.jpg", "icon.jpeg"]:
                p = slot_path / "Honoka" / name
                if p.exists():
                    return p
        elif bt in ("marie", "marierose"):
            for name in ["icon.png", "Icon.png", "icon.jpg", "icon.jpeg"]:
                p = slot_path / "Marie" / name
                if p.exists():
                    return p

        # 4. Common fallback filenames
        for name in ["icon.png", "Icon.png", "icon.jpg", "Icon.jpg", "icon.jpeg"]:
            p = slot_path / name
            if p.exists():
                return p

        # 5. If body-specific was requested but not found, try XML icon as last resort
        if bt != "common" and xml_icon:
            resolved = self._resolve_path(slot_path, xml_icon)
            if resolved:
                return resolved

        return None

    def get_all_images(self, slot_num: int) -> dict:
        """Get all available images for a slot.

        Returns a dict with keys: 'common_preview', 'common_icon',
        'honoka_preview', 'honoka_icon', 'marie_preview', 'marie_icon'.
        Each value is a relative path string or None.
        """
        slot_path = self._slot_path(slot_num)
        if not slot_path:
            return {}

        xml_config = self._parse_xml_config(slot_path)

        result = {}
        for bt in ["common", "honoka", "marie"]:
            prev = self._find_preview(slot_path, bt, xml_config)
            icon = self._find_icon(slot_path, bt, xml_config)
            result[f"{bt}_preview"] = str(prev.relative_to(self.cc_dir)) if prev else None
            result[f"{bt}_icon"] = str(icon.relative_to(self.cc_dir)) if icon else None

        # Also include the XML-specified paths for reference
        result["xml_preview_file"] = xml_config.get("preview_file", "")
        result["xml_icon_file"] = xml_config.get("icon_file", "")

        return result
