/* ═══════════════════════════════════════════════════════════════
   DOAXVV CC Mod Manager — Frontend Logic
   ═══════════════════════════════════════════════════════════════ */

// ── State ────────────────────────────────────────────────────────
// Preview cache-buster. WebView2 keeps decoded images keyed by URL; after a
// swap/move the slot number & folder name stay the same but the CONTENT changes,
// so we append a version to every preview URL and bump it after any write op.
let imgVer = 1;
function pv(url) { return `${url}${url.includes("?") ? "&" : "?"}_v=${imgVer}`; }
function bumpPreviewVersion() { imgVer++; }

let allSlots = [];
let selectedSlot = null;
let currentSlotData = null;
let currentFilter = { status: "all", body: "all", search: "" };
let duplicateSlots = new Set();        // Set of slot_num that are duplicates
let duplicateGroups = [];               // Full duplicate group data
let duplicateSummary = null;            // Summary { groups, slots }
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

// ── View / UI state ──────────────────────────────────────────────
let currentView = "grid";               // "grid" | "list"
let filteredCache = [];                 // Filtered slot list for keyboard navigation

// Thumbnail lazy loader — only fetch previews when card scrolls into view
const thumbObserver = new IntersectionObserver((entries) => {
    for (const en of entries) {
        if (!en.isIntersecting) continue;
        thumbObserver.unobserve(en.target);
        const img = en.target;
        img.src = pv(`/api/preview/${img.dataset.slot}?type=preview&body=${img.dataset.body || "common"}`);
    }
}, { rootMargin: "400px" });

// ── Unified confirm dialog (promise-based) ───────────────────────
function uiConfirm(message, title = "确认操作", okText = "确定") {
    return new Promise((resolve) => {
        const bd = $("#ui-confirm");
        if (!bd) { resolve(window.confirm(message)); return; }
        $("#ui-confirm-title").textContent = title;
        $("#ui-confirm-msg").textContent = message;
        $("#ui-confirm-ok").textContent = okText;
        bd.style.display = "flex";
        const done = (v) => { bd.style.display = "none"; cleanup(); resolve(v); };
        const onOk = () => done(true);
        const onCancel = () => done(false);
        const onBd = (e) => { if (e.target === bd) done(false); };
        const onKey = (e) => { if (e.key === "Escape") done(false); };
        function cleanup() {
            $("#ui-confirm-ok").removeEventListener("click", onOk);
            $("#ui-confirm-cancel").removeEventListener("click", onCancel);
            bd.removeEventListener("click", onBd);
            document.removeEventListener("keydown", onKey, true);
        }
        $("#ui-confirm-ok").addEventListener("click", onOk);
        $("#ui-confirm-cancel").addEventListener("click", onCancel);
        bd.addEventListener("click", onBd);
        document.addEventListener("keydown", onKey, true);
        $("#ui-confirm-ok").focus();
    });
}

// ── Dropdown menus ───────────────────────────────────────────────
function toggleMenu(sel) {
    const m = $(sel);
    if (!m) return;
    const show = m.style.display === "none";
    closeAllMenus();
    if (show) m.style.display = "flex";
}
function closeAllMenus() {
    const mm = $("#more-menu"); if (mm) mm.style.display = "none";
    const hm = $("#hs-menu"); if (hm) hm.style.display = "none";
}

// ── Keyboard navigation ──────────────────────────────────────────
function keyboardNav(e) {
    const tag = (e.target.tagName || "").toLowerCase();
    if (["input", "textarea", "select"].includes(tag)) return;
    if (e.key === "Escape") { closeAllMenus(); return; }

    // Ignore when any modal / dialog is open
    const modalOpen = ["#install-modal", "#mix-builder-modal", "#mixmatch-panel"].some((s) => {
        const el = $(s); return el && el.style.display !== "none";
    }) || ($("#ui-confirm") && $("#ui-confirm").style.display !== "none")
       || document.querySelector(".image-modal") || document.querySelector(".file-preview-modal");
    if (modalOpen) return;

    if (e.key === "/") { e.preventDefault(); $("#search-input").focus(); return; }

    if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
        if (!filteredCache.length) return;
        const idx = filteredCache.findIndex((s) => s.slot_num === selectedSlot);
        const next = idx === -1 ? 0
            : Math.min(filteredCache.length - 1, Math.max(0, idx + (e.key === "ArrowRight" ? 1 : -1)));
        selectSlot(filteredCache[next].slot_num);
        const card = $(`#slot-grid .slot-card[data-slot="${filteredCache[next].slot_num}"]`);
        if (card) card.scrollIntoView({ block: "nearest", behavior: "smooth" });
    }
}

// ── DOM refs ─────────────────────────────────────────────────────
const $ = (sel) => document.querySelector(sel);
const slotGrid = $("#slot-grid");
const detailPanel = $("#detail-panel");
const loadingOverlay = $("#loading-overlay");
const loadingSub = $("#loading-sub");

// ── Init ─────────────────────────────────────────────────────────
document.addEventListener("DOMContentLoaded", init);

// ── Card size slider (grid column density) ───────────────────────
function initCardSize() {
    const slider = $("#card-size");
    if (!slider) return;

    const apply = (v) => {
        document.documentElement.style.setProperty("--card-min", v + "px");
    };

    // Restore saved size
    const saved = parseInt(localStorage.getItem("cardMinSize"));
    if (saved >= 96 && saved <= 240) {
        slider.value = saved;
        apply(saved);
    }

    slider.addEventListener("input", () => {
        apply(slider.value);
        localStorage.setItem("cardMinSize", slider.value);
    });
}

// ── Detail panel resizable splitter ──────────────────────────────
function initResizer() {
    const resizer = $("#layout-resizer");
    if (!resizer) return;

    // One-time migration: drop the old pixel-based value so the new 1/3 default applies.
    localStorage.removeItem("detailPanelWidth");
    // Restore saved percentage width (default 33.333% = one third of window)
    const saved = parseFloat(localStorage.getItem("detailPanelPct"));
    if (saved >= 15 && saved <= 60) {
        document.documentElement.style.setProperty("--detail-w", saved + "%");
    }

    let startX = 0, startPct = 0;

    const onMove = (e) => {
        const containerW = $("#mods-view") ? $("#mods-view").getBoundingClientRect().width : window.innerWidth;
        const deltaPct = ((startX - e.clientX) / containerW) * 100;
        const pct = Math.min(60, Math.max(15, startPct + deltaPct));
        document.documentElement.style.setProperty("--detail-w", pct + "%");
    };
    const onUp = () => {
        document.body.classList.remove("resizing");
        resizer.classList.remove("active");
        document.removeEventListener("mousemove", onMove);
        document.removeEventListener("mouseup", onUp);
        const w = getComputedStyle(document.documentElement).getPropertyValue("--detail-w").trim();
        if (w.endsWith("%")) localStorage.setItem("detailPanelPct", parseFloat(w));
    };

    resizer.addEventListener("mousedown", (e) => {
        e.preventDefault();
        startX = e.clientX;
        const containerW = $("#mods-view") ? $("#mods-view").getBoundingClientRect().width : window.innerWidth;
        const curW = $("#detail-panel").getBoundingClientRect().width;
        startPct = (curW / containerW) * 100;
        document.body.classList.add("resizing");
        resizer.classList.add("active");
        document.addEventListener("mousemove", onMove);
        document.addEventListener("mouseup", onUp);
    });

    // Double-click resets to default (one third)
    resizer.addEventListener("dblclick", () => {
        document.documentElement.style.removeProperty("--detail-w");
        localStorage.removeItem("detailPanelPct");
    });
}

// Vault 3-column resizers: store widths as PERCENT of the vault container so the
// proportion stays constant when the window is resized / maximized.
function initVaultResizers() {
    // one-time migration: drop legacy fixed-pixel widths from older builds — they
    // used to override the balanced % default and blew up the middle pane on fullscreen.
    localStorage.removeItem("vaultLeftWidth");
    localStorage.removeItem("vaultRightWidth");
    const container = $(".vault-main");
    const makeResizer = (resizerSel, paneSel, varName, savedKey, minPct, maxPct, invert) => {
        const resizer = $(resizerSel);
        const pane = $(paneSel);
        if (!resizer || !pane) return;
        const saved = parseFloat(localStorage.getItem(savedKey));
        if (saved >= minPct && saved <= maxPct) {
            document.documentElement.style.setProperty(varName, saved + "%");
        }
        let startX = 0, startPct = 0;
        const onMove = (e) => {
            const span = container ? container.getBoundingClientRect().width : window.innerWidth;
            const deltaPx = invert ? (startX - e.clientX) : (e.clientX - startX);
            const pct = startPct + (deltaPx / span) * 100;
            document.documentElement.style.setProperty(varName, pct.toFixed(2) + "%");
        };
        const onUp = () => {
            document.body.classList.remove("resizing");
            resizer.classList.remove("active");
            document.removeEventListener("mousemove", onMove);
            document.removeEventListener("mouseup", onUp);
            const v = getComputedStyle(document.documentElement).getPropertyValue(varName).trim();
            const num = parseFloat(v);
            if (v.endsWith("%") && !isNaN(num)) {
                localStorage.setItem(savedKey, Math.min(maxPct, Math.max(minPct, num)));
            }
        };
        resizer.addEventListener("mousedown", (e) => {
            e.preventDefault();
            startX = e.clientX;
            const cur = getComputedStyle(document.documentElement).getPropertyValue(varName).trim();
            startPct = parseFloat(cur) || (pane.getBoundingClientRect().width /
                (container ? container.getBoundingClientRect().width : window.innerWidth) * 100);
            document.body.classList.add("resizing");
            resizer.classList.add("active");
            document.addEventListener("mousemove", onMove);
            document.addEventListener("mouseup", onUp);
        });
        resizer.addEventListener("dblclick", () => {
            document.documentElement.style.removeProperty(varName);
            localStorage.removeItem(savedKey);
        });
    };
    // Left pane: dragging right widens it. Right pane: dragging left widens it.
    // Percent bounds keep each side between ~15% and ~45% of the container.
    makeResizer("#vault-resizer-left", "#vault-left-pane", "--vault-left-w", "vaultLeftPct", 15, 45, false);
    makeResizer("#vault-resizer-right", "#vault-right-pane", "--vault-right-w", "vaultRightPct", 15, 45, true);
}

async function init() {
    bindEvents();
    initResizer();
    initVaultResizers();
    initCardSize();
    initModTreeEvents();
    await loadStats();
    await loadSlots();
    checkPathStatus();
    loadHotSwapConfig();
    // Await autoCheckDuplicates so duplicate bar is shown before user interacts
    await autoCheckDuplicates();
    // 深链接：/?tab=mods|vault|modtree
    const tabParam = new URLSearchParams(location.search).get("tab");
    if (tabParam && ["mods", "vault", "modtree", "skins"].includes(tabParam)) switchTab(tabParam);
    // 预读 Mods 目录树（只填 tab 计数，切页时不再等待）
    if (!mtData) loadModTree();
    // 深链接：/?tab=modtree&conflicts=1 直接跑一次冲突检测
    if (/[?&]conflicts=1/.test(location.search))
        setTimeout(async () => {
            if (typeof mtDetectConflicts !== "function") return;
            await mtDetectConflicts();
            const g = ((mtConflicts && mtConflicts.conflicts) || [])[0];
            if (g && g.mods && g.mods[0]) mtSelect(g.mods[0].rel);
        }, 1500);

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

    // Vault — header button switches to the vault tab
    const vaultBtn = $("#btn-vault");
    if (vaultBtn) vaultBtn.addEventListener("click", () => switchTab("vault"));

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
    const slotInput = $("#install-slot-num");
    if (slotInput) slotInput.addEventListener("input", () => updateInstallButton());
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
    // Close dropdown menus on click anywhere
    document.addEventListener("click", closeAllMenus);

    // View switch (grid / list)
    $("#view-seg").addEventListener("click", (e) => {
        const b = e.target.closest("button[data-view]");
        if (!b) return;
        currentView = b.dataset.view;
        $("#view-seg").querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b));
        $("#slot-grid").classList.toggle("list-view", currentView === "list");
    });

    // Header menus
    $("#btn-more").addEventListener("click", (e) => { e.stopPropagation(); toggleMenu("#more-menu"); });
    $("#hotswap-status").addEventListener("click", (e) => { e.stopPropagation(); toggleMenu("#hs-menu"); });

    // Keyboard shortcuts
    document.addEventListener("keydown", keyboardNav);

    // Close file preview modal on click
    document.addEventListener("keydown", (e) => {
        if (e.key === "Escape") {
            hideContextMenu();
            closeFilePreview();
            closeMixBuilder();
            closeVaultImageZoom();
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
    const data = await res.json();
    // Any successful write may change mod contents/slots → invalidate cached previews.
    const method = ((opts.method || "GET").toUpperCase());
    if (method !== "GET" && method !== "HEAD") bumpPreviewVersion();
    return data;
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

// ── Render slot grid (thumbnail gallery) ─────────────────────────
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

    // "只看重复"模式下，把同组重复槽位排在一起（组顺序 = 弹窗中的组顺序）
    if (currentFilter.status === "duplicates" && duplicateGroups.length) {
        const groupOrder = new Map();
        duplicateGroups.forEach((g, gi) => {
            for (const d of (g.slot_details || [])) {
                if (!groupOrder.has(d.slot_num)) groupOrder.set(d.slot_num, gi);
            }
        });
        filtered.sort((a, b) => {
            const ga = groupOrder.has(a.slot_num) ? groupOrder.get(a.slot_num) : 999999;
            const gb = groupOrder.has(b.slot_num) ? groupOrder.get(b.slot_num) : 999999;
            return ga - gb || a.slot_num - b.slot_num;
        });
    }
    filteredCache = filtered;

    $("#result-count").textContent = `${filtered.length} / ${allSlots.length}`;

    if (!filtered.length) {
        slotGrid.innerHTML = '<p style="color:var(--text-muted);padding:20px;">无匹配结果</p>';
        return;
    }

    slotGrid.innerHTML = filtered.map((s) => {
        const classes = ["slot-card", s.installed ? "inst" : "empty"];
        if (selectedSlot === s.slot_num) classes.push("selected");
        if (duplicateSlots.has(s.slot_num)) classes.push("duplicate");

        const badges = [];
        if (duplicateSlots.has(s.slot_num)) badges.push('<span class="slot-badge dup" title="重复安装">重</span>');
        if (s.has_bp) badges.push('<span class="slot-badge bp">BP</span>');
        if (s.has_honoka) badges.push('<span class="slot-badge honoka">H</span>');
        if (s.has_marie) badges.push('<span class="slot-badge marie">M</span>');

        const bodyLabel = s.has_marie ? "Marie" : (s.has_honoka ? "Honoka" : "Common");
        const initial = (s.title || "").trim().charAt(0) || "·";

        const fbTries = [];
        if (s.has_honoka) fbTries.push(pv(`/api/preview/${s.slot_num}?type=preview&body=honoka`));
        if (s.has_marie) fbTries.push(pv(`/api/preview/${s.slot_num}?type=preview&body=marie`));
        fbTries.push(pv(`/api/preview/${s.slot_num}?type=icon&body=common`));

        const thumbInner = s.installed
            ? `<img class="thumb-img" data-slot="${s.slot_num}" data-body="common"
                    data-fallback='${escapeAttr(JSON.stringify(fbTries))}' alt="">
               <span class="thumb-ph">${escapeHtml(initial)}</span>
               <span class="num-badge">#${s.slot_num}</span>
               <span class="state-dot"></span>
               ${badges.length ? `<span class="badge-row">${badges.join("")}</span>` : ""}`
            : `<span class="ph-plus">＋</span>
               <span class="num-badge">#${s.slot_num}</span>
               <span class="state-dot"></span>`;

        return `
            <div class="${classes.join(" ")}" data-slot="${s.slot_num}" tabindex="0" role="button" aria-label="槽位 ${s.slot_num} ${s.installed ? escapeHtml(s.title || "") : "空闲"}">
                <div class="slot-thumb">${thumbInner}</div>
                <div class="slot-meta">
                    <div class="slot-title">${escapeHtml(s.title || "空闲槽位 · 点击安装")}</div>
                    <div class="slot-sub"><span>${s.installed ? bodyLabel : "—"}</span></div>
                </div>
            </div>`;
    }).join("");

    // Bind events + lazy-load thumbnails
    slotGrid.querySelectorAll(".slot-card").forEach((card) => {
        card.addEventListener("click", () => selectSlot(parseInt(card.dataset.slot)));
        card.addEventListener("keydown", (e) => {
            if (e.key === "Enter") selectSlot(parseInt(card.dataset.slot));
        });
    });
    slotGrid.querySelectorAll("img.thumb-img").forEach((img) => {
        img.addEventListener("load", () => {
            img.classList.add("loaded");
            const ph = img.parentElement.querySelector(".thumb-ph");
            if (ph) ph.style.display = "none";
        });
        // Fallback chain: preview(common) → other bodies → icon → give up
        img.addEventListener("error", () => {
            const slot = img.dataset.slot;
            const tries = JSON.parse(img.dataset.fallback || "[]");
            if (tries.length) {
                img.dataset.fallback = JSON.stringify(tries.slice(1));
                img.src = tries[0];
                return;
            }
            img.remove();
        });
        thumbObserver.observe(img);
    });
}

// ── Select slot & show detail ────────────────────────────────────
async function selectSlot(slotNum) {
    selectedSlot = slotNum;
    renderGrid(); // Update selected state

    // Scroll the card into view + flash highlight (useful when jumping from dup list)
    const card = slotGrid.querySelector(`.slot-card[data-slot="${slotNum}"]`);
    if (card) {
        card.scrollIntoView({ block: "nearest", behavior: "smooth" });
        card.classList.remove("flash");
        void card.offsetWidth; // restart animation
        card.classList.add("flash");
    }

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
    const statusClass = data.installed ? "inst" : "empty";
    const statusText = data.installed ? "已安装" : "空闲";

    // Body type tags
    const tags = [];
    if (data.installed) tags.push('<span class="tag common">Common</span>');
    if (data.has_honoka) tags.push('<span class="tag honoka">Honoka</span>');
    if (data.has_marie) tags.push('<span class="tag marie">Marie</span>');
    if (data.has_bp) tags.push('<span class="tag bp">BP变体</span>');
    if (duplicateSlots.has(data.slot_num)) tags.push('<span class="tag bp">重复</span>');

    // Hero preview (3-level fallback handled by img error)
    const previewHtml = data.installed
        ? `<div class="detail-hero">
               <img src="${pv(`/api/preview/${data.slot_num}?type=preview&body=common`)}" alt="preview"
                   onclick="openImageModal('${pv(`/api/preview/${data.slot_num}?type=preview&body=common`)}')">
               <span class="corner">#${data.slot_num}</span>
           </div>`
        : `<div class="detail-hero">
               <span class="hero-ph">＋</span>
               <span class="corner">#${data.slot_num}</span>
           </div>`;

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
                return `<div class="detail-icon-item" onclick="openImageModal('${pv(`/api/preview/${data.slot_num}?type=icon&body=${it.body}`)}')">
                    <img src="${pv(`/api/preview/${data.slot_num}?type=icon&body=${it.body}`)}" alt="icon" onerror="this.style.display='none'">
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
                <div class="warning-strip">⚠ 检测到 ${hotswapConfig.phantom_conflicts || 0} 个物理按键冲突！HotSwap 会干扰你的键盘操作。<a href="javascript:void(0)" onclick="remapToPhantom()" style="color:var(--yellow);text-decoration:underline;font-weight:600;">点击此处重映射</a></div>
                ` : `
                <div class="warning-strip" style="background:var(--blue-soft);border-color:rgba(90,167,240,.3);color:var(--blue);">✓ 安全码模式 — 不冲突物理按键</div>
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
                    ⚠ 当前仅支持 ${hotswapConfig.max_slots} 槽位，请在顶部 HotSwap 菜单中「扩展热换」升级到 720
                </div>` : ''}
            </div>`;
    }

    detailPanel.innerHTML = `
        <div class="detail-content">
            ${previewHtml}

            <div>
                <div class="detail-title">${escapeHtml(data.title || "空闲槽位")}</div>
                <div class="detail-id">SLOT #${data.slot_num} · ${statusText}${data.mod_version ? ` · v${escapeHtml(data.mod_version)}` : ""}</div>
            </div>

            ${tags.length ? `<div class="detail-tags">${tags.join("")}</div>` : ""}

            ${iconsHtml ? `<div class="detail-icons">${iconsHtml}</div>` : ""}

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

    // Hero image 3-level fallback: preview -> placeholder text
    const heroImg = detailPanel.querySelector(".detail-hero img");
    if (heroImg) {
        heroImg.addEventListener("error", () => {
            heroImg.style.display = "none";
            const hero = heroImg.parentElement;
            if (hero && !hero.querySelector(".hero-fallback")) {
                const fb = document.createElement("span");
                fb.className = "hero-fallback";
                fb.textContent = "无预览图";
                hero.appendChild(fb);
            }
        });
    }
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

    duplicateGroups = result.duplicates_by_title || [];
    duplicateSummary = {
        groups: result.total_duplicate_groups || 0,
        slots: result.total_duplicate_slots || 0,
    };

    // Build set of duplicate slot numbers
    duplicateSlots = new Set();
    for (const group of duplicateGroups) {
        if (group.slots) {
            for (const slot of group.slots) {
                duplicateSlots.add(slot);
            }
        }
    }

    // Update tiny badge
    updateDupBadge();

    // Update header stat chip
    const dupStat = $("#stat-dup");
    if (dupStat) dupStat.textContent = duplicateSummary.slots;

    // Re-render grid to show duplicate badges
    renderGrid();
}

function filterDuplicates() {
    $("#filter-status").value = "duplicates";
    handleFilter();
}

async function checkDuplicates() {
    const btn = $("#btn-duplicates");
    btn.textContent = "检查中...";
    btn.disabled = true;

    try {
        const result = await api("/api/duplicates");
        updateDuplicateState(result);
        if (duplicateSlots.size === 0) {
            showToast("未发现重复安装的模组", "success");
        } else {
            toggleDupPopover();
        }
    } catch (e) {
        showToast(`检查失败: ${e.message}`, "error");
    }

    btn.textContent = "重复检查";
    btn.disabled = false;
}

// ── Duplicate Badge & Popover ────────────────────────────────────

function updateDupBadge() {
    const badge = $("#dup-badge-icon");
    if (!badge) return;

    if (duplicateSlots.size === 0) {
        badge.style.display = "none";
        closeDupPopover();
        return;
    }

    badge.style.display = "flex";
    const countEl = $("#dup-badge-count");
    if (countEl) {
        const groups = duplicateSummary ? duplicateSummary.groups : 0;
        countEl.textContent = groups;
    }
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

function updateDupPopoverBody() {
    const body = $("#dup-popover-body");
    if (!body) return;

    if (!duplicateGroups.length) {
        body.innerHTML = '<p style="color:var(--text-muted);text-align:center;padding:12px;">暂无重复</p>';
        return;
    }

    let html = `<button class="dup-popover-filter-btn" onclick="filterDuplicates(); closeDupPopover();">🔍 只看重复槽位（按组分簇排列）</button>`;
    html += duplicateGroups.map(group => {
        const details = group.slot_details || [];

        const cards = details.map((s, idx) => {
            const imgSrc = pv(`/api/preview/${s.slot_num}?type=preview&body=common`);
            return `
            <div class="dup-slot-card">
                <div class="dup-slot-thumb">
                    <img src="${imgSrc}" loading="lazy" alt=""
                        onerror="this.replaceWith(Object.assign(document.createElement('div'),{className:'dup-thumb-ph',textContent:'#${s.slot_num}'}))">
                </div>
                <div class="dup-slot-info">
                    <div class="dup-slot-num">#${s.slot_num} ${idx === 0 ? '<span class="dup-keep-hint">最早</span>' : ""}</div>
                    <div class="dup-slot-meta">
                        ${s.mod_version ? `<div>版本: ${escapeHtml(s.mod_version)}</div>` : "<div>版本: —</div>"}
                        <div>${s.size_mb != null ? s.size_mb + " MB" : "—"} · ${s.file_count || 0} 文件</div>
                        <div>${s.installed_at ? "装于 " + s.installed_at : ""}</div>
                    </div>
                    <div class="dup-slot-actions">
                        <button class="dup-btn" onclick="selectSlot(${s.slot_num}); closeDupPopover();" title="在网格中定位并选中">定位</button>
                        <button class="dup-btn" onclick="openFolder(${s.slot_num})" title="在资源管理器中打开">打开</button>
                        <button class="dup-btn danger" onclick="dupDeleteSlot(${s.slot_num}, '${escapeAttr(group.title)}')" title="清空槽位内容（保留槽位）">清空</button>
                    </div>
                </div>
            </div>`;
        }).join("");

        // Clicking the group title jumps to the group's first slot
        const first = details.length ? details[0].slot_num : null;
        const titleAttr = first !== null
            ? ` title="点击定位到该组第一个槽位" onclick="selectSlot(${first}); closeDupPopover();" style="cursor:pointer;"`
            : "";

        // Same-title-but-different-content slots — informational, not duplicates
        const diffs = group.different_details || [];
        const diffHtml = diffs.length ? `
            <div class="dup-diff-section">
                <div class="dup-diff-label">⚠ 同名但内容不同（非重复，可放心保留）</div>
                ${diffs.map(s => `
                    <div class="dup-slot-card diff">
                        <div class="dup-slot-thumb">
                            <img src="${pv(`/api/preview/${s.slot_num}?type=preview&body=common`)}" loading="lazy" alt=""
                                onerror="this.replaceWith(Object.assign(document.createElement('div'),{className:'dup-thumb-ph',textContent:'#${s.slot_num}'}))">
                        </div>
                        <div class="dup-slot-info">
                            <div class="dup-slot-num">#${s.slot_num}</div>
                            <div class="dup-slot-meta">
                                ${s.mod_version ? `<div>版本: ${escapeHtml(s.mod_version)}</div>` : ""}
                                <div>${s.size_mb != null ? s.size_mb + " MB" : "—"} · ${s.file_count || 0} 文件</div>
                            </div>
                            <div class="dup-slot-actions">
                                <button class="dup-btn" onclick="selectSlot(${s.slot_num}); closeDupPopover();">定位</button>
                                <button class="dup-btn" onclick="openFolder(${s.slot_num})">打开</button>
                            </div>
                        </div>
                    </div>
                `).join("")}
            </div>` : "";

        return `
            <div class="dup-popover-group">
                <div class="dup-popover-group-title"${titleAttr}>${escapeHtml(group.title)} <span class="dup-badge">${group.count}</span></div>
                <div class="dup-slot-cards">${cards}</div>
                ${diffHtml}
            </div>`;
    }).join("");

    body.innerHTML = html;
}

window.dupDeleteSlot = async function (slotNum, title) {
    const ok = await uiConfirm(
        `确定清空槽位 #${slotNum} 的「${title}」?\n\n` +
        `只清空该槽位内的模组文件，槽位 #${slotNum} 本身会保留为空槽（总数不变）。\n` +
        `文件不会永久删除——移到:\nMods\\Costumes\\ModManager_Trash\\slot${slotNum}_时间戳\n` +
        `随时可在资源管理器里手动找回。`,
        "清空重复模组",
        "清空槽位"
    );
    if (!ok) return;

    try {
        const res = await api(`/api/slot/${slotNum}/delete`, { method: "POST" });
        showToast(res.message || `槽位 #${slotNum} 内容已清空`, "success");

        // Refresh data: slots + duplicate list
        await loadSlots();
        await loadStats();
        await autoCheckDuplicates();
        // Keep the popover open with the refreshed list
        updateDupPopoverBody();
    } catch (e) {
        showToast("删除失败: " + e.message, "error");
    }
};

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
        const hsMenu = $("#hs-menu");

        if (!cfg.valid) {
            dot.className = "dot inactive";
            text.textContent = "HotSwap 未配置";
            if (hsMenu) hsMenu.innerHTML = "";
            if (phantomBtn) phantomBtn.style.display = "none";
            if (expandBtn) expandBtn.style.display = "none";
            return;
        }

        const isPhantom = cfg.phantom;
        const conflictCount = cfg.phantom_conflicts || 0;

        if (isPhantom) {
            dot.className = "dot";
            text.textContent = `HotSwap · ${cfg.max_slots}槽位 · 安全码`;
            text.title = "使用非物理键码 — 不与物理按键冲突";
            if (phantomBtn) phantomBtn.style.display = "none";
        } else {
            dot.className = "dot warning";
            text.textContent = `HotSwap · ${conflictCount}个冲突!`;
            text.title = `检测到 ${conflictCount} 个物理按键码，点击菜单处理`;
            if (phantomBtn) {
                phantomBtn.style.display = "";
                phantomBtn.textContent = `👻 幽灵重映射 (${conflictCount}冲突)`;
            }
        }

        // HotSwap dropdown menu
        if (hsMenu) {
            let items = `<div style="padding:6px 14px;font-size:11px;color:var(--text-muted);">HotSwap.ini · ${cfg.max_slots} 槽位</div>`;
            if (cfg.needs_expansion) items += `<button class="dropdown-item" id="hs-menu-expand">⚡ 扩展到 720 槽位</button>`;
            if (!isPhantom && conflictCount > 0) items += `<button class="dropdown-item" id="hs-menu-remap">👻 幽灵重映射</button>`;
            items += `<button class="dropdown-item" id="hs-menu-restore">♻ 从备份恢复</button>`;
            hsMenu.innerHTML = items;
            const ex = $("#hs-menu-expand"); if (ex) ex.addEventListener("click", () => { closeAllMenus(); expandHotSwap(); });
            const rm = $("#hs-menu-remap"); if (rm) rm.addEventListener("click", () => { closeAllMenus(); remapToPhantom(); });
            const rs = $("#hs-menu-restore"); if (rs) rs.addEventListener("click", () => { closeAllMenus(); window.restoreHotSwap(); });
        }

        if (cfg.needs_expansion) {
            if (expandBtn) {
                expandBtn.style.display = "";
                expandBtn.textContent = `⚡ 扩展热换`;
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
    msg += "请确保游戏未在运行中。";

    if (!(await uiConfirm(msg, "幽灵重映射", "开始重映射"))) return;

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
            if (selectedSlot !== null) {
                selectSlot(selectedSlot);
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
            const doRemap = await uiConfirm(
                result.message + "\n\n是否立即执行幽灵重映射?\n" +
                "重映射后 HotSwap 按键将不再冲突你的键盘操作。",
                "安全锁提示", "立即重映射");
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
            const doRemap = await uiConfirm(
                result.message + "\n\n是否立即执行幽灵重映射?",
                "安全锁提示", "立即重映射");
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
    if (!(await uiConfirm(
        "即将扩展 HotSwap.ini 到 720 槽位 (8x9x10)。\n\n将自动创建备份文件。\n请确保游戏未在运行中。",
        "扩展热换", "开始扩展"))) {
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
    if (!(await uiConfirm("从备份恢复 HotSwap.ini?", "恢复备份", "恢复"))) return;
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

window.quickAddToComponent = async function () {
    if (!pendingQuickAddSlot) return;

    const catId = parseInt($("#mix-quickadd-cat").value);
    const cat = CC_CATEGORIES.find(c => c.id === catId);
    if (!cat) return;

    // Check if this category already has a mod
    if (mixComponents[catId]) {
        const replace = await uiConfirm(
            `组件「${cat.name}」已分配 #${mixComponents[catId].slot_num}，是否替换?`,
            "替换组件", "替换");
        if (!replace) {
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

    if (!(await uiConfirm(`确定删除混搭「${preset.name}」?`, "删除混搭", "删除"))) return;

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

    if (!(await uiConfirm(
        `即将激活混搭「${preset.name}」\n` +
        `体型: ${bodyName} | 组件数: ${items.length}\n` +
        `─────────────────────\n${itemDesc}\n` +
        `─────────────────────\n` +
        `将先清除所有服装类别，再依次激活每个组件。\n` +
        `请确保游戏窗口处于前台！`,
        "一键激活", "开始激活"))) {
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
    installPreviewData = null;
    $("#install-modal").style.display = "none";
}

function switchInstallTab(tab) {
    installTab = tab;
    $("#tab-archive").classList.toggle("active", tab === "archive");
    $("#tab-folder").classList.toggle("active", tab === "folder");
    $("#install-archive-panel").style.display = tab === "archive" ? "" : "none";
    $("#install-folder-panel").style.display = tab === "folder" ? "" : "none";
}

function hasNativePicker() {
    return !!(window.pywebview && window.pywebview.api && window.pywebview.api.select_folder);
}

// ── Native archive picker (no upload — pass local path directly) ─
async function pickArchiveFile() {
    if (!hasNativePicker()) {
        // Fallback to old upload flow
        $("#install-file-input").click();
        return;
    }
    try {
        const path = await window.pywebview.api.select_archive();
        if (!path) return;
        $("#install-native-path").textContent = path;
        await previewArchiveByPath(path);
    } catch (e) {
        showToast(`选择文件失败: ${e.message}`, "error");
    }
}

async function previewArchiveByPath(path) {
    $("#install-source").style.display = "none";
    $("#install-preview").style.display = "";
    $("#install-loading").style.display = "";
    $("#install-preview-content").style.display = "none";

    try {
        const resp = await fetch("/api/install/preview-path", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ path }),
        });
        const data = await resp.json();

        $("#install-loading").style.display = "none";
        if (data.error) {
            showInstallError(data.error);
            $("#install-source").style.display = "";
            $("#install-preview").style.display = "none";
            return;
        }
        installPreviewData = data;
        renderInstallPreview(data);
    } catch (e) {
        $("#install-loading").style.display = "none";
        showInstallError(`分析失败: ${e.message}`);
    }
}

async function browseInstallFolder() {
    if (hasNativePicker()) {
        try {
            const path = await window.pywebview.api.select_folder();
            if (!path) return;
            $("#install-folder-path").value = path;
            previewFolder(); // auto-preview after picking
            return;
        } catch (e) {
            showToast(`选择文件夹失败: ${e.message}`, "error");
            return;
        }
    }
    // Fallback for non-native environments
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
            const confirmed = await uiConfirm(
                `槽位 #${slotNum} 已安装模组: ${data.current_title || "未知"}\n\n` +
                `确定要备份并替换吗？\n` +
                `(原模组将备份为 .slot${slotNum}.bak)`,
                "覆盖安装", "备份并替换");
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


function escapeHtml(str) {
    const div = document.createElement("div");
    div.textContent = str || "";
    return div.innerHTML;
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
    const container = $("#toast-container") || document.body;
    const toast = document.createElement("div");
    toast.className = `toast ${type}`;
    toast.textContent = msg;
    container.appendChild(toast);
    setTimeout(() => {
        toast.classList.add("out");
        setTimeout(() => toast.remove(), 320);
    }, 3400);
}

// ═══════════════════════════════════════════════════════════════
// Mod Vault — tab view: left list + right detail, swap in-place
// ═══════════════════════════════════════════════════════════════
let vaultMods = [];
let vaultConfig = null;
let selectedVaultFolder = null;
let swapTargetSlot = null;
let currentTab = "mods";

// Lazy thumbnail loaders — a request is issued only when a thumb scrolls into view.
const vaultThumbObserver = new IntersectionObserver((entries) => {
    for (const en of entries) {
        if (!en.isIntersecting) continue;
        vaultThumbObserver.unobserve(en.target);
        const img = en.target;
        img.src = pv(`/api/vault/preview/${encodeURIComponent(img.dataset.folder)}?type=preview&body=common`);
    }
}, { rootMargin: "200px" });

const swapSlotObserver = new IntersectionObserver((entries) => {
    for (const en of entries) {
        if (!en.isIntersecting) continue;
        swapSlotObserver.unobserve(en.target);
        const img = en.target;
        const tries = JSON.parse(img.dataset.fallback || "[]");
        if (tries.length) {
            img.dataset.fallback = JSON.stringify(tries.slice(1));
            img.src = tries[0];
        }
    }
}, { rootMargin: "160px" });

// Build the preview fallback chain for an installed slot (same as the mods grid).
function slotPreviewTries(s) {
    if (!s) return [];
    const n = s.slot_num;
    const tries = [pv(`/api/preview/${n}?type=preview&body=common`)];
    if (s.has_honoka) tries.push(pv(`/api/preview/${n}?type=preview&body=honoka`));
    if (s.has_marie) tries.push(pv(`/api/preview/${n}?type=preview&body=marie`));
    tries.push(pv(`/api/preview/${n}?type=icon&body=common`));
    return tries;
}

// Shared image fallback handler for swap cards and the right-side compare image.
function swapImgFallback(img) {
    const tries = JSON.parse(img.dataset.fallback || "[]");
    if (tries.length) {
        img.dataset.fallback = JSON.stringify(tries.slice(1));
        img.src = tries[0];
        return;
    }
    img.style.display = "none";
    const ph = img.parentElement && img.parentElement.querySelector(".sc-ph, .ssc-ph");
    if (ph) ph.style.display = "flex";
}
function swapImgLoaded(img) {
    img.classList.add("loaded");
    const ph = img.parentElement && img.parentElement.querySelector(".sc-ph, .ssc-ph");
    if (ph) ph.style.display = "none";
}

// ── Tab switching ───────────────────────────────────────────────
// ═══════════════════════════════════════════════════════════════
// Mods 目录树（移植 VV_ModManager：树 / DISABLED 开关 / hash 冲突）
// ═══════════════════════════════════════════════════════════════
let mtData = null;            // {valid, tree, summary, message}
let mtExpanded = new Set();   // 已展开的 rel
let mtSelected = null;        // 当前选中的 rel
let mtCurrentInfo = null;     // 当前详情数据
let mtView = "all";           // all | enabled | disabled | conflict
let mtConflicts = null;       // 冲突检测结果

function mtNodeIsOff(n) {
    // 目录自己被关了（名字带 DISABLED，或任一上层被关）→ 一定是关闭
    if (!n.enabled) return true;
    // 分组行自己没有 ini（例如 Appearance/Makeup Mod，ini 都在子目录里），
    // 不能因为 ini_enabled=0 就把整组标成关闭 —— 它的子模组是照常加载的
    if (!n.ini_count) return false;
    return n.ini_enabled === 0;
}

async function loadModTree(force = false) {
    const treeEl = $("#mt-tree");
    if (force && treeEl) treeEl.innerHTML = `<div class="vault-empty">正在扫描 Mods 目录…</div>`;
    try {
        mtData = await api("/api/modtree" + (force ? "?force=1" : ""));
        if (!mtData.valid) {
            if (treeEl) treeEl.innerHTML = `<div class="vault-empty">${escapeHtml(mtData.message || "未找到游戏 Mods 目录")}</div>`;
            return;
        }
        // 首次加载：展开第一层，直接看到各分类下的模组
        if (!mtExpanded.size) {
            for (const n of mtData.tree) mtExpanded.add(n.rel);
        }
        mtRenderTree();
        const cnt = $("#tab-modtree-count");
        if (cnt) cnt.textContent = mtData.summary.mods;
        const el = $("#mt-count");
        if (el) el.textContent = `${mtData.summary.mods} 个模组 · ${mtData.summary.enabled} 启用 / ${mtData.summary.disabled} 关闭`;
    } catch (e) {
        if (treeEl) treeEl.innerHTML = `<div class="vault-empty">加载失败：${escapeHtml(e.message)}</div>`;
    }
}

function mtSetView(v) {
    mtView = v;
    document.querySelectorAll("#mt-seg button").forEach((b) => {
        b.classList.toggle("on", b.dataset.mtView === v);
    });
    mtRenderBanner();
    mtRenderTree();
}

function mtFilterChanged() {
    mtRenderTree();
}

function mtNodeHit(n, q, conflictMap) {
    if (q && !n.name.toLowerCase().includes(q)) return false;
    if (mtView === "enabled" && mtNodeIsOff(n)) return false;
    if (mtView === "disabled" && !mtNodeIsOff(n)) return false;
    if (mtView === "conflict" && !(conflictMap[n.rel] > 0)) return false;
    return true;
}

function mtRenderTree() {
    const wrap = $("#mt-tree");
    if (!wrap) return;
    if (!mtData || !mtData.valid) {
        wrap.innerHTML = `<div class="vault-empty">${escapeHtml((mtData && mtData.message) || "未找到游戏 Mods 目录")}</div>`;
        return;
    }
    const q = ($("#mt-search")?.value || "").trim().toLowerCase();
    const conflictMap = (mtConflicts && mtConflicts.mod_conflicts) || {};
    const filtering = !!q || mtView !== "all";

    // 过滤时收集命中节点 + 其所有祖先
    const hits = new Set();
    const ancestor = new Set();
    const collect = (nodes) => {
        let any = false;
        for (const n of nodes) {
            const childAny = collect(n.children || []);
            if (childAny) { ancestor.add(n.rel); any = true; }
            if (mtNodeHit(n, q, conflictMap)) { hits.add(n.rel); any = true; }
        }
        return any;
    };
    if (filtering) collect(mtData.tree);

    const rows = [];
    const walk = (nodes) => {
        for (const n of nodes) {
            const keep = !filtering || hits.has(n.rel) || ancestor.has(n.rel);
            if (!keep) continue;
            const kids = n.children || [];
            const hasKids = kids.length > 0;
            const open = mtExpanded.has(n.rel) || (filtering && ancestor.has(n.rel));
            const off = mtNodeIsOff(n);
            const isGroup = n.ini_count === 0 && hasKids;
            const conf = conflictMap[n.rel] || 0;
            const active = mtSelected === n.rel ? " active" : "";
            const cls = ["mt-row", off ? "is-disabled" : "", isGroup ? "is-group" : "", active].join(" ");
            const pad = 10 + (n.depth || 0) * 16;

            const caret = hasKids
                ? `<span class="mt-caret ${open ? "open" : ""}" data-caret="${escapeAttr(n.rel)}">▶</span>`
                : `<span class="mt-caret empty">▶</span>`;
            const kidsOff = isGroup ? kids.filter(mtNodeIsOff).length : 0;
            const badges = [
                n.ini_count ? `<span class="mt-badge">${n.ini_count} ini</span>` : "",
                isGroup ? `<span class="mt-badge">${kids.length} 个子项</span>` : "",
                kidsOff ? `<span class="mt-badge warn" title="这个分组里有 ${kidsOff} 个子模组被关闭；其余子模组仍在加载">${kidsOff} 个已关</span>` : "",
                conf ? `<span class="mt-badge warn" title="与其它模组争用同一个 hash">冲突 ${conf}</span>` : "",
            ].join("");
            const toggleLabel = off ? "启用" : "关闭";
            const toggleCls = off ? "mt-toggle off" : "mt-toggle";

            rows.push(
                `<div class="${cls}" data-rel="${escapeAttr(n.rel)}" data-kind="${n.kind}" style="padding-left:${pad}px">` +
                caret +
                `<span class="mt-dot"></span>` +
                `<span class="mt-name" title="${escapeAttr(n.rel)}">${escapeHtml(n.name)}</span>` +
                badges +
                `<span class="mt-spacer"></span>` +
                `<button class="${toggleCls}" data-toggle="${escapeAttr(n.rel)}" data-kind="${n.kind}">${toggleLabel}</button>` +
                `</div>`
            );
            if (hasKids && open) walk(kids);
        }
    };
    walk(mtData.tree);

    wrap.innerHTML = rows.length
        ? rows.join("")
        : `<div class="vault-empty">没有符合条件的模组</div>`;
}

function mtSwapPreview(btn, rel) {
    const box = btn.closest(".mt-preview");
    if (!box) return;
    const img = box.querySelector("img");
    const cap = box.querySelector(".mt-preview-cap");
    const name = btn.dataset.official || "";
    const next = img.dataset.which === "mod" ? "official" : "mod";
    img.src = `/api/modtree/preview?which=${next}&rel=${encodeURIComponent(rel)}`;
    img.dataset.which = next;
    btn.textContent = next === "mod" ? "看原版" : "看模组图";
    if (cap) {
        cap.firstChild.textContent = next === "mod"
            ? ("模组预览" + (name ? ` · 原版：${name}` : ""))
            : ("官方原版预览" + (name ? ` · ${name}` : ""));
    }
}

function mtRenderBanner() {
    const slot = $("#mt-banner-slot");
    if (!slot) return;
    if (!mtConflicts) { slot.innerHTML = ""; return; }

    if (!mtConflicts.success) {
        slot.innerHTML = `<div class="mt-banner">${escapeHtml(mtConflicts.message || "冲突检测失败")}</div>`;
        return;
    }
    const total = mtConflicts.total_conflicts || 0;
    const skipped = mtConflicts.skipped_disabled || 0;
    const skipNote = skipped
        ? `；已跳过 ${skipped} 个被关闭（DISABLED）的 ini，它们不参与冲突判定`
        : "";
    if (!total) {
        slot.innerHTML = `<div class="mt-banner info"><span>✓</span><span class="mt-banner-text">未发现 hash 冲突` +
            `（扫描 ${mtConflicts.scanned_ini} 个 ini、${mtConflicts.total_hashes} 个 hash，用时 ${mtConflicts.duration}s${skipNote}）</span></div>`;
        return;
    }
    const modsCount = Object.keys(mtConflicts.mod_conflicts || {}).length;
    let html = `<div class="mt-banner"><span>⚠</span><span class="mt-banner-text">` +
        `发现 <b>${total}</b> 组 hash 冲突，涉及 <b>${modsCount}</b> 个模组 —— 同一 hash 被多个模组加载，` +
        `后加载的会顶掉先加载的（这里只标记，不删除任何文件）` +
        (mtConflicts.truncated ? `（仅显示前 ${mtConflicts.conflicts.length} 组）` : "") +
        skipNote +
        `</span><button class="btn btn-sm btn-secondary" onclick="mtSetView('${mtView === "conflict" ? "all" : "conflict"}')">` +
        `${mtView === "conflict" ? "显示全部" : "仅看冲突"}</button></div>`;

    if (mtView === "conflict") {
        html += `<div class="mt-conflict-list">` + mtConflicts.conflicts.map((g) => (
            `<div class="mt-conflict-group">` +
            `<div class="mt-conflict-head"><span class="mt-conflict-hash">hash ${escapeHtml(g.hash)}</span>` +
            `<span class="mt-badge warn">${g.count} 个模组争用</span></div>` +
            `<div class="mt-conflict-mods">` + g.mods.map((m) =>
                `<span class="mt-conflict-mod" data-conflict-rel="${escapeAttr(m.rel)}" ` +
                `title="点击看这个模组的详情">` +
                `${escapeHtml(m.rel)}` +
                ((m.inis || []).length ? `<em class="mt-conflict-inis">${escapeHtml(m.inis.join(", "))}</em>` : "") +
                `</span>`
            ).join("") + `</div></div>`
        )).join("") + `</div>`;
    }
    slot.innerHTML = html;
}

async function mtDetectConflicts(silent = false) {
    const btn = $("#btn-mt-conflicts");
    if (btn) { btn.disabled = true; btn.textContent = "检测中…"; }
    try {
        const cc = $("#mt-include-cc")?.checked ? "?cc=1" : "";
        mtConflicts = await api("/api/modtree/conflicts" + cc);
        if (mtConflicts.success) {
            const n = mtConflicts.total_conflicts || 0;
            // 手动检测且有冲突时直接切到「仅看冲突」，省得还要自己找入口
            if (n && mtView === "all" && !silent) {
                mtSetView("conflict");
            } else {
                mtRenderBanner();
                if (mtView === "conflict") mtRenderTree();
            }
            if (!silent) showToast(n ? `发现 ${n} 组 hash 冲突` : "未发现 hash 冲突", n ? "warn" : "success");
        } else {
            mtRenderBanner();
            if (mtView === "conflict") mtRenderTree();
            if (!silent) showToast(mtConflicts.message || "检测失败", "error");
        }
    } catch (e) {
        if (!silent) showToast("检测失败：" + e.message, "error");
    } finally {
        if (btn) { btn.disabled = false; btn.textContent = "⚡ 冲突检测"; }
    }
}

function mtExpandTo(rel) {
    const parts = rel.replace(/\\/g, "/").split("/");
    let acc = "";
    let changed = false;
    for (let i = 0; i < parts.length - 1; i++) {
        acc = acc ? `${acc}/${parts[i]}` : parts[i];
        if (!mtExpanded.has(acc)) { mtExpanded.add(acc); changed = true; }
    }
    if (changed) mtRenderTree();
}

async function mtSelect(rel) {
    mtSelected = rel;
    mtExpandTo(rel);
    document.querySelectorAll("#mt-tree .mt-row").forEach((r) => {
        r.classList.toggle("active", r.dataset.rel === rel);
    });
    const pane = $("#mt-detail");
    if (pane) pane.innerHTML = `<div class="vault-empty">读取中…</div>`;
    try {
        const info = await api("/api/modtree/info?path=" + encodeURIComponent(rel));
        mtCurrentInfo = info;
        mtRenderDetail(info);
    } catch (e) {
        if (pane) pane.innerHTML = `<div class="vault-empty">读取失败：${escapeHtml(e.message)}</div>`;
    }
}

function mtRenderDetail(info) {
    const pane = $("#mt-detail");
    if (!pane) return;
    if (!info || !info.success) {
        pane.innerHTML = `<div class="vault-empty">${escapeHtml((info && info.message) || "读取失败")}</div>`;
        return;
    }
    const conf = (mtConflicts && mtConflicts.mod_conflicts) || {};
    const myConf = conf[info.rel] || 0;
    const iniRows = (info.ini_files && info.ini_files.length)
        ? info.ini_files.map((f) => (
            `<div class="mt-ini-row ${f.disabled ? "is-disabled" : ""}">` +
            `<span class="mt-dot"></span>` +
            `<span class="mt-ini-name" title="${escapeAttr(f.name)}">${escapeHtml(f.name)}</span>` +
            `<span class="mt-badge">${f.hash_count} hash</span>` +
            `<button class="mt-toggle" style="opacity:1" data-ini-toggle="${escapeAttr(f.name)}">${f.disabled ? "启用" : "关闭"}</button>` +
            `</div>`
        )).join("")
        : `<div class="vault-empty" style="padding:16px 0">该目录没有直接的 ini 文件</div>`;

    const myGroups = myConf
        ? ((mtConflicts.conflicts || []).filter((g) => g.mods.some((m) => m.rel === info.rel)))
        : [];
    const confBlock = myGroups.length
        ? `<div class="mt-section-title">冲突明细（${myGroups.length} 组 · 点模组名可跳转）</div>` +
          `<div class="mt-conflict-list">` + myGroups.map((g) => (
              `<div class="mt-conflict-group">` +
              `<div class="mt-conflict-head"><span class="mt-conflict-hash">hash ${escapeHtml(g.hash)}</span>` +
              `<span class="mt-badge warn">${g.count} 个模组</span></div>` +
              `<div class="mt-conflict-mods">` + g.mods.map((m) => {
                  const self = m.rel === info.rel;
                  return `<span class="mt-conflict-mod${self ? " self" : ""}" ` +
                      (self ? "" : `data-conflict-rel="${escapeAttr(m.rel)}" `) +
                      `title="${escapeAttr((m.inis || []).join(", "))}">` +
                      escapeHtml(m.rel) + (self ? "（本模组）" : "") +
                      ((m.inis || []).length ? `<em class="mt-conflict-inis">${escapeHtml(m.inis.join(", "))}</em>` : "") +
                      `</span>`;
              }).join("") + `</div></div>`
          )).join("") + `</div>`
        : "";

    const pvInfo = info.preview || {};
    const pvRel = encodeURIComponent(info.rel);
    let previewBlock = "";
    if (pvInfo.has_mod || pvInfo.has_official) {
        const first = pvInfo.has_mod ? "mod" : "official";
        const cap = first === "mod"
            ? ("模组预览" + (pvInfo.official_name ? ` · 原版：${pvInfo.official_name}` : ""))
            : ("官方原版预览" + (pvInfo.official_name ? ` · ${pvInfo.official_name}` : ""));
        previewBlock =
            `<div class="mt-preview">` +
            `<img src="/api/modtree/preview?which=${first}&rel=${pvRel}" data-which="${first}" alt="" ` +
            `loading="lazy" title="点开看大图" onclick="window.open(this.src,'_blank')">` +
            `<div class="mt-preview-cap">${escapeHtml(cap)}` +
            ((pvInfo.has_mod && pvInfo.has_official)
                ? `<button class="btn btn-ghost btn-sm" data-official="${escapeAttr(pvInfo.official_name || "")}" ` +
                  `onclick="mtSwapPreview(this,'${escapeAttr(info.rel)}')">看${first === "mod" ? "原版" : "模组"}图</button>`
                : "") +
            `</div></div>`;
    }

    pane.innerHTML =
        `<div class="mt-detail-head">` +
        `<div style="flex:1;min-width:0">` +
        `<div class="mt-detail-title">${escapeHtml(info.name)}</div>` +
        `<div class="mt-detail-path">${escapeHtml(info.rel)}</div></div>` +
        `<span class="mt-badge ${info.enabled ? "ok" : "warn"}">${info.enabled ? "启用" : "关闭"}</span>` +
        `</div>` +
        previewBlock +
        `<div class="mt-detail-actions">` +
        `<button class="btn btn-primary btn-sm" onclick="mtToggleSelected()">${info.enabled ? "⏸ 关闭此模组" : "▶ 启用此模组"}</button>` +
        `<button class="btn btn-secondary btn-sm" onclick="mtOpenSelected()">📁 打开位置</button>` +
        `</div>` +
        `<dl class="mt-kv">` +
        `<dt>ini 文件</dt><dd>${(info.ini_files || []).length}</dd>` +
        `<dt>hash 总数</dt><dd>${info.hash_count}</dd>` +
        `<dt>文件 / 体积</dt><dd>${info.file_count}${info.size_capped ? "+" : ""} 个 · ${info.size_capped ? "≥" : ""}${info.size_mb} MB</dd>` +
        `<dt>原版服装</dt><dd>${pvInfo.official_name ? escapeHtml(pvInfo.official_name) : '<span style="color:var(--text-muted)">未识别（不是替换官方服装的模组）</span>'}</dd>` +
        `<dt>冲突</dt><dd>${myConf ? `<span style="color:var(--red)">${myConf} 组 hash 被争用</span>` : "无"}</dd>` +
        `</dl>` +
        confBlock +
        `<div class="mt-section-title">ini 文件（可单独开关）</div>` +
        `<div class="mt-ini-list">${iniRows}</div>` +
        `<div class="mt-section-title">说明</div>` +
        `<div style="font-size:12px;color:var(--text-muted);line-height:1.7">` +
        `关闭 = 给文件夹或 ini 加 <code>DISABLED </code> 前缀，3Dmigoto 找不到路径就不会加载；` +
        `文件内容、体积都不变，随时可原样启用。</div>`;
}

async function mtToggle(rel, kind) {
    try {
        const r = await api("/api/modtree/toggle", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ path: rel, kind }),
        });
        showToast(r.message, r.success ? "success" : "error");
        if (!r.success) return;
        const prevSel = mtSelected;
        await loadModTree(true);
        if (prevSel) {
            mtSelected = r.rel;
            await mtSelect(r.rel);
        }
        if (mtConflicts) {  // 开关会改变冲突集合，重新检测（静默，不再弹第二条提示）
            await mtDetectConflicts(true);
        }
    } catch (e) {
        showToast("操作失败：" + e.message, "error");
    }
}

function mtToggleSelected() {
    if (!mtCurrentInfo) return;
    mtToggle(mtCurrentInfo.rel, mtCurrentInfo.is_dir ? "dir" : "file");
}

async function mtToggleIni(iniName) {
    if (!mtCurrentInfo) return;
    const base = mtCurrentInfo.rel.replace(/\\/g, "/");
    const rel = mtCurrentInfo.is_dir ? `${base}/${iniName}` : base;
    mtToggle(rel, "file");
}

async function mtOpenSelected() {
    if (!mtCurrentInfo) return;
    try {
        await api("/api/modtree/open", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ path: mtCurrentInfo.rel }),
        });
    } catch (e) {
        showToast("打开失败：" + e.message, "error");
    }
}

function initModTreeEvents() {
    const tree = $("#mt-tree");
    if (tree) {
        tree.addEventListener("click", (e) => {
            const tgl = e.target.closest("[data-toggle]");
            if (tgl) {
                e.stopPropagation();
                mtToggle(tgl.dataset.toggle, tgl.dataset.kind || "dir");
                return;
            }
            const caret = e.target.closest("[data-caret]");
            if (caret) {
                e.stopPropagation();
                const rel = caret.dataset.caret;
                if (mtExpanded.has(rel)) mtExpanded.delete(rel); else mtExpanded.add(rel);
                mtRenderTree();
                return;
            }
            const row = e.target.closest(".mt-row");
            if (row) mtSelect(row.dataset.rel);
        });
    }
    const slot = $("#mt-banner-slot");
    if (slot) {
        slot.addEventListener("click", (e) => {
            const chip = e.target.closest("[data-conflict-rel]");
            if (chip) mtSelect(chip.dataset.conflictRel);
        });
    }
    const pane = $("#mt-detail");
    if (pane) {
        pane.addEventListener("click", (e) => {
            const btn = e.target.closest("[data-ini-toggle]");
            if (btn) mtToggleIni(btn.dataset.iniToggle);
        });
    }

    // 详情栏宽度拖动（百分比存储，全屏不变形）
    const resizer = $("#mt-resizer");
    if (!resizer) return;
    const saved = parseFloat(localStorage.getItem("mtDetailPct"));
    if (saved >= 20 && saved <= 46) {
        document.documentElement.style.setProperty("--mt-detail-w", saved + "%");
    }
    let startX = 0, startPct = 0;
    const onMove = (e) => {
        const box = $(".mt-main");
        const w = box ? box.getBoundingClientRect().width : window.innerWidth;
        const delta = ((startX - e.clientX) / w) * 100;
        const pct = Math.min(46, Math.max(20, startPct + delta));
        document.documentElement.style.setProperty("--mt-detail-w", pct + "%");
    };
    const onUp = () => {
        document.body.classList.remove("resizing");
        resizer.classList.remove("active");
        document.removeEventListener("mousemove", onMove);
        document.removeEventListener("mouseup", onUp);
        const w = getComputedStyle(document.documentElement).getPropertyValue("--mt-detail-w").trim();
        if (w.endsWith("%")) localStorage.setItem("mtDetailPct", parseFloat(w));
    };
    resizer.addEventListener("mousedown", (e) => {
        e.preventDefault();
        startX = e.clientX;
        const pane = $("#mt-detail");
        const box = $(".mt-main");
        const w = box ? box.getBoundingClientRect().width : window.innerWidth;
        startPct = pane ? (pane.getBoundingClientRect().width / w) * 100 : 34;
        document.body.classList.add("resizing");
        resizer.classList.add("active");
        document.addEventListener("mousemove", onMove);
        document.addEventListener("mouseup", onUp);
    });
    resizer.addEventListener("dblclick", () => {
        document.documentElement.style.removeProperty("--mt-detail-w");
        localStorage.removeItem("mtDetailPct");
    });
}

function switchTab(tab) {
    currentTab = tab;
    document.querySelectorAll(".view-tab").forEach((b) => {
        b.classList.toggle("active", b.dataset.tab === tab);
    });
    const modsView = $("#mods-view");
    const vaultEl = $("#vault-view");
    const modsToolbar = $("#mods-toolbar");
    const modtreeEl = $("#modtree-view");
    const skinsEl = $("#skins-view");
    const hideNonSkin = () => {
        if (modsView) modsView.style.display = "none";
        if (modsToolbar) modsToolbar.style.display = "none";
        if (vaultEl) vaultEl.style.display = "none";
        if (modtreeEl) modtreeEl.style.display = "none";
        if (skinsEl) skinsEl.style.display = "none";
    };

    if (tab === "vault") {
        hideNonSkin();
        if (vaultEl) vaultEl.style.display = "flex";
        const c = $("#tab-mods-count");
        if (c) c.textContent = (allSlots || []).filter((s) => s.installed).length;
        loadVaultConfig();
        loadVaultMods();
    } else if (tab === "modtree") {
        hideNonSkin();
        if (modtreeEl) modtreeEl.style.display = "flex";
        const c = $("#tab-mods-count");
        if (c) c.textContent = (allSlots || []).filter((s) => s.installed).length;
        if (!mtData) loadModTree();
        else mtRenderTree();
    } else if (tab === "skins") {
        hideNonSkin();
        if (skinsEl) skinsEl.style.display = "flex";
        if (typeof initSkins === "function") initSkins();
    } else {
        if (vaultEl) vaultEl.style.display = "none";
        if (modtreeEl) modtreeEl.style.display = "none";
        if (skinsEl) skinsEl.style.display = "none";
        if (modsView) modsView.style.display = "";      // restore CSS grid
        if (modsToolbar) modsToolbar.style.display = ""; // restore CSS flex
    }
}

// ── Vault config ────────────────────────────────────────────────
async function loadVaultConfig() {
    try {
        vaultConfig = await api("/api/vault/config");
        const pathEl = $("#vault-path");
        const hintEl = $("#vault-config-hint");
        if (pathEl) pathEl.textContent = vaultConfig.configured
            ? vaultConfig.vault_dir
            : (vaultConfig.suggested ? `建议: ${vaultConfig.suggested}` : "未设置");
        if (hintEl) {
            hintEl.textContent = vaultConfig.configured
                ? (vaultConfig.exists
                    ? "✓ 仓库就绪。游戏只加载 720 个槽位，仓库里的模组不占资源。"
                    : "⚠ 仓库文件夹不存在，请重新选择。")
                : "点击「更换」指定仓库文件夹（必须放在游戏目录之外）。";
        }
        const warn = $("#vault-unsafe-warn");
        const warnText = $("#vault-unsafe-text");
        if (warn) {
            if (vaultConfig.in_game_dir) {
                if (warnText) warnText.textContent =
                    `当前仓库在游戏目录内（${vaultConfig.vault_dir || ""}），会被游戏持续扫描导致变慢。建议位置：${vaultConfig.suggested || ""}`;
                warn.style.display = "flex";
            } else {
                warn.style.display = "none";
            }
        }
    } catch (e) {
        console.error("Vault config error:", e);
    }
}

async function relocateVault() {
    const target = vaultConfig?.suggested || "";
    if (!await uiConfirm(
        "把仓库整个文件夹搬到游戏目录之外。\n\n" +
        `目标位置：${target}\n\n` +
        "所有模组会被移动（同盘为瞬时重命名），不会删除。继续?",
        "迁移仓库位置", "立即搬到游戏外")) return;
    try {
        const r = await api("/api/vault/relocate", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ target }),
        });
        showToast(r.message, r.success ? "success" : "error");
        if (r.success) { await loadVaultConfig(); await loadVaultMods(); }
    } catch (e) {
        showToast(`迁移失败: ${e.message}`, "error");
    }
}

async function pickVaultFolder() {
    if (!hasNativePicker()) {
        const v = prompt("请输入仓库文件夹的完整路径:", vaultConfig?.suggested || "");
        if (!v) return;
        await setVaultFolder(v.trim());
        return;
    }
    try {
        const path = await window.pywebview.api.select_folder();
        if (!path) return;
        await setVaultFolder(path);
    } catch (e) {
        showToast(`选择文件夹失败: ${e.message}`, "error");
    }
}

async function setVaultFolder(path) {
    try {
        const r = await api("/api/vault/config", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ vault_dir: path }),
        });
        if (!r.success) { showToast(r.message, "error"); return; }
        showToast(r.message, "success");
        await loadVaultConfig();
        await loadVaultMods();
    } catch (e) {
        showToast(`设置失败: ${e.message}`, "error");
    }
}

async function openVaultRoot() {
    try {
        const r = await api("/api/vault/open-root", { method: "POST" });
        if (!r.success) showToast(r.message, "error");
    } catch (e) {
        showToast(`打开失败: ${e.message}`, "error");
    }
}

async function openVaultFolder(folder) {
    try {
        const r = await api(`/api/vault/open/${encodeURIComponent(folder)}`, { method: "POST" });
        if (!r.success) showToast(r.message, "error");
    } catch (e) {
        showToast(`打开失败: ${e.message}`, "error");
    }
}

// ── Vault list (left pane) ──────────────────────────────────────
async function loadVaultMods() {
    const empty = $("#vault-empty");
    try {
        const data = await api("/api/vault/mods");
        vaultMods = data.mods || [];
        const cnt = $("#vault-count");
        const tabCnt = $("#tab-vault-count");
        if (cnt) cnt.textContent = vaultMods.length;
        if (tabCnt) tabCnt.textContent = vaultMods.length;
        const instCnt = $("#vault-installed-count");
        if (instCnt) instCnt.textContent = (allSlots || []).filter((s) => s.installed).length;
        if (!data.valid) {
            if (empty) { empty.style.display = "block"; empty.textContent = "请先设置仓库文件夹"; renderVaultList(); }
            renderVaultSlotGrid();
            return;
        }
        if (empty) empty.style.display = "none";
        renderVaultList();
        renderVaultSlotGrid();
    } catch (e) {
        console.error("Vault mods error:", e);
        if (empty) { empty.style.display = "block"; empty.textContent = `加载失败: ${e.message}`; }
    }
}

function renderVaultList() {
    const list = $("#vault-list");
    if (!list) return;
    const q = ($("#vault-search")?.value || "").trim().toLowerCase();
    const mods = (vaultMods || []).filter((m) =>
        !q || (m.title || "").toLowerCase().includes(q) || m.folder.toLowerCase().includes(q));
    list.innerHTML = "";
    const empty = $("#vault-empty");
    if (!mods.length) {
        if (empty) { empty.style.display = "block"; empty.textContent = q ? "没有匹配的模组" : "仓库为空——用「移入仓库」腾出槽位"; }
        return;
    }
    if (empty) empty.style.display = "none";
    for (const mod of mods) {
        const sel = selectedVaultFolder === mod.folder ? " selected" : "";
        const badges = [];
        if (mod.has_bp) badges.push('<span class="vault-badge">BP</span>');
        if (mod.has_honoka) badges.push('<span class="vault-badge h">H</span>');
        if (mod.has_marie) badges.push('<span class="vault-badge m">M</span>');
        const card = document.createElement("div");
        card.className = `vault-item${sel}`;
        card.dataset.folder = mod.folder;
        // Show the numeric folder id as a corner badge when available (mirrors middle #N badge)
        const numMatch = String(mod.folder).match(/(\d+)/);
        const badgeNum = numMatch ? "#" + numMatch[1] : "仓";
        card.innerHTML = `
            <div class="vi-thumb">
                <img class="vi-img" data-folder="${escapeHtml(mod.folder)}"
                     onerror="this.style.display='none';">
                <div class="vi-ph">${escapeHtml((mod.title || mod.folder).slice(0, 1))}</div>
                <span class="vi-num-badge">${escapeHtml(badgeNum)}</span>
            </div>
            <div class="vi-body">
                <div class="vi-title" title="${escapeHtml(mod.title || mod.folder)}">${escapeHtml(mod.title || mod.folder)}</div>
                <div class="vi-meta"><span>${mod.size_mb} MB</span><span>${mod.file_count} 文件</span>${mod.mod_version ? `<span>v${escapeHtml(mod.mod_version)}</span>` : ""}</div>
                ${badges.length ? `<div class="vi-badges">${badges.join("")}</div>` : ""}
            </div>`;
        card.addEventListener("click", () => selectVaultMod(mod.folder));
        list.appendChild(card);
        const img = card.querySelector(".vi-img");
        if (img) vaultThumbObserver.observe(img);
    }
}

function selectVaultMod(folder) {
    selectedVaultFolder = folder;
    document.querySelectorAll("#vault-list .vault-item").forEach((el) => {
        el.classList.toggle("selected", el.dataset.folder === folder);
    });
    renderVaultCompare();
}

// ── Middle pane: slot grid + filter + search ───────────────────
let vaultSlotFilter = "all";  // all | installed | empty

function setVaultSlotFilter(f) {
    vaultSlotFilter = f;
    document.querySelectorAll("#vault-slot-filter .vsf-btn").forEach((b) => {
        b.classList.toggle("active", b.dataset.filter === f);
    });
    renderVaultSlotGrid();
}

function renderVaultSlotGrid() {
    const grid = $("#vault-slot-grid");
    if (!grid) return;
    let q = ($("#vault-slot-search")?.value || "").trim().toLowerCase();
    if (q.startsWith("#")) q = q.slice(1).trim();
    let slots = (allSlots || []).slice();
    if (vaultSlotFilter === "installed") slots = slots.filter((s) => s.installed);
    else if (vaultSlotFilter === "empty") slots = slots.filter((s) => !s.installed);
    slots.sort((a, b) => {
        if (q && /^\d+$/.test(q)) {
            const ae = String(a.slot_num) === q ? 0 : 1;
            const be = String(b.slot_num) === q ? 0 : 1;
            if (ae !== be) return ae - be;
        }
        return a.slot_num - b.slot_num;
    });
    slots = slots.filter((s) => !q || String(s.slot_num).includes(q) || (s.title || "").toLowerCase().includes(q));
    grid.innerHTML = "";
    if (!slots.length) {
        grid.innerHTML = '<div class="vsg-empty">没有匹配的槽位</div>';
        return;
    }
    for (const s of slots) {
        const sel = s.installed && swapTargetSlot === s.slot_num ? " selected" : "";
        const empty = s.installed ? "" : " empty";
        const initial = (s.title || "").trim().charAt(0) || (s.installed ? "·" : "+");
        const tries = s.installed ? slotPreviewTries(s) : [];
        const card = document.createElement("div");
        card.className = `vsg-card${sel}${empty}`;
        card.dataset.slot = s.slot_num;
        const bodyLabel = s.has_marie ? "Marie" : (s.has_honoka ? "Honoka" : "Common");
        card.innerHTML = `
            <div class="vsg-thumb">
                ${s.installed
                    ? `<img class="vsg-img" data-fallback='${escapeAttr(JSON.stringify(tries.slice(1)))}'
                            onerror="swapImgFallback(this)" onload="swapImgLoaded(this)">
                       <span class="vsg-ph" style="display:none;">${escapeHtml(initial)}</span>`
                    : `<span class="vsg-plus">＋</span>`}
                <span class="vsg-num-badge">#${s.slot_num}</span>
            </div>
            <div class="vsg-body">
                <div class="vsg-title">${s.installed ? escapeHtml(s.title || "未命名") : `空槽 #${s.slot_num}`}</div>
                <div class="vsg-meta">${s.installed ? `<span class="vsg-body-tag">${bodyLabel}</span>` : "空槽位"}</div>
            </div>`;
        card.addEventListener("click", () => onVaultSlotClick(s));
        grid.appendChild(card);
        const img = card.querySelector(".vsg-img");
        if (img) swapSlotObserver.observe(img);
    }
}

function onVaultSlotClick(s) {
    if (!s.installed) {
        // Empty slot: view only, not a swap target
        showToast(`#${s.slot_num} 是空白槽位。互换只能选已安装槽位；装模组到空槽请用右上「装到空槽」。`, "info");
        return;
    }
    swapTargetSlot = s.slot_num;
    document.querySelectorAll("#vault-slot-grid .vsg-card").forEach((el) => {
        el.classList.toggle("selected", Number(el.dataset.slot) === swapTargetSlot);
    });
    renderVaultCompare();
}

// ── Right pane: big-image compare + confirm ────────────────────
function renderVaultCompare() {
    const panel = $("#vault-detail");
    if (!panel) return;
    const mod = (vaultMods || []).find((m) => m.folder === selectedVaultFolder);
    if (!mod) {
        panel.innerHTML = '<div class="detail-empty"><div class="detail-empty-icon">⚖️</div><p>先在左栏选一个仓库模组</p></div>';
        return;
    }
    const safeFolder = encodeURIComponent(mod.folder);

    let outHtml = '<div class="sc-ph">在中栏点选一个已安装槽位<br>即显示它当前装的模组</div>';
    let outName = "尚未选择槽位";
    let outSub = "—";
    if (swapTargetSlot) {
        const slot = (allSlots || []).find((s) => s.slot_num === swapTargetSlot);
        const tries = slotPreviewTries(slot);
        const bodyLabel = slot ? (slot.has_marie ? "Marie" : (slot.has_honoka ? "Honoka" : "Common")) : "";
        outHtml = `
            <img class="sc-rimg" data-fallback='${escapeAttr(JSON.stringify(tries.slice(1)))}'
                 src="${tries[0] || ""}" onerror="swapImgFallback(this)" onload="swapImgLoaded(this)">
            <div class="sc-ph" style="display:none;">#${swapTargetSlot}</div>
            <div class="sc-slot-tag">#${swapTargetSlot}</div>`;
        outName = escapeHtml((slot && slot.title) || "槽位模组") + ` <span class="sc-slotno">#${swapTargetSlot}</span>`;
        outSub = bodyLabel + " · 换出后自动存入仓库";
    }

    panel.innerHTML = `
        <div class="vcp-pair">
            <div class="vcp-in vcp-side">
                <div class="sc-label">换入 · 仓库模组</div>
                <div class="sc-img" onclick="openVaultImageZoom(this)" title="点击查看大图">
                    <img src="${pv(`/api/vault/preview/${safeFolder}?type=preview&body=common`)}"
                         onerror="this.style.display='none';this.nextElementSibling.style.display='flex';">
                    <div class="sc-ph" style="display:none;">${escapeHtml((mod.title || mod.folder).slice(0, 1))}</div>
                </div>
                <div class="sc-name">${escapeHtml(mod.title || mod.folder)}</div>
                <div class="sc-sub">${mod.size_mb} MB · ${mod.file_count} 文件</div>
            </div>
            <div class="vcp-arrow">⇄</div>
            <div class="vcp-out vcp-side">
                <div class="sc-label">换出 · 槽位模组</div>
                <div class="sc-img" onclick="openVaultImageZoom(this)" title="点击查看大图">${outHtml}</div>
                <div class="sc-name">${outName}</div>
                <div class="sc-sub">${outSub}</div>
            </div>
        </div>
        <div class="vcp-actions">
            <button class="btn btn-primary" id="swap-confirm-btn" ${swapTargetSlot ? "" : "disabled"} onclick="confirmSwap()">⇄ 确认互换</button>
            <button class="btn btn-secondary" onclick="openVaultFolder('${escapeHtml(mod.folder)}')">📁 打开模组文件夹</button>
        </div>`;
}

// ── Full-size compare preview viewer ──────────────────────────────
// Click either compare preview to open the original image at full aspect ratio.
let vaultZoomBox = null;
function openVaultImageZoom(el) {
    const img = el && el.querySelector ? el.querySelector("img") : null;
    if (!img || !img.naturalWidth) {
        showToast("这张预览图尚未加载成功", "error");
        return;
    }
    const src = img.currentSrc || img.src;
    if (!src) return;
    const side = el.closest ? el.closest(".vcp-side") : null;
    const labelEl = side ? side.querySelector(".sc-label") : null;
    const nameEl = side ? side.querySelector(".sc-name") : null;
    const label = labelEl ? labelEl.textContent.trim() : "";
    const title = nameEl ? nameEl.textContent.trim() : "预览图";

    if (!vaultZoomBox) {
        vaultZoomBox = document.createElement("div");
        vaultZoomBox.id = "vault-image-zoom";
        vaultZoomBox.className = "vault-image-zoom";
        vaultZoomBox.innerHTML = `
            <div class="viz-backdrop" onclick="closeVaultImageZoom()"></div>
            <div class="viz-box" role="dialog" aria-modal="true" aria-label="预览大图">
                <div class="viz-head">
                    <div class="viz-titles">
                        <div class="viz-label"></div>
                        <div class="viz-name"></div>
                    </div>
                    <button class="viz-close" onclick="closeVaultImageZoom()" title="关闭 (Esc)">✕</button>
                </div>
                <div class="viz-stage"><img class="viz-img" src="" alt=""></div>
                <div class="viz-foot">按 Esc 或点击图片外区域关闭</div>
            </div>`;
        document.body.appendChild(vaultZoomBox);
    }
    vaultZoomBox.querySelector(".viz-label").textContent = label;
    vaultZoomBox.querySelector(".viz-name").textContent = title;
    const big = vaultZoomBox.querySelector(".viz-img");
    big.src = src;
    big.alt = title;
    vaultZoomBox.style.display = "flex";
}
function closeVaultImageZoom() {
    if (vaultZoomBox) {
        vaultZoomBox.style.display = "none";
        const big = vaultZoomBox.querySelector(".viz-img");
        if (big) big.removeAttribute("src");
    }
}

// Refresh all three panes after an operation (used by swap/stash/unstash).
function renderVaultDetail() {
    renderVaultSlotGrid();
    renderVaultCompare();
}

async function confirmSwap() {
    if (!selectedVaultFolder || !swapTargetSlot) return;
    const btn = $("#swap-confirm-btn");
    if (btn) btn.disabled = true;
    try {
        const r = await api("/api/vault/swap", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ slot_num: swapTargetSlot, folder: selectedVaultFolder }),
        });
        showToast(r.message, r.success ? "success" : "error");
        if (r.success) {
            selectedVaultFolder = null;
            swapTargetSlot = null;
            await loadVaultMods();
            await loadSlots();
            await loadStats();
            renderVaultDetail();
        } else if (btn) btn.disabled = false;
    } catch (e) {
        showToast(`互换失败: ${e.message}`, "error");
        if (btn) btn.disabled = false;
    }
}

// ── Install vault mod into an empty slot ───────────────────────
async function vaultUnstashPrompt(folder) {
    const mod = vaultMods.find((m) => m.folder === folder);
    const title = mod ? (mod.title || folder) : folder;
    const ok = await uiConfirm(
        `把仓库模组「${title}」安装到一个空闲槽位。\n\n目标槽位必须是空的（没有安装模组）。\n继续?`,
        "装到空槽", "下一步");
    if (!ok) return;
    const input = await promptSlotNumber("输入空闲槽位号 (1-720)", "");
    if (!input) return;
    try {
        const r = await api("/api/vault/unstash", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ slot_num: input, folder: folder }),
        });
        showToast(r.message, r.success ? "success" : "error");
        if (r.success) {
            await loadVaultMods();
            await loadSlots();
            await loadStats();
            renderVaultDetail();
        }
    } catch (e) {
        showToast(`安装失败: ${e.message}`, "error");
    }
}

function promptSlotNumber(message, defaultValue) {
    return new Promise((resolve) => {
        let bd = $("#slot-num-backdrop");
        if (!bd) {
            bd = document.createElement("div");
            bd.id = "slot-num-backdrop";
            bd.className = "ui-confirm-backdrop";
            bd.style.display = "none";
            bd.innerHTML = `
                <div class="ui-confirm-box" role="dialog" aria-modal="true">
                    <div class="ui-confirm-title" id="slot-num-title">槽位号</div>
                    <div class="slot-picker-select-wrap">
                        <input type="number" id="slot-num-input" min="1" max="720" class="install-slot-input" style="width:100%;">
                    </div>
                    <div class="ui-confirm-actions">
                        <button class="btn btn-secondary" id="slot-num-cancel">取消</button>
                        <button class="btn btn-primary" id="slot-num-ok">确定</button>
                    </div>
                </div>`;
            document.body.appendChild(bd);
        }
        $("#slot-num-title").textContent = message;
        $("#slot-num-input").value = defaultValue || "";
        bd.style.display = "flex";
        const done = (v) => {
            bd.style.display = "none";
            $("#slot-num-ok").removeEventListener("click", onOk);
            $("#slot-num-cancel").removeEventListener("click", onCancel);
            document.removeEventListener("keydown", onKey, true);
            resolve(v);
        };
        const onOk = () => {
            const n = parseInt($("#slot-num-input").value);
            if (!n || n < 1 || n > 720) { showToast("请输入 1-720 的槽位号", "error"); return; }
            done(n);
        };
        const onCancel = () => done(null);
        const onKey = (e) => { if (e.key === "Escape") done(null); };
        $("#slot-num-ok").addEventListener("click", onOk);
        $("#slot-num-cancel").addEventListener("click", onCancel);
        bd.addEventListener("click", (e) => { if (e.target === bd) done(null); }, { once: true });
        document.addEventListener("keydown", onKey, true);
        $("#slot-num-input").focus();
    });
}

// ── Stash an installed slot into the vault ─────────────────────
async function stashSlotToVault() {
    const input = await promptSlotNumber("输入要移入仓库的已安装槽位号 (1-720)", "");
    if (!input) return;
    const slot = (allSlots || []).find((s) => s.slot_num === input);
    const label = slot && slot.title ? `「${slot.title}」` : "";
    const ok = await uiConfirm(
        `把槽位 #${input} ${label} 的模组移入仓库，腾空该槽位。\n\n` +
        `这是文件移动，模组不会丢失；之后可从仓库「装到空槽」或「互换」。\n继续?`,
        "移入仓库", "移入");
    if (!ok) return;
    try {
        const r = await api("/api/vault/stash", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ slot_num: input }),
        });
        showToast(r.message, r.success ? "success" : "error");
        if (r.success) {
            await loadVaultMods();
            await loadSlots();
            await loadStats();
            renderVaultDetail();
        }
    } catch (e) {
        showToast(`移入失败: ${e.message}`, "error");
    }
}
