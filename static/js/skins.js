/* ═══════════════════════════════════════════════════════════════
   皮肤管理（HI-METAL）前端
   依赖 app.js 的 $() / api() / pv() / escapeHtml() / escapeAttr() / showToast()

   数据流：
     /api/skins/status      → 目录是否就绪、INI 是否生成
     /api/skins/characters  → 角色 + 每个角色的皮肤清单（含备注名/是否有截图）
     切换 = 后端发 Shift+专属假键码（游戏必须在前台，否则后端直接拒绝）
   ═══════════════════════════════════════════════════════════════ */

let skChars = [];
let skStatus = null;
let skSel = null;          // 选中的角色名
let skSearch = "";
let skLoaded = false;

// ── 进入页面 ────────────────────────────────────────────────────
function initSkins() {
    if (skLoaded) return;
    skLoaded = true;
    skLoad();
}

async function skLoad(force) {
    if (force) skLoaded = true;
    try {
        skStatus = await api("/api/skins/status");
    } catch (e) {
        showToast("读取皮肤状态失败", "error");
        return;
    }
    const setup = $("#sk-setup");
    const main = $("#sk-main");
    const grid = $("#sk-grid");

    if (!skStatus || !skStatus.valid) {
        if (setup) {
            setup.style.display = "";
            const input = $("#sk-dir-input");
            if (input && skStatus && skStatus.suggested) input.value = skStatus.suggested;
            const hint = $("#sk-setup-hint");
            if (hint) {
                hint.textContent = (skStatus && skStatus.message) || "";
                hint.className = "sk-setup-hint" + (skStatus && skStatus.suggested ? " ok" : "");
            }
        }
        if (main) main.style.display = "none";
        const c = $("#tab-skins-count");
        if (c) c.textContent = "—";
        if (grid) grid.innerHTML =
            '<div class="vault-empty">未配置皮肤目录</div>';
        return;
    }

    if (setup) setup.style.display = "none";
    if (main) main.style.display = "flex";

    try {
        const data = await api("/api/skins/characters");
        skChars = data.characters || [];
        skStatus = data.status || skStatus;
    } catch (e) {
        showToast("读取角色列表失败", "error");
        return;
    }
    if (!skSel && skChars.length) skSel = skChars[0].name;
    const c = $("#tab-skins-count");
    if (c) c.textContent = skStatus.skins || skChars.length;
    skRender();
}

function skFilterChanged() {
    const el = $("#sk-search");
    skSearch = (el && el.value || "").trim().toLowerCase();
    skRender();
}

// ── 角色宫格 ────────────────────────────────────────────────────
function skRender() {
    const grid = $("#sk-grid");
    if (!grid) return;

    let list = skChars;
    if (skSearch) {
        list = list.filter(
            (c) =>
                c.name.toLowerCase().includes(skSearch) ||
                (c.norm || "").toLowerCase().includes(skSearch)
        );
    }
    const cnt = $("#sk-count");
    if (cnt)
        cnt.textContent = `${list.length} 角色 · ${list.reduce((a, c) => a + c.count, 0)} 皮肤`;

    if (!list.length) {
        grid.innerHTML = '<div class="vault-empty">没有匹配的角色</div>';
        skRenderDetail();
        return;
    }

    grid.innerHTML = list
        .map((c) => {
            const cur = c.skins[c.idx] || {};
            const note = cur.name || "";
            const pct = c.count ? ((c.idx + 1) / c.count) * 100 : 0;
            const img = c.count
                ? `<img src="${pv(`/api/skins/preview/${encodeURIComponent(c.norm)}/${c.idx}`)}"
                        alt="" loading="lazy"
                        onerror="this.style.display='none';this.nextElementSibling.style.display=''">
                   <span class="sk-ph" style="display:none">无预览</span>`
                : '<span class="sk-ph">无预览</span>';
            return `<div class="sk-card ${c.name === skSel ? "active" : ""}"
                         onclick="skSelect('${escapeAttr(c.name)}')"
                         ondblclick="skSwitch('${escapeAttr(c.name)}','next')">
                    <div class="sk-card-preview">
                        ${img}
                        <span class="sk-card-idx">#${c.idx + 1}/${c.count}</span>
                        ${c.ini_ok ? "" : '<span class="sk-card-noini" title="角色 ini 里没有对应节名，切换可能无效">ini?</span>'}
                    </div>
                    <div class="sk-card-body">
                        <div class="sk-card-name" title="${escapeHtml(c.name)}">${escapeHtml(c.name)}</div>
                        <div class="sk-card-skin ${note ? "has" : ""}" title="${escapeHtml(note || cur.file || "")}">
                            ${escapeHtml(note || cur.file || "—")}
                        </div>
                        <div class="sk-bar"><div class="sk-bar-fill" style="width:${pct}%"></div></div>
                        <div class="sk-card-actions">
                            <button class="sk-btn-nav" onclick="event.stopPropagation();skSwitch('${escapeAttr(c.name)}','prev')">◀</button>
                            <button class="sk-btn-nav" onclick="event.stopPropagation();skSwitch('${escapeAttr(c.name)}','next')">▶</button>
                        </div>
                    </div>
                </div>`;
        })
        .join("");

    skRenderDetail();
}

function skSelect(name) {
    skSel = name;
    skRender();
}

// ── 右侧：该角色的皮肤清单（宫格，每张贴图显示自己的缩略图）─────────
function skRenderDetail() {
    const pane = $("#sk-detail");
    if (!pane) return;
    const c = skChars.find((x) => x.name === skSel);
    if (!c) {
        pane.innerHTML = `<div class="detail-empty">
            <div class="detail-empty-icon">🎨</div>
            <p>左侧选一个角色，查看它的全部皮肤</p>
            <p class="detail-empty-sub">宫格里每张贴图占一格，可加备注名和截图</p>
        </div>`;
        return;
    }
    // 重建时保留 readme 的展开状态
    const wasOpen = !!pane.querySelector(".sk-readme.open");
    const chordN = (c.skins || []).filter((s) => s.chord && s.chord.length).length;

    const cards = c.skins
        .map((s) => {
            const cur = s.idx === c.idx ? " cur" : "";
            const thumb = s.shot
                ? `<img src="${pv(`/api/skins/preview/${encodeURIComponent(c.norm)}/${s.idx}`)}"
                        alt="" loading="lazy"
                        onerror="this.replaceWith(Object.assign(document.createElement('span'),{className:'sk-skin-ph',textContent:'🖼'}))">`
                : `<span class="sk-skin-ph" title="点这里：可以直接截一张游戏画面框选，也可以从文件选图"
                         onclick="event.stopPropagation();skPickShot('${escapeAttr(c.name)}',${s.idx})">📷<em>截图 / 加图</em></span>`;
            const chordTxt = s.chord && s.chord.length
                ? " · 直达码 " + s.chord.map((x) => "0x" + x.toString(16).padStart(2, "0")).join(" ")
                : " · 还没有直达码（先点「⟳ 全部更新 ini」）";
            return `<div class="sk-skin-card${cur}" data-idx="${s.idx}"
                         onclick="skSwitchTo('${escapeAttr(c.name)}',${s.idx})"
                         title="${escapeAttr(s.file + chordTxt)}">
                    <div class="sk-skin-thumb">
                        ${thumb}
                        <span class="sk-skin-no">${String(s.idx + 1).padStart(2, "0")}</span>
                        <button class="sk-skin-cam" title="截图或上传这张的预览图"
                                onclick="event.stopPropagation();skPickShot('${escapeAttr(c.name)}',${s.idx})">📷</button>
                        ${s.shot ? `<button class="sk-skin-cam sk-skin-del" title="删掉这张的截图"
                                onclick="event.stopPropagation();skDeleteShot('${escapeAttr(c.name)}',${s.idx})">🗑</button>` : ""}
                        ${s.chord && s.chord.length ? `<span class="sk-skin-chord">1 键直达</span>` : `<span class="sk-skin-chord warn">无码</span>`}
                    </div>
                    <div class="sk-skin-info">
                        <div class="sk-skin-name" contenteditable="true"
                             data-char="${escapeAttr(c.name)}" data-idx="${s.idx}"
                             data-placeholder="备注"
                             onclick="event.stopPropagation()"
                             onkeydown="if(event.key==='Enter'){event.preventDefault();this.blur();}"
                             onblur="skSaveNote(this)">${escapeHtml(s.name || "")}</div>
                        <div class="sk-skin-fname">${escapeHtml(s.file)}</div>
                    </div>
                </div>`;
        })
        .join("");

    const manual = c.manual_key
        ? `<span class="sk-chip" title="该角色 ini 的 [KeySwitch] 原样键位；下面的「上一个/下一个」发的就是这组键，在游戏里自己按也是同一个效果">游戏内 ${escapeHtml(c.manual_key)} / ${escapeHtml(c.manual_back || "—")}</span>`
        : `<span class="sk-chip warn" title="角色 ini 里没有 [KeySwitch]，游戏内无法切换">无切换键</span>`;

    const readme = c.readme
        ? escapeHtml(c.readme)
        : "（这个角色目录里还没有 readme_info.txt，点「更新 ini」会生成）";

    pane.innerHTML = `
        <div class="sk-d-head">
            <div class="sk-d-title">${escapeHtml(c.name)}</div>
            <div class="sk-d-sub">Resource${escapeHtml(c.norm)} · hash ${escapeHtml(c.hash || "—")}</div>
        </div>
        <div class="sk-d-meta">
            <span class="sk-chip">${c.count} 张皮肤</span>
            <span class="sk-chip ${chordN === c.count ? "ok" : "warn"}" title="每张皮肤在角色 ini 里有一个唯一的三码组合，点一下发一次，不连按">${chordN}/${c.count} 直达码</span>
            ${manual}
            <span class="sk-chip ${c.ini_ok ? "ok" : "warn"}">${c.ini_ok ? "ini 正常" : "ini 缺节名"}</span>
        </div>
        <div class="sk-d-actions">
            <button class="btn btn-secondary btn-sm" onclick="skSwitch('${escapeAttr(c.name)}','prev')">◀ 上一个</button>
            <button class="btn btn-secondary btn-sm" onclick="skSwitch('${escapeAttr(c.name)}','next')">下一个 ▶</button>
            <button class="btn btn-primary btn-sm" onclick="skOpenCharFolder('${escapeAttr(c.name)}')" title="自己把 .dds 放进这个目录">📂 打开角色文件夹</button>
            <button class="btn btn-accent-ghost btn-sm" onclick="skRegenChar('${escapeAttr(c.name)}')" title="按目录现有贴图重排角色 ini（[KeySwitch] 键位原样保留），并更新 readme_info.txt">⟳ 更新 ini</button>
            <button class="btn btn-ghost btn-sm" onclick="skReset('${escapeAttr(c.name)}')" title="只重置界面显示的序号">序号归零</button>
        </div>
        <div class="sk-d-section">贴图（${c.count}）</div>
        <div class="sk-skin-grid">${cards}</div>
        <div class="sk-readme${wasOpen ? " open" : ""}">
            <div class="sk-readme-head" onclick="this.parentNode.classList.toggle('open')">
                <span class="sk-readme-caret">▶</span> readme_info.txt（游戏内手动切换说明）
            </div>
            <pre class="sk-readme-body">${readme}</pre>
        </div>`;

    // contenteditable 占位符
    pane.querySelectorAll(".sk-skin-name").forEach((el) => {
        if (!el.textContent.trim()) el.classList.add("empty");
    });
}

// ── 切换 ────────────────────────────────────────────────────────
async function skSwitch(name, direction) {
    try {
        const r = await api("/api/skins/switch", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ char: name, direction }),
        });
        if (r.success) {
            skApplyIndex(name, r.idx, r.count);
            showToast(r.message || "已切换", "success");
        } else {
            showToast(r.message || "切换失败", "error");
        }
    } catch (e) {
        showToast("切换失败：" + e.message, "error");
    }
}

async function skSwitchTo(name, idx) {
    try {
        const r = await api("/api/skins/switch-to", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ char: name, idx }),
        });
        if (r.success) {
            skApplyIndex(name, r.idx, r.count);
            showToast(r.message || "已切换", r.aligned === false ? "error" : "success");
        } else if (r.needs_regen) {
            showToast(r.message || "这张还没有直达码，请先点「⟳ 全部更新 ini」", "error");
        } else {
            showToast(r.message || "切换失败", "error");
        }
    } catch (e) {
        showToast("切换失败：" + e.message, "error");
    }
}

async function skSwitchAll(direction) {
    showToast("正在逐个角色切换…", "success");
    try {
        const r = await api("/api/skins/switch-all", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ direction }),
        });
        showToast(r.message || (r.success ? "已切换" : "切换失败"), r.success ? "success" : "error");
        if (r.success) skLoad(true);
    } catch (e) {
        showToast("切换失败：" + e.message, "error");
    }
}

function skApplyIndex(name, idx, count) {
    const c = skChars.find((x) => x.name === name);
    if (!c) return;
    c.idx = idx;
    if (typeof count === "number") c.count = count;
    c.skins.forEach((s) => (s.current = s.idx === idx));
    skRender();
}

async function skReset(name) {
    try {
        const r = await api("/api/skins/reset", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ char: name }),
        });
        showToast(r.message || "已重置", r.success ? "success" : "error");
        if (r.success) {
            const c = skChars.find((x) => x.name === name);
            if (c) { c.idx = 0; skRender(); }
        }
    } catch (e) {
        showToast("重置失败", "error");
    }
}

// ── 生成 / 检查 / 同步 ──────────────────────────────────────────
async function skGenerate() {
    try {
        const r = await api("/api/skins/generate", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ backup: true }),
        });
        if (r.success) {
            let msg = r.message;
            if (r.missing_ini && r.missing_ini.length)
                msg += `；${r.missing_ini.length} 个角色 ini 缺节名：${r.missing_ini.slice(0, 3).join("、")}`;
            showToast(msg, "success");
            skLoad(true);
        } else {
            showToast(r.message || "生成失败", "error");
        }
    } catch (e) {
        showToast("生成失败：" + e.message, "error");
    }
}

async function skCheckUpdates() {
    try {
        const r = await api("/api/skins/check-updates", { method: "POST" });
        const parts = [];
        if (r.added && r.added.length) parts.push(`新增角色 ${r.added.length}`);
        if (r.removed && r.removed.length) parts.push(`消失角色 ${r.removed.length}`);
        if (r.skin_delta && r.skin_delta.length) parts.push(`贴图数量变化 ${r.skin_delta.length}`);
        if (r.hash_changed && r.hash_changed.length) parts.push(`哈希变化 ${r.hash_changed.length}`);
        if (r.ini_missing) parts.push("INI 不存在");
        if (!parts.length) {
            showToast(`没有变化（${r.summary.characters} 角色 / ${r.summary.skins} 皮肤）`, "success");
        } else {
            showToast("检测到变化：" + parts.join("，") + " → 点「🔁 同步」重建", "success");
        }
    } catch (e) {
        showToast("检查失败：" + e.message, "error");
    }
}

async function skSync() {
    try {
        const r = await api("/api/skins/sync", { method: "POST" });
        showToast(r.message || (r.success ? "已同步" : "同步失败"), r.success ? "success" : "error");
        if (r.success) skLoad(true);
    } catch (e) {
        showToast("同步失败：" + e.message, "error");
    }
}

// ── 目录 ────────────────────────────────────────────────────────
async function skBrowse() {
    if (window.pywebview && window.pywebview.api && window.pywebview.api.select_folder) {
        try {
            const p = await window.pywebview.api.select_folder();
            if (p) {
                const input = $("#sk-dir-input");
                if (input) input.value = p;
            }
        } catch (e) {
            showToast("打开文件夹选择器失败", "error");
        }
    } else {
        showToast("浏览器模式请手动粘贴路径", "error");
    }
}

async function skSetDir() {
    const input = $("#sk-dir-input");
    const dir = (input && input.value || "").trim();
    if (!dir) {
        showToast("请先填目录", "error");
        return;
    }
    try {
        const r = await api("/api/skins/set-dir", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ dir }),
        });
        if (r.success) {
            showToast(`已设置：找到 ${r.characters} 个角色`, "success");
            skLoaded = false;
            skSel = null;
            skLoad(true);
        } else {
            const hint = $("#sk-setup-hint");
            if (hint) { hint.textContent = r.message || "设置失败"; hint.className = "sk-setup-hint err"; }
            showToast(r.message || "设置失败", "error");
        }
    } catch (e) {
        showToast("设置失败：" + e.message, "error");
    }
}

function skChangeDir() {
    const setup = $("#sk-setup");
    const main = $("#sk-main");
    if (main) main.style.display = "none";
    if (setup) {
        setup.style.display = "";
        const input = $("#sk-dir-input");
        if (input && skStatus && skStatus.skins_dir) input.value = skStatus.skins_dir;
    }
}

async function skOpenDir() {
    try {
        await api("/api/skins/open", { method: "POST" });
    } catch (e) {
        showToast("打开目录失败", "error");
    }
}

// ── 备注名 / 截图 ───────────────────────────────────────────────
async function skSaveNote(el) {
    const name = el.dataset.char;
    const idx = parseInt(el.dataset.idx, 10);
    const val = el.textContent.trim();
    const c = skChars.find((x) => x.name === name);
    const old = c && c.skins[idx] ? c.skins[idx].name : "";
    if (val === old) return;
    try {
        const r = await api("/api/skins/rename", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ char: name, idx, name: val }),
        });
        if (r.success) {
            if (c && c.skins[idx]) c.skins[idx].name = val;
            el.classList.toggle("empty", !val);
            if (skSel === name) skRenderDetail();
        } else {
            showToast(r.message || "保存失败", "error");
        }
    } catch (e) {
        showToast("保存失败：" + e.message, "error");
    }
}

// ── 预览图：点一下就直接截游戏窗口 + 拖框选；截不到才退回「选文件」 ──
function skPickShot(name, idx) {
    skCaptureWindow(name, idx);
}

function skCloseEl(sel) {
    const el = document.querySelector(sel);
    if (el) el.remove();
}

function skShotSource(name, idx) {
    skCloseEl("#sk-shot-menu");
    const ov = document.createElement("div");
    ov.id = "sk-shot-menu";
    ov.className = "sk-mask";
    ov.innerHTML = `<div class="sk-shot-card">
        <div class="sk-shot-title">给第 ${idx + 1} 张配预览图</div>
        <button class="sk-shot-opt" onclick="skCaptureWindow('${escapeAttr(name)}',${idx})">
            <b>📷 截取游戏窗口</b>
            <span>直接抓一张游戏画面，再拖框选要的那块（推荐）</span>
        </button>
        <button class="sk-shot-opt" onclick="skPickShotFile('${escapeAttr(name)}',${idx})">
            <b>🖼 从文件选择</b>
            <span>用电脑里现成的 png / jpg</span>
        </button>
        <div class="sk-shot-foot"><button class="btn btn-ghost" onclick="skCloseEl('#sk-shot-menu')">取消</button></div>
    </div>`;
    ov.onclick = (e) => {
        if (e.target === ov) skCloseEl("#sk-shot-menu");
    };
    document.body.appendChild(ov);
}

function skPickShotFile(name, idx) {
    skCloseEl("#sk-shot-menu");
    const input = document.createElement("input");
    input.type = "file";
    input.accept = "image/*";
    input.onchange = () => {
        const f = input.files && input.files[0];
        if (!f) return;
        const reader = new FileReader();
        reader.onload = () => skUploadShot(name, idx, reader.result);
        reader.readAsDataURL(f);
    };
    input.click();
}

async function skCaptureWindow(name, idx) {
    skCloseEl("#sk-shot-menu");
    const ov = document.createElement("div");
    ov.id = "sk-shot-busy";
    ov.className = "sk-mask";
    ov.innerHTML = `<div class="sk-shot-card"><div class="sk-shot-title">正在截取游戏窗口…</div></div>`;
    document.body.appendChild(ov);
    try {
        const r = await fetch("/api/skins/capture-window").then((x) => x.json());
        skCloseEl("#sk-shot-busy");
        if (!r.success) {
            showToast(r.message || "截图失败", "error");
            skShotSource(name, idx);      // 截不到就给「从文件选」，别把路堵死
            return;
        }
        skOpenCrop(name, idx, r.image, r.width, r.height);
    } catch (e) {
        skCloseEl("#sk-shot-busy");
        showToast("截图失败：" + e.message, "error");
        skShotSource(name, idx);
    }
}

let skCropSel = null;

function skOpenCrop(name, idx, src, w, h) {
    skCloseEl("#sk-crop");
    skCropSel = null;
    const ov = document.createElement("div");
    ov.id = "sk-crop";
    ov.className = "sk-mask sk-crop-mask";
    ov.innerHTML = `<div class="sk-crop-panel">
        <div class="sk-crop-head">
            <span>截图 ${w}×${h} · 按住鼠标拖一个框</span>
            <span class="sk-crop-tip">不框选 = 整张都要</span>
        </div>
        <div class="sk-crop-stage">
            <div class="sk-crop-wrap" id="sk-crop-wrap">
                <img id="sk-crop-img" src="${src}" draggable="false" alt="">
                <div id="sk-crop-sel" class="sk-crop-sel" style="display:none"></div>
            </div>
        </div>
        <div class="sk-crop-foot">
            <button class="btn btn-ghost" onclick="skCloseEl('#sk-crop');skPickShotFile('${escapeAttr(name)}',${idx})">从文件选</button>
            <button class="btn btn-ghost" onclick="skCloseEl('#sk-crop')">取消</button>
            <span style="flex:1"></span>
            <button class="btn" onclick="skCropUse('${escapeAttr(name)}',${idx},false)">整张都用</button>
            <button class="btn btn-primary" onclick="skCropUse('${escapeAttr(name)}',${idx},true)">用框选的这块</button>
        </div>
    </div>`;
    document.body.appendChild(ov);
    skBindCrop();
    ov.onclick = (e) => {
        if (e.target === ov) skCloseEl("#sk-crop");
    };
}

function skBindCrop() {
    const wrap = document.getElementById("sk-crop-wrap");
    const img = document.getElementById("sk-crop-img");
    const sel = document.getElementById("sk-crop-sel");
    if (!wrap || !img || !sel) return;
    let start = null;

    // 坐标一律换算成「图片内部坐标」（相对 wrap 左上角）
    const place = (a, b) => {
        const r = wrap.getBoundingClientRect();
        const x1 = Math.max(0, Math.min(a.x, b.x) - r.left);
        const y1 = Math.max(0, Math.min(a.y, b.y) - r.top);
        const x2 = Math.min(r.width, Math.max(a.x, b.x) - r.left);
        const y2 = Math.min(r.height, Math.max(a.y, b.y) - r.top);
        const w = Math.max(0, x2 - x1);
        const h = Math.max(0, y2 - y1);
        sel.style.display = w > 2 && h > 2 ? "block" : "none";
        sel.style.left = x1 + "px";
        sel.style.top = y1 + "px";
        sel.style.width = w + "px";
        sel.style.height = h + "px";
        skCropSel = w > 2 && h > 2 ? { x: x1, y: y1, w, h } : null;
    };

    wrap.addEventListener("pointerdown", (e) => {
        start = { x: e.clientX, y: e.clientY };
        skCropSel = null;
        place(start, start);
        try { wrap.setPointerCapture(e.pointerId); } catch (_) {}
        e.preventDefault();
    });
    wrap.addEventListener("pointermove", (e) => {
        if (!start) return;
        place(start, { x: e.clientX, y: e.clientY });
    });
    const finish = (e) => {
        if (!start) return;
        place(start, { x: e.clientX, y: e.clientY });
        start = null;
        if (skCropSel && (skCropSel.w < 8 || skCropSel.h < 8)) {
            skCropSel = null;
            sel.style.display = "none";
        }
    };
    wrap.addEventListener("pointerup", finish);
    wrap.addEventListener("pointercancel", finish);
}

function skCropUse(name, idx, useSel) {
    const wrap = document.getElementById("sk-crop-wrap");
    const img = document.getElementById("sk-crop-img");
    if (!wrap || !img || !img.naturalWidth) return;
    const scale = img.naturalWidth / Math.max(1, wrap.clientWidth);
    let sx = 0, sy = 0, sw = img.naturalWidth, sh = img.naturalHeight;
    if (useSel && skCropSel && skCropSel.w > 4 && skCropSel.h > 4) {
        sx = Math.round(skCropSel.x * scale);
        sy = Math.round(skCropSel.y * scale);
        sw = Math.max(1, Math.round(skCropSel.w * scale));
        sh = Math.max(1, Math.round(skCropSel.h * scale));
    } else if (useSel) {
        showToast("先拖一个框，或点「整张都用」", "warning");
        return;
    }
    const cv = document.createElement("canvas");
    cv.width = Math.max(1, sw);
    cv.height = Math.max(1, sh);
    cv.getContext("2d").drawImage(img, sx, sy, sw, sh, 0, 0, cv.width, cv.height);
    const dataUrl = cv.toDataURL("image/png");
    skCloseEl("#sk-crop");
    skCropSel = null;
    skUploadShot(name, idx, dataUrl);
}

async function skUploadShot(name, idx, dataUrl) {
    try {
        const r = await api("/api/skins/screenshot", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ char: name, idx, image: dataUrl }),
        });
        if (r.success) {
            bumpPreviewVersion();
            const c = skChars.find((x) => x.name === name);
            if (c && c.skins[idx]) c.skins[idx].shot = true;
            skRender();
            showToast("截图已保存", "success");
        } else {
            showToast(r.message || "保存失败", "error");
        }
    } catch (e) {
        showToast("保存失败：" + e.message, "error");
    }
}

async function skDeleteShot(name, idx) {
    try {
        const r = await api("/api/skins/screenshot", {
            method: "DELETE",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ char: name, idx }),
        });
        if (r.success) {
            bumpPreviewVersion();
            const c = skChars.find((x) => x.name === name);
            if (c && c.skins[idx]) c.skins[idx].shot = false;
            skRender();
            showToast(r.message || "已删除", "success");
        } else {
            showToast(r.message || "删除失败", "error");
        }
    } catch (e) {
        showToast("删除失败：" + e.message, "error");
    }
}

// ── 装贴图：不猜角色，直接打开角色目录让用户自己放 ─────────────────
async function skOpenCharFolder(name) {
    const target = name || skSel || "";
    if (!target) {
        showToast("先选一个角色", "warning");
        return;
    }
    try {
        const r = await api("/api/skins/open", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ char: target }),
        });
        if (!r.success) showToast(r.message || "打开失败", "error");
        else showToast(`已打开 ${target} 的目录，放好 .dds 后点「⟳ 更新 ini」`, "info");
    } catch (e) {
        showToast("打开失败：" + e.message, "error");
    }
}

async function skRegenChar(name) {
    try {
        showToast(`正在更新 ${name} 的 ini…`, "info");
        const r = await api("/api/skins/regen", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ char: name }),
        });
        showToast(r.message || (r.success ? "已更新" : "更新失败"), r.success ? "success" : "error");
        if (r.success) skLoad(true);
    } catch (e) {
        showToast("更新失败：" + e.message, "error");
    }
}

// ── 全体更新：按目录现有贴图重排所有角色的 ini + readme_info.txt ─────
async function skRegenAll() {
    let pre;
    try {
        showToast("正在预检各角色 ini…", "info");
        pre = await api("/api/skins/regen-all", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ dry_run: true }),
        });
    } catch (e) {
        showToast("预检失败：" + e.message, "error");
        return;
    }
    if (!pre.success) {
        showToast(pre.message || "预检失败", "error");
        return;
    }
    if (!pre.changed) {
        showToast(`${pre.total} 个角色的 ini 都是最新的（readme 会顺手同步）`, "success");
    } else {
        const list = (pre.items || [])
            .filter((it) => it.changed)
            .slice(0, 8)
            .map((it) => `· ${it.name}（${it.count} 张）`)
            .join("\n");
        const more = pre.changed > 8 ? `\n… 还有 ${pre.changed - 8} 个` : "";
        const ok = await uiConfirm(
            `${pre.message}\n\n过期角色：\n${list}${more}\n\n会把它们的 ini 按目录现有贴图重排，并重写 readme_info.txt；` +
                `每个角色原有的 ini 首次会备份成「<角色>.ini.bak」。`,
            "全部更新 ini",
            "开始更新"
        );
        if (!ok) return;
    }

    try {
        showToast("正在更新全部角色…", "info");
        const r = await api("/api/skins/regen-all", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ dry_run: false }),
        });
        showToast(r.message || (r.success ? "已更新" : "部分失败"), r.success ? "success" : "error");
        if (r.failed) {
            const bad = (r.items || []).filter((it) => it.error).map((it) => `${it.name}：${it.error}`);
            if (bad.length) console.warn("更新失败的角色：\n" + bad.join("\n"));
        }
        skLoad(true);
    } catch (e) {
        showToast("更新失败：" + e.message, "error");
    }
}

// ── 体检 ─────────────────────────────────────────────────────
async function skHealth() {
    const box = document.getElementById("sk-health");
    const body = document.getElementById("sk-health-body");
    const sub = document.getElementById("sk-health-sub");
    const fixBtn = document.getElementById("sk-health-fix");
    if (box) box.style.display = "block";
    if (body) body.innerHTML = '<div class="sk-health-item"><span class="sk-health-dot"></span><span class="sk-health-d">正在检查…</span></div>';
    try {
        const r = await api("/api/skins/health", { method: "POST" });
        if (sub)
            sub.textContent = `${r.characters} 个角色 / ${r.skins} 张皮肤` +
                (r.skin_ini && r.skin_ini.exists
                    ? ` · ⚠ 遗留 SkinSwitch.ini 还在，建议清理`
                    : ` · ${(r.skin_ini && r.skin_ini.keys) || 0} 个角色靠自身 [KeySwitch] 切换`);
        const items = (r.items || []).slice();
        if (!items.length)
            items.push({ level: "ok", title: "没发现问题", detail: "角色 ini 唯一、循环数与贴图数一致、各角色 [KeySwitch] 齐全。" });
        if (body) {
            body.innerHTML = items
                .map(
                    (it) =>
                        `<div class="sk-health-item ${it.level}"><span class="sk-health-dot"></span><span>` +
                        `<span class="sk-health-t">${escapeHtml(it.title)}</span>` +
                        `<span class="sk-health-d">${escapeHtml(it.detail || "")}</span></span></div>`
                )
                .join("");
        }
        if (fixBtn) fixBtn.style.display = r.dups && r.dups.length ? "" : "none";
        const userBtn = document.getElementById("sk-health-user");
        if (userBtn)
            userBtn.style.display = (r.items || []).some((it) => it.action === "reset-user-ini") ? "" : "none";
    } catch (e) {
        if (body) body.innerHTML = `<div class="sk-health-item error"><span class="sk-health-dot"></span><span class="sk-health-d">体检失败：${escapeHtml(e.message)}</span></div>`;
    }
}

async function skFixDuplicates() {
    try {
        const r = await api("/api/skins/fix-duplicates", { method: "POST" });
        showToast(r.message || (r.success ? "已处理" : "处理失败"), r.success ? "success" : "error");
        skLoad(true);
        skHealth();
    } catch (e) {
        showToast("处理失败：" + e.message, "error");
    }
}

async function skResetUserIni() {
    if (!confirm("删除 d3dx_user.ini？\n\n它只是 3Dmigoto 的持久化设置缓存，删掉后下次启动会自动重建；\n模组的颜色/开关状态会回到 ini 里的默认值（会自动备份）。")) return;
    try {
        const r = await api("/api/skins/reset-user-ini", { method: "POST" });
        showToast(r.message || (r.success ? "已清理" : "清理失败"), r.success ? "success" : "error");
        skHealth();
    } catch (e) {
        showToast("清理失败：" + e.message, "error");
    }
}

// 支持 ?tab=skins&health=1 直接展开体检（也方便无头测试）
window.addEventListener("DOMContentLoaded", () => {
    if (/[?&]health=1/.test(location.search)) setTimeout(() => { try { skHealth(); } catch (e) {} }, 1200);
    if (/[?&]readme=1/.test(location.search))
        setTimeout(() => { const r = document.querySelector(".sk-readme"); if (r) r.classList.add("open"); }, 1400);
});
