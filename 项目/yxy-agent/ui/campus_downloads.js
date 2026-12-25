/* ─────────────────────────────────────────────────────────────
   campus_downloads.js · 📥 云南大学文件与模板下载站
   含：本科毕业论文 LaTeX 模板（YNU-thesis-bachelor）、校纪校规题库、
      四六级/期末承诺书、体测免测与推优表格、综测与学习模板、常用手册原件
   暴露 window.YNUStudios.renderDownloadsStudio
   ───────────────────────────────────────────────────────────── */
(function(){
  "use strict";

  const esc = s => String(s ?? "")
    .replace(/&/g,"&amp;").replace(/</g,"&lt;")
    .replace(/>/g,"&gt;").replace(/"/g,"&quot;");

  async function apiJson(url){
    const res = await fetch(url);
    if (!res.ok) throw new Error("HTTP " + res.status);
    return await res.json();
  }

  function extColor(ext){
    const e = String(ext || "").toLowerCase();
    if (e === "pdf") return "#dc2626";
    if (e === "docx" || e === "doc") return "#2563eb";
    if (e === "xlsx" || e === "xls") return "#15803d";
    if (e === "zip") return "#7c3aed";
    return "#0f766e";
  }

  async function renderDownloadsStudio(container, hooks){
    container.innerHTML =
      '<div class="studio-wrap kit">' +
        '<button class="feature-back" id="dlBack">← 返回全部功能</button>' +
        '<div class="st-card">正在加载文件与模板下载目录…</div>' +
      '</div>';
    container.querySelector("#dlBack").onclick = hooks.onBack;

    let meta, allData;
    try {
      [meta, allData] = await Promise.all([
        apiJson("/api/downloads/meta"),
        apiJson("/api/downloads/list"),
      ]);
    } catch(e){
      container.innerHTML =
        '<div class="studio-wrap kit">' +
          '<button class="feature-back" id="dlBack">← 返回全部功能</button>' +
          '<div class="err">下载中心加载失败：' + esc(e.message) + '</div>' +
        '</div>';
      container.querySelector("#dlBack").onclick = hooks.onBack;
      return;
    }

    let activeCat = "全部";
    let keyword = "";
    const thesisItem = (allData.items || []).find(x => x.id === "ynu-thesis-bachelor");

    container.innerHTML =
      '<div class="studio-wrap kit">' +
        '<button class="feature-back" id="dlBack">← 返回全部功能</button>' +
        '<section class="studio-hero kit" style="background:linear-gradient(135deg,#0f4c5c 0%,#155e75 55%,#0f766e 100%);color:#fff">' +
          '<div>' +
            '<span class="studio-eyebrow" style="color:#a5f3fc">📥 本科毕业论文模板 · 校纪校规题库 · 承诺书 · 综测申报表 · 常用手册原件</span>' +
            '<h2 style="color:#fff">云大常用文件与模板下载中心</h2>' +
            '<p style="color:#e0f2fe">已去重并脱敏收录 <b>' + esc(meta.total) + ' 份</b>高频校园模板、考试题库、诚信承诺书与政策原件，支持本地一键直接下载（U 盘断网也可离线获取），无需四处翻群找文件。</p>' +
          '</div>' +
          '<div class="studio-emblem">📥</div>' +
        '</section>' +

        /* 🎓 毕业论文模板置顶专区 */
        '<div class="st-card" style="border:1.5px solid #0f766e;background:linear-gradient(180deg,rgba(15,118,110,0.06),rgba(15,118,110,0.01))">' +
          '<div style="display:flex;justify-content:space-between;align-items:flex-start;gap:12px;flex-wrap:wrap">' +
            '<div style="flex:1;min-width:260px">' +
              '<div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">' +
                '<span style="background:#0f766e;color:#fff;font-size:12px;font-weight:700;padding:2px 9px;border-radius:999px">🎓 毕业论文专区</span>' +
                '<h3 style="margin:0;font-size:17px">云南大学本科生毕业论文（设计）LaTeX 模板（YNU-thesis-bachelor）</h3>' +
              '</div>' +
              '<p class="st-muted" style="margin:8px 0 6px;line-height:1.6">' +
                '开源项目 <b>Astro-Lee/YNU-thesis-bachelor</b>，依据云南大学教务处本科毕业论文写作规范编写，支持本地 <code>XeLaTeX</code> 编译及 Overleaf 在线编辑。' +
                '<br><span style="color:#b45309">⚠ 提醒：属云大校友/学生维护的民间开源模板，非教务处官方 Word 模板；提交前请对照本学院最新规范与导师要求核对。</span>' +
              '</p>' +
            '</div>' +
            '<div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">' +
              (thesisItem && thesisItem.has_local_file
                ? '<a class="st-btn kit-primary" style="text-decoration:none" href="' + esc(thesisItem.download_url) + '" download>📦 一键下载离线模板包 (' + esc(thesisItem.size_label) + ')</a>'
                : '') +
              '<a class="st-btn" style="text-decoration:none" href="' + esc(meta.thesis_repo) + '" target="_blank" rel="noopener">GitHub 本科模板仓库 ↗</a>' +
              '<a class="st-btn sm" style="text-decoration:none" href="' + esc(meta.grad_thesis_repo) + '" target="_blank" rel="noopener">研究生模板 (YNUthesis) ↗</a>' +
              '<button class="st-btn sm" id="dlAskThesis">💬 问云小助怎么用</button>' +
            '</div>' +
          '</div>' +
        '</div>' +

        /* 🔍 搜索与分类栏 */
        '<div class="st-card" style="padding:14px 16px">' +
          '<div style="display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-bottom:10px">' +
            '<input class="st-input" id="dlSearch" style="flex:1;min-width:220px" placeholder="🔍 搜索文件名或关键词（如：毕业论文、题库、承诺书、体测免测、综测、竞赛目录、教材…）" />' +
            '<span class="st-muted" id="dlCount" style="font-size:13px"></span>' +
          '</div>' +
          '<div class="studio-tabs" id="dlTabs" style="margin:0">' +
            meta.categories.map(c =>
              '<button class="studio-tab' + (c.name === "全部" ? " active" : "") + '" data-cat="' + esc(c.name) + '">' +
                esc(c.name) + ' (' + esc(c.count) + ')' +
              '</button>'
            ).join("") +
          '</div>' +
        '</div>' +

        '<div id="dlGrid" style="display:grid;grid-template-columns:repeat(auto-fill,minmax(310px,1fr));gap:14px"></div>' +
      '</div>';

    container.querySelector("#dlBack").onclick = hooks.onBack;
    const askThesisBtn = container.querySelector("#dlAskThesis");
    if (askThesisBtn) {
      askThesisBtn.onclick = () => hooks.onAskChat && hooks.onAskChat("云南大学本科毕业论文 LaTeX 模板怎么下载和使用？需要注意什么？");
    }

    const grid = container.querySelector("#dlGrid");
    const countEl = container.querySelector("#dlCount");
    const searchEl = container.querySelector("#dlSearch");

    function renderGrid(){
      const q = keyword.trim().toLowerCase();
      const filtered = (allData.items || []).filter(it => {
        if (activeCat !== "全部" && it.category !== activeCat) return false;
        if (!q) return true;
        const hay = [it.title, it.category, it.description, it.filename, (it.tags || []).join(" ")].join(" ").toLowerCase();
        return q.split(/\s+/).every(tok => hay.includes(tok));
      });
      countEl.textContent = "共匹配 " + filtered.length + " 份资料";
      if (!filtered.length){
        grid.innerHTML = '<div class="st-card" style="grid-column:1/-1;text-align:center;padding:28px">未找到匹配的文件或模板，试试换个关键词或切换「全部」分类。</div>';
        return;
      }
      grid.innerHTML = filtered.map(it => {
        const ext = String(it.ext || "file").toUpperCase();
        const color = extColor(it.ext);
        return (
          '<div class="st-card" style="display:flex;flex-direction:column;justify-content:space-between;gap:10px;margin:0">' +
            '<div>' +
              '<div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:6px">' +
                '<span style="font-size:11px;font-weight:700;padding:2px 8px;border-radius:6px;background:' + color + '18;color:' + color + '">' + esc(ext) + ' · ' + esc(it.size_label) + '</span>' +
                '<span style="font-size:12px;color:#0f766e;font-weight:600">' + esc(it.badge || it.category) + '</span>' +
              '</div>' +
              '<h4 style="margin:0 0 6px;font-size:15px;line-height:1.4">' + esc(it.title) + '</h4>' +
              '<p class="st-muted" style="margin:0 0 8px;font-size:13px;line-height:1.55">' + esc(it.description) + '</p>' +
              '<div style="display:flex;gap:5px;flex-wrap:wrap">' +
                (it.tags || []).slice(0, 4).map(t => '<span style="font-size:11px;padding:1px 7px;border-radius:999px;background:rgba(15,118,110,0.08);color:#0f766e">#' + esc(t) + '</span>').join("") +
              '</div>' +
            '</div>' +
            '<div style="display:flex;gap:8px;flex-wrap:wrap;padding-top:8px;border-top:1px dashed rgba(148,163,184,0.35)">' +
              (it.has_local_file
                ? '<a class="st-btn kit-primary sm" style="text-decoration:none" href="' + esc(it.download_url) + '" download>⬇ 直接下载</a>'
                : '') +
              (it.external_url
                ? '<a class="st-btn sm" style="text-decoration:none" href="' + esc(it.external_url) + '" target="_blank" rel="noopener">🔗 访问开源仓库 ↗</a>'
                : '') +
              '<button class="st-btn sm dl-ask-btn" data-title="' + esc(it.title) + '">💬 问云小助</button>' +
            '</div>' +
          '</div>'
        );
      }).join("");

      grid.querySelectorAll(".dl-ask-btn").forEach(btn => {
        btn.onclick = () => {
          const title = btn.dataset.title || "";
          hooks.onAskChat && hooks.onAskChat("请介绍一下《" + title + "》怎么填写或使用，有哪些注意事项？");
        };
      });
    }

    container.querySelectorAll("#dlTabs .studio-tab").forEach(b => {
      b.onclick = () => {
        container.querySelectorAll("#dlTabs .studio-tab").forEach(x => x.classList.remove("active"));
        b.classList.add("active");
        activeCat = b.dataset.cat || "全部";
        renderGrid();
      };
    });
    searchEl.addEventListener("input", () => {
      keyword = searchEl.value || "";
      renderGrid();
    });

    renderGrid();
  }

  window.YNUStudios = Object.assign(window.YNUStudios || {}, {
    renderDownloadsStudio,
  });
})();
