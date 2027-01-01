/* DOAXVV Mod Manager - UI localization (zh / en)
 * Default: zh. Switch via header button; choice persisted in localStorage.
 */
(function () {
  "use strict";

  const EN = {
    // ── Header / tabs / global ──────────────────────────────────────────
    "界面版本": "UI version",
    "槽位": "Slots",
    "已安装": "Installed",
    "空闲": "Empty",
    "重复": "Duplicates",
    "GB": "GB",
    "重复安装的模组": "Duplicate installed mods",
    "点击展开 HotSwap 菜单": "Click to open HotSwap menu",
    "打开混搭预设面板": "Open mix-and-match presets",
    "🎨 混搭": "🎨 Mix & Match",
    "打开离线仓库（互换/存放暂时不用的模组）": "Open offline vault (swap / store unused mods)",
    "🗄️ 仓库": "🗄️ Vault",
    "安装新模组到槽位": "Install a new mod into a slot",
    "📦 安装模组": "📦 Install Mod",
    "更多操作": "More",
    "🔍 重复检查": "🔍 Check Duplicates",
    "🔄 重新扫描": "🔄 Rescan",
    "🛠 修复路径": "🛠 Fix Paths",
    "👻 幽灵重映射": "👻 Ghost Remap",
    "⚡ 扩展热换": "⚡ Extend HotSwap",
    "模组": "Mods",
    "仓库": "Vault",
    "Mod 管理": "Mod Tree",
    "皮肤": "Skins",
    "网格": "Grid",
    "列表": "List",
    "全部状态": "All Statuses",
    "全部体型": "All Body Types",
    "仅重复": "Duplicates Only",
    "调整卡片大小（列数）": "Card size (columns)",
    "正在扫描 CC 目录...": "Scanning CC directory...",
    "正在扫描 720+ 槽位...": "Scanning 720+ slots...",
    "这可能需要几秒钟": "This may take a few seconds",
    "点击左侧槽位查看详情": "Select a slot on the left to view details",
    "支持 ← → 方向键切换 · 按 / 搜索": "Use ← → arrow keys · press / to search",
    "搜索模组名称或槽位号…（按 / 快速聚焦）": "Search mod name or slot number… (press / to focus)",
    "搜索仓库模组名称…": "Search vault mods…",
    "搜索模组名称 / 槽位号…": "Search mod name / slot number…",
    "搜索 Mods 目录下的模组…": "Search mods under Mods directory…",
    "搜索角色…": "Search characters…",
    "无匹配结果": "No matching results",
    "没有匹配的槽位": "No matching slots",
    "没有匹配的模组": "No matching mods",
    "没有匹配的角色": "No matching characters",
    "没有符合条件的模组": "No qualifying mods",

    // ── Vault ───────────────────────────────────────────────────────────
    "仓库文件夹": "Vault folder",
    "未设置": "Not set",
    "📂 更换": "📂 Change",
    "📁 打开": "📁 Open",
    "一键搬到游戏目录外": "Move outside game folder",
    "当前仓库位于游戏目录内，会被游戏持续扫描导致变慢。": "The vault is inside the game directory and will be scanned continuously, slowing the game down.",
    "仓库存放暂时不用的完整模组。游戏只加载 720 个槽位，仓库里的模组不占资源。": "The vault stores complete unused mods. The game only loads 720 slots; mods in the vault consume no resources.",
    "仓库为空——用「移入仓库」腾出槽位": "Vault is empty — use \"Stash\" to free a slot",
    "点击「📂 更换」设置仓库文件夹": "Click \"📂 Change\" to set the vault folder",
    "拖动调整仓库栏宽度": "Drag to resize vault pane",
    "拖动调整对比栏宽度": "Drag to resize compare pane",
    "拖动调整详情宽度": "Drag to resize detail pane",
    "拖动调整详情面板宽度": "Drag to resize detail panel",
    "📤 移入": "📤 Stash",
    "把已安装槽位的模组移入仓库": "Move installed slot mod into vault",
    "刷新仓库": "Refresh vault",
    "替换槽位": "Target Slots",
    "全部": "All",
    "已安装": "Installed",
    "空白": "Blank",
    "对比确认": "Compare & Confirm",
    "装到空槽": "Install to Empty Slot",
    "把选中的仓库模组装到一个空槽": "Install selected vault mod into an empty slot",
    "左栏选仓库模组，中栏选要替换的槽位": "Pick a vault mod on the left and a target slot in the middle",
    "⚖️ 先在左栏选一个仓库模组": "⚖️ First select a vault mod on the left",
    "在中栏点选一个已安装槽位 即显示它当前装的模组": "Select an installed slot in the middle pane to see its current mod",
    "换入 · 仓库模组": "Incoming · Vault Mod",
    "换出 · 槽位模组": "Outgoing · Slot Mod",
    "⇄ 确认互换": "⇄ Confirm Swap",
    "· 换出后自动存入仓库": "· Outgoing mod is automatically stashed to the vault",
    "目标槽位必须是空的（没有安装模组）。": "Target slot must be empty (no mod installed).",
    "请输入仓库文件夹的完整路径:": "Enter the full path of the vault folder:",
    "点击「更换」指定仓库文件夹（必须放在游戏目录之外）。": "Click \"Change\" to choose a vault folder (must be outside the game directory).",
    "把仓库整个文件夹搬到游戏目录之外。": "Move the entire vault folder outside the game directory.",
    "所有模组会被移动（同盘为瞬时重命名），不会删除。继续?": "All mods will be moved (instant rename on same drive), nothing deleted. Continue?",
    "迁移仓库位置": "Relocate Vault",
    "立即搬到游戏外": "Move Now",
    "当前仓库在游戏目录内（": "The vault is inside the game directory (",
    "），会被游戏持续扫描导致变慢。建议位置：": "), which causes continuous scanning and slowdowns. Recommended location:",
    "✓ 仓库就绪。游戏只加载 720 个槽位，仓库里的模组不占资源。": "✓ Vault ready. The game only loads 720 slots; vault mods use no resources.",
    "⚠ 仓库文件夹不存在，请重新选择。": "⚠ Vault folder not found, please choose again.",
    "这是文件移动，模组不会丢失；之后可从仓库「装到空槽」或「互换」。": "This moves files; no mods are lost. You can later use \"Install to Empty Slot\" or \"Swap\".",
    "请先设置仓库文件夹": "Please set the vault folder first",
    "请输入要移入仓库的已安装槽位号 (1-720)": "Enter the installed slot number to stash (1-720)",
    "把槽位 #": "Move slot #",
    "的模组移入仓库，腾空该槽位。": "'s mod into the vault, freeing the slot.",
    "是空白槽位。互换只能选已安装槽位；装模组到空槽请用右上「装到空槽」。": "is an empty slot. Swap requires an installed slot; use \"Install to Empty Slot\" for empty ones.",

    // ── Mod Tree / conflicts ────────────────────────────────────────────
    "含 CC 槽位": "Include CC slots",
    "同时扫描 CostumeCustomizer 槽位（更慢）": "Also scan CostumeCustomizer slots (slower)",
    "⚡ 冲突检测": "⚡ Detect Conflicts",
    "解析每个 ini 的 hash=，找互相顶替的模组": "Parse hash= in each ini to find overriding mods",
    "🔄 刷新": "🔄 Refresh",
    "正在读取 Mods 目录…": "Reading Mods directory…",
    "左侧选择一个模组查看详情": "Select a mod on the left to view details",
    "DISABLED 前缀改名即可开关，不动内容": "Toggle by adding/removing the DISABLED prefix; contents untouched",
    "已启用": "Enabled",
    "已关闭": "Disabled",
    "仅冲突": "Conflicts Only",
    "检测中…": "Detecting…",
    "未发现 hash 冲突": "No hash conflicts found",
    "✓ 未发现 hash 冲突": "✓ No hash conflicts found",
    "组 hash 冲突，涉及": "Group hash conflict involving",
    "个模组争用": "mods competing",
    "后加载的会顶掉先加载的（这里只标记，不删除任何文件）": "Later-loaded mods override earlier ones (flagged only; no files deleted)",
    "个被关闭（DISABLED）的 ini，它们不参与冲突判定": "disabled (DISABLED) inis excluded from conflict detection",
    "冲突明细（": "Conflict details (",
    "组 · 点模组名可跳转）": "groups · click a mod name to jump)",
    "个 hash，用时": "hashes, took",
    "关闭 = 给文件夹或 ini 加 DISABLED 前缀，3Dmigoto 找不到路径就不会加载；": "Disable = add DISABLED prefix to a folder or ini so 3Dmigoto skips it;",
    "启用": "Enable",
    "关闭": "Disable",
    "启用 /": "Enable /",
    "文件内容、体积都不变，随时可原样启用。": "File contents and size stay unchanged; can be re-enabled anytime.",
    "ini 文件（可单独开关）": "ini files (individually toggleable)",
    "无预览图": "No preview",
    "点击预览 · 右键打开": "Click to preview · right-click to open",
    "点击看这个模组的详情": "Click to view this mod's details",
    "点击定位到该组第一个槽位": "Click to locate the first slot in this group",
    "在网格中定位并选中": "Locate and select in grid",
    "在资源管理器中打开": "Open in Explorer",
    "📁 打开位置": "📁 Open Location",
    "📂 在资源管理器中打开": "📂 Open in Explorer",
    "清空槽位内容（保留槽位）": "Clear slot contents (keep the slot)",
    "清空槽位": "Clear Slot",
    "清空": "Clear",
    "确定清空槽位 #": "Clear slot #",
    "只清空该槽位内的模组文件，槽位 #": "Only mod files inside slot #",
    "本身会保留为空槽（总数不变）。": "will be removed; the slot itself stays empty (total count unchanged).",
    "文件不会永久删除——移到:": "Files are not permanently deleted — moved to:",
    "随时可在资源管理器里手动找回。": "You can always recover them manually in Explorer.",
    "内容已清空": "Contents cleared",
    "清空重复模组": "Clear duplicate mods",

    // ── Install modal ───────────────────────────────────────────────────
    "📦 安装模组": "📦 Install Mod",
    "压缩文件": "Archive",
    "文件夹路径": "Folder Path",
    "拖放压缩文件到此处，或点击选择": "Drop an archive here, or click to choose",
    "支持 .zip / .7z / .rar 格式": "Supports .zip / .7z / .rar",
    "📂 选择压缩包文件…": "📂 Choose archive…",
    "📂 选择文件夹…": "📂 Choose folder…",
    "输入或粘贴模组文件夹路径，或点右侧按钮选择…": "Enter or paste a mod folder path, or use the button…",
    "路径应包含 CostumeCustomizerModConfig.xml 的文件夹": "Path should contain CostumeCustomizerModConfig.xml",
    "预览": "Preview",
    "正在解析模组...": "Parsing mod...",
    "文件结构": "File Structure",
    "安装到槽位": "Install to Slot",
    "槽位号 (1-720)": "Slot # (1-720)",
    "查找空闲": "Find Empty",
    "检查槽位": "Check Slot",
    "输入空闲槽位号 (1-720)": "Enter empty slot number (1-720)",
    "请输入 1-720 的槽位号": "Enter a slot number from 1 to 720",
    "请输入有效槽位号 (1-720)": "Enter a valid slot number (1-720)",
    "请输入有效槽位号": "Enter a valid slot number",
    "安装中...": "Installing...",
    "安装": "Install",
    "覆盖安装": "Overwrite Install",
    "备份并替换": "Backup & Replace",
    "安装将自动备份并替换现有模组": "Installation will back up and replace the existing mod",
    "确定要备份并替换吗？": "Back up and replace?",
    "已备份原模组到:": "Original mod backed up to:",
    "模组校验未通过，无法安装": "Mod validation failed; cannot install",
    "✓ 校验通过 — 模组结构有效": "✓ Validation passed — mod structure is valid",
    "✓ 校验通过": "✓ Validation passed",
    "官方原版预览": "Official original preview",
    "原版服装": "Original costume",
    "看原版": "View Original",
    "看模组图": "View Mod Preview",
    "图片不能超过 5MB": "Image must be under 5 MB",
    "图片加载失败": "Image failed to load",
    "文件可能已损坏或格式不支持浏览器预览 请右键用其他软件打开": "File may be corrupt or unsupported by browser preview; right-click to open externally",
    "请右键用其他软件打开": "Right-click to open with another app",
    "不支持预览此文件类型": "Preview not supported for this file type",
    "不支持预览此文件类型，请右键用其他软件打开": "Preview not supported; right-click to open with another app",
    "👁️ 预览文件": "👁️ Preview File",
    "用默认程序打开": "Open with default app",
    "🔗 用默认程序打开": "🔗 Open with default app",
    "📋 选择其他软件打开...": "📋 Open with…",
    "已用默认程序打开": "Opened with default app",
    "已弹出「打开方式」对话框": "Open-with dialog shown",
    "... (内容过长，已截断。请右键用其他软件打开查看完整内容)": "... (truncated; right-click to view full content in another app)",
    "... (已截断)": "... (truncated)",
    "按 Esc 或点击图片外区域关闭": "Press Esc or click outside the image to close",
    "内容过长，已截断。请右键用其他软件打开查看完整内容": "Content truncated; right-click to view full content in another app",
    "不支持的格式，仅支持 .zip/.7z/.rar": "Unsupported format; only .zip/.7z/.rar allowed",
    "浏览器模式请手动粘贴路径": "In browser mode, please paste the path manually",

    // ── Mix & Match / Presets ───────────────────────────────────────────
    "🎨 混搭预设": "🎨 Mix & Match Presets",
    "+ 新建混搭": "+ New Mix",
    "暂无混搭预设，点击「新建混搭」创建": "No mixes yet — click \"New Mix\" to create one",
    "构建混搭": "Build Mix",
    "混搭名称 (如: 夏日混搭)": "Mix name (e.g. Summer Mix)",
    "Common 体型": "Common Body",
    "Honoka 体型": "Honoka Body",
    "Marie 体型": "Marie Body",
    "备注 (可选)": "Note (optional)",
    "快速添加": "Quick Add",
    "添加到组件": "Add to Component",
    "服装组件 — 每个组件可选不同模组": "Costume Components — each can use a different mod",
    "截图参考": "Screenshot Reference",
    "📷 点击上传游戏截图": "📷 Click to upload a game screenshot",
    "方便查看混搭效果": "Helps preview the combined look",
    "取消": "Cancel",
    "保存混搭": "Save Mix",
    "编辑混搭": "Edit Mix",
    "删除混搭": "Delete Mix",
    "确定删除混搭「": "Delete mix \"",
    "」安装到一个空闲槽位。": "\" into an empty slot.",
    "即将激活混搭「": "About to activate mix \"",
    "将先清除所有服装类别，再依次激活每个组件。": "All costume categories will be cleared first, then each component activated in order.",
    "请至少配置一个服装组件": "Please configure at least one costume component",
    "请输入混搭名称": "Enter a mix name",
    "将自动创建备份文件。": "A backup file will be created automatically.",
    "清除所有服装类别...": "Clearing all costume categories...",
    "预设": "Presets",
    "预设数": "Preset Count",
    "加入混搭 (选择组件)": "Add to Mix (choose component)",
    "预设中没有组件": "Preset has no components",
    "预设未找到": "Preset not found",
    "替换组件": "Replace Component",
    "组件 ·": "Components ·",
    "| 组件数:": "| Components:",
    "个组件 · 共": "components · total",
    "效果:": "Effect:",
    "配置:": "Config:",

    // ── Duplicates / status / confirm ───────────────────────────────────
    "⚠ 重复模组": "⚠ Duplicate Mods",
    "暂无重复": "No duplicates",
    "🔍 只看重复槽位（按组分簇排列）": "🔍 Duplicates only (grouped)",
    "只看重复\"模式下，把同组重复槽位排在一起（组顺序": "In \"Duplicates only\" mode, group duplicate slots together (group order",
    "弹窗中的组顺序）": "matches order in the popover)",
    "同名但内容不同（非重复，可放心保留）": "Same name but different content (not a duplicate; safe to keep)",
    "(原模组将备份为 .slot": "(original mod will be backed up as .slot",
    "装于 \"": "Installed at \"",
    "组）": "groups)",
    "重复安装\"": "\"Duplicate Install\"",
    "重复检查\" to retry": "\"Check Duplicates\" to retry",
    "未发现重复安装的模组": "No duplicate installed mods found",
    "组 hash 冲突": "Group hash conflict",
    "（本模组）": "(this mod)",
    "（仅显示前": "(showing first",
    "（扫描": "(scan",
    "… 还有": "… plus",
    "...还有": "... plus",
    "确认操作": "Confirm Action",
    "确定": "OK",
    "继续?": "Continue?",
    "下一步": "Next",
    "返回": "Back",
    "← 返回重新选择": "← Back to reselect",
    "← 重新选择": "← Reselect",
    "说明": "Info",
    "详情...": "Details...",
    "加载中...": "Loading...",
    "保存中...": "Saving...",
    "扫描中...": "Scanning...",
    "检查中...": "Checking...",
    "检测失败": "Detection Failed",
    "检测失败：": "Detection failed:",
    "处理失败": "Operation Failed",
    "处理失败：": "Operation failed:",
    "操作失败：": "Operation failed:",
    "未设置": "Not set",

    // ── Skins (HI-METAL) ────────────────────────────────────────────────
    "📂 角色文件夹": "📂 Character Folder",
    "⟳ 全部更新 ini": "⟳ Regenerate All ini",
    "⚙ 清理 SkinSwitch": "⚙ Clean SkinSwitch",
    "🩺 体检": "🩺 Health Check",
    "🔍 检查更新": "🔍 Check Updates",
    "🔁 同步": "🔁 Sync",
    "🔄 重新扫描": "🔄 Rescan",
    "📂 目录": "📂 Folder",
    "✏ 换目录": "✏ Change Folder",
    "还没设置 HI-METAL 皮肤目录": "HI-METAL skin folder not set yet",
    "选皮肤根目录（里面有 Amy / Fiona 这类角色文件夹 + 哈希表.txt）": "Select the skin root (contains character folders like Amy / Fiona plus the hash table)",
    "例如 F:\\...\\Mods\\Skins\\HI-METAL v4": "e.g. F:\\...\\Mods\\Skins\\HI-METAL v4",
    "浏览…": "Browse…",
    "使用此目录": "Use This Folder",
    "请先填目录": "Please enter a folder first",
    "未配置皮肤目录": "Skin folder not configured",
    "更换皮肤根目录": "Change skin root folder",
    "打开当前选中角色的文件夹，自己把 .dds 放进去，再点详情栏的「更新 ini」": "Open the selected character's folder, drop .dds files in, then click \"Update ini\" in the detail panel",
    "按目录现有贴图，一次性重排全部角色的 ini 并同步各自的 readme_info.txt（先预检，确认后才写）": "Rebuild all characters' ini from current textures and sync readme_info.txt (pre-check first)",
    "停用遗留的 SkinSwitch.ini（它跨文件赋值，会被 3Dmigoto 判成上千条 Unrecognised entry），切换改由各角色 ini 自带的 [KeySwitch] 负责": "Disable legacy SkinSwitch.ini (its cross-file assignments cause thousands of 3Dmigoto warnings); switching is handled by each character's own [KeySwitch]",
    "查重复的角色 ini、贴图数不符、日志报错": "Check duplicate character inis, texture count mismatches, log errors",
    "对比磁盘与上次扫描": "Compare disk with last scan",
    "重新扫描并重新生成 INI": "Rescan and regenerate INI",
    "重新扫描角色与贴图": "Rescan characters and textures",
    "正在读取皮肤目录…": "Reading skin folder…",
    "🩺 体检结果": "🩺 Health Check Results",
    "一键停用重复 ini": "Disable Duplicate ini",
    "清理 d3dx_user.ini": "Clean d3dx_user.ini",
    "删除 d3dx_user.ini？": "Delete d3dx_user.ini?",
    "它只是 3Dmigoto 的持久化设置缓存，删掉后下次启动会自动重建；": "It is only 3Dmigoto's persistent cache and will be recreated on next launch;",
    "模组的颜色/开关状态会回到 ini 里的默认值（会自动备份）。": "Mod color/toggle states will return to ini defaults (a backup is created).",
    "全局切换": "Global Switch",
    "◀ 全部上一个": "◀ All Previous",
    "全部下一个 ▶": "All Next ▶",
    "游戏内 F5/F6 手动切换不受影响": "In-game F5/F6 manual switching is unaffected",
    "左侧选一个角色，查看它的全部皮肤": "Select a character on the left to see all skins",
    "可直接跳到某一张，也能给每张加备注名和截图": "Jump directly to any skin, or add a note and screenshot to each",
    "宫格里每张贴图占一格，可加备注名和截图": "Each texture fills one tile; you can add notes and screenshots",
    "正在逐个角色切换…": "Switching character by character…",
    "请勿切换窗口，等待按键发送完成...": "Do not switch windows; wait for key sending to finish...",
    "🎮 发送中...": "🎮 Sending...",
    "正在预检各角色 ini…": "Pre-checking character inis…",
    "正在更新全部角色…": "Updating all characters…",
    "正在检查…": "Checking…",
    "已同步": "Synced",
    "已更新": "Updated",
    "已重置": "Reset",
    "已切换": "Switched",
    "没有变化（": "No changes (",
    "；已跳过": "; skipped",
    "检测到变化：": "Changes detected:",
    "过期角色：": "Outdated characters:",
    "更新失败的角色：": "Characters that failed to update:",
    "新增角色": "New characters",
    "消失角色": "Removed characters",
    "贴图数量变化": "Texture count changed",
    "哈希变化": "Hash changed",
    "目标位置：": "Target:",
    "张皮肤": "skins",
    "张配预览图": "with preview images",
    "张图片": "images",
    "个角色": "characters",
    "个角色 /": "characters /",
    "角色 /": "Characters /",
    "角色 ·": "Character ·",
    "张）": "images)",
    "直达码": "Direct Code",
    "· 直达码": "· Direct Code",
    "· 按住鼠标拖一个框": "· Drag a selection box",
    "不框选 = 整张都要": "No selection = use whole image",
    "先拖一个框，或点「整张都用」": "Drag a box first, or click \"Use Whole Image\"",
    "整张都用": "Use Whole Image",
    "用框选的这块": "Use Selected Area",
    "📷 截取游戏窗口": "📷 Capture Game Window",
    "🖼 从文件选择": "🖼 Choose from File",
    "从文件选": "Choose File",
    "正在截取游戏窗口…": "Capturing game window…",
    "请确保游戏窗口处于前台！": "Make sure the game window is in the foreground!",
    "截图失败": "Capture Failed",
    "截图失败：": "Capture failed:",
    "截图已保存": "Screenshot saved",
    "删掉这张的截图": "Delete this screenshot",
    "这张预览图尚未加载成功": "This preview image failed to load",
    "用电脑里现成的 png / jpg": "Use an existing png / jpg from your computer",
    "直接抓一张游戏画面，再拖框选要的那块（推荐）": "Capture the game window and drag a selection box (recommended)",
    "点这里：可以直接截一张游戏画面框选，也可以从文件选图": "Click here: capture the game window and crop, or pick an image from disk",
    "📷 截图 / 加图": "📷 Capture / Add Image",
    "✏️ 编辑": "✏️ Edit",
    "📋 复制": "📋 Copy",
    "🗑️ 删除": "🗑️ Delete",
    "📂 打开模组文件夹": "📂 Open Mod Folder",
    "看": "View",
    "看原版": "View Original",
    "删除": "Delete",
    "清空": "Clear",
    "恢复": "Restore",
    "序号归零": "Reset Numbers",
    "↻ 更新 ini": "↻ Update ini",
    "⚡ 一键激活": "⚡ Quick Activate",
    "编辑": "Edit",
    "名称": "Name",
    "备注": "Note",
    "⇄ 互换": "⇄ Swap",
    "下一个 ▶": "Next ▶",
    "◀ 上一个": "◀ Previous",
    "无切换键": "No hotkey",
    "— 不使用 —": "— None —",
    "每个角色原有的 ini 首次会备份成「 .ini.bak」。": "Each character's original ini is backed up as .ini.bak on first update.",
    "▶ readme_info.txt（游戏内手动切换说明）": "▶ readme_info.txt (in-game manual switch guide)",
    "（这个角色目录里还没有 readme_info.txt，点「更新 ini」会生成）": "(No readme_info.txt yet in this folder; click \"Update ini\" to generate)",
    "这张还没有直达码，请先点「⟳ 全部更新 ini」": "No direct code yet — click \"⟳ Regenerate All ini\" first",
    "· 还没有直达码（先点「⟳ 全部更新 ini」）": "· No direct code yet (click \"⟳ Regenerate All ini\" first)",
    "· ⚠ 遗留 SkinSwitch.ini 还在，建议清理": "· ⚠ Legacy SkinSwitch.ini still present; cleanup recommended",
    "· 原版：": "· Original:",
    "角色 ini 唯一、循环数与贴图数一致、各角色 [KeySwitch] 齐全。": "Unique character inis, cycle counts match texture counts, all [KeySwitch] sections present.",
    "个角色靠自身 [KeySwitch] 切换": "characters switch via their own [KeySwitch]",
    "个角色的 ini 都是最新的（readme 会顺手同步）": "characters have up-to-date inis (readme synced too)",
    "个角色 ini 缺节名：": "character inis missing section names:",
    "没发现问题": "No issues found",
    "INI 不存在": "INI missing",
    "请先选一个角色": "Select a character first",

    // ── HotSwap ─────────────────────────────────────────────────────────
    "⚡ HotSwap 实时切换": "⚡ HotSwap Live Switch",
    "HotSwap 未配置": "HotSwap not configured",
    "安全码模式": "Safe-code Mode",
    "槽位 · 安全码": "Slots · Safe-code",
    "使用非物理键码 — 不与物理按键冲突": "Uses non-physical key codes — no conflict with keyboard keys",
    "不冲突物理按键": "No physical key conflicts",
    "检测到": "Detected",
    "个物理按键冲突。": "physical key conflicts.",
    "个物理按键码，点击菜单处理": "physical key codes; click menu to resolve",
    "点击此处重映射": "Click here to remap",
    "安全锁提示": "Safety lock notice",
    "立即重映射": "Remap Now",
    "即将把 HotSwap.ini 的所有按键重映射为幽灵扫描码。": "All keys in HotSwap.ini will be remapped to ghost scan codes.",
    "幽灵扫描码是 DIK 表中未分配的扫描码 (0xE2-0xFE, 0x5A-0x7C)，": "Ghost scan codes are unassigned DIK codes (0xE2-0xFE, 0x5A-0x7C),",
    "3Dmigoto 能通过 DirectInput 接收，但游戏输入系统会忽略。": "accepted by 3Dmigoto via DirectInput but ignored by the game input system.",
    "· F2/F3/F4、Backspace、Tab 等物理键全部替换": "· Physical keys like F2/F3/F4, Backspace, Tab are all replaced",
    "· HotSwap 按键模拟不再冲突你的键盘操作": "· HotSwap key simulation no longer conflicts with your keyboard",
    "· 自动创建 .ini.phantom_bak 备份": "· Creates .ini.phantom_bak backup automatically",
    "是否立即执行幽灵重映射?": "Run ghost remap now?",
    "重映射后 HotSwap 按键将不再冲突你的键盘操作。": "After remapping, HotSwap keys will not conflict with your keyboard.",
    "从备份恢复 HotSwap.ini?": "Restore HotSwap.ini from backup?",
    "♻ 从备份恢复": "♻ Restore Backup",
    "恢复备份": "Restore Backup",
    "即将扩展 HotSwap.ini 到 720 槽位 (8x9x10)。": "About to expand HotSwap.ini to 720 slots (8x9x10).",
    "开始扩展": "Start Expansion",
    "扩展中...": "Expanding...",
    "重映射中...": "Remapping...",
    "激活中...": "Activating...",
    "开始重映射": "Start Remap",
    "开始激活": "Start Activation",
    "开始更新": "Start Update",

    // ── Slots / details / misc ──────────────────────────────────────────
    "槽位号": "Slot #",
    "文件": "File",
    "文件数": "Files",
    "总大小": "Total Size",
    "文件 / 体积": "Files / Size",
    "版本:": "Version:",
    "体型": "Body Type",
    "体型:": "Body:",
    "类别": "Category",
    "服装类别": "Costume Category",
    "纹理:": "Texture:",
    "缓冲:": "Buffer:",
    "配置": "Config",
    "预设": "Presets",
    "已安装:": "Installed:",
    "已安装模组:": "Installed mod:",
    "空槽位": "Empty Slot",
    "尚未选择槽位": "No slot selected",
    "空闲槽位 · 点击安装": "Empty slot · click to install",
    "未找到空闲槽位": "No empty slot found",
    "请输入文件夹路径": "Enter a folder path",
    "请输入混搭名称": "Enter a mix name",
    "请选择图片文件": "Select an image file",
    "路径已修复! settings.json 已更新": "Paths fixed! settings.json updated",
    "路径已经是正确的，无需修复": "Paths are already correct; nothing to fix",
    "settings.json 路径不匹配，建议点击「修复路径」": "settings.json paths do not match; click \"Fix Paths\"",
    "路径应包含 CostumeCustomizerModConfig.xml 的文件夹": "Folder should contain CostumeCustomizerModConfig.xml",
    "正在扫描 720 槽位...": "Scanning 720 slots...",
    "扫描完成，耗时": "Scan complete in",
    "扫描完成:": "Scan complete:",
    "扫描失败:": "Scan failed:",
    "加载失败:": "Load failed:",
    "加载失败：": "Load failed:",
    "读取失败：": "Read failed:",
    "读取中…": "Reading…",
    "打开失败": "Open Failed",
    "打开失败:": "Open failed:",
    "打开失败：": "Open failed:",
    "打开目录失败": "Failed to open folder",
    "打开文件夹选择器失败": "Failed to open folder picker",
    "选择文件夹失败:": "Failed to select folder:",
    "选择文件失败:": "Failed to select file:",
    "删除失败": "Delete Failed",
    "删除失败:": "Delete failed:",
    "删除失败：": "Delete failed:",
    "复制失败:": "Copy failed:",
    "保存失败": "Save Failed",
    "保存失败:": "Save failed:",
    "保存失败：": "Save failed:",
    "设置失败": "Setting Failed",
    "设置失败:": "Setting failed:",
    "设置失败：": "Setting failed:",
    "安装失败": "Install Failed",
    "安装失败:": "Install failed:",
    "恢复失败:": "Restore failed:",
    "迁移失败:": "Relocate failed:",
    "清除失败:": "Clear failed:",
    "移动失败:": "Move failed:",
    "生成失败": "Generate Failed",
    "生成失败：": "Generate failed:",
    "同步失败": "Sync Failed",
    "同步失败：": "Sync failed:",
    "更新失败": "Update Failed",
    "更新失败：": "Update failed:",
    "预检失败": "Pre-check Failed",
    "预检失败：": "Pre-check failed:",
    "体检失败：": "Health check failed:",
    "重置失败": "Reset Failed",
    "清理失败": "Cleanup Failed",
    "清理失败：": "Cleanup failed:",
    "切换失败": "Switch Failed",
    "切换失败：": "Switch failed:",
    "查找失败:": "Search failed:",
    "分析失败:": "Analysis failed:",
    "激活失败:": "Activation failed:",
    "扩展失败:": "Expansion failed:",
    "重映射失败:": "Remap failed:",
    "互换失败:": "Swap failed:",
    "移入失败:": "Stash failed:",
    "上传失败:": "Upload failed:",
    "检查失败:": "Check failed:",
    "检查失败：": "Check failed:",
    "处理中...": "Processing...",
    "修复中...": "Fixing...",
    "修复失败:": "Fix failed:",
    "加载槽位 #": "Loading slot #",
    "详情...": "Details...",
    "已在资源管理器中打开": "Opened in Explorer",
    "已删除": "Deleted",
    "已打开": "Opened",
    "已复制为「": "Copied as \"",
    "已分配 #": "Assigned #",
    "已处理": "Processed",
    "已清理": "Cleaned",
    "已切换到": "Switched to",
    "已切换": "Switched",
    "已保存": "Saved",
    "混搭已创建": "Mix created",
    "混搭已更新": "Mix updated",
    "部分失败": "Partial failure",
    "建议:": "Suggestion:",
    "效果": "Effect",
    "没有变化": "No changes",
    "个": "",
    "个 ·": "",
    "个模组": " mods",
    "个模组 ·": " mods ·",
    "个槽位": " slots",
    "个冲突!": " conflicts!",
    "个子项": " sub-items",
    "个已关": " disabled",
    "这个分组里有": "This group has ",
    "个子Mod被Close": " child mods disabled",
    "其余子Mod仍在Load": "other child mods remain loaded",
    "可以不激活)": " can be left inactive)",
    "解析错误": "Parse Error",
    "个角色": " characters",
    "步": " steps",
    "步成功": " steps succeeded",
    "类": "Type",
    "为": "as",
    "的": "'s",
    "（": " (",
    "）": ")",
    "，是否替换?": ", replace?",
    "：": ":",
    "·": "·",
    "↻": "↻",
    "→": "→",
    "←": "←",
    "成功": "Success",
    "失败": "Failed",
    "警告": "Warning",
    "信息": "Info",
    "备注": "Note",
    "分类": "Category",
    "上衣/连衣裙": "Top / Dress",
    "胸罩": "Bra",
    "内裤": "Panties",
    "裙子": "Skirt",
    "手套": "Gloves",
    "鞋袜": "Socks / Shoes",
    "配饰1": "Accessory 1",
    "配饰2": "Accessory 2",
    "配饰3": "Accessory 3",
    "配饰4": "Accessory 4",
    "BP变体": "BP Variant",
    "截图": "Screenshot",
    "预览图": "Preview",
    "预览": "Preview",
    "替换": "Replace",
    "恢复": "Restore",
    "复制": "Copy",
    "创建": "Create",
    "删除": "Delete",
    "编辑": "Edit",
    "关闭": "Close",
    "确定": "OK",
    "取消": "Cancel",
    "继续": "Continue",
    "返回": "Back",
    "选择": "Choose",
    "搜索": "Search",
    "刷新": "Refresh",
    "重置": "Reset",
    "同步": "Sync",
    "启用": "Enable",
    "禁用": "Disable",
    "安装": "Install",
    "仓库": "Vault",
    "模组": "Mod",
    "槽位": "Slot",
    "皮肤": "Skin",
    "角色": "Character",
    "文件": "File",
    "文件夹": "Folder",
    "路径": "Path",
    "备注": "Note",
    "组合": "Combo",
    "冲突": "Conflict",
    "重复": "Duplicate",
    "空闲": "Empty",
    "已安装": "Installed",
    "已启用": "Enabled",
    "已关闭": "Disabled",
    "体": "Body",
    "名": "Name",
    "大小": "Size",
    "数量": "Count",
    "状态": "Status",
    "操作": "Action",
    "设置": "Settings",
    "更新": "Update",
    "检查": "Check",
    "清理": "Clean",
    "切换": "Switch",
    "发送": "Send",
    "显示": "Show",
    "隐藏": "Hide",
    "打开": "Open",
    "保存": "Save",
    "加载": "Load",
    "截图或上传这张的预览图": "Capture or upload preview for this skin",
    "更换": "Change",
    "全部": "All",
    "无": "None",
    "图": "Image",
    "重": "Duplicates"
  };

  // Sort longest-first so compound phrases win over short words.
  const KEYS = Object.keys(EN).sort((a, b) => b.length - a.length);
  // Only multi-char keys for substring substitution (avoid mangling arbitrary names).
  const SUB_KEYS = KEYS.filter(function (k) { return k.length >= 2; });
  const CJK = /[\u4e00-\u9fff]/;

  let lang = localStorage.getItem("mm_lang") === "en" ? "en" : "zh";
  let applying = false;
  const origText = new WeakMap();
  const origAttr = new WeakMap();
  const SKIP_CLASSES = /^(slot-title|vault-item-title|sk-d-title|mix-title|title|mod-title|detail-title)$/;

  function looksLikeData(s) {
    return /[A-Za-z]:\\|\\\\|\.(dds|png|jpg|jpeg|zip|7z|rar|ini|xml|txt|dat|exe)(\b|$)/i.test(s);
  }

  function translate(s) {
    if (lang !== "en" || !s || !CJK.test(s)) return s;
    if (Object.prototype.hasOwnProperty.call(EN, s)) return EN[s];
    let out = s;
    for (let i = 0; i < SUB_KEYS.length; i++) {
      const k = SUB_KEYS[i];
      if (out.indexOf(k) !== -1) out = out.split(k).join(EN[k]);
    }
    return out;
  }
  window.t = translate;

  const ATTRS = ["title", "placeholder", "alt", "aria-label"];

  function applyNode(node) {
    if (node.nodeType === 3) {
      const raw = origText.has(node) ? origText.get(node) : node.nodeValue;
      if (!origText.has(node)) origText.set(node, raw);
      if (!CJK.test(raw)) return;
      const exact = Object.prototype.hasOwnProperty.call(EN, raw.trim());
      const next = (exact || !looksLikeData(raw)) ? translate(raw) : raw;
      if (node.nodeValue !== next) node.nodeValue = next;
    } else if (node.nodeType === 1) {
      const el = node;
      const skipExactOnly = (el.dataset && el.dataset.noI18n === "1") || SKIP_CLASSES.test(el.className || "");
      for (let i = 0; i < ATTRS.length; i++) {
        const a = ATTRS[i];
        const raw = el.getAttribute(a);
        if (!raw) continue;
        const map = origAttr.get(el) || {};
        if (!(a in map)) map[a] = raw;
        origAttr.set(el, map);
        if (!CJK.test(raw)) continue;
        const exact = Object.prototype.hasOwnProperty.call(EN, raw.trim());
        if (skipExactOnly && !exact) continue;
        if (!exact && looksLikeData(raw)) continue;
        const next = translate(raw);
        if (next !== raw) el.setAttribute(a, next);
      }
      if (skipExactOnly) {
        for (let t = el.firstChild; t; t = t.nextSibling) {
          if (t.nodeType !== 3) continue;
          const raw = origText.has(t) ? origText.get(t) : t.nodeValue;
          if (!origText.has(t)) origText.set(t, raw);
          if (Object.prototype.hasOwnProperty.call(EN, raw.trim())) {
            const next = translate(raw);
            if (t.nodeValue !== next) t.nodeValue = next;
          }
        }
        return;
      }
      for (let c = el.firstChild; c; c = c.nextSibling) applyNode(c);
    }
  }

  function applyDom(root) {
    applying = true;
    try {
      applyNode(root);
    } finally {
      applying = false;
    }
  }

  function restoreDom(root) {
    applying = true;
    try {
      if (root.nodeType === 3) {
        if (origText.has(root)) root.nodeValue = origText.get(root);
      } else if (root.nodeType === 1) {
        const map = origAttr.get(root);
        if (map) for (const a in map) root.setAttribute(a, map[a]);
        for (let c = root.firstChild; c; c = c.nextSibling) restoreDom(c);
      }
    } finally {
      applying = false;
    }
  }

  function updateButton() {
    const btn = document.getElementById("btn-lang");
    const label = document.getElementById("lang-label");
    if (btn) btn.title = lang === "en" ? "切换到中文" : "Switch to English";
    if (label) label.textContent = lang === "en" ? "中" : "EN";
    document.documentElement.lang = lang === "en" ? "en" : "zh-CN";
  }

  window.toggleLang = function () {
    lang = lang === "en" ? "zh" : "en";
    localStorage.setItem("mm_lang", lang);
    if (lang === "en") applyDom(document.body);
    else restoreDom(document.body);
    updateButton();
    if (typeof window.showToast === "function") {
      window.showToast(lang === "en" ? "Language: English" : "语言：简体中文", "success");
    }
  };

  // Translate native dialogs as well.
  ["alert", "confirm", "prompt"].forEach(function (fn) {
    const orig = window[fn];
    if (typeof orig !== "function") return;
    window[fn] = function (msg) {
      const rest = Array.prototype.slice.call(arguments, 1);
      return orig.apply(window, [translate(typeof msg === "string" ? msg : "")].concat(rest));
    };
  });

  // Add X-Lang header to same-origin API calls so backend hints are localized.
  const nativeFetch = window.fetch;
  window.fetch = function (input, init) {
    init = init || {};
    const url = typeof input === "string" ? input : (input && input.url) || "";
    if (url.startsWith("/") || url.startsWith(location.origin)) {
      const headers = new Headers(init.headers || (input && input.headers) || {});
      headers.set("X-Lang", lang);
      init.headers = headers;
    }
    return nativeFetch.call(window, input, init);
  };

  const mo = new MutationObserver(function () {
    if (!applying && lang === "en") applyDom(document.body);
  });

  function init() {
    const qs = new URLSearchParams(location.search).get("lang");
    if (qs === "en" || qs === "zh") {
      lang = qs;
      localStorage.setItem("mm_lang", lang);
    }
    updateButton();
    if (lang === "en") applyDom(document.body);
    mo.observe(document.body, { childList: true, subtree: true, characterData: true });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
