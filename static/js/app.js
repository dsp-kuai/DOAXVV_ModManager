/* ═══════════════════════════════════════════════════════════════
   DOAXVV CC Mod Manager — Frontend Logic
   ═══════════════════════════════════════════════════════════════ */

// ── State ────────────────────────────────────────────────────────
let allSlots = [];
let selectedSlot = null;
let currentSlotData = null;
let currentFilter = { status: "all", body: "all", search: "" };
let duplicateSlots = new Set();        // Set of slot_num flagged as CONFIRMED duplicates (red badge)
let confirmedGroups = [];               // Tier 1 — same title + same preview MD5 + same XML paths
let variantGroups = [];                 // Tier 2 — same preview MD5, different XML paths (shared preview variants)
let possibleGroups = [];                // Tier 3 — same title, different preview MD5
let noPreviewGroups = [];               // Tier 4 — title match but no preview available
let duplicateSummary = null;            // Summary { confirmed, variant, possible, noPreview }
let hotswapConfig = null;               // HotSwap configuration

// CC component categories (from Menu.ini)
const CC_CATEGORIES = [
    { id: 1, name: "上衣/连衣裙", icon: "👕", en: "Shirts/Dresses" },
    { id: 2, name: "胸罩",       icon: "👙", en: "Bras" },
    { id: 3, name: "内裤",       icon: "👖", en: "Panties" },
    { id: 4, name: "裙子",       icon: "👗", en: "Skirts" },
    { id: 5, name: "手套",       icon: "🧤", en: "Gloves" },
    { id: 6, name: "鞋袜",       icon: "👟", en: "Shoes/Socks" },
    { id: 7, name: "配饰1",      icon: "🎀", en: "Accessory 1" },
    { id: 8, name: "配饰2",      icon: "🎀", en: "Accessory 2" },
    { id: 9, name: "配饰3",      icon: "🎀", en: "Accessory 3" },
    { id: 10, name: "配饰4",     icon: "🎀", en: "Accessory 4" },
];

// Mix-and-Match state (component-based)
let installedMods = [];                // Cached list of installed mods for dropdowns
let mixComponents = {};                // {category_id: {slot_num, option, label}}
let editingPresetId = null;            // null = creating new, string = editing existing
let mixScreenshotData = null;          // Base64 screenshot data for current builder
let allPresets = [];                   // Cached preset list
let pendingQuickAddSlot = null;        // {slot_num, title} pending assignment to a category

// Install state
let installPreviewData = null;         // Current mod preview data
let installTab = "archive";             // "archive" or "folder"

// ── DOM refs ─────────────────────────────────────────────────────
const $ = (sel) => document.querySelector(sel);
const slotGrid = $("#slot-grid");
const detailPanel = $("#detail-panel");
const loadingOverlay = $("#loading-overlay");
const loadingSub = $("#loading-sub");

// ── Init ─────────────────────────────────────────────────────────
document.addEventListener("DOMContentLoaded", init);

async function init() {
    bindEvents();
    detectDesktopMode();
    // Check setup status FIRST. If not configured, show first-run wizard
    // and stop here — the rest of the app depends on the CC directory.
    const setupStatus = await checkSetupStatus();
    if (!setupStatus || !setupStatus.configured) {
        showFirstRunModal(setupStatus);
        return;
    }
    await loadStats();
    await loadSlots();
    checkPathStatus();
    loadHotSwapConfig();
    // Await autoCheckDuplicates so duplicate bar is shown before user interacts
    await autoCheckDuplicates();
}

function bindEvents() {
    $("#search-input").addEventListener("input", debounce(handleFilter, 200));
    $("#filter-status").addEventListener("change", handleFilter);
    $("#filter-body").addEventListener("change", handleFilter);
    $("#btn-fix-paths").addEventListener("click", fixPaths);
    $("#btn-rescan").addEventListener("click", rescan);
    $("#btn-duplicates").addEventListener("click", checkDuplicates);
    $("#btn-hotswap-expand").addEventListener("click", expandHotSwap);
    const phantomBtn = $("#btn-phantom-remap");
    if (phantomBtn) phantomBtn.addEventListener("click", remapToPhantom);

    // Mix-and-Match
    $("#btn-mixmatch").addEventListener("click", toggleMixPanel);
    $("#btn-new-mix").addEventListener("click", () => openMixBuilder());
    $("#btn-save-mix").addEventListener("click", saveMix);

    // Screenshot upload
    const screenshotInput = $("#mix-screenshot-input");
    if (screenshotInput) {
        screenshotInput.addEventListener("change", handleScreenshotUpload);
    }

    // Install
    $("#btn-install").addEventListener("click", openInstallModal);
    const fileInput = $("#install-file-input");
    if (fileInput) fileInput.addEventListener("change", handleArchiveSelect);
    const dropzone = $("#install-dropzone");
    if (dropzone) {
        dropzone.addEventListener("click", () => fileInput.click());
        dropzone.addEventListener("dragover", (e) => { e.preventDefault(); dropzone.classList.add("drag-over"); });
        dropzone.addEventListener("dragleave", () => dropzone.classList.remove("drag-over"));
        dropzone.addEventListener("drop", (e) => {
            e.preventDefault();
            dropzone.classList.remove("drag-over");
            if (e.dataTransfer.files.length > 0) {
                const fakeInput = $("#install-file-input");
                fakeInput.files = e.dataTransfer.files;
                handleArchiveSelect({ target: fakeInput });
            }
        });
    }

    // Batch install dropzone
    const batchFileInput = $("#install-batch-file-input");
    if (batchFileInput) batchFileInput.addEventListener("change", () => {
        // Just update visual hint; the actual upload happens on "分析"
        if (batchFileInput.files.length > 0) {
            const dropzone = $("#install-batch-dropzone");
            if (dropzone) {
                dropzone.querySelector(".dropzone-text").textContent =
                    `已选择 ${batchFileInput.files.length} 个文件`;
            }
        }
    });
    const batchDropzone = $("#install-batch-dropzone");
    if (batchDropzone) {
        batchDropzone.addEventListener("click", () => batchFileInput.click());
        batchDropzone.addEventListener("dragover", (e) => { e.preventDefault(); batchDropzone.classList.add("drag-over"); });
        batchDropzone.addEventListener("dragleave", () => batchDropzone.classList.remove("drag-over"));
        batchDropzone.addEventListener("drop", (e) => {
            e.preventDefault();
            batchDropzone.classList.remove("drag-over");
            if (e.dataTransfer.files.length > 0) {
                batchFileInput.files = e.dataTransfer.files;
                batchDropzone.querySelector(".dropzone-text").textContent =
                    `已选择 ${e.dataTransfer.files.length} 个文件`;
            }
        });
    }
    const slotInput = $("#install-slot-num");
    if (slotInput) slotInput.addEventListener("input", () => updateInstallButton());

    // Settings
    const btnSettings = $("#btn-settings");
    if (btnSettings) btnSettings.addEventListener("click", openSettingsModal);

    // First-run wizard
    bindFirstRunEvents();

    // Settings modal
    bindSettingsEvents();

    // Replace the install modal's "browse" with a real folder-picker
    bindInstallFolderBrowse();

    const screenshotArea = $("#mix-screenshot-area");
    if (screenshotArea) {
        screenshotArea.addEventListener("click", (e) => {
            // Don't trigger if clicking the preview image (it has its own handler)
            if (e.target.tagName !== "IMG") {
                screenshotInput.click();
            }
        });
    }

    // Close context menu on click anywhere
    document.addEventListener("click", hideContextMenu);
    // Close file preview modal on click
    document.addEventListener("keydown", (e) => {
        if (e.key === "Escape") {
            hideContextMenu();
            closeFilePreview();
            closeMixBuilder();
        }
    });
}

// ── API helpers ──────────────────────────────────────────────────
async function api(url, opts = {}) {
    const res = await fetch(url, opts);
    if (!res.ok) {
        const err = await res.json().catch(() => ({ error: res.statusText }));
        throw new Error(err.error || `HTTP ${res.status}`);
    }
    return res.json();
}

// ── Load stats ───────────────────────────────────────────────────
async function loadStats() {
    try {
        const stats = await api("/api/stats");
        $("#stat-total").textContent = stats.total_slots;
        $("#stat-installed").textContent = stats.installed;
        $("#stat-empty").textContent = stats.empty;
        $("#stat-size").textContent = stats.total_size_gb;
    } catch (e) {
        console.error("Stats error:", e);
    }
}

// ── Load all slots ───────────────────────────────────────────────
async function loadSlots() {
    try {
        loadingOverlay.style.display = "flex";
        loadingSub.textContent = "正在扫描 720+ 槽位...";

        const t0 = performance.now();
        allSlots = await api("/api/slots");
        const dt = ((performance.now() - t0) / 1000).toFixed(1);

        loadingSub.textContent = `扫描完成，耗时 ${dt}s`;
        loadingOverlay.style.display = "none";

        renderGrid();
    } catch (e) {
        loadingSub.textContent = `加载失败: ${e.message}`;
        console.error("Load slots error:", e);
    }
}

// ── Filter handling ──────────────────────────────────────────────
function handleFilter() {
    currentFilter.status = $("#filter-status").value;
    currentFilter.body = $("#filter-body").value;
    currentFilter.search = $("#search-input").value.toLowerCase().trim();
    renderGrid();
}

// ── Render slot grid ─────────────────────────────────────────────
function renderGrid() {
    const filtered = allSlots.filter((s) => {
        if (currentFilter.status === "installed" && !s.installed) return false;
        if (currentFilter.status === "empty" && s.installed) return false;
        if (currentFilter.status === "duplicates" && !duplicateSlots.has(s.slot_num)) return false;
        if (currentFilter.body === "common" && !s.installed) return false;
        if (currentFilter.body === "honoka" && !s.has_honoka) return false;
        if (currentFilter.body === "marie" && !s.has_marie) return false;
        if (currentFilter.search) {
            const inTitle = (s.title || "").toLowerCase().includes(currentFilter.search);
            const inNum = String(s.slot_num).includes(currentFilter.search);
            if (!inTitle && !inNum) return false;
        }
        return true;
    });

    $("#result-count").textContent = `${filtered.length} / ${allSlots.length}`;

    // Build HTML
    const html = filtered.map((s) => {
        const classes = ["slot-card"];
        classes.push(s.installed ? "installed" : "empty");
        if (selectedSlot === s.slot_num) classes.push("selected");
        if (duplicateSlots.has(s.slot_num)) classes.push("duplicate");

        const badges = [];
        if (duplicateSlots.has(s.slot_num)) badges.push('<span class="slot-badge dup" title="重复安装">重</span>');
        if (s.has_bp) badges.push('<span class="slot-badge bp">BP</span>');
        if (s.has_honoka) badges.push('<span class="slot-badge honoka">H</span>');
        if (s.has_marie) badges.push('<span class="slot-badge marie">M</span>');

        return `
            <div class="${classes.join(" ")}" data-slot="${s.slot_num}">
                ${s.icon_url
                    ? `<img class="slot-card-icon" src="${s.icon_url}" alt="" loading="lazy"
                         onclick="event.stopPropagation();openImageModal('${s.icon_url}')"
                         onerror="this.remove()">`
                    : ""}
                <div class="slot-card-body">
                    <div class="slot-card-header">
                        <span class="slot-num">#${s.slot_num}</span>
                        ${s.icon_url
                            ? ""
                            : `<span class="slot-status-dot ${s.installed ? "installed" : "empty"}"></span>`}
                    </div>
                    <div class="slot-title">${escapeHtml(s.title || "空闲槽位")}</div>
                    ${badges.length ? `<div class="slot-badges">${badges.join("")}</div>` : ""}
                </div>
            </div>`;
    }).join("");

    slotGrid.innerHTML = html || '<p style="color:var(--text-muted);padding:20px;">无匹配结果</p>';

    // Bind click events
    slotGrid.querySelectorAll(".slot-card").forEach((card) => {
        card.addEventListener("click", () => {
            const num = parseInt(card.dataset.slot);
            selectSlot(num);
        });
    });
}

// ── Select slot & show detail ────────────────────────────────────
async function selectSlot(slotNum) {
    selectedSlot = slotNum;
    renderGrid(); // Update selected state

    detailPanel.innerHTML = `
        <div class="detail-content">
            <div class="loading-overlay" style="position:relative;min-height:200px;">
                <div class="spinner"></div>
                <p class="loading-text" style="font-size:13px;">加载槽位 #${slotNum} 详情...</p>
            </div>
        </div>`;

    try {
        const data = await api(`/api/slots/${slotNum}`);
        currentSlotData = data;
        renderDetail(data);
    } catch (e) {
        detailPanel.innerHTML = `<div class="detail-content"><p style="color:var(--red);">加载失败: ${e.message}</p></div>`;
    }
}

// ── Render detail panel ──────────────────────────────────────────
function renderDetail(data) {
    const statusClass = data.installed ? "installed" : "empty";
    const statusText = data.installed ? "已安装" : "空闲";

    // Body type tags
    const tags = [];
    if (data.installed) tags.push('<span class="tag common">Common</span>');
    if (data.has_honoka) tags.push('<span class="tag honoka">Honoka</span>');
    if (data.has_marie) tags.push('<span class="tag marie">Marie</span>');
    if (data.has_bp) tags.push('<span class="tag bp">BP变体</span>');

    // Preview image - use XML-specified path
    let previewHtml = "";
    if (data.installed) {
        previewHtml = `<img src="/api/preview/${data.slot_num}?type=preview&body=common" alt="preview"
            onerror="this.parentElement.innerHTML='<div class=\\'detail-preview-fallback\\'>无预览图</div>'"
            onclick="openImageModal(this.src)">`;
    } else {
        previewHtml = '<div class="detail-preview-fallback">空闲槽位 — 无模组</div>';
    }

    // Icon images
    let iconsHtml = "";
    if (data.installed && data.images) {
        const iconTypes = [
            { key: "common_icon", label: "C", body: "common" },
            { key: "honoka_icon", label: "H", body: "honoka" },
            { key: "marie_icon", label: "M", body: "marie" },
        ];
        iconsHtml = iconTypes
            .filter((it) => data.images[it.key])
            .map((it) => {
                return `<div class="detail-icon-item" onclick="openImageModal('/api/preview/${data.slot_num}?type=icon&body=${it.body}')">
                    <img src="/api/preview/${data.slot_num}?type=icon&body=${it.body}" alt="icon" onerror="this.style.display='none'">
                    <div class="detail-icon-label">${it.label}</div>
                </div>`;
            }).join("");
    }

    // File tree
    let treeHtml = "";
    if (data.file_tree) {
        treeHtml = `<div class="file-tree" id="file-tree-container">${renderTreeNode(data.file_tree, data.slot_num)}</div>`;
    }

    // Size formatting
    const sizeText = data.total_size_mb > 0
        ? (data.total_size_mb > 1024 ? `${(data.total_size_mb / 1024).toFixed(2)} GB` : `${data.total_size_mb} MB`)
        : "—";

    // Action buttons
    let actionsHtml = "";
    if (data.installed) {
        actionsHtml = `
            <div class="detail-actions">
                <button class="btn btn-primary btn-sm" onclick="openFolder(${data.slot_num})">
                    📂 在资源管理器中打开
                </button>
            </div>`;
    }

    // HotSwap control panel
    let hotswapHtml = "";
    if (data.installed && hotswapConfig && hotswapConfig.valid) {
        const slotSupported = data.slot_num <= hotswapConfig.max_slots;
        const bodyOptions = [];
        if (data.installed) bodyOptions.push(`<option value="1">Common</option>`);
        if (data.has_honoka) bodyOptions.push(`<option value="2">Honoka</option>`);
        if (data.has_marie) bodyOptions.push(`<option value="3">Marie</option>`);

        const categoryOpts = [
            { id: 0, name: "预设" },
            ...CC_CATEGORIES
        ].map(c => `<option value="${c.id}">${c.name}</option>`).join("");
        const optionOpts = Array.from({length: Math.min(data.max_option || 20, 20)}, (_, i) =>
            `<option value="${i+1}">${i+1}</option>`).join("");

        hotswapHtml = `
            <div class="hotswap-panel ${slotSupported ? '' : 'unsupported'}">
                <div class="hotswap-panel-title">
                    ⚡ HotSwap 实时切换
                    ${!slotSupported ? `<span class="hotswap-warning">槽位超出范围 (max ${hotswapConfig.max_slots})</span>` : ''}
                </div>
                ${!hotswapConfig.phantom ? `
                <div class="hotswap-phantom-warning" style="background:var(--red-soft);border:1px solid var(--red);border-radius:var(--radius);padding:8px 10px;margin-bottom:8px;font-size:11px;color:var(--red);">
                    ⚠ 检测到 ${hotswapConfig.phantom_conflicts || 0} 个物理按键冲突！HotSwap 会干扰你的键盘操作。<br>
                    <a href="javascript:void(0)" onclick="remapToPhantom()" style="color:var(--red);text-decoration:underline;font-weight:600;">点击此处重映射为幽灵扫描码</a>
                </div>
                ` : `
                <div style="background:var(--blue-soft);border:1px solid var(--blue);border-radius:var(--radius);padding:6px 10px;margin-bottom:8px;font-size:11px;color:var(--blue);">
                    ✓ 幽灵扫描码模式 — 不冲突物理按键
                </div>
                `}
                <div class="hotswap-controls">
                    <div class="hotswap-field">
                        <label>体型</label>
                        <select id="hs-body-${data.slot_num}" class="filter-select hs-select">
                            ${bodyOptions.join("")}
                        </select>
                    </div>
                    <div class="hotswap-field">
                        <label>类别</label>
                        <select id="hs-cat-${data.slot_num}" class="filter-select hs-select">
                            ${categoryOpts}
                        </select>
                    </div>
                    <div class="hotswap-field">
                        <label>组合</label>
                        <select id="hs-opt-${data.slot_num}" class="filter-select hs-select">
                            ${optionOpts || '<option value="1">1</option>'}
                        </select>
                    </div>
                </div>
                <div class="hotswap-actions">
                    <button class="btn btn-primary btn-sm hs-activate-btn"
                        ${slotSupported ? '' : 'disabled'}
                        onclick="hotswapActivateFromDetail(${data.slot_num})">
                        🎮 激活
                    </button>
                    <button class="btn btn-secondary btn-sm hs-clear-btn"
                        onclick="hotswapClearFromDetail(${data.slot_num})">
                        ✕ 清除
                    </button>
                </div>
                ${hotswapConfig.needs_expansion ? `
                <div class="hotswap-expand-hint">
                    ⚠ 当前仅支持 ${hotswapConfig.max_slots} 槽位，点击顶部「扩展热换」升级到 720
                </div>` : ''}
            </div>`;
    }

    detailPanel.innerHTML = `
        <div class="detail-content">
            <div class="detail-header">
                <span class="detail-slot-num">#${data.slot_num}</span>
                <span class="detail-status-badge ${statusClass}">${statusText}</span>
            </div>

            <div class="detail-title">${escapeHtml(data.title || "空闲槽位")}</div>
            ${data.mod_version ? `<div class="detail-version">版本: ${escapeHtml(data.mod_version)}</div>` : ""}

            <div class="detail-preview">${previewHtml}</div>

            ${iconsHtml ? `<div class="detail-icons">${iconsHtml}</div>` : ""}

            ${tags.length ? `<div class="detail-tags">${tags.join("")}</div>` : ""}

            ${actionsHtml}

            ${hotswapHtml}

            ${data.installed ? `
            <button class="mix-add-btn" onclick="addToMix(${data.slot_num}, '${escapeAttr(data.title || "")}')">
                🎨 加入混搭 (选择组件)
            </button>` : ""}

            <div class="detail-info-grid">
                <div class="info-item">
                    <div class="info-label">预设数</div>
                    <div class="info-value">${data.preset_count || "—"}</div>
                </div>
                <div class="info-item">
                    <div class="info-label">文件数</div>
                    <div class="info-value">${data.file_count || "—"}</div>
                </div>
                <div class="info-item">
                    <div class="info-label">总大小</div>
                    <div class="info-value">${sizeText}</div>
                </div>
                <div class="info-item">
                    <div class="info-label">最大组合</div>
                    <div class="info-value">${data.max_option || "—"}</div>
                </div>
            </div>

            ${data.categories && data.categories.length ? `
            <div class="detail-section-title">服装类别</div>
            <div class="detail-tags">${data.categories.map(c => `<span class="tag common">${escapeHtml(c)}</span>`).join("")}</div>
            ` : ""}

            ${treeHtml ? `
            <div class="detail-section-title">
                文件结构
                <span class="tree-hint">点击预览 · 右键打开</span>
            </div>
            ${treeHtml}
            ` : ""}

            ${data.slot_path ? `<div class="detail-path">${escapeHtml(data.slot_path)}</div>` : ""}
        </div>`;
}

// ── Render file tree node ────────────────────────────────────────
function renderTreeNode(node, slotNum) {
    if (!node) return "";

    const isDir = node.type === "dir";
    const icon = isDir ? "📁" : getFileIcon(node.name);
    const sizeStr = node.size > 0 ? formatSize(node.size) : "";
    const relPath = node.path === "." ? "" : node.path;

    // File extension for preview capability
    const ext = node.name.split(".").pop().toLowerCase();
    const previewable = isPreviewable(ext);

    let rowAttrs = "";
    let rowClasses = "tree-row";
    if (isDir) {
        rowClasses += " dir";
        rowAttrs = `onclick="toggleTree(this)"`;
    } else if (previewable) {
        rowClasses += " file-previewable";
        rowAttrs = `onclick="previewFile(${slotNum}, '${escapeAttr(relPath)}')" oncontextmenu="showFileContextMenu(event, ${slotNum}, '${escapeAttr(relPath)}', '${escapeAttr(node.name)}'); return false"`;
    } else {
        rowClasses += " file";
        rowAttrs = `oncontextmenu="showFileContextMenu(event, ${slotNum}, '${escapeAttr(relPath)}', '${escapeAttr(node.name)}'); return false"`;
    }

    let html = `<div class="tree-node">
        <div class="${rowClasses}" ${rowAttrs}>
            <span class="tree-icon">${icon}</span>
            <span class="tree-name">${escapeHtml(node.name)}</span>
            ${sizeStr ? `<span class="tree-size">${sizeStr}</span>` : ""}
        </div>`;

    if (isDir && node.children && node.children.length > 0) {
        html += `<div class="tree-children">`;
        for (const child of node.children) {
            html += renderTreeNode(child, slotNum);
        }
        html += `</div>`;
    } else if (isDir && node.children === null) {
        html += `<div class="tree-children"><span style="color:var(--text-muted);font-size:11px;padding:2px 6px;">...</span></div>`;
    }

    html += `</div>`;
    return html;
}

function isPreviewable(ext) {
    const imageExts = ["png", "jpg", "jpeg", "gif", "bmp", "webp"];
    const textExts = ["xml", "ini", "txt", "json", "hlsl", "fx", "lua", "py", "log", "cfg", "csv", "md"];
    return imageExts.includes(ext) || textExts.includes(ext);
}

function isImageFile(ext) {
    return ["png", "jpg", "jpeg", "gif", "bmp", "webp"].includes(ext);
}

function isTextFile(ext) {
    return ["xml", "ini", "txt", "json", "hlsl", "fx", "lua", "py", "log", "cfg", "csv", "md"].includes(ext);
}

function isTextureFile(ext) {
    return ["dds", "tga"].includes(ext);
}

function toggleTree(row) {
    const children = row.nextElementSibling;
    if (children && children.classList.contains("tree-children")) {
        children.style.display = children.style.display === "none" ? "block" : "none";
        const icon = row.querySelector(".tree-icon");
        icon.textContent = children.style.display === "none" ? "📁" : "📂";
    }
}

// ── Open folder in Explorer ──────────────────────────────────────
window.openFolder = async function (slotNum) {
    try {
        await api(`/api/open-folder/${slotNum}`, { method: "POST" });
        showToast("已在资源管理器中打开", "success");
    } catch (e) {
        showToast(`打开失败: ${e.message}`, "error");
    }
};

// ── File preview ─────────────────────────────────────────────────
window.previewFile = async function (slotNum, relPath) {
    try {
        const url = `/api/file-preview?slot_num=${slotNum}&path=${encodeURIComponent(relPath)}`;
        const res = await fetch(url);

        // Handle non-200 responses FIRST (before checking content-type)
        if (!res.ok) {
            const errData = await res.json().catch(() => ({ error: res.statusText }));
            showToast(`预览失败: ${errData.error || res.statusText}`, "error");
            return;
        }

        const contentType = res.headers.get("content-type") || "";

        // Image response: binary data, NOT JSON — must not call res.json()
        if (contentType.startsWith("image/")) {
            openImageModal(url, relPath.split(/[\\/]/).pop());
            return;
        }

        // JSON response: text content or unsupported file type
        if (contentType.includes("application/json")) {
            const data = await res.json();
            if (data.type === "text") {
                showTextPreview(data.filename, data.content);
            } else if (data.type === "unsupported") {
                showToast(data.message || "不支持预览此文件类型", "warning");
            } else if (data.error) {
                showToast(`预览失败: ${data.error}`, "error");
            }
            return;
        }

        // Unknown content type — cannot preview
        showToast("不支持预览此文件类型，请右键用其他软件打开", "warning");
    } catch (e) {
        showToast(`预览失败: ${e.message}`, "error");
    }
};

function showTextPreview(filename, content) {
    // Remove existing
    closeFilePreview();

    const modal = document.createElement("div");
    modal.className = "file-preview-modal";
    modal.id = "file-preview-modal";

    // Truncate very long content for display
    const maxLen = 50000;
    const displayContent = content.length > maxLen
        ? content.substring(0, maxLen) + "\n\n... (内容过长，已截断。请右键用其他软件打开查看完整内容)"
        : content;

    modal.innerHTML = `
        <div class="file-preview-content">
            <div class="file-preview-header">
                <span class="file-preview-title">${escapeHtml(filename)}</span>
                <button class="file-preview-close" onclick="closeFilePreview()">✕</button>
            </div>
            <pre class="file-preview-text">${escapeHtml(displayContent)}</pre>
        </div>`;

    modal.addEventListener("click", (e) => {
        if (e.target === modal) closeFilePreview();
    });

    document.body.appendChild(modal);
}

window.closeFilePreview = function () {
    const modal = document.getElementById("file-preview-modal");
    if (modal) modal.remove();
};

// ── Context menu for files ───────────────────────────────────────
window.showFileContextMenu = function (event, slotNum, relPath, filename) {
    hideContextMenu();

    const ext = filename.split(".").pop().toLowerCase();
    const canPreview = isPreviewable(ext);

    const menu = document.createElement("div");
    menu.className = "context-menu";
    menu.id = "context-menu";

    let menuHtml = "";

    // Only show preview option for previewable files
    if (canPreview) {
        menuHtml += `<div class="context-menu-item" onclick="previewFile(${slotNum}, '${escapeAttr(relPath)}'); hideContextMenu();">
            👁️ 预览文件
        </div>`;
    }

    menuHtml += `
        <div class="context-menu-item" onclick="openFileDirect(${slotNum}, '${escapeAttr(relPath)}'); hideContextMenu();">
            🔗 用默认程序打开
        </div>
        <div class="context-menu-item" onclick="openWithDialog(${slotNum}, '${escapeAttr(relPath)}'); hideContextMenu();">
            📋 选择其他软件打开...
        </div>
        <div class="context-menu-divider"></div>
        <div class="context-menu-item context-menu-info">
            📄 ${escapeHtml(filename)}
        </div>`;

    menu.innerHTML = menuHtml;

    // Position menu at cursor, clamping to viewport
    const x = Math.min(event.clientX, window.innerWidth - 220);
    const y = Math.min(event.clientY, window.innerHeight - 160);
    menu.style.left = x + "px";
    menu.style.top = y + "px";

    document.body.appendChild(menu);
};

function hideContextMenu() {
    const menu = document.getElementById("context-menu");
    if (menu) menu.remove();
}

// ── Open file with default app ───────────────────────────────────
window.openFileDirect = async function (slotNum, relPath) {
    try {
        await api("/api/open-file", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ slot_num: slotNum, path: relPath }),
        });
        showToast("已用默认程序打开", "success");
    } catch (e) {
        showToast(`打开失败: ${e.message}`, "error");
    }
};

// ── Open "Open with" dialog ──────────────────────────────────────
window.openWithDialog = async function (slotNum, relPath) {
    try {
        await api("/api/open-with", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ slot_num: slotNum, path: relPath }),
        });
        showToast("已弹出「打开方式」对话框", "success");
    } catch (e) {
        showToast(`打开失败: ${e.message}`, "error");
    }
};

// ── Image modal ──────────────────────────────────────────────────
window.openImageModal = function (src, filename) {
    const modal = document.createElement("div");
    modal.className = "image-modal";

    const img = document.createElement("img");
    img.src = src;
    img.alt = filename || "preview";
    img.onerror = function () {
        // Image failed to load — show fallback message
        modal.innerHTML = `
            <div class="image-modal-error">
                <div class="image-modal-error-icon">🖼️</div>
                <p>图片加载失败</p>
                <p class="image-modal-error-file">${escapeHtml(filename || "")}</p>
                <p class="image-modal-error-hint">文件可能已损坏或格式不支持浏览器预览<br>请右键用其他软件打开</p>
            </div>`;
    };
    modal.appendChild(img);

    modal.addEventListener("click", () => modal.remove());
    document.body.appendChild(modal);
};

// ── Duplicate check ──────────────────────────────────────────────
async function autoCheckDuplicates() {
    try {
        const result = await api("/api/duplicates");
        updateDuplicateState(result);
    } catch (e) {
        console.error("Auto duplicate check error:", e);
        // Don't show toast on auto-check failure to avoid noise
        // The user can manually click "重复检查" to retry
    }
}

function updateDuplicateState(result) {
    if (!result) return;

    // Four categories:
    //   - confirmed (red badge):   same title + same preview MD5 + same XML paths
    //   - variant (yellow, popover): same title + same preview MD5, different XML paths
    //   - possible (blue, popover): same title, different preview MD5
    //   - no-preview (gray, popover): title match but no preview available
    confirmedGroups = result.confirmed_groups || result.real_duplicate_groups || [];
    variantGroups = result.variant_groups || [];
    possibleGroups = result.possible_groups || [];
    noPreviewGroups = result.no_preview_groups || [];
    duplicateSummary = {
        groups: result.total_duplicate_groups || 0,
        confirmed: result.confirmed_slot_count || 0,
        variant: result.variant_slot_count || 0,
        possible: result.possible_slot_count || 0,
        noPreview: result.no_preview_slot_count || 0,
    };

    // Only "confirmed" duplicates get the red badge.
    duplicateSlots = new Set();
    for (const group of confirmedGroups) {
        if (group.slots) {
            for (const slot of group.slots) {
                duplicateSlots.add(slot);
            }
        }
    }

    updateDupBadge();
    renderGrid();
}

function filterDuplicates() {
    $("#filter-status").value = "duplicates";
    handleFilter();
}

async function checkDuplicates() {
    const btn = $("#btn-duplicates");
    const original = btn.textContent;
    btn.textContent = "检查中...";
    btn.disabled = true;

    try {
        const result = await api("/api/duplicates");
        updateDuplicateState(result);
        const softCount = variantGroups.length + possibleGroups.length + noPreviewGroups.length;
        if (duplicateSlots.size > 0) {
            toggleDupPopover();
        } else if (softCount > 0) {
            showToast(
                `发现 ${variantGroups.length} 个共享预览的变体、` +
                `${possibleGroups.length} 个可能重复、` +
                `${noPreviewGroups.length} 个无预览，请查看浮窗`,
                "warning"
            );
            toggleDupPopover();
        } else {
            showToast("未发现重复安装的模组", "success");
        }
    } catch (e) {
        showToast(`检查失败: ${e.message}`, "error");
    }

    btn.textContent = original || "重复检查";
    btn.disabled = false;
}

// ── Duplicate Badge & Popover ────────────────────────────────────

function updateDupBadge() {
    const badge = $("#dup-badge-icon");
    if (!badge) return;

    // Badge only counts CONFIRMED duplicates (red).
    // All other categories show in the popover but never trigger the badge.
    const softCount = variantGroups.length + possibleGroups.length + noPreviewGroups.length;
    const totalCount = duplicateSlots.size + softCount;
    if (totalCount === 0) {
        badge.style.display = "none";
        closeDupPopover();
        return;
    }

    badge.style.display = "flex";
    const countEl = $("#dup-badge-count");
    if (countEl) {
        countEl.textContent = duplicateSlots.size || "";
    }

    // Visual hint: red when confirmed exist, yellow otherwise.
    badge.classList.toggle("has-confirmed", duplicateSlots.size > 0);
    badge.classList.toggle("has-soft",
        duplicateSlots.size === 0 && softCount > 0);
}

window.toggleDupPopover = function (event) {
    if (event) event.stopPropagation();
    const popover = $("#dup-popover");
    if (!popover) return;

    if (popover.style.display === "none") {
        popover.style.display = "flex";
        updateDupPopoverBody();
    } else {
        popover.style.display = "none";
    }
};

window.closeDupPopover = function () {
    const popover = $("#dup-popover");
    if (popover) popover.style.display = "none";
};

function renderGroupBody(group, slotClass) {
    const slotsHtml = (group.slot_details || []).map(s => `
        <span class="dup-popover-slot ${slotClass}"
              onclick="selectSlot(${s.slot_num}); closeDupPopover();"
              title="版本: ${escapeHtml(s.mod_version || '—')}${s.body_subdirs ? ' · 体型: ' + s.body_subdirs : ''}">
            #${s.slot_num}
        </span>
    `).join("");
    return slotsHtml;
}

function updateDupPopoverBody() {
    const body = $("#dup-popover-body");
    if (!body) return;

    const confirmed = confirmedGroups || [];
    const variants = variantGroups || [];
    const possible = possibleGroups || [];
    const noPreview = noPreviewGroups || [];

    if (!confirmed.length && !variants.length && !possible.length && !noPreview.length) {
        body.innerHTML = '<p style="color:var(--text-muted);text-align:center;padding:12px;">暂无重复</p>';
        return;
    }

    let html = '';

    if (confirmed.length > 0) {
        html += `<button class="dup-popover-filter-btn" onclick="filterDuplicates(); closeDupPopover();">🔍 只看重复槽位</button>`;
    }

    // ── Confirmed duplicates ──
    confirmed.forEach(group => {
        const slotsHtml = renderGroupBody(group, "is-dup");
        html += `
            <div class="dup-popover-group dup-confirmed">
                <div class="dup-popover-group-title">
                    <span class="dup-tag tag-confirmed">重复</span>
                    ${escapeHtml(group.title)}
                    <span class="dup-badge">${group.count}</span>
                </div>
                <div class="dup-popover-reason">${escapeHtml(group.reason || "预览图 MD5 + XML 文件一致")}</div>
                <div class="dup-popover-slots">${slotsHtml}</div>
            </div>`;
    });

    // ── Variants: shared preview, different XML files ──
    if (variants.length > 0) {
        html += `<div class="dup-section-divider"><span>共享预览图的变体（不同网格）</span></div>`;
        variants.forEach(group => {
            const bodyKeys = Array.from(new Set(
                (group.slot_details || []).map(s => s.body_subdirs).filter(Boolean)
            )).join(' / ') || '—';
            const xmlGroups = group.xml_path_groups || '?';
            const slotsHtml = renderGroupBody(group, "is-variant");
            html += `
                <div class="dup-popover-group dup-variant">
                    <div class="dup-popover-group-title">
                        <span class="dup-tag tag-variant">变体</span>
                        ${escapeHtml(group.title)}
                        <span class="dup-badge">${group.count}</span>
                        <span class="dup-body-keys">${escapeHtml(bodyKeys)}</span>
                    </div>
                    <div class="dup-popover-reason">预览图相同，但 XML 中声明了 ${xmlGroups} 组不同的网格文件</div>
                    <div class="dup-popover-slots">${slotsHtml}</div>
                </div>`;
        });
    }

    // ── Possible duplicates: same title, different preview MD5 ──
    if (possible.length > 0) {
        html += `<div class="dup-section-divider"><span>可能重复（标题相同但预览图不同）</span></div>`;
        possible.forEach(group => {
            const slotsHtml = renderGroupBody(group, "is-possible");
            html += `
                <div class="dup-popover-group dup-possible">
                    <div class="dup-popover-group-title">
                        <span class="dup-tag tag-possible">? 可能</span>
                        ${escapeHtml(group.title)}
                        <span class="dup-badge">${group.count}</span>
                    </div>
                    <div class="dup-popover-reason">${escapeHtml(group.reason || "请人工确认是否重复")}</div>
                    <div class="dup-popover-slots">${slotsHtml}</div>
                </div>`;
        });
    }

    // ── No-preview groups: title match but preview missing ──
    if (noPreview.length > 0) {
        html += `<div class="dup-section-divider"><span>标题相同但缺少预览图（无法判定）</span></div>`;
        noPreview.forEach(group => {
            const slotsHtml = renderGroupBody(group, "is-no-preview");
            html += `
                <div class="dup-popover-group dup-no-preview">
                    <div class="dup-popover-group-title">
                        <span class="dup-tag tag-no-preview">无预览</span>
                        ${escapeHtml(group.title)}
                        <span class="dup-badge">${group.count}</span>
                    </div>
                    <div class="dup-popover-reason">${escapeHtml(group.reason || "")}</div>
                    <div class="dup-popover-slots">${slotsHtml}</div>
                </div>`;
        });
    }

    body.innerHTML = html;
}

// Close popover when clicking outside
document.addEventListener("click", (e) => {
    const popover = $("#dup-popover");
    const badge = $("#dup-badge-icon");
    if (popover && popover.style.display !== "none" && badge) {
        if (!popover.contains(e.target) && !badge.contains(e.target)) {
            closeDupPopover();
        }
    }
});

// ── Fix paths ────────────────────────────────────────────────────
async function fixPaths() {
    const btn = $("#btn-fix-paths");
    btn.textContent = "修复中...";
    btn.disabled = true;
    try {
        const result = await api("/api/fix-paths", { method: "POST" });
        if (result.changed) {
            showToast("路径已修复! settings.json 已更新", "success");
            btn.style.display = "none";
        } else {
            showToast("路径已经是正确的，无需修复", "success");
        }
    } catch (e) {
        showToast(`修复失败: ${e.message}`, "error");
    }
    btn.textContent = "修复路径";
    btn.disabled = false;
}

// ── Check path status ────────────────────────────────────────────
async function checkPathStatus() {
    try {
        const status = await api("/api/path-status");
        if (!status.valid) {
            const btn = $("#btn-fix-paths");
            btn.style.animation = "pulse 1.5s ease infinite";
            showToast("settings.json 路径不匹配，建议点击「修复路径」", "warning");
        } else {
            $("#btn-fix-paths").style.display = "none";
        }
    } catch (e) {
        console.error("Path status error:", e);
    }
}

// ── Rescan ───────────────────────────────────────────────────────
async function rescan() {
    const btn = $("#btn-rescan");
    btn.textContent = "扫描中...";
    btn.disabled = true;
    loadingOverlay.style.display = "flex";
    loadingSub.textContent = "正在重新扫描...";

    try {
        const result = await api("/api/scan", { method: "POST" });
        allSlots = await api("/api/slots");
        renderGrid();
        await loadStats();
        // Reset and re-check duplicates after rescan
        await autoCheckDuplicates();
        showToast(`扫描完成: ${result.count} 个槽位`, "success");
    } catch (e) {
        showToast(`扫描失败: ${e.message}`, "error");
    }

    loadingOverlay.style.display = "none";
    btn.textContent = "重新扫描";
    btn.disabled = false;
}

// ── HotSwap ──────────────────────────────────────────────────────
async function loadHotSwapConfig() {
    try {
        const cfg = await api("/api/hotswap/config");
        hotswapConfig = cfg;

        const dot = $("#hotswap-dot");
        const text = $("#hotswap-text");
        const expandBtn = $("#btn-hotswap-expand");
        const phantomBtn = $("#btn-phantom-remap");

        if (!cfg.valid) {
            dot.className = "hotswap-dot inactive";
            text.textContent = "HotSwap 未配置";
            if (phantomBtn) phantomBtn.style.display = "none";
            return;
        }

        // Check phantom status
        const isPhantom = cfg.phantom;
        const conflictCount = cfg.phantom_conflicts || 0;

        if (isPhantom) {
            dot.className = "hotswap-dot phantom";
            text.textContent = `HotSwap ${cfg.max_slots}槽位 · 幽灵码`;
            text.title = "使用幽灵扫描码 — 不与物理按键冲突";
            if (phantomBtn) phantomBtn.style.display = "none";
        } else {
            dot.className = "hotswap-dot warning";
            text.textContent = `HotSwap ${cfg.max_slots}槽位 · ${conflictCount}个物理键冲突!`;
            text.title = `检测到 ${conflictCount} 个物理按键扫描码，点击「幽灵重映射」修复`;
            if (phantomBtn) {
                phantomBtn.style.display = "";
                phantomBtn.textContent = `幽灵重映射 (${conflictCount}冲突)`;
            }
        }

        if (cfg.needs_expansion) {
            if (expandBtn) {
                expandBtn.style.display = "";
                expandBtn.textContent = `扩展到720槽位`;
            }
        } else {
            if (expandBtn) expandBtn.style.display = "none";
        }
    } catch (e) {
        console.error("HotSwap config error:", e);
    }
}

// ── Phantom remap ───────────────────────────────────────────────
async function remapToPhantom() {
    const btn = $("#btn-phantom-remap");
    const conflictCount = hotswapConfig ? (hotswapConfig.phantom_conflicts || 0) : 0;

    let msg = "即将把 HotSwap.ini 的所有按键重映射为幽灵扫描码。\n\n";
    msg += "幽灵扫描码是 DIK 表中未分配的扫描码 (0xE2-0xFE, 0x5A-0x7C)，\n";
    msg += "3Dmigoto 能通过 DirectInput 接收，但游戏输入系统会忽略。\n\n";
    msg += "效果:\n";
    msg += "  · HotSwap 按键模拟不再冲突你的键盘操作\n";
    msg += "  · F2/F3/F4、Backspace、Tab 等物理键全部替换\n";
    msg += "  · 自动创建 .ini.phantom_bak 备份\n\n";
    msg += `当前检测到 ${conflictCount} 个物理按键冲突。\n\n`;
    msg += "请确保游戏未在运行中。\n\n继续?";

    if (!confirm(msg)) return;

    if (btn) {
        btn.disabled = true;
        btn.textContent = "重映射中...";
    }

    try {
        const result = await api("/api/hotswap/remap-phantom", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ backup: true }),
        });

        if (result.success) {
            showToast(result.message, "success");
            if (result.backup_path) {
                console.log("Phantom backup:", result.backup_path);
            }
            await loadHotSwapConfig();
            // Refresh detail panel if open
            if (currentSlot) {
                showSlotDetail(currentSlot);
            }
        } else {
            showToast(result.message, "error");
        }
    } catch (e) {
        showToast(`重映射失败: ${e.message}`, "error");
    }

    if (btn) {
        btn.disabled = false;
        btn.textContent = "幽灵重映射";
    }
}

window.remapToPhantom = remapToPhantom;

window.hotswapActivate = async function (slotNum, bodyType, category, option) {
    bodyType = bodyType || 1;
    category = category !== undefined ? category : 0;
    option = option !== undefined ? option : 1;

    try {
        const result = await api("/api/hotswap/activate", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                slot_num: slotNum,
                body_type: bodyType,
                category: category,
                option: option,
            }),
        });

        if (result.success) {
            showToast(result.message, "success");
        } else if (result.needs_remap) {
            // Safety lock triggered — offer to remap
            const doRemap = confirm(
                result.message + "\n\n是否立即执行幽灵重映射?\n" +
                "重映射后 HotSwap 按键将不再冲突你的键盘操作。"
            );
            if (doRemap) {
                await remapToPhantom();
            }
        } else {
            showToast(result.message, "error");
        }
        return result;
    } catch (e) {
        showToast(`HotSwap 激活失败: ${e.message}`, "error");
        return { success: false, message: e.message };
    }
};

window.hotswapClear = async function (category, bodyType) {
    bodyType = bodyType || 1;
    try {
        const result = await api("/api/hotswap/clear", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ category: category, body_type: bodyType }),
        });
        if (result.success) {
            showToast(result.message, "success");
        } else if (result.needs_remap) {
            const doRemap = confirm(
                result.message + "\n\n是否立即执行幽灵重映射?"
            );
            if (doRemap) {
                await remapToPhantom();
            }
        } else {
            showToast(result.message, "error");
        }
    } catch (e) {
        showToast(`清除失败: ${e.message}`, "error");
    }
};

window.hotswapActivateFromDetail = async function (slotNum) {
    const bodySel = document.getElementById(`hs-body-${slotNum}`);
    const catSel = document.getElementById(`hs-cat-${slotNum}`);
    const optSel = document.getElementById(`hs-opt-${slotNum}`);

    const bodyType = bodySel ? parseInt(bodySel.value) : 1;
    const category = catSel ? parseInt(catSel.value) : 0;
    const option = optSel ? parseInt(optSel.value) : 1;

    const btn = document.querySelector(".hs-activate-btn");
    if (btn) {
        btn.disabled = true;
        btn.textContent = "🎮 发送中...";
    }

    await window.hotswapActivate(slotNum, bodyType, category, option);

    if (btn) {
        btn.disabled = false;
        btn.textContent = "🎮 激活";
    }
};

window.hotswapClearFromDetail = async function (slotNum) {
    const bodySel = document.getElementById(`hs-body-${slotNum}`);
    const catSel = document.getElementById(`hs-cat-${slotNum}`);

    const bodyType = bodySel ? parseInt(bodySel.value) : 1;
    const category = catSel ? parseInt(catSel.value) : 0;

    await window.hotswapClear(category, bodyType);
};

async function expandHotSwap() {
    const btn = $("#btn-hotswap-expand");
    if (!confirm("即将扩展 HotSwap.ini 到 720 槽位 (8x9x10)。\n\n将自动创建备份文件。\n请确保游戏未在运行中。\n\n继续?")) {
        return;
    }

    btn.textContent = "扩展中...";
    btn.disabled = true;

    try {
        const result = await api("/api/hotswap/expand", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ backup: true }),
        });

        if (result.success) {
            showToast(result.message, "success");
            if (result.backup_path) {
                console.log("HotSwap backup:", result.backup_path);
            }
            await loadHotSwapConfig();
        } else {
            showToast(result.message, "error");
        }
    } catch (e) {
        showToast(`扩展失败: ${e.message}`, "error");
    }

    btn.textContent = "扩展热换";
    btn.disabled = false;
}

window.restoreHotSwap = async function () {
    if (!confirm("从备份恢复 HotSwap.ini?")) return;
    try {
        const result = await api("/api/hotswap/restore", { method: "POST" });
        if (result.success) {
            showToast(result.message, "success");
            await loadHotSwapConfig();
        } else {
            showToast(result.message, "error");
        }
    } catch (e) {
        showToast(`恢复失败: ${e.message}`, "error");
    }
};

// ═══ Mix-and-Match System (component-based) ═════════════════════

window.toggleMixPanel = function () {
    const panel = $("#mixmatch-panel");
    if (!panel) return;
    if (panel.style.display === "none") {
        panel.style.display = "flex";
        loadPresets();
    } else {
        panel.style.display = "none";
    }
};

// ── Load installed mods for dropdowns ────────────────────────────

async function loadInstalledMods() {
    if (installedMods.length > 0) return installedMods;
    try {
        const all = await api("/api/slots");
        installedMods = all.filter(s => s.installed);
    } catch (e) {
        console.error("Failed to load installed mods:", e);
        installedMods = [];
    }
    return installedMods;
}

// ── Preset list ──────────────────────────────────────────────────

async function loadPresets() {
    const body = $("#mixmatch-body");
    if (!body) return;
    body.innerHTML = '<p style="color:var(--text-muted);text-align:center;padding:20px;">加载中...</p>';

    try {
        allPresets = await api("/api/presets");
        renderPresetList();
    } catch (e) {
        body.innerHTML = `<p style="color:var(--red);text-align:center;padding:20px;">加载失败: ${e.message}</p>`;
    }
}

function renderPresetList() {
    const body = $("#mixmatch-body");
    if (!body) return;

    if (!allPresets.length) {
        body.innerHTML = '<p style="color:var(--text-muted);text-align:center;padding:20px;">暂无混搭预设，点击「新建混搭」创建</p>';
        return;
    }

    body.innerHTML = allPresets.map(p => renderPresetCard(p)).join("");
}

function renderPresetCard(preset) {
    const bodyTypeNames = { 1: "Common", 2: "Honoka", 3: "Marie" };
    const bodyName = bodyTypeNames[preset.body_type] || "Common";
    const items = preset.items || [];

    // Map items to component names
    const itemTags = items.map(item => {
        const cat = CC_CATEGORIES.find(c => c.id === item.category);
        const catName = cat ? cat.name : `类${item.category}`;
        const catIcon = cat ? cat.icon : "📦";
        return `<span class="preset-item-tag" title="${escapeHtml(item.label || catName)}">${catIcon} ${catName} #${item.slot_num}</span>`;
    }).join("");

    // Screenshot
    let screenshotHtml = "";
    if (preset.screenshot) {
        screenshotHtml = `<img class="preset-card-screenshot"
            src="/api/presets/${preset.id}/screenshot"
            alt="screenshot"
            onclick="openImageModal(this.src, '${escapeAttr(preset.name)}')"
            onerror="this.parentElement.innerHTML='<div class=\\'preset-card-no-screenshot\\'>📷</div>'">`;
    } else {
        screenshotHtml = '<div class="preset-card-no-screenshot">📷</div>';
    }

    return `
        <div class="preset-card" data-preset-id="${preset.id}">
            ${screenshotHtml}
            <div class="preset-card-info">
                <div class="preset-card-name">${escapeHtml(preset.name)}</div>
                <div class="preset-card-meta">${bodyName} · ${items.length}组件 · ${preset.updated_at || ""}</div>
                ${itemTags ? `<div class="preset-card-items">${itemTags}</div>` : ""}
                ${preset.note ? `<div class="preset-card-meta" style="margin-bottom:8px;">📝 ${escapeHtml(preset.note)}</div>` : ""}
                <div class="preset-card-actions">
                    <button class="preset-activate-btn" onclick="activatePreset('${preset.id}', this)">⚡ 一键激活</button>
                    <button class="preset-edit-btn" onclick="editPreset('${preset.id}')">✏️ 编辑</button>
                    <button class="preset-duplicate-btn" onclick="duplicatePreset('${preset.id}')">📋 复制</button>
                    <button class="preset-delete-btn" onclick="deletePreset('${preset.id}')">🗑️ 删除</button>
                </div>
            </div>
        </div>`;
}

// ── Mix Builder (component-based) ────────────────────────────────

window.openMixBuilder = async function (presetId) {
    editingPresetId = presetId || null;
    mixComponents = {};
    mixScreenshotData = null;
    pendingQuickAddSlot = null;

    const modal = $("#mix-builder-modal");
    if (!modal) return;

    // Reset form
    $("#mix-name").value = "";
    $("#mix-body-type").value = "1";
    $("#mix-note").value = "";

    // Reset screenshot
    $("#mix-screenshot-placeholder").style.display = "flex";
    const preview = $("#mix-screenshot-preview");
    preview.style.display = "none";
    preview.src = "";

    // Reset quick-add bar
    $("#mix-quickadd").style.display = "none";

    // Load installed mods for dropdowns
    await loadInstalledMods();

    // Populate quick-add category dropdown
    const quickAddCat = $("#mix-quickadd-cat");
    if (quickAddCat) {
        quickAddCat.innerHTML = CC_CATEGORIES.map(c =>
            `<option value="${c.id}">${c.icon} ${c.name}</option>`
        ).join("");
    }

    // If editing, load preset data
    if (presetId) {
        const preset = allPresets.find(p => p.id === presetId);
        if (preset) {
            $("#mix-name").value = preset.name || "";
            $("#mix-body-type").value = String(preset.body_type || 1);
            $("#mix-note").value = preset.note || "";

            // Load items into mixComponents
            for (const item of (preset.items || [])) {
                mixComponents[item.category] = {
                    slot_num: item.slot_num,
                    option: item.option || 1,
                    label: item.label || "",
                };
            }

            // Load existing screenshot
            if (preset.screenshot) {
                preview.src = `/api/presets/${preset.id}/screenshot`;
                preview.style.display = "block";
                $("#mix-screenshot-placeholder").style.display = "none";
                mixScreenshotData = "__existing__";
            }

            $(".mix-builder-title").textContent = "编辑混搭";
        }
    } else {
        $(".mix-builder-title").textContent = "构建混搭";
    }

    renderMixComponents();
    modal.style.display = "flex";
};

window.closeMixBuilder = function () {
    const modal = $("#mix-builder-modal");
    if (modal) modal.style.display = "none";
    editingPresetId = null;
    mixComponents = {};
    mixScreenshotData = null;
    pendingQuickAddSlot = null;
};

// ── Render component rows ────────────────────────────────────────

function renderMixComponents() {
    const list = $("#mix-components-list");
    if (!list) return;

    list.innerHTML = CC_CATEGORIES.map(cat => {
        const comp = mixComponents[cat.id];
        const isActive = !!comp;

        // Build slot dropdown options
        const slotOptions = ['<option value="">— 不使用 —</option>'] +
            installedMods.map(m =>
                `<option value="${m.slot_num}" ${comp && comp.slot_num === m.slot_num ? "selected" : ""}>` +
                `#${m.slot_num} ${escapeHtml(m.title || "未命名")}</option>`
            ).join("");

        // Build option dropdown (1-20)
        const currentOption = comp ? comp.option : 1;
        const optionOptions = Array.from({length: 20}, (_, i) =>
            `<option value="${i+1}" ${currentOption === i+1 ? "selected" : ""}>${i+1}</option>`
        ).join("");

        return `
            <div class="mix-component-row ${isActive ? "active" : ""}" data-cat="${cat.id}">
                <span class="mix-comp-icon">${cat.icon}</span>
                <span class="mix-comp-name">${cat.name}</span>
                <select class="filter-select mix-comp-slot" onchange="updateMixComponent(${cat.id}, 'slot', this.value)">
                    ${slotOptions}
                </select>
                <select class="filter-select mix-comp-option" onchange="updateMixComponent(${cat.id}, 'option', this.value)">
                    ${optionOptions}
                </select>
                ${isActive ? `<button class="mix-comp-clear" onclick="clearMixComponent(${cat.id})" title="清除">✕</button>` : ""}
            </div>`;
    }).join("");
}

window.updateMixComponent = function (catId, field, value) {
    if (field === "slot") {
        const slotNum = parseInt(value);
        if (!slotNum) {
            // Clear this component
            delete mixComponents[catId];
            renderMixComponents();
            return;
        }
        if (!mixComponents[catId]) {
            mixComponents[catId] = { slot_num: slotNum, option: 1, label: "" };
        } else {
            mixComponents[catId].slot_num = slotNum;
        }
    } else if (field === "option") {
        if (mixComponents[catId]) {
            mixComponents[catId].option = parseInt(value);
        }
    }

    // Update label based on category
    if (mixComponents[catId]) {
        const cat = CC_CATEGORIES.find(c => c.id === catId);
        const mod = installedMods.find(m => m.slot_num === mixComponents[catId].slot_num);
        mixComponents[catId].label = cat ? cat.name : "";
        if (mod) mixComponents[catId].label += ` (${mod.title || ""})`;
    }

    // Re-render to update active state and clear button
    renderMixComponents();
};

window.clearMixComponent = function (catId) {
    delete mixComponents[catId];
    renderMixComponents();
};

// ── Quick-add from detail panel ──────────────────────────────────

window.addToMix = function (slotNum, slotTitle) {
    // Set pending slot for quick-add
    pendingQuickAddSlot = { slot_num: slotNum, title: slotTitle || "" };

    // Open builder if not open
    const modal = $("#mix-builder-modal");
    if (!modal || modal.style.display === "none") {
        openMixBuilder().then(() => {
            showQuickAddBar();
        });
    } else {
        showQuickAddBar();
    }
};

function showQuickAddBar() {
    if (!pendingQuickAddSlot) return;

    const bar = $("#mix-quickadd");
    const slotLabel = $("#mix-quickadd-slot");
    if (bar && slotLabel) {
        slotLabel.textContent = `#${pendingQuickAddSlot.slot_num} ${pendingQuickAddSlot.title}`;
        bar.style.display = "flex";
    }
}

window.quickAddToComponent = function () {
    if (!pendingQuickAddSlot) return;

    const catId = parseInt($("#mix-quickadd-cat").value);
    const cat = CC_CATEGORIES.find(c => c.id === catId);
    if (!cat) return;

    // Check if this category already has a mod
    if (mixComponents[catId]) {
        if (!confirm(`组件「${cat.name}」已分配 #${mixComponents[catId].slot_num}，是否替换?`)) {
            return;
        }
    }

    // Assign slot to component
    mixComponents[catId] = {
        slot_num: pendingQuickAddSlot.slot_num,
        option: 1,
        label: cat.name + ` (${pendingQuickAddSlot.title})`,
    };

    // Clear pending and hide bar
    pendingQuickAddSlot = null;
    $("#mix-quickadd").style.display = "none";

    renderMixComponents();
    showToast(`已分配到「${cat.name}」`, "success");
};

// ── Save preset ──────────────────────────────────────────────────

async function saveMix() {
    const name = $("#mix-name").value.trim();
    if (!name) {
        showToast("请输入混搭名称", "warning");
        return;
    }

    // Collect items from mixComponents
    const items = [];
    for (const catId of Object.keys(mixComponents)) {
        const comp = mixComponents[catId];
        const cat = CC_CATEGORIES.find(c => c.id === parseInt(catId));
        items.push({
            slot_num: comp.slot_num,
            category: parseInt(catId),
            option: comp.option || 1,
            label: cat ? cat.name : comp.label || "",
        });
    }

    if (!items.length) {
        showToast("请至少配置一个服装组件", "warning");
        return;
    }

    const bodyType = parseInt($("#mix-body-type").value) || 1;
    const note = $("#mix-note").value.trim();

    const btn = $("#btn-save-mix");
    btn.disabled = true;
    btn.textContent = "保存中...";

    try {
        let presetId;

        if (editingPresetId) {
            await api(`/api/presets/${editingPresetId}`, {
                method: "PUT",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    name: name,
                    body_type: bodyType,
                    items: items,
                    note: note,
                }),
            });
            presetId = editingPresetId;
        } else {
            const result = await api("/api/presets", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    name: name,
                    body_type: bodyType,
                    items: items,
                    note: note,
                }),
            });
            presetId = result.id;
        }

        // Upload screenshot if new one was selected
        if (mixScreenshotData && mixScreenshotData !== "__existing__") {
            await api(`/api/presets/${presetId}/screenshot`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ image: mixScreenshotData }),
            });
        }

        showToast(editingPresetId ? "混搭已更新" : "混搭已创建", "success");
        closeMixBuilder();
        await loadPresets();
    } catch (e) {
        showToast(`保存失败: ${e.message}`, "error");
    }

    btn.disabled = false;
    btn.textContent = "保存混搭";
}

window.editPreset = function (presetId) {
    openMixBuilder(presetId);
};

window.deletePreset = async function (presetId) {
    const preset = allPresets.find(p => p.id === presetId);
    if (!preset) return;

    if (!confirm(`确定删除混搭「${preset.name}」?`)) return;

    try {
        await api(`/api/presets/${presetId}`, { method: "DELETE" });
        showToast("已删除", "success");
        await loadPresets();
    } catch (e) {
        showToast(`删除失败: ${e.message}`, "error");
    }
};

window.activatePreset = async function (presetId, btnEl) {
    const preset = allPresets.find(p => p.id === presetId);
    if (!preset) {
        showToast("预设未找到", "error");
        return;
    }

    const items = preset.items || [];
    if (!items.length) {
        showToast("预设中没有组件", "warning");
        return;
    }

    // Build item description for confirmation
    const itemDesc = items.map(item => {
        const cat = CC_CATEGORIES.find(c => c.id === item.category);
        const catName = cat ? cat.name : `类${item.category}`;
        const catIcon = cat ? cat.icon : "📦";
        return `${catIcon} ${catName} → #${item.slot_num} (组合${item.option || 1})`;
    }).join("\n");

    const bodyTypeNames = { 1: "Common", 2: "Honoka", 3: "Marie" };
    const bodyName = bodyTypeNames[preset.body_type] || "Common";

    if (!confirm(`即将激活混搭「${preset.name}」\n` +
        `体型: ${bodyName} | 组件数: ${items.length}\n` +
        `─────────────────────\n${itemDesc}\n` +
        `─────────────────────\n` +
        `将先清除所有服装类别，再依次激活每个组件。\n` +
        `请确保游戏窗口处于前台！\n\n继续?`)) {
        return;
    }

    // Disable activate button
    if (btnEl) {
        btnEl.disabled = true;
        btnEl.textContent = "激活中...";
    }

    // Show progress overlay
    showActivationProgress(preset, items.length);

    try {
        const result = await api(`/api/presets/${presetId}/activate`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ clear_first: true }),
        });

        // Hide progress, show results
        hideActivationProgress();
        showActivationResults(result, preset);

    } catch (e) {
        hideActivationProgress();
        showToast(`激活失败: ${e.message}`, "error");
    }

    if (btnEl) {
        btnEl.disabled = false;
        btnEl.textContent = "⚡ 一键激活";
    }
};

// ── Activation progress overlay ──────────────────────────────────

function showActivationProgress(preset, itemCount) {
    hideActivationProgress(); // Remove existing

    const overlay = document.createElement("div");
    overlay.className = "activation-overlay";
    overlay.id = "activation-overlay";

    const totalSteps = itemCount + 1; // +1 for clear step
    const bodyTypeNames = { 1: "Common", 2: "Honoka", 3: "Marie" };
    const bodyName = bodyTypeNames[preset.body_type] || "Common";

    overlay.innerHTML = `
        <div class="activation-progress-box">
            <div class="activation-spinner"></div>
            <div class="activation-title">正在激活混搭</div>
            <div class="activation-preset-name">${escapeHtml(preset.name)}</div>
            <div class="activation-meta">${bodyName} · ${itemCount}个组件 · 共${totalSteps}步</div>
            <div class="activation-steps" id="activation-steps">
                <div class="activation-step active">
                    <span class="activation-step-icon">⏳</span>
                    <span class="activation-step-text">清除所有服装类别...</span>
                </div>
                ${preset.items.map((item, i) => {
                    const cat = CC_CATEGORIES.find(c => c.id === item.category);
                    const catName = cat ? cat.name : `类${item.category}`;
                    const catIcon = cat ? cat.icon : "📦";
                    return `<div class="activation-step pending">
                        <span class="activation-step-icon">${catIcon}</span>
                        <span class="activation-step-text">${catName} → #${item.slot_num}</span>
                    </div>`;
                }).join("")}
            </div>
            <div class="activation-hint">请勿切换窗口，等待按键发送完成...</div>
        </div>`;

    document.body.appendChild(overlay);
}

function hideActivationProgress() {
    const overlay = document.getElementById("activation-overlay");
    if (overlay) overlay.remove();
}

// ── Activation results modal ─────────────────────────────────────

function showActivationResults(result, preset) {
    // Remove existing
    const existing = document.getElementById("activation-result-modal");
    if (existing) existing.remove();

    const details = result.details || [];
    const successCount = details.filter(d => d.success).length;
    const failCount = details.filter(d => !d.success).length;
    const isSuccess = result.success;

    const stepsHtml = details.map(d => {
        const icon = d.success ? "✅" : "❌";
        const cls = d.success ? "success" : "fail";
        return `<div class="result-step ${cls}">
            <span class="result-step-icon">${icon}</span>
            <span class="result-step-label">${escapeHtml(d.label)}</span>
            <span class="result-step-msg">${escapeHtml(d.message || "")}</span>
        </div>`;
    }).join("");

    const bodyTypeNames = { 1: "Common", 2: "Honoka", 3: "Marie" };
    const bodyName = bodyTypeNames[preset.body_type] || "Common";

    const modal = document.createElement("div");
    modal.className = "activation-result-modal";
    modal.id = "activation-result-modal";

    modal.innerHTML = `
        <div class="activation-result-content">
            <div class="activation-result-header ${isSuccess ? 'success' : 'fail'}">
                <span class="activation-result-icon">${isSuccess ? '✅' : '❌'}</span>
                <span class="activation-result-title">${isSuccess ? '激活成功' : '激活失败'}</span>
                <button class="activation-result-close" onclick="this.closest('.activation-result-modal').remove()">✕</button>
            </div>
            <div class="activation-result-body">
                <div class="activation-result-preset">
                    <span class="activation-result-name">${escapeHtml(preset.name)}</span>
                    <span class="activation-result-meta">${bodyName} · ${successCount}/${details.length}步成功</span>
                </div>
                <div class="activation-result-message ${isSuccess ? 'success' : 'fail'}">
                    ${escapeHtml(result.message || '')}
                </div>
                <div class="activation-result-steps">
                    ${stepsHtml}
                </div>
            </div>
            <div class="activation-result-footer">
                <button class="btn btn-secondary" onclick="this.closest('.activation-result-modal').remove()">关闭</button>
            </div>
        </div>`;

    modal.addEventListener("click", (e) => {
        if (e.target === modal) modal.remove();
    });

    document.body.appendChild(modal);

    // Also show a toast
    showToast(result.message, isSuccess ? "success" : "error");
}

// ── Duplicate preset ─────────────────────────────────────────────

window.duplicatePreset = async function (presetId) {
    const preset = allPresets.find(p => p.id === presetId);
    if (!preset) return;

    const newName = `${preset.name} (副本)`;

    try {
        const result = await api("/api/presets", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                name: newName,
                body_type: preset.body_type || 1,
                items: preset.items || [],
                note: preset.note || "",
            }),
        });

        // Copy screenshot if exists
        if (preset.screenshot) {
            try {
                const imgResp = await fetch(`/api/presets/${preset.id}/screenshot`);
                if (imgResp.ok) {
                    const blob = await imgResp.blob();
                    const reader = new FileReader();
                    const base64 = await new Promise(resolve => {
                        reader.onload = () => resolve(reader.result);
                        reader.readAsDataURL(blob);
                    });
                    await api(`/api/presets/${result.id}/screenshot`, {
                        method: "POST",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify({ image: base64 }),
                    });
                }
            } catch (e) {
                console.error("Screenshot copy failed:", e);
            }
        }

        showToast(`已复制为「${newName}」`, "success");
        await loadPresets();
    } catch (e) {
        showToast(`复制失败: ${e.message}`, "error");
    }
};

// ── Screenshot upload ────────────────────────────────────────────

function handleScreenshotUpload(event) {
    const file = event.target.files[0];
    if (!file) return;

    // Validate image type
    if (!file.type.startsWith("image/")) {
        showToast("请选择图片文件", "warning");
        return;
    }

    // Max 5MB
    if (file.size > 5 * 1024 * 1024) {
        showToast("图片不能超过 5MB", "warning");
        return;
    }

    const reader = new FileReader();
    reader.onload = function (e) {
        mixScreenshotData = e.target.result; // Full data URI

        const preview = $("#mix-screenshot-preview");
        const placeholder = $("#mix-screenshot-placeholder");

        preview.src = e.target.result;
        preview.style.display = "block";
        placeholder.style.display = "none";
    };
    reader.readAsDataURL(file);
}

// ── Mod Installation ─────────────────────────────────────────────

function openInstallModal() {
    $("#install-modal").style.display = "flex";
    // Reset state
    installPreviewData = null;
    installTab = "archive";
    $("#install-source").style.display = "";
    $("#install-preview").style.display = "none";
    $("#install-preview-content").style.display = "none";
    $("#install-loading").style.display = "none";
    $("#install-error-box").style.display = "none";
    $("#install-file-input").value = "";
    $("#install-folder-path").value = "";
    $("#install-slot-num").value = "";
    $("#install-slot-info").innerHTML = "";
    $("#btn-do-install").disabled = true;
    // Footer visibility (single-install by default)
    $("#install-footer").style.display = "";
    $("#install-batch-footer").style.display = "none";
    $("#install-batch-preview").style.display = "none";
    switchInstallTab("archive");
}

function closeInstallModal() {
    // Cleanup temp if from archive
    if (installPreviewData && installPreviewData.temp_id) {
        fetch("/api/install/cleanup", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ temp_id: installPreviewData.temp_id }),
        }).catch(() => {});
    }
    // Cleanup any batch temps
    if (batchQueue && batchQueue.length) {
        batchQueue.filter(p => !p.error).forEach(p => {
            fetch("/api/install/cleanup", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ temp_id: p.temp_id }),
            }).catch(() => {});
        });
        batchQueue = [];
        batchDecisions = {};
        batchTargets = {};
    }
    installPreviewData = null;
    $("#install-modal").style.display = "none";
}

function switchInstallTab(tab) {
    installTab = tab;
    $("#tab-archive").classList.toggle("active", tab === "archive");
    $("#tab-folder").classList.toggle("active", tab === "folder");
    $("#tab-batch").classList.toggle("active", tab === "batch");
    $("#install-archive-panel").style.display = tab === "archive" ? "" : "none";
    $("#install-folder-panel").style.display = tab === "folder" ? "" : "none";
    $("#install-batch-panel").style.display = tab === "batch" ? "" : "none";
    // Toggle footer based on tab
    if (tab === "batch") {
        $("#install-footer").style.display = "none";
        $("#install-batch-footer").style.display = "";
    } else {
        $("#install-footer").style.display = "";
        $("#install-batch-footer").style.display = "none";
        $("#install-batch-preview").style.display = "none";
        $("#install-source").style.display = "";
    }
}

function browseInstallFolder() {
    // Try to use Windows folder picker via the backend
    const path = prompt("请输入模组文件夹路径:");
    if (path) {
        $("#install-folder-path").value = path.trim();
    }
}

async function handleArchiveSelect(event) {
    const file = event.target.files[0];
    if (!file) return;

    const ext = file.name.split(".").pop().toLowerCase();
    if (!["zip", "7z", "rar"].includes(ext)) {
        showToast("不支持的格式，仅支持 .zip/.7z/.rar", "warning");
        return;
    }

    // Show preview area with loading
    $("#install-source").style.display = "none";
    $("#install-preview").style.display = "";
    $("#install-loading").style.display = "";
    $("#install-preview-content").style.display = "none";

    const formData = new FormData();
    formData.append("file", file);

    try {
        const resp = await fetch("/api/install/upload", { method: "POST", body: formData });
        const data = await resp.json();

        $("#install-loading").style.display = "none";

        if (data.error) {
            showInstallError(data.error);
            return;
        }

        installPreviewData = data;
        renderInstallPreview(data);
    } catch (e) {
        $("#install-loading").style.display = "none";
        showInstallError(`上传失败: ${e.message}`);
    }
}

async function previewFolder() {
    const folderPath = $("#install-folder-path").value.trim();
    if (!folderPath) {
        showToast("请输入文件夹路径", "warning");
        return;
    }

    $("#install-source").style.display = "none";
    $("#install-preview").style.display = "";
    $("#install-loading").style.display = "";
    $("#install-preview-content").style.display = "none";

    try {
        const resp = await fetch("/api/install/preview-folder", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ folder_path: folderPath }),
        });
        const data = await resp.json();

        $("#install-loading").style.display = "none";

        if (data.error) {
            showInstallError(data.error);
            return;
        }

        installPreviewData = data;
        renderInstallPreview(data);
    } catch (e) {
        $("#install-loading").style.display = "none";
        showInstallError(`预览失败: ${e.message}`);
    }
}

function showInstallError(msg) {
    $("#install-error-box").style.display = "";
    $("#install-error-box").innerHTML = `<div class="install-error-item">❌ ${escapeHtml(msg)}</div>`;
    $("#install-preview-content").style.display = "";
    // Show a "back" button
    $("#install-mod-info").innerHTML = `<button class="btn btn-secondary btn-sm" onclick="resetInstallSource()">← 返回重新选择</button>`;
    $("#install-validation").innerHTML = "";
    $("#install-images").innerHTML = "";
    $("#install-slot-section")?.remove();
    $("#btn-do-install").disabled = true;
}

function resetInstallSource() {
    installPreviewData = null;
    $("#install-source").style.display = "";
    $("#install-preview").style.display = "none";
    $("#install-error-box").style.display = "none";
    $("#install-preview-content").style.display = "none";
    $("#install-batch-preview").style.display = "none";
    $("#install-batch-results").style.display = "none";
    $("#install-batch-footer").style.display = "none";
    batchQueue = [];
    batchDecisions = {};
    batchTargets = {};
    switchInstallTab(installTab);
    $("#btn-do-install").disabled = true;
}

function renderInstallPreview(data) {
    $("#install-preview-content").style.display = "";
    $("#install-error-box").style.display = "none";

    // Mod info
    const bodyTypes = [];
    if (data.has_bp) bodyTypes.push("BP");
    if (data.has_honoka) bodyTypes.push("Honoka");
    if (data.has_marie) bodyTypes.push("Marie");
    if (!bodyTypes.length) bodyTypes.push("Common");

    $("#install-mod-info").innerHTML = `
        <div class="install-back-row">
            <button class="btn btn-secondary btn-sm" onclick="resetInstallSource()">← 重新选择</button>
        </div>
        <div class="install-mod-title">${escapeHtml(data.title || "(未命名模组)")}</div>
        <div class="install-mod-meta">
            ${data.mod_version ? `<span class="install-meta-tag">版本 ${escapeHtml(data.mod_version)}</span>` : ""}
            <span class="install-meta-tag">📦 ${data.file_count} 文件</span>
            <span class="install-meta-tag">💾 ${data.total_size_mb} MB</span>
            ${bodyTypes.map(b => `<span class="install-meta-tag body">${escapeHtml(b)}</span>`).join("")}
        </div>
        <div class="install-mod-stats">
            <span>网格: ${data.mesh_count}</span>
            <span>纹理: ${data.texture_count}</span>
            <span>配置: ${data.config_count}</span>
            <span>缓冲: ${data.buffer_count}</span>
            ${data.preset_count ? `<span>预设: ${data.preset_count}</span>` : ""}
            ${data.categories.length ? `<span>分类: ${data.categories.join(", ")}</span>` : ""}
        </div>
    `;

    // Validation
    let valHtml = "";
    if (data.is_valid) {
        valHtml += '<div class="install-valid-ok">✓ 校验通过 — 模组结构有效</div>';
    }
    if (data.errors && data.errors.length > 0) {
        valHtml += data.errors.map(e => `<div class="install-valid-err">❌ ${escapeHtml(e)}</div>`).join("");
    }
    if (data.warnings && data.warnings.length > 0) {
        valHtml += data.warnings.map(w => `<div class="install-valid-warn">⚠ ${escapeHtml(w)}</div>`).join("");
    }
    if (!valHtml) valHtml = '<div class="install-valid-ok">✓ 校验通过</div>';
    $("#install-validation").innerHTML = valHtml;

    // Preview images
    let imgHtml = "";
    if (data.all_images && data.all_images.length > 0) {
        imgHtml = '<div class="install-img-grid">';
        data.all_images.slice(0, 12).forEach(img => {
            const src = data.temp_id
                ? `/api/install/preview-image?temp_id=${data.temp_id}&path=${encodeURIComponent(img.path)}`
                : `/api/file-preview?path=${encodeURIComponent(img.path)}`;
            imgHtml += `<div class="install-img-item"><img src="${src}" loading="lazy" title="${escapeAttr(img.name)}"></div>`;
        });
        imgHtml += "</div>";
        if (data.all_images.length > 12) {
            imgHtml += `<p class="install-img-more">...还有 ${data.all_images.length - 12} 张图片</p>`;
        }
    }
    $("#install-images").innerHTML = imgHtml;

    // File tree
    if (data.file_tree) {
        $("#install-filetree").innerHTML = renderInstallTree(data.file_tree);
    }

    // Re-add slot section if removed by error
    if (!$("#install-slot-section")) {
        const slotHtml = `
            <div class="install-slot-section" id="install-slot-section">
                <div class="install-slot-title">安装到槽位</div>
                <div class="install-slot-row">
                    <input type="number" id="install-slot-num" min="1" max="720" placeholder="槽位号 (1-720)" class="install-slot-input">
                    <button class="btn btn-secondary btn-sm" onclick="findEmptySlot()">查找空闲</button>
                    <button class="btn btn-secondary btn-sm" onclick="checkSlotInfo()">检查槽位</button>
                </div>
                <div class="install-slot-info" id="install-slot-info"></div>
            </div>
        `;
        const content = $("#install-preview-content");
        content.insertAdjacentHTML("beforeend", slotHtml);
        $("#install-slot-num").addEventListener("input", () => updateInstallButton());
    }

    // Enable install button only if valid
    updateInstallButton();
}

function renderInstallTree(node) {
    if (!node) return "";
    let html = "";
    if (node.type === "file") {
        html += `<div class="tree-item file"><span class="tree-icon">${getFileIcon(node.name)}</span> ${escapeHtml(node.name)} <span class="tree-size">${formatSize(node.size)}</span></div>`;
    } else {
        if (node.path !== ".") {
            html += `<div class="tree-item dir"><span class="tree-icon">📁</span> ${escapeHtml(node.name)}</div>`;
        }
        if (node.children === null) {
            html += `<div class="tree-truncated">... (已截断)</div>`;
        } else if (node.children) {
            html += '<div class="tree-children">';
            node.children.forEach(c => { html += renderInstallTree(c); });
            html += '</div>';
        }
    }
    return html;
}

function toggleInstallFileTree() {
    const tree = $("#install-filetree");
    const arrow = $("#install-filetree-arrow");
    if (tree.style.display === "none") {
        tree.style.display = "";
        arrow.textContent = "▼";
    } else {
        tree.style.display = "none";
        arrow.textContent = "▶";
    }
}

async function findEmptySlot() {
    try {
        const resp = await fetch("/api/install/slots/empty?count=1");
        const data = await resp.json();
        if (data.empty_slots && data.empty_slots.length > 0) {
            const slot = data.empty_slots[0];
            $("#install-slot-num").value = slot;
            checkSlotInfo();
        } else {
            showToast("未找到空闲槽位", "warning");
        }
    } catch (e) {
        showToast(`查找失败: ${e.message}`, "error");
    }
}

async function checkSlotInfo() {
    const slotNum = parseInt($("#install-slot-num").value);
    if (!slotNum || slotNum < 1 || slotNum > 720) {
        $("#install-slot-info").innerHTML = '<span class="slot-info-warn">请输入有效槽位号 (1-720)</span>';
        updateInstallButton();
        return;
    }

    try {
        const resp = await fetch(`/api/install/slot-info/${slotNum}`);
        const data = await resp.json();

        if (data.occupied) {
            const bodyInfo = [];
            if (data.has_bp) bodyInfo.push("BP");
            if (data.has_honoka) bodyInfo.push("Honoka");
            if (data.has_marie) bodyInfo.push("Marie");
            const bodyStr = bodyInfo.length ? ` [${bodyInfo.join(", ")}]` : "";

            $("#install-slot-info").innerHTML = `
                <div class="slot-info-occupied">
                    ⚠ 槽位 #${slotNum} 已安装: <strong>${escapeHtml(data.title || "未知")}</strong>${bodyStr}
                    ${data.mod_version ? ` (v${escapeHtml(data.mod_version)})` : ""}
                    <br><span class="slot-info-replace-hint">安装将自动备份并替换现有模组</span>
                </div>
            `;
        } else {
            $("#install-slot-info").innerHTML = `<div class="slot-info-empty">✓ 槽位 #${slotNum} 为空闲</div>`;
        }
        updateInstallButton();
    } catch (e) {
        $("#install-slot-info").innerHTML = `<span class="slot-info-warn">检查失败: ${escapeHtml(e.message)}</span>`;
    }
}

function updateInstallButton() {
    const btn = $("#btn-do-install");
    if (!btn) return;
    const slotNum = parseInt($("#install-slot-num")?.value || "0");
    const hasValidMod = installPreviewData && installPreviewData.is_valid;
    btn.disabled = !(hasValidMod && slotNum >= 1 && slotNum <= 720);
}

// ── Batch install ────────────────────────────────────────────────

let batchQueue = [];              // Array of preview dicts from server
let batchDecisions = {};          // temp_id -> "skip" | "replace" | "next_empty"
let batchTargets = {};            // temp_id -> slot_num (only for "replace")
let batchConflictViewer = null;    // Currently viewed conflict diff

async function browseBatchFolder() {
    const path = await pickFolder();
    if (path) $("#install-batch-folder-path").value = path;
}

async function previewBatch() {
    const folderPath = $("#install-batch-folder-path").value.trim();
    const files = $("#install-batch-file-input").files;

    if (!folderPath && (!files || files.length === 0)) {
        showToast("请选择压缩文件或文件夹", "warning");
        return;
    }

    // Show batch preview area, hide source
    $("#install-source").style.display = "none";
    $("#install-batch-preview").style.display = "";
    $("#install-batch-list").innerHTML = '<div class="batch-loading"><div class="spinner"></div><p>正在分析模组...</p></div>';

    try {
        const fd = new FormData();
        if (folderPath) fd.append("folder_path", folderPath);
        if (files) {
            for (const f of files) fd.append("file", f, f.name);
        }

        const resp = await fetch("/api/install/batch-upload", {
            method: "POST",
            body: fd,
        });
        const data = await resp.json();
        if (!resp.ok || data.error) {
            $("#install-batch-list").innerHTML =
                `<div class="install-error-box">❌ ${escapeHtml(data.error || "请求失败")}</div>`;
            return;
        }
        batchQueue = data.previews || [];
        // Reset decisions
        batchDecisions = {};
        batchTargets = {};
        for (const p of batchQueue) {
            if (p.error) continue;
            // Default: install to next empty slot. If similar exists, default to "skip".
            const similar = p.similar_installed || [];
            batchDecisions[p.temp_id] = similar.length > 0 ? "skip" : "next_empty";
        }
        renderBatchList();
        renderBatchSummary();
    } catch (e) {
        $("#install-batch-list").innerHTML =
            `<div class="install-error-box">❌ ${escapeHtml(e.message)}</div>`;
    }
}

function renderBatchList() {
    const list = $("#install-batch-list");
    if (!batchQueue.length) {
        list.innerHTML = '<div class="batch-empty">没有可用的模组</div>';
        return;
    }

    const html = batchQueue.map((p, idx) => renderBatchItem(p, idx)).join("");
    list.innerHTML = html;
}

function renderBatchItem(p, idx) {
    if (p.error) {
        return `
            <div class="batch-item batch-item-error">
                <div class="batch-item-head">
                    <span class="batch-item-num">${idx + 1}</span>
                    <span class="batch-item-name">${escapeHtml(p.name || p.source_path || "未知")}</span>
                </div>
                <div class="batch-item-error-msg">❌ ${escapeHtml(p.error)}</div>
            </div>`;
    }

    const similar = p.similar_installed || [];
    const conflictBadge = similar.length > 0
        ? `<span class="batch-badge batch-badge-warn">⚠ 与 ${similar.length} 个已安装模组相似</span>`
        : "";
    const validityBadge = p.is_valid
        ? '<span class="batch-badge batch-badge-ok">✓ 通过校验</span>'
        : `<span class="batch-badge batch-badge-err">✗ 校验失败</span>`;
    const errorsHtml = (p.errors || []).length
        ? `<div class="batch-item-errors">${p.errors.map(e => `<div>• ${escapeHtml(e)}</div>`).join("")}</div>`
        : "";

    // Similar mods list with action buttons
    let conflictHtml = "";
    if (similar.length > 0) {
        conflictHtml = `
            <div class="batch-item-conflicts">
                <div class="batch-item-conflicts-title">可能冲突的已安装模组:</div>
                ${similar.map(s => `
                    <div class="batch-conflict-row">
                        <div class="batch-conflict-info">
                            <span class="batch-conflict-slot">#${s.slot_num}</span>
                            <span class="batch-conflict-title">${escapeHtml(s.title || "(无标题)")}</span>
                            <span class="batch-conflict-match">匹配方式: ${s.match === "mod_id" ? "mod_id" : "title"}</span>
                        </div>
                        <div class="batch-conflict-actions">
                            <button class="btn btn-secondary btn-sm" onclick="compareBatchMod('${p.temp_id}', ${s.slot_num})">📋 对比文件</button>
                        </div>
                    </div>
                `).join("")}
            </div>`;
    }

    const decision = batchDecisions[p.temp_id] || "next_empty";
    const targetSlot = batchTargets[p.temp_id] || "";

    return `
        <div class="batch-item" data-temp-id="${p.temp_id}">
            <div class="batch-item-head">
                <span class="batch-item-num">${idx + 1}</span>
                <span class="batch-item-name">${escapeHtml(p.title || "(无标题)")}</span>
                <span class="batch-item-version">${escapeHtml(p.mod_version || "")}</span>
                ${validityBadge}
                ${conflictBadge}
            </div>
            <div class="batch-item-meta">
                <span>📁 ${p.file_count} 文件</span>
                <span>💾 ${p.total_size_mb || 0} MB</span>
                ${p.source_path ? `<span class="batch-item-src" title="${escapeAttr(p.source_path)}">${escapeHtml((p.source_path || "").split(/[\\/]/).pop())}</span>` : ""}
            </div>
            ${errorsHtml}
            ${conflictHtml}
            <div class="batch-item-decision">
                <span class="batch-item-decision-label">操作:</span>
                <label class="batch-decision-opt ${decision === "next_empty" ? "active" : ""}">
                    <input type="radio" name="decision-${p.temp_id}" value="next_empty"
                        ${decision === "next_empty" ? "checked" : ""}
                        onchange="setBatchDecision('${p.temp_id}', 'next_empty')">
                    <span>安装到下一个空槽位</span>
                </label>
                <label class="batch-decision-opt ${decision === "replace" ? "active" : ""}">
                    <input type="radio" name="decision-${p.temp_id}" value="replace"
                        ${decision === "replace" ? "checked" : ""}
                        onchange="setBatchDecision('${p.temp_id}', 'replace')">
                    <span>替换槽位</span>
                    <input type="number" min="1" max="720" placeholder="槽位 #" value="${targetSlot}"
                        class="batch-replace-input"
                        onchange="setBatchTarget('${p.temp_id}', this.value)">
                </label>
                <label class="batch-decision-opt ${decision === "skip" ? "active" : ""}">
                    <input type="radio" name="decision-${p.temp_id}" value="skip"
                        ${decision === "skip" ? "checked" : ""}
                        onchange="setBatchDecision('${p.temp_id}', 'skip')">
                    <span>跳过</span>
                </label>
            </div>
        </div>`;
}

function setBatchDecision(tempId, decision) {
    batchDecisions[tempId] = decision;
    // Update radio visual state
    const item = document.querySelector(`.batch-item[data-temp-id="${tempId}"]`);
    if (item) {
        item.querySelectorAll(".batch-decision-opt").forEach(el => el.classList.remove("active"));
        const labels = item.querySelectorAll(".batch-decision-opt");
        labels.forEach((lbl) => {
            const input = lbl.querySelector("input[type=radio]");
            if (input && input.value === decision) lbl.classList.add("active");
        });
    }
}

function setBatchTarget(tempId, slotStr) {
    const n = parseInt(slotStr);
    if (n >= 1 && n <= 720) batchTargets[tempId] = n;
    else delete batchTargets[tempId];
}

function renderBatchSummary() {
    const summary = $("#install-batch-summary");
    const total = batchQueue.filter(p => !p.error).length;
    const errors = batchQueue.filter(p => p.error).length;
    const toInstall = batchQueue.filter(p => !p.error && batchDecisions[p.temp_id] !== "skip").length;
    const toReplace = batchQueue.filter(p => !p.error && batchDecisions[p.temp_id] === "replace").length;
    const toSkip = batchQueue.filter(p => !p.error && batchDecisions[p.temp_id] === "skip").length;
    const toNext = batchQueue.filter(p => !p.error && batchDecisions[p.temp_id] === "next_empty").length;
    summary.innerHTML = `
        <div class="batch-summary-stat">
            <span class="batch-summary-num">${total}</span>
            <span class="batch-summary-label">总计</span>
        </div>
        <div class="batch-summary-stat">
            <span class="batch-summary-num">${toInstall}</span>
            <span class="batch-summary-label">将安装</span>
        </div>
        <div class="batch-summary-stat">
            <span class="batch-summary-num">${toNext}</span>
            <span class="batch-summary-label">→ 空槽位</span>
        </div>
        <div class="batch-summary-stat">
            <span class="batch-summary-num">${toReplace}</span>
            <span class="batch-summary-label">替换</span>
        </div>
        <div class="batch-summary-stat">
            <span class="batch-summary-num">${toSkip}</span>
            <span class="batch-summary-label">跳过</span>
        </div>
        ${errors ? `<div class="batch-summary-stat">
            <span class="batch-summary-num" style="color:var(--red)">${errors}</span>
            <span class="batch-summary-label">错误</span>
        </div>` : ""}
    `;
}

async function compareBatchMod(tempId, slotNum) {
    const detail = $(`#batch-compare-${tempId}-${slotNum}`);
    if (detail && detail.style.display !== "none") {
        detail.style.display = "none";
        return;
    }

    const placeholder = `<div class="batch-compare-loading">正在对比文件...</div>`;
    let container = detail;
    if (!container) {
        // Create the container on-demand
        const item = document.querySelector(`.batch-item[data-temp-id="${tempId}"]`);
        if (!item) return;
        container = document.createElement("div");
        container.className = "batch-compare";
        container.id = `batch-compare-${tempId}-${slotNum}`;
        item.appendChild(container);
    }
    container.style.display = "";
    container.innerHTML = placeholder;

    try {
        const resp = await fetch("/api/install/compare", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ temp_id: tempId, slot_num: slotNum }),
        });
        const data = await resp.json();
        if (data.error) {
            container.innerHTML = `<div class="install-error-box">❌ ${escapeHtml(data.error)}</div>`;
            return;
        }
        container.innerHTML = renderCompareResult(data, tempId, slotNum);
    } catch (e) {
        container.innerHTML = `<div class="install-error-box">❌ ${escapeHtml(e.message)}</div>`;
    }
}

function renderCompareResult(d, tempId, slotNum) {
    const newMeta = d.new_preview || {};
    const oldMeta = d.installed || {};
    const same = d.same_file_count || 0;
    const added = (d.new_files || []).length;
    const missing = (d.missing_files || []).length;
    const changed = (d.size_changed || []).length;
    const identical = d.identical;

    const head = `
        <div class="batch-compare-head">
            <div class="batch-compare-side">
                <div class="batch-compare-title">新模组</div>
                <div class="batch-compare-name">${escapeHtml(newMeta.title || "(无标题)")}</div>
                <div class="batch-compare-stat">${newMeta.file_count || 0} 文件 · ${formatSize(newMeta.total_size || 0)}</div>
            </div>
            <div class="batch-compare-vs">VS</div>
            <div class="batch-compare-side">
                <div class="batch-compare-title">已安装 #${oldMeta.slot_num}</div>
                <div class="batch-compare-name">${escapeHtml(oldMeta.title || "(无标题)")}</div>
                <div class="batch-compare-stat">${oldMeta.file_count || 0} 文件 · ${formatSize(oldMeta.total_size || 0)}</div>
            </div>
        </div>
        <div class="batch-compare-stats">
            <span class="batch-compare-stat-item batch-compare-same">✓ ${same} 个相同文件 (${formatSize(d.same_size_bytes || 0)})</span>
            <span class="batch-compare-stat-item batch-compare-new">+ ${added} 个新文件</span>
            <span class="batch-compare-stat-item batch-compare-missing">− ${missing} 个已删除</span>
            <span class="batch-compare-stat-item batch-compare-changed">≠ ${changed} 个大小变化</span>
            ${identical ? '<span class="batch-compare-stat-item batch-compare-identical">🎯 文件完全一致</span>' : ''}
        </div>
    `;

    const renderList = (label, items, kind) => {
        if (!items || items.length === 0) return "";
        const cls = kind;
        const rows = items.slice(0, 100).map(it => {
            if (kind === "changed") {
                return `<div class="batch-compare-file ${cls}">
                    <span class="batch-compare-file-path">${escapeHtml(it.path)}</span>
                    <span class="batch-compare-file-sizes">${formatSize(it.old_size)} → ${formatSize(it.new_size)}</span>
                </div>`;
            }
            return `<div class="batch-compare-file ${cls}">
                <span class="batch-compare-file-path">${escapeHtml(it.path)}</span>
                <span class="batch-compare-file-size">${formatSize(it.size)}</span>
            </div>`;
        }).join("");
        const more = items.length > 100 ? `<div class="batch-compare-more">还有 ${items.length - 100} 个未显示...</div>` : "";
        return `<div class="batch-compare-section">
            <div class="batch-compare-section-title ${cls}">${label} (${items.length})</div>
            <div class="batch-compare-files">${rows}${more}</div>
        </div>`;
    };

    return head +
        renderList("新文件 (新增)", d.new_files, "new") +
        renderList("已删除文件 (新模组无)", d.missing_files, "missing") +
        renderList("大小变化的文件", d.size_changed, "changed");
}

async function doBatchInstall() {
    const items = batchQueue
        .filter(p => !p.error)
        .map(p => {
            const decision = batchDecisions[p.temp_id] || "skip";
            const out = { temp_id: p.temp_id, decision };
            if (decision === "replace" && batchTargets[p.temp_id]) {
                out.target_slot = batchTargets[p.temp_id];
            }
            return out;
        });

    if (!items.length) {
        showToast("没有可安装的模组", "warning");
        return;
    }

    // Validation
    const invalid = items.filter(i => i.decision === "replace" && !i.target_slot);
    if (invalid.length > 0) {
        showToast("请为每个\"替换\"选项指定槽位号", "warning");
        return;
    }

    const btn = $("#btn-do-batch-install");
    if (btn) {
        btn.disabled = true;
        btn.textContent = "安装中...";
    }

    try {
        const resp = await fetch("/api/install/batch-install", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ installs: items }),
        });
        const data = await resp.json();
        if (!resp.ok || data.error) {
            showToast(data.error || "批量安装失败", "error");
            return;
        }
        showBatchResults(data);
    } catch (e) {
        showToast("批量安装失败: " + e.message, "error");
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.textContent = "批量安装";
        }
    }
}

function showBatchResults(data) {
    const results = data.results || [];
    const summary = data.summary || {};
    const ok = [];
    const skipped = [];
    const failed = [];

    results.forEach(r => {
        if (r.skipped) skipped.push(r);
        else if (r.success) ok.push(r);
        else failed.push(r);
    });

    const lines = [];
    lines.push(`<div class="batch-results-summary">`);
    lines.push(`<div class="batch-results-stat">
        <span class="batch-results-num" style="color:var(--green)">${summary.succeeded || 0}</span>
        <span>成功</span>
    </div>`);
    lines.push(`<div class="batch-results-stat">
        <span class="batch-results-num">${summary.skipped || 0}</span>
        <span>跳过</span>
    </div>`);
    if (summary.failed) {
        lines.push(`<div class="batch-results-stat">
            <span class="batch-results-num" style="color:var(--red)">${summary.failed}</span>
            <span>失败</span>
        </div>`);
    }
    lines.push(`</div>`);

    const renderSection = (title, items, color) => {
        if (!items.length) return "";
        return `<div class="batch-results-section">
            <div class="batch-results-section-title" style="color:${color}">${title} (${items.length})</div>
            ${items.map(r => `
                <div class="batch-results-row">
                    <span class="batch-results-icon">${color === "var(--green)" ? "✓" : (color === "var(--red)" ? "✗" : "⊘")}</span>
                    <span class="batch-results-title">${escapeHtml(r.title || "(无标题)")}</span>
                    <span class="batch-results-detail">${escapeHtml(r.message || "")}</span>
                    ${r.slot_num ? `<span class="batch-results-slot">#${r.slot_num}</span>` : ""}
                </div>
            `).join("")}
        </div>`;
    };

    lines.push(renderSection("✓ 成功", ok, "var(--green)"));
    lines.push(renderSection("⊘ 跳过", skipped, "var(--text-muted)"));
    lines.push(renderSection("✗ 失败", failed, "var(--red)"));

    const resultsEl = $("#install-batch-results");
    resultsEl.innerHTML = lines.join("");
    resultsEl.style.display = "";

    // Hide the list + footer buttons
    $("#install-batch-list").style.display = "none";
    $("#install-batch-footer").style.display = "none";

    if (summary.succeeded > 0) {
        showToast(`批量安装完成: ${summary.succeeded} 成功${summary.failed ? `, ${summary.failed} 失败` : ""}`, "success");
        // Refresh slot grid
        if (typeof loadSlots === "function") loadSlots();
        if (typeof loadStats === "function") loadStats();
    }
}

function resetBatch() {
    batchQueue = [];
    batchDecisions = {};
    batchTargets = {};
    batchConflictViewer = null;
    $("#install-batch-preview").style.display = "none";
    $("#install-batch-results").style.display = "none";
    $("#install-batch-list").innerHTML = "";
    $("#install-batch-list").style.display = "";
    $("#install-batch-footer").style.display = "";
    $("#install-batch-file-input").value = "";
    $("#install-batch-folder-path").value = "";
    $("#install-source").style.display = "";
    switchInstallTab("batch");
}

async function doInstall() {
    const slotNum = parseInt($("#install-slot-num").value);
    if (!slotNum || slotNum < 1 || slotNum > 720) {
        showToast("请输入有效槽位号", "warning");
        return;
    }
    if (!installPreviewData || !installPreviewData.is_valid) {
        showToast("模组校验未通过，无法安装", "warning");
        return;
    }

    const btn = $("#btn-do-install");
    btn.disabled = true;
    btn.textContent = "安装中...";

    try {
        // First attempt without replace
        let resp = await fetch("/api/install", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                source_path: installPreviewData.mod_root,
                slot_num: slotNum,
                replace: false,
                temp_id: installPreviewData.temp_id || "",
            }),
        });
        let data = await resp.json();

        // If slot is occupied, ask for confirmation
        if (data.needs_confirm) {
            const confirmed = confirm(
                `槽位 #${slotNum} 已安装模组: ${data.current_title || "未知"}\n\n` +
                `确定要备份并替换吗？\n` +
                `(原模组将备份为 .slot${slotNum}.bak)`
            );
            if (!confirmed) {
                btn.disabled = false;
                btn.textContent = "安装";
                return;
            }

            // Retry with replace=true
            resp = await fetch("/api/install", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    source_path: installPreviewData.mod_root,
                    slot_num: slotNum,
                    replace: true,
                    temp_id: installPreviewData.temp_id || "",
                }),
            });
            data = await resp.json();
        }

        if (data.success) {
            showToast(data.message, "success");
            if (data.backup_path) {
                showToast(`已备份原模组到: ${data.backup_path}`, "success");
            }
            // Refresh data
            await loadStats();
            await loadSlots();
            closeInstallModal();
        } else {
            showToast(data.message || data.error || "安装失败", "error");
            btn.disabled = false;
            btn.textContent = "安装";
        }
    } catch (e) {
        showToast(`安装失败: ${e.message}`, "error");
        btn.disabled = false;
        btn.textContent = "安装";
    }
}

// ── Setup / First-Run / Settings ────────────────────────────────

let cachedConfigPath = "";

async function checkSetupStatus() {
    try {
        const resp = await fetch("/api/setup/status");
        if (!resp.ok) return null;
        const data = await resp.json();
        cachedConfigPath = data.app_config_path || "";
        // Remember the current CC path so the path-confirmation dialog
        // can pre-fill "parentDir/<pickedFolderName>".
        if (data.cc_dir) window.__lastCcDir = data.cc_dir;
        // Note: __lastCcDir is exposed for the desktop Api to seed
        // the native folder dialog at the previous location.
        return data;
    } catch (e) {
        console.error("setup status failed:", e);
        return null;
    }
}

function showFirstRunModal(status) {
    const modal = $("#firstrun-modal");
    if (!modal) return;
    modal.style.display = "flex";
    if (cachedConfigPath) {
        const el = $("#firstrun-config-path");
        if (el) el.textContent = cachedConfigPath;
    }
    // If status reports a configured path but the modal still opened
    // (e.g. user reset it), show that in the description.
    const cur = modal.querySelector(".firstrun-current");
    if (cur && status && status.cc_dir) {
        cur.innerHTML = `当前检测状态：<span class="status-ok">✓ ${escapeHtml(status.cc_dir)}</span>`;
    }
}

function closeFirstRunModal() {
    $("#firstrun-modal").style.display = "none";
}

function bindFirstRunEvents() {
    const browseBtn = $("#btn-firstrun-browse");
    if (browseBtn) browseBtn.addEventListener("click", () => firstRunPickFolder());

    const autoBtn = $("#btn-firstrun-autodetect");
    if (autoBtn) autoBtn.addEventListener("click", firstRunAutoDetect);

    const validateBtn = $("#btn-firstrun-validate");
    if (validateBtn) validateBtn.addEventListener("click", firstRunValidate);

    const saveBtn = $("#btn-firstrun-save");
    if (saveBtn) saveBtn.addEventListener("click", firstRunSave);
}

async function firstRunPickFolder() {
    const status = $("#firstrun-manual-status");
    if (status) { status.textContent = "正在打开文件夹选择对话框..."; status.className = "firstrun-manual-status"; }
    try {
        const path = await pickFolder();
        if (path) {
            $("#firstrun-manual-path").value = path;
            // After picking, try to save it directly
            await firstRunSave();
        } else {
            if (status) { status.textContent = "已取消"; status.className = "firstrun-manual-status"; }
        }
    } catch (e) {
        if (status) { status.textContent = "错误: " + e.message; status.className = "firstrun-manual-status status-err"; }
    }
}

async function firstRunAutoDetect() {
    const status = $("#firstrun-manual-status");
    if (status) { status.textContent = "正在扫描常见位置..."; status.className = "firstrun-manual-status"; }
    try {
        const resp = await fetch("/api/setup/auto-detect", { method: "POST" });
        const data = await resp.json();
        if (data.success) {
            if (status) { status.textContent = "✓ 已自动检测: " + data.cc_dir; status.className = "firstrun-manual-status status-ok"; }
            // Reload the page to enter the app
            setTimeout(() => window.location.reload(), 500);
        } else {
            if (status) { status.textContent = "✗ " + (data.error || "未自动检测到，请手动选择"); status.className = "firstrun-manual-status status-warn"; }
        }
    } catch (e) {
        if (status) { status.textContent = "错误: " + e.message; status.className = "firstrun-manual-status status-err"; }
    }
}

async function firstRunValidate() {
    const path = $("#firstrun-manual-path").value.trim();
    const status = $("#firstrun-manual-status");
    if (!path) {
        if (status) { status.textContent = "请输入路径"; status.className = "firstrun-manual-status status-warn"; }
        return;
    }
    if (status) { status.textContent = "验证中..."; status.className = "firstrun-manual-status"; }
    try {
        const resp = await fetch("/api/setup/validate-path", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ cc_dir: path }),
        });
        const data = await resp.json();
        if (data.valid) {
            if (status) { status.textContent = `✓ 有效 (发现 ${data.slot_count} 个槽位目录)`; status.className = "firstrun-manual-status status-ok"; }
        } else {
            if (status) { status.textContent = "✗ " + (data.error || "无效"); status.className = "firstrun-manual-status status-err"; }
        }
    } catch (e) {
        if (status) { status.textContent = "错误: " + e.message; status.className = "firstrun-manual-status status-err"; }
    }
}

async function firstRunSave() {
    const path = $("#firstrun-manual-path").value.trim();
    const status = $("#firstrun-manual-status");
    if (!path) {
        if (status) { status.textContent = "请输入路径"; status.className = "firstrun-manual-status status-warn"; }
        return;
    }
    try {
        const resp = await fetch("/api/setup/set-cc-dir", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ cc_dir: path }),
        });
        const data = await resp.json();
        if (data.success) {
            if (status) { status.textContent = "✓ 已保存，3秒后自动刷新..."; status.className = "firstrun-manual-status status-ok"; }
            showToast("CC 目录已保存", "success");
            setTimeout(() => window.location.reload(), 1500);
        } else {
            if (status) { status.textContent = "✗ " + (data.error || "保存失败"); status.className = "firstrun-manual-status status-err"; }
        }
    } catch (e) {
        if (status) { status.textContent = "错误: " + e.message; status.className = "firstrun-manual-status status-err"; }
    }
}

// ── Settings modal ───────────────────────────────────────────────

function openSettingsModal() {
    const modal = $("#settings-modal");
    if (!modal) return;
    modal.style.display = "flex";
    if (cachedConfigPath) {
        const el = $("#settings-config-path");
        if (el) el.textContent = cachedConfigPath;
    }
    refreshSettingsView();
}

function closeSettingsModal() {
    $("#settings-modal").style.display = "none";
}

function bindSettingsEvents() {
    const browseBtn = $("#btn-settings-browse");
    if (browseBtn) browseBtn.addEventListener("click", settingsPickFolder);

    const autoBtn = $("#btn-settings-autodetect");
    if (autoBtn) autoBtn.addEventListener("click", settingsAutoDetect);

    const validateBtn = $("#btn-settings-validate");
    if (validateBtn) validateBtn.addEventListener("click", settingsValidate);

    const saveBtn = $("#btn-settings-save");
    if (saveBtn) saveBtn.addEventListener("click", settingsSave);

    const clearBtn = $("#btn-settings-clear");
    if (clearBtn) clearBtn.addEventListener("click", settingsClear);
}

async function refreshSettingsView() {
    const status = await checkSetupStatus();
    if (!status) return;
    $("#settings-cc-path").value = status.cc_dir || "";
    const stEl = $("#settings-cc-status");
    if (status.configured) {
        stEl.innerHTML = `<span class="status-ok">✓ 路径有效</span>`;
    } else if (status.cc_dir) {
        stEl.innerHTML = `<span class="status-err">✗ 路径无效或被移动</span>`;
    } else {
        stEl.innerHTML = `<span class="status-warn">⚠ 未配置</span>`;
    }
}

async function settingsPickFolder() {
    const status = $("#settings-manual-status");
    if (status) { status.textContent = "正在打开文件夹选择对话框..."; status.className = "settings-manual-status"; }
    try {
        const path = await pickFolder();
        if (path) {
            $("#settings-manual-path").value = path;
            await settingsSave();
        } else {
            if (status) { status.textContent = "已取消"; status.className = "settings-manual-status"; }
        }
    } catch (e) {
        if (status) { status.textContent = "错误: " + e.message; status.className = "settings-manual-status status-err"; }
    }
}

async function settingsAutoDetect() {
    const status = $("#settings-manual-status");
    if (status) { status.textContent = "扫描中..."; status.className = "settings-manual-status"; }
    try {
        const resp = await fetch("/api/setup/auto-detect", { method: "POST" });
        const data = await resp.json();
        if (data.success) {
            if (status) { status.textContent = "✓ " + data.cc_dir; status.className = "settings-manual-status status-ok"; }
            $("#settings-cc-path").value = data.cc_dir;
            setTimeout(() => { closeSettingsModal(); window.location.reload(); }, 800);
        } else {
            if (status) { status.textContent = "✗ " + (data.error || "未自动检测到"); status.className = "settings-manual-status status-warn"; }
        }
    } catch (e) {
        if (status) { status.textContent = "错误: " + e.message; status.className = "settings-manual-status status-err"; }
    }
}

async function settingsValidate() {
    const path = $("#settings-manual-path").value.trim();
    const status = $("#settings-manual-status");
    if (!path) {
        if (status) { status.textContent = "请输入路径"; status.className = "settings-manual-status status-warn"; }
        return;
    }
    if (status) { status.textContent = "验证中..."; status.className = "settings-manual-status"; }
    try {
        const resp = await fetch("/api/setup/validate-path", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ cc_dir: path }),
        });
        const data = await resp.json();
        if (data.valid) {
            if (status) { status.textContent = `✓ 有效 (${data.slot_count} 槽位)`; status.className = "settings-manual-status status-ok"; }
        } else {
            if (status) { status.textContent = "✗ " + (data.error || "无效"); status.className = "settings-manual-status status-err"; }
        }
    } catch (e) {
        if (status) { status.textContent = "错误: " + e.message; status.className = "settings-manual-status status-err"; }
    }
}

async function settingsSave() {
    const path = $("#settings-manual-path").value.trim();
    const status = $("#settings-manual-status");
    if (!path) {
        if (status) { status.textContent = "请输入路径"; status.className = "settings-manual-status status-warn"; }
        return;
    }
    try {
        const resp = await fetch("/api/setup/set-cc-dir", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ cc_dir: path }),
        });
        const data = await resp.json();
        if (data.success) {
            if (status) { status.textContent = "✓ 已保存"; status.className = "settings-manual-status status-ok"; }
            showToast("CC 目录已更新", "success");
            $("#settings-cc-path").value = data.cc_dir;
            setTimeout(() => { closeSettingsModal(); window.location.reload(); }, 800);
        } else {
            if (status) { status.textContent = "✗ " + (data.error || "保存失败"); status.className = "settings-manual-status status-err"; }
        }
    } catch (e) {
        if (status) { status.textContent = "错误: " + e.message; status.className = "settings-manual-status status-err"; }
    }
}

async function settingsClear() {
    if (!confirm("确定要清除保存的 CC 目录吗？\n清除后下次启动会进入首次启动向导。")) return;
    try {
        const resp = await fetch("/api/setup/clear-cc-dir", { method: "POST" });
        const data = await resp.json();
        if (data.success) {
            showToast("已清除，3秒后刷新", "success");
            setTimeout(() => window.location.reload(), 1500);
        } else {
            showToast("清除失败", "error");
        }
    } catch (e) {
        showToast("错误: " + e.message, "error");
    }
}

// ── Folder picker (desktop launcher only) ───────────────────────

/**
 * Open a NATIVE folder-picker dialog via the desktop launcher
 * (pywebview) and return the selected absolute path. Returns null
 * if the user cancelled.
 *
 * The app runs only in desktop mode (python desktop.py). The
 * Python side exposes window.pywebview.api.pick_folder which uses
 * pywebview's native file dialog — no browser, no security
 * restrictions, no path-masking.
 */
async function pickFolder(startDir = "") {
    if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.pick_folder) {
        console.error("[Mod Manager] window.pywebview.api.pick_folder not available — are you running in desktop mode? (python desktop.py)");
        showToast("请使用桌面模式启动 (python desktop.py)", "error");
        return null;
    }
    try {
        const path = await window.pywebview.api.pick_folder(startDir || "");
        return path || null;
    } catch (e) {
        console.error("pickFolder failed:", e);
        showToast("文件夹选择失败: " + e.message, "error");
        return null;
    }
}

/**
 * Open a NATIVE file-picker dialog. Returns a list of paths.
 * file_types_str: pipe-separated, e.g. "Archive (*.zip;*.7z;*.rar)|All files (*.*)"
 */
async function pickFiles(multiple = false, file_types_str = "") {
    if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.pick_files) {
        showToast("请使用桌面模式启动 (python desktop.py)", "error");
        return [];
    }
    try {
        const paths = await window.pywebview.api.pick_files(!!multiple, file_types_str || "");
        return Array.isArray(paths) ? paths : (paths ? [paths] : []);
    } catch (e) {
        console.error("pickFiles failed:", e);
        showToast("文件选择失败: " + e.message, "error");
        return [];
    }
}

/**
 * Open the OS file manager at the given path.
 */
async function openInExplorer(path) {
    if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.open_in_explorer) return;
    try {
        await window.pywebview.api.open_in_explorer(path);
    } catch (e) {
        console.error("openInExplorer failed:", e);
    }
}

// ── Install modal folder browse ─────────────────────────────────

function bindInstallFolderBrowse() {
    // Replace the placeholder prompt() in browseInstallFolder() with a real
    // native folder picker.
    const btn = document.querySelector("#install-folder-panel button");
    // The first button in the panel is the "浏览..." button
    const buttons = document.querySelectorAll("#install-folder-panel .btn");
    if (buttons.length >= 1) {
        buttons[0].onclick = async () => {
            const result = await pickFolder();
            if (result) $("#install-folder-path").value = result;
        };
    }
}


function escapeHtml(str) {
    const div = document.createElement("div");
    div.textContent = str || "";
    return div.innerHTML;
}

// ── Desktop mode detection ──────────────────────────────────────

function detectDesktopMode() {
    // pywebview injects window.pywebview with .api and .token when
    // the page is hosted inside the native window. Detect that and
    // show a banner so the user knows they're in the desktop app.
    const isDesktop = !!(window.pywebview && window.pywebview.api);
    if (!isDesktop) return;

    const banner = document.querySelector("#desktop-banner");
    if (banner) banner.style.display = "";

    // Also fetch version info from the Python side
    if (window.pywebview.api.get_info) {
        window.pywebview.api.get_info().then(function (info) {
            const v = document.querySelector("#desktop-banner-version");
            if (v && info && info.pywebview_version) {
                v.textContent = "pywebview " + info.pywebview_version;
            }
        }).catch(() => {});
    }

    console.log("[Mod Manager] Running in DESKTOP mode (pywebview)");
}

function escapeAttr(str) {
    // Escape backslashes first (Windows paths), then quotes
    return (str || "").replace(/\\/g, "\\\\").replace(/'/g, "\\'").replace(/"/g, "&quot;");
}

function formatSize(bytes) {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
    if (bytes < 1024 * 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
    return `${(bytes / 1024 / 1024 / 1024).toFixed(2)} GB`;
}

function getFileIcon(name) {
    const ext = name.split(".").pop().toLowerCase();
    const map = {
        xml: "📄", ini: "📄", txt: "📄", json: "📄", cfg: "📄", csv: "📄", md: "📄", log: "📄",
        png: "🖼️", jpg: "🖼️", jpeg: "🖼️", gif: "🖼️", bmp: "🖼️", webp: "🖼️",
        dds: "🎨", tga: "🎨",
        fmt: "📦", ib: "📦", vb: "📦", buf: "🔧",
        hlsl: "📝", fx: "📝", lua: "📝", py: "📝",
    };
    return map[ext] || "📄";
}

function debounce(fn, ms) {
    let t;
    return (...args) => {
        clearTimeout(t);
        t = setTimeout(() => fn(...args), ms);
    };
}

function showToast(msg, type = "success") {
    const toast = document.createElement("div");
    toast.className = `toast ${type}`;
    toast.textContent = msg;
    document.body.appendChild(toast);
    setTimeout(() => toast.remove(), 3500);
}

// ═══════════════════════════════════════════════════════════════
// Resizable Detail Panel — Native-edge feel
// ───────────────────────────────────────────────────────────────
// Behaviour goals (matching a native Windows window edge):
//   • Pixel-tight: panel follows the cursor 1-to-1, no inertia or easing.
//   • Won't drop the drag if the cursor leaves the splitter.
//   • No CSS transitions on the panel width during drag.
//   • Persists across reloads via localStorage.
//   • Keyboard: ←/→ step 16px, Home/End min/max, double-click reset.
//   • Below 720 px window width the splitter is hidden by CSS; the
//     panel becomes a bottom drawer and JS becomes a no-op.
// ═══════════════════════════════════════════════════════════════
(function initResizableDetailPanel() {
    const app = document.getElementById("app");
    const splitter = document.getElementById("splitter");
    const panel = document.getElementById("detail-panel");
    if (!app || !splitter || !panel) return;

    const STORAGE_KEY = "doaxvv.detailPanelWidth";
    const DEFAULT_WIDTH = 380;
    const MIN_WIDTH = 240;
    const MAX_WIDTH = 720;
    const KEY_STEP = 16;
    // Reserve this much horizontal space for the grid + splitter itself
    const MIN_GRID_SPACE = 260;

    // ── Restore saved width (validated) ──────────────────────────
    const saved = clamp(
        parseInt(localStorage.getItem(STORAGE_KEY) || "", 10) || DEFAULT_WIDTH,
        MIN_WIDTH, MAX_WIDTH
    );
    applyWidth(saved, /*persist*/ false);

    // ── Drag state ───────────────────────────────────────────────
    let dragging = false;
    let pointerId = null;

    function onPointerDown(e) {
        // Only primary button (mouse) or touch/pen
        if (e.button !== undefined && e.button !== 0) return;
        // Skip when narrow layout (CSS hides splitter via media query)
        if (window.innerWidth <= 720) return;

        dragging = true;
        pointerId = e.pointerId;
        // Capture so move/up events keep firing even off the splitter
        try { splitter.setPointerCapture(e.pointerId); } catch (_) {}
        splitter.classList.add("dragging");
        document.body.classList.add("is-dragging");
        e.preventDefault();
    }

    function onPointerMove(e) {
        if (!dragging) return;
        // Map cursor X directly to panel right edge — no offset accumulation.
        // Detail panel sits on the right; its width = (window width − cursor X − half splitter).
        const splitterHalf = splitter.getBoundingClientRect().width / 2;
        const raw = window.innerWidth - e.clientX - splitterHalf;
        const next = clamp(raw, MIN_WIDTH, MAX_WIDTH);
        // While dragging, bypass CSS variable indirection and write directly
        panel.style.width = next + "px";
    }

    function endDrag(e) {
        if (!dragging) return;
        dragging = false;
        splitter.classList.remove("dragging");
        document.body.classList.remove("is-dragging");
        if (pointerId !== null) {
            try { splitter.releasePointerCapture(pointerId); } catch (_) {}
        }
        pointerId = null;
        // Persist final measured width (rounded for stability)
        const final = Math.round(panel.getBoundingClientRect().width);
        localStorage.setItem(STORAGE_KEY, String(clamp(final, MIN_WIDTH, MAX_WIDTH)));
    }

    splitter.addEventListener("pointerdown", onPointerDown);
    // Move/up on document so we don't lose the drag when crossing other elements
    document.addEventListener("pointermove", onPointerMove);
    document.addEventListener("pointerup", endDrag);
    document.addEventListener("pointercancel", endDrag);

    // ── Double-click to reset to default ─────────────────────────
    splitter.addEventListener("dblclick", () => {
        applyWidth(DEFAULT_WIDTH, /*persist*/ true);
    });

    // ── Keyboard accessibility ───────────────────────────────────
    splitter.addEventListener("keydown", (e) => {
        let current = panel.getBoundingClientRect().width;
        let next = current;
        switch (e.key) {
            case "ArrowLeft":  next = current - KEY_STEP; break;
            case "ArrowRight": next = current + KEY_STEP; break;
            case "Home":       next = MIN_WIDTH; break;
            case "End":        next = MAX_WIDTH; break;
            case "Enter":
            case " ":
                next = DEFAULT_WIDTH; break;
            default: return;
        }
        e.preventDefault();
        next = clamp(next, MIN_WIDTH, MAX_WIDTH);
        applyWidth(next, /*persist*/ true);
    });

    // ── Helpers ──────────────────────────────────────────────────
    function applyWidth(px, persist) {
        // Hard cap against viewport to keep the grid usable
        const maxAllowed = Math.max(
            MIN_WIDTH,
            Math.min(MAX_WIDTH, window.innerWidth - MIN_GRID_SPACE)
        );
        const v = clamp(Math.round(px), MIN_WIDTH, maxAllowed);
        // Use the CSS variable for the resting state; during drag we also
        // write panel.style.width directly. Both end up in the same place.
        app.style.setProperty("--detail-width", v + "px");
        panel.style.width = v + "px";
        if (persist) localStorage.setItem(STORAGE_KEY, String(v));
    }
    function clamp(v, lo, hi) {
        return Math.max(lo, Math.min(hi, v));
    }
})();

// ═══════════════════════════════════════════════════════════════
// Slot Grid Column Count (single, simple, continuous)
// ───────────────────────────────────────────────────────────────
// Single source of truth: the GRID CONTAINER's actual width.
//   cols = max(1, floor((containerWidth + gap) / targetCardPx))
// The targetCardPx shrinks as the container shrinks, so the column
// count grows accordingly. The grid-template-columns is then set
// to `repeat(N, 1fr)` and the cards flow naturally.
//
// A simple "slot-tier-N" class is also toggled by column count so
// CSS can hide progressively richer card content at higher tiers:
//   cols ≥ 7 → tier 0 (full card)
//   cols = 5-6 → tier 1 (compact)
//   cols = 3-4 → tier 2 (hide title/badges)
//   cols = 2   → tier 3 (compact)
//   cols = 1   → tier 4 (number only)
// ═══════════════════════════════════════════════════════════════
(function initSlotColumns() {
    const GAP = 8;

    // Computes the column count from the grid container's actual width.
    // Smaller container → smaller target card width → more columns.
    // Floor at 1 column.
    function computeCols(containerWidth) {
        let targetCardPx;
        // With a 48px icon on the left, cards need at least ~80px wide
        // for the title to still be readable.
        if (containerWidth >= 1300) targetCardPx = 170;
        else if (containerWidth >= 900)  targetCardPx = 150;
        else if (containerWidth >= 600)  targetCardPx = 130;
        else if (containerWidth >= 400)  targetCardPx = 110;
        else if (containerWidth >= 250)  targetCardPx = 90;
        else if (containerWidth >= 150)  targetCardPx = 75;
        else targetCardPx = 65;
        return Math.max(1, Math.floor((containerWidth + GAP) / (targetCardPx + GAP)));
    }

    function tierForCols(cols) {
        if (cols >= 7) return null;
        if (cols === 5 || cols === 6) return 1;
        if (cols === 3 || cols === 4) return 2;
        if (cols === 2) return 3;
        return 4;
    }

    const grid = document.querySelector(".slot-grid-container");
    const slotGrid = document.getElementById("slot-grid");
    if (!grid || !slotGrid || typeof ResizeObserver === "undefined") return;

    let lastCols = -1;
    let lastTier = -1;
    let raf = 0;

    function apply() {
        const w = grid.getBoundingClientRect().width;
        const cols = computeCols(w);
        const tier = tierForCols(cols);

        if (cols !== lastCols) {
            slotGrid.style.setProperty("--slot-cols", String(cols));
            lastCols = cols;
        }
        if (tier !== lastTier) {
            const body = document.body;
            for (let i = 1; i <= 4; i++) body.classList.remove(`slot-tier-${i}`);
            if (tier !== null) body.classList.add(`slot-tier-${tier}`);
            lastTier = tier;
        }
    }

    const ro = new ResizeObserver(() => {
        if (raf) return;
        raf = requestAnimationFrame(() => {
            raf = 0;
            apply();
        });
    });
    ro.observe(grid);
    apply();
})();
