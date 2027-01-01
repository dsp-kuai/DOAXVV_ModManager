"""启动源码版管理器（原生窗口，免打包）。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import webview
from app import app
from main import NativeApi

if __name__ == "__main__":
    webview.create_window(
        "DOAXVV Mod Manager (源码版)",
        app,
        width=1440,
        height=920,
        min_size=(1000, 640),
        background_color="#12121f",
        js_api=NativeApi(),
    )
    webview.start(debug=False)
