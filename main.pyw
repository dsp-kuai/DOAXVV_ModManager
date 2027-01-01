"""DOAXVV Mod Manager - native desktop window entry.

Wraps the Flask UI in a native window (WebView2 / Edge engine on Windows).
No browser tab, no fixed port, no cache issues.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import webview
from app import app


class NativeApi:
    """Expose native file dialogs to the UI via window.pywebview.api."""

    def select_archive(self):
        """Open a native open-file dialog for mod archives. Returns path or ''."""
        result = webview.windows[0].create_file_dialog(
            webview.OPEN_DIALOG,
            allow_multiple=False,
            file_types=("Mod 压缩包 (*.zip;*.7z;*.rar)", "所有文件 (*.*)"),
        )
        return result[0] if result else ""

    def select_skin_files(self):
        """多选皮肤贴图 / 皮肤包，返回路径列表。"""
        result = webview.windows[0].create_file_dialog(
            webview.OPEN_DIALOG,
            allow_multiple=True,
            file_types=(
                "皮肤贴图 / 皮肤包 (*.dds;*.zip;*.7z;*.rar)",
                "贴图 (*.dds)",
                "压缩包 (*.zip;*.7z;*.rar)",
                "所有文件 (*.*)",
            ),
        )
        return list(result) if result else []

    def select_folder(self):
        """Open a native folder picker. Returns path or ''."""
        result = webview.windows[0].create_file_dialog(webview.FOLDER_DIALOG)
        return result[0] if result else ""

    def select_file_or_folder(self):
        """Pick a mod archive OR a mod folder. Returns path or ''.

        Tries the archive file dialog first; an empty result means either
        cancel or the user wants a folder, so also offer the folder picker.
        The UI confirms intent separately, so we return the file if chosen.
        """
        result = webview.windows[0].create_file_dialog(
            webview.OPEN_DIALOG,
            allow_multiple=False,
            file_types=("Mod 压缩包 (*.zip;*.7z;*.rar)", "所有文件 (*.*)"),
        )
        if result:
            return result[0]
        # No file selected — fall back to folder picker
        result = webview.windows[0].create_file_dialog(webview.FOLDER_DIALOG)
        return result[0] if result else ""


def main():
    webview.create_window(
        "DOAXVV Mod Manager",
        app,                      # WSGI app served on a random internal port
        width=1440,
        height=920,
        min_size=(1000, 640),
        background_color="#12121f",
        js_api=NativeApi(),
    )
    webview.start(debug=False)


if __name__ == "__main__":
    main()
