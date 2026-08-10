# DOAXVV CC Mod Manager

本地 CC 模组管理器（**仅 Windows**）。支持浏览、安装、批量安装、重复检测、HotSwap 幽灵码。

## 启动方式

### 🖥️ 桌面模式（唯一启动方式）

```bash
python desktop.py
```

会弹出一个**原生 Windows 窗口**，**不需要任何浏览器**，**无安全限制**：
- 文件夹选择用**系统原生对话框**（Windows 资源管理器风格）
- 文件选择对话框也是**系统原生**
- JS ↔ Python 直接调用（`window.pywebview.api.*`）
- 看起来像真正的桌面应用

依赖：`pip install pywebview`
Windows 系统需要装 [WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/)（Win11 默认自带）

### 启动失败排查

如果看到 "Port 5566 is already in use"，说明已经有一个 Mod Manager 在跑。先关掉旧实例再启动。

## 主要功能

- 🔍 **扫描 CC 目录** 显示 720 槽位状态
- 📦 **单个安装** — 拖放压缩文件或选文件夹路径
- 📚 **批量安装** — 一次选多个压缩文件或扫描文件夹
  - 🔄 自动检测已安装的相似模组（mod_id / title 匹配）
  - 📋 文件级 diff 显示新增 / 删除 / 大小变化
  - 决策选项：替换指定槽位 / 安装到下一个空槽位 / 跳过
- 🎨 **混搭预览** — 截图识别当前装扮
- ⚙️ **设置** — 配置 CC 路径、自动检测、清除
- 👻 **HotSwap 幽灵码** — 720 槽位顺序映射

## 项目结构

```
DOAXVV_ModManager/
├── desktop.py              # 唯一入口（pywebview + Flask 后台线程）
├── app.py                  # Flask 应用 + 所有 API
├── core/
│   ├── installer.py        # 安装/批量安装/对比
│   ├── scanner.py          # 扫描已安装模组
│   └── config.py
├── templates/
│   └── index.html
├── static/
│   ├── css/style.css
│   └── js/app.js
└── settings.json           # 用户配置 (CC 路径)
```

## API 列表

- `/api/setup/status` — 设置状态
- `/api/setup/set-cc-dir` — 设置 CC 路径
- `/api/slots`, `/api/stats`, `/api/duplicates` — 扫描数据
- `/api/install/upload`, `/api/install/preview-folder` — 单个安装预览
- `/api/install` — 单个安装
- `/api/install/batch-upload`, `/api/install/compare`, `/api/install/batch-install` — 批量安装
- `/api/pick-folder` — **已弃用**（501 提示用桌面模式）— 在桌面模式下由 `window.pywebview.api.pick_folder` 直接提供
- `/api/hotswap/config`, `/api/hotswap/encode`, `/api/hotswap/decode` — HotSwap

## 开发说明

- 唯一入口：`python desktop.py`。`python app.py` 可以独立运行（仅用于浏览器调试，文件夹选择会失败）。
- 前端 JS 通过 `window.pywebview.api.*` 调用原生对话框（pick_folder / pick_files / open_in_explorer 等）。
- 所有 Flask API 在两种模式下完全相同（除了 `/api/pick-folder` 已弃用）。