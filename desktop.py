"""
DOAXVV CC Mod Manager — Desktop launcher.

The only entry point for the application. Starts Flask in a background
thread, then opens a native pywebview window that talks to Flask over
localhost. This is the recommended way to run the mod manager because:
  - Real native folder-picker dialogs (no browser security limits)
  - Real native file-picker dialogs for the install dropzone fallback
  - JS ↔ Python direct calls via window.pywebview.api.*
  - Looks and behaves like a normal desktop application

Usage:
    python desktop.py            # launch in desktop window
    python desktop.py --debug    # open with DevTools enabled
"""

import os
import sys
import socket
import threading
import time
import subprocess
import webbrowser

import webview  # top-level so the Api class can use it without re-imports

# ── Config ────────────────────────────────────────────────────────
HOST = "127.0.0.1"
# Preferred port; if it's taken, we'll find another free one in range.
PORT_PREFERRED = 5566
WINDOW_TITLE = "DOAXVV CC Mod Manager"
WINDOW_WIDTH = 1320
WINDOW_HEIGHT = 820
WINDOW_MIN_WIDTH = 420
WINDOW_MIN_HEIGHT = 400

# The actual port Flask binds to (may differ from PORT_PREFERRED if that
# was busy). Set by main() before Flask starts.
PORT = PORT_PREFERRED


def is_port_free(host: str, port: int) -> bool:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind((host, port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def find_free_port(host: str, start: int, end: int = None) -> int:
    """Find the first free port in the range [start, end)."""
    if end is None:
        end = start + 100
    for p in range(start, end):
        if is_port_free(host, p):
            return p
    return 0


def show_error_and_quit(title: str, message: str):
    """Show a native error dialog before exiting (if pywebview is available)."""
    try:
        # pywebview might not be initialized yet, so use ctypes for
        # a Windows MessageBox.
        import ctypes
        MB_ICONERROR = 0x10
        ctypes.windll.user32.MessageBoxW(0, message, title, MB_ICONERROR)
    except Exception:
        # Fall back to console output
        print(f"[{title}] {message}")
    sys.exit(1)


def open_in_explorer(path: str):
    """Open a file or folder in the OS file manager."""
    if not path:
        return False
    try:
        if sys.platform == "win32":
            # Use explorer.exe directly — handles both files and folders
            if os.path.isfile(path):
                subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
            else:
                subprocess.Popen(["explorer", os.path.normpath(path)])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
        return True
    except Exception as e:
        print(f"[Desktop] open_in_explorer failed: {e}")
        return False


def run_flask_in_background():
    """Start the Flask app on the given host:port. Runs in a daemon thread."""
    # Import here so this file can be parsed even without Flask installed
    from app import app, config

    cc = config.cc_dir
    if cc:
        print(f"[Desktop] CC Directory: {cc}")
        print(f"[Desktop] Settings: {config.settings_path}")
    else:
        print("[Desktop] WARNING: CC directory not found!")

    print(f"[Desktop] Starting Flask server at http://{HOST}:{PORT}")
    # CRITICAL: debug=False and use_reloader=False.
    # pywebview runs on the main thread and the Flask reloader would
    # fork a child process that the GUI can't track, breaking the
    # native dialog API binding.
    app.run(host=HOST, port=PORT, debug=False, use_reloader=False)


class Api:
    """Methods exposed to the front-end via window.pywebview.api.*."""

    @staticmethod
    def pick_folder(start_dir: str = ""):
        """Open a NATIVE folder-picker dialog and return the selected path.

        Returns "" if cancelled. This is the key advantage of desktop
        mode — no PowerShell subprocess, no security restrictions,
        just the real OS-native folder dialog.
        """
        window = webview.active_window()
        if window is None:
            return ""

        kwargs = {}
        if start_dir:
            kwargs["directory"] = start_dir

        result = window.create_file_dialog(
            webview.FileDialog.FOLDER,
            **kwargs,
        )
        if not result:
            return ""
        if isinstance(result, (list, tuple)):
            return result[0] if result else ""
        return str(result)

    @staticmethod
    def pick_files(multiple: bool = False, file_types: str = ""):
        """Open a NATIVE file-picker dialog.

        file_types: e.g. "Archive (*.zip;*.7z;*.rar)|All files (*.*)"
        Returns a list of paths (possibly empty).
        """
        window = webview.active_window()
        if window is None:
            return []

        ft = None
        if file_types:
            ft = tuple(file_types.split("|"))

        result = window.create_file_dialog(
            webview.FileDialog.OPEN,
            allow_multiple=bool(multiple),
            file_types=ft,
        )
        if not result:
            return []
        if isinstance(result, str):
            return [result]
        return list(result)

    @staticmethod
    def open_in_explorer(path: str):
        """Open a file or folder in the OS file manager."""
        return open_in_explorer(path)

    @staticmethod
    def open_external(url: str):
        """Open a URL in the user's default browser."""
        try:
            webbrowser.open(url)
            return True
        except Exception as e:
            print(f"[Desktop] open_external failed: {e}")
            return False

    @staticmethod
    def get_info():
        """Return runtime info."""
        return {
            "desktop_mode": True,
            "pywebview_version": getattr(webview, "__version__", "unknown"),
            "host": HOST,
            "port": PORT,
        }

    @staticmethod
    def quit_app():
        """Quit the application. Bound to the window close button."""
        window = webview.active_window()
        if window:
            window.destroy()


def main():
    global PORT

    # ── Pick a port ──────────────────────────────────────────────
    # First try the preferred port. If it's taken, try the next few
    # in case an old Flask process is still hanging around.
    PORT = PORT_PREFERRED
    if not is_port_free(HOST, PORT):
        alt = find_free_port(HOST, PORT_PREFERRED + 1, PORT_PREFERRED + 50)
        if alt:
            print(f"[Desktop] Port {PORT_PREFERRED} in use; using port {alt} instead.")
            PORT = alt
        else:
            show_error_and_quit(
                "DOAXVV CC Mod Manager — 启动失败",
                f"端口 {PORT_PREFERRED}-{PORT_PREFERRED + 49} 全部被占用。\n\n"
                f"可能的原因:\n"
                f"  • 上一次 Mod Manager 进程没有正常关闭\n"
                f"  • 任务栏图标残留\n\n"
                f"解决方法:\n"
                f"  • 关闭任务栏上的 Mod Manager 窗口\n"
                f"  • 或者重启电脑后再试\n",
            )

    # ── Start Flask in a background thread ──────────────────────
    flask_thread = threading.Thread(target=run_flask_in_background, daemon=True)
    flask_thread.start()

    # Give Flask a moment to bind the port
    for _ in range(20):
        if not is_port_free(HOST, PORT):
            break
        time.sleep(0.1)
    else:
        print("[Desktop] WARNING: Flask did not bind the port within 2 seconds")

    # ── Create the native window ────────────────────────────────
    api = Api()
    window = webview.create_window(
        title=WINDOW_TITLE,
        url=f"http://{HOST}:{PORT}",
        width=WINDOW_WIDTH,
        height=WINDOW_HEIGHT,
        resizable=True,
        min_size=(WINDOW_MIN_WIDTH, WINDOW_MIN_HEIGHT),
        js_api=api,
        background_color="#0a0a14",
        confirm_close=False,           # we handle it ourselves via the X button
        text_select=True,
        zoomable=False,
    )

    def on_closing():
        # We don't have any in-flight operations to interrupt (the
        # server runs in another thread), so just allow close.
        return True
    window.events.closing += on_closing

    debug = "--debug" in sys.argv
    webview.start(debug=debug)


if __name__ == "__main__":
    main()