# DOAXVV Mod Manager

适用于《DOAX-VenusVacation》的本地 Mod 管理器，配合 **3Dmigoto** 与 **CostumeCustomizer (CC)** 使用。
采用 Flask 提供界面逻辑、pywebview (WebView2) 承载原生窗口；源码运行与 PyInstaller 单文件发行包均支持。

> 本项目为非官方粉丝工具，不包含任何游戏本体文件或第三方 Mod 资源，请自行准备合法取得的游戏与 Mod。

---

## 主要功能

| 模块 | 说明 |
| --- | --- |
| **槽位管理** | 扫描 720 个 CC 槽位，查看/安装/删除/打开文件夹，缩略图预览、查重、路径修复 |
| **Mod 仓库** | 仓库与已安装槽位可视化互换（三栏可拖分栏 + 左右大图对比）、装到空槽、移入仓库、一键搬迁仓库到游戏目录外 |
| **预设** | 保存当前槽位组合，一键切换，可为预设配截图 |
| **皮肤一键切换** | 为 31 个角色生成组合按键，共 749 张皮肤；支持逐角色切换、全部重置、冲突修复、健康检查、更新检查 |
| **皮肤预览图** | 每张皮肤可截取游戏窗口并框选取图（D3D11 交换链纯色自动兜底），也可手动选本地图片 |
| **Mod 树 / 冲突** | 查看 mod 文件树、开启/禁用与冲突检测 |
| **热切换** | 与 3Dmigoto `[KeySwitch]` 联动，支持激活、还原、幻影键位重映射 |
| **界面语言** | 顶栏 🌐 按钮一键切换简体中文 / English，选择保存在本地；后端 API 提示信息同步翻译 |

---

## 目录结构

```
.
├── main.pyw                 # 原生窗口入口（pywebview 承载 Flask app）
├── 启动源码版.pyw            # 源码调试启动入口
├── 启动新界面.bat            # Windows 双击启动（带控制台便于看报错）
├── app.py                   # Flask 应用与全部 /api/* 路由
├── DOAXVV_ModManager.spec   # PyInstaller onefile 打包配置
├── requirements.txt         # Python 依赖
├── app_icon.ico             # 窗口 / 发行包图标
├── core/
│   ├── config.py            # CC 目录检测与 settings.json 读写
│   ├── scanner.py           # 槽位扫描与统计
│   ├── preview.py           # 缩略图/预览图解析（槽位与仓库目录）
│   ├── installer.py         # 压缩包/文件夹安装到槽位
│   ├── presets.py           # 预设管理
│   ├── vault.py             # Mod 仓库（三步 move 互换与回滚）
│   ├── modtree.py           # Mod 文件树与冲突分析
│   ├── hotswap.py           # 3Dmigoto 热切换联动
│   ├── skins.py             # 皮肤键位生成、按键发送、readme 输出、物理键名翻译
│   ├── capture.py           # 纯 ctypes 游戏窗口截屏与 PNG 编码（无 Pillow 依赖）
│   └── i18n.py              # 后端 API 提示信息英文化
├── static/
│   ├── css/style.css
│   └── js/{app,skins,i18n,...}.js   # i18n.js 为中/英语言包与切换逻辑
├── templates/index.html     # 单页界面
├── data/official/           # 官方服装数据库与预览图
└── presets_data/            # 预设数据目录
```

---

## 从源码运行

需要 **Windows + Python 3.10+**（pywebview 在 Windows 使用系统自带的 WebView2 运行时）。

```bat
pip install -r requirements.txt
pip install pywebview
python 启动源码版.pyw
```

或直接双击 `启动新界面.bat`（窗口闪退时可在控制台看到完整报错）。

若仅调试 Web 界面，也可以直接运行 `python app.py`（Flask 监听 `127.0.0.1:5566`）。

---

## 构建发行包

```bat
pip install pyinstaller
pyinstaller DOAXVV_ModManager.spec
```

产物在 `dist/DOAXVV_ModManager.exe`（onefile，约 22 MB，无需安装 Python 即可运行）。
`spec` 中的 `hiddenimports=['core.capture']` 不可删除，否则截屏功能在发行包中找不到模块。
`datas` 需包含 `templates`、`static`、`data/official` 三项。

最新发行包见本仓库 **Releases**：`DOAXVV_ModManager_20270102-P8.zip`（含 `DOAXVV_ModManager_20270102-P8.exe` 与本文档）。

---

## 3Dmigoto 键位约定（重要）

皮肤一键切换依赖 3Dmigoto 的 `[KeySwitch]` 组合键。生成键位时必须遵守以下经验证的规则：

1. **组合键每行必须带 `no_modifiers`**，例如：
   ```ini
   Key = no_modifiers 0x7a 0x31 0x22
   ```
   3Dmigoto 解析 `Key` 行时先尝试按单个虚拟键解析；`0x..` 形式会被 `swscanf_s` 只吃掉第一个 token 就返回成功，导致后面的键被忽略、条件恒真，最终所有皮肤都切到最后一个。加 `no_modifiers` 会让单键解析必然失败，从而正确回落到空格切分的组合解析。
2. **手动切换键避开 `A S D F J K L`**，这些键与游戏内功能冲突。
3. **条件不要互相包含**：若 `{2, VK_NEXT} ⊂ {X, 2, VK_NEXT}`，会连带触发。
4. **改 ini 键位必须同步 `readme_info.txt` 与 `键盘位表.txt`**，否则界面/文档与配置不一致。
5. `readme_info.txt` 中的按键使用**物理按键名称**（如 `PageDown` / `PageUp` / `空格` / `CapsLock`），而不是原始 `VK_NEXT` 等记号；`core/skins.py` 的 `physical_key()` / `chord_physical()` 负责翻译。

---

## 截图实现说明

`core/capture.py` 仅使用 `ctypes` 调用 Win32 API，不依赖 Pillow：

1. 游戏在前台 → 直接 `BitBlt` 屏幕抓取；
2. 不在前台 → `PrintWindow` 静默抓取；
3. 若得到整块纯色（D3D11 独立翻转交换链的典型表现，用颜色集中度 ≥97% 判定）→ 临时将游戏置前（`AttachThreadInput` + `SetWindowPos(NOACTIVATE)` 只改 Z 序）后再 `BitBlt`，随后恢复；
4. BGRA → RGBA 后由内置 `zlib` 编码器写出 PNG。

抓不到窗口时前端自动回落到手动选择图片文件，不会阻塞流程。

---

## 许可与免责

仅供个人学习与本地使用；游戏名称、角色与服装版权归各自权利人所有。使用者需自行遵守游戏服务条款与当地法律。
