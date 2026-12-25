/* ─────────────────────────────────────────────────────────────
   云小助 · 🍜 云大美食雷达工作站（50家实名 口碑门店 · 6大商圈 · 社媒溯源与分页）
   暴露 window.YNUStudios.renderFoodStudio
   ───────────────────────────────────────────────────────────── */
(function(){
  "use strict";

  const esc = s => String(s ?? "")
    .replace(/&/g,"&amp;").replace(/</g,"&lt;")
    .replace(/>/g,"&gt;").replace(/"/g,"&quot;");

  async function apiJson(url, opts){
    const res = await fetch(url, opts);
    if (!res.ok){
      let detail = "";
      try { const j = await res.json(); detail = j.detail || JSON.stringify(j); }
      catch(_e){ detail = await res.text(); }
      throw new Error("HTTP " + res.status + (detail ? " · " + detail : ""));
    }
    return await res.json();
  }

  let foodMetaCache = null;

  async function renderFoodStudio(container, hooks){
    if (!foodMetaCache){
      try { foodMetaCache = await apiJson("/api/food/meta"); }
      catch(e){
        container.innerHTML = '<div class="studio-wrap food"><button class="feature-back" id="fdBack">← 返回全部功能</button>' +
          '<div class="err">美食雷达初始化失败：' + esc(e.message) + '</div></div>';
        container.querySelector("#fdBack").onclick = hooks.onBack;
        return;
      }
    }
    const meta = foodMetaCache;
    const PAGE_SIZE = 12;
    let profCampus = "全部";
    try {
      const pf = JSON.parse(localStorage.getItem("ynu_profile_v1") || "{}") || {};
      if (pf.campus === "呈贡校区" || pf.campus === "东陆校区") profCampus = pf.campus;
    } catch(_e){}
    let selCampus = profCampus;
    let selArea = "全部";
    let selScene = "全部";
    let selPlatform = "全部";
    let selCategory = "全部";
    let selBudget = "";
    let selSort = "recommend";
    let searchQuery = "";
    let curOffset = 0;
    let loadedItems = [];
    let lastMatched = 0;

    const cc = meta.campus_counts || {};
    container.innerHTML =
      '<div class="studio-wrap food">' +
        '<button class="feature-back" id="fdBack">← 返回全部功能</button>' +
        '<section class="studio-hero food">' +
          '<div>' +
            '<span class="studio-eyebrow">🍜 小红书 · 大众点评必吃榜 · 美团 · 抖音（共 ' + esc(meta.total) + ' 家门店）</span>' +
            '<h2>云大美食雷达 · 呈贡 &amp; 东陆 ' + esc(meta.total) + ' 家吃喝全图鉴</h2>' +
            '<p>' + esc(meta.curated_note) + '</p>' +
          '</div>' +
          '<div class="studio-emblem">🍜</div>' +
        '</section>' +

        '<div class="food-slot-card" id="fdSlotBox">' +
          '<div>' +
            '<div style="font-size:12px;color:var(--food);font-weight:700">🎰 今天吃什么 · 社媒高分盲盒</div>' +
            '<div class="food-slot-title" id="fdSlotTitle">点击右侧按钮，在 ' + esc(meta.total) + ' 家口碑店中为你抽一家宝藏好店！</div>' +
            '<div class="st-muted" id="fdSlotSub">呈贡生活圈 ' + esc(cc["呈贡校区"]||25) + ' 家 · 东陆生活圈 ' + esc(cc["东陆校区"]||25) + ' 家（全实名核验门店，自动联动下方筛选条件）</div>' +
          '</div>' +
          '<div class="st-btn-row" style="margin-top:0">' +
            '<button class="st-btn food-primary" id="fdSpinBtn">🎲 摇一摇美食盲盒</button>' +
            '<button class="st-btn sm" id="fdGoLove">💘 去恋爱约会搭配路线</button>' +
          '</div>' +
        '</div>' +

        '<div class="st-card">' +
          '<div class="food-filter-row">' +
            '<div class="st-field" style="margin:0"><label class="st-label">校区筛选</label><div class="pill-group" data-fgrp="campus">' +
              meta.campuses.map(c => '<button class="pill-btn'+(c===selCampus?' active':'')+'" data-v="'+esc(c)+'">'+esc(c)+(cc[c]?' ('+cc[c]+')':'')+'</button>').join("") +
            '</div></div>' +
            '<div class="st-field" style="margin:0"><label class="st-label">热门商圈 / 食堂片区</label><div class="pill-group" id="fdAreaGrp" data-fgrp="area"></div></div>' +
            '<div class="st-field" style="margin:0"><label class="st-label">用餐场景</label><div class="pill-group" data-fgrp="scene">' +
              meta.scenes.map(s => '<button class="pill-btn'+(s===selScene?' active':'')+'" data-v="'+esc(s)+'">'+esc(s)+'</button>').join("") +
            '</div></div>' +
            '<div class="st-field" style="margin:0"><label class="st-label">社媒平台来源</label><div class="pill-group" data-fgrp="platform">' +
              meta.platforms.map(p => '<button class="pill-btn'+(p===selPlatform?' active':'')+'" data-v="'+esc(p)+'">'+esc(p)+(meta.platform_counts[p]?' ('+meta.platform_counts[p]+')':'')+'</button>').join("") +
            '</div></div>' +
            '<div class="food-controls">' +
              '<div class="st-field" style="margin:0"><label class="st-label">菜系/品类</label><select class="st-select" id="fdCat">' +
                meta.categories.map(c => '<option value="'+esc(c)+'">'+esc(c)+'</option>').join("") +
              '</select></div>' +
              '<div class="st-field" style="margin:0"><label class="st-label">人均预算上限</label><select class="st-select" id="fdBudget">' +
                '<option value="">不限预算</option>' +
                '<option value="20">20 元以内（实惠）</option>' +
                '<option value="40">40 元以内（日常）</option>' +
                '<option value="80">80 元以内（聚餐约会）</option>' +
              '</select></div>' +
              '<div class="st-field" style="margin:0"><label class="st-label">排序方式</label><select class="st-select" id="fdSort">' +
                (meta.sort_options || []).map(o => '<option value="'+esc(o.id)+'">'+esc(o.label)+'</option>').join("") +
              '</select></div>' +
              '<div class="st-field" style="margin:0"><label class="st-label">关键词（如 篆新/仕林街/菌锅/咖啡）</label>' +
                '<input class="st-input" id="fdSearch" placeholder="搜店名、街区、菜系或必吃榜..." /></div>' +
              '<button class="st-btn food-primary" id="fdSearchBtn">🔍 立即筛选</button>' +
            '</div>' +
          '</div>' +
        '</div>' +

        '<div style="display:flex;justify-content:space-between;align-items:center;margin:4px 0 10px;flex-wrap:wrap;gap:8px">' +
          '<b style="font-size:13.5px" id="fdCountLabel">加载推荐中…</b>' +
          '<span class="st-muted">每张卡片均提供「📋 门店档案与实况核验」、各平台实时搜店及高德位置查实况</span>' +
        '</div>' +
        '<div class="food-grid" id="fdGrid"></div>' +
        '<div class="food-pager" id="fdPager" hidden></div>' +
      '</div>';

    container.querySelector("#fdBack").onclick = hooks.onBack;
    container.querySelector("#fdGoLove").onclick = () => hooks.onOpenFeature && hooks.onOpenFeature("love");

    function renderAreaPills(){
      const wrap = container.querySelector("#fdAreaGrp");
      const list = (meta.areas_by_campus && meta.areas_by_campus[selCampus]) || meta.areas || ["全部"];
      const ac = meta.area_counts || {};
      if (!list.includes(selArea)) selArea = "全部";
      wrap.innerHTML = list.map(a =>
        '<button class="pill-btn'+(a===selArea?' active':'')+'" data-v="'+esc(a)+'">' +
          esc(a) + (a !== "全部" && ac[a] ? ' ('+ac[a]+')' : '') +
        '</button>'
      ).join("");
      wrap.querySelectorAll(".pill-btn").forEach(btn => btn.onclick = () => {
        wrap.querySelectorAll(".pill-btn").forEach(x => x.classList.remove("active"));
        btn.classList.add("active");
        selArea = btn.dataset.v;
        refreshList(true);
      });
    }

    function cardHtml(it){
      return '<article class="food-card">' +
        '<div class="food-card-head">' +
          '<div class="food-card-title">' + esc(it.name) + '</div>' +
          '<span class="food-price-badge">人均 ¥' + esc(it.avg_price) + ' · ★' + esc(it.rating) + '</span>' +
        '</div>' +
        '<div class="food-meta-line">' + esc(it.campus) + ' · ' + esc(it.area) + ' · ' + esc(it.open_hours) + '</div>' +
        '<div class="food-plat-row">' +
          it.platforms.map(p => '<span class="plat-pill" data-p="' + esc(p) + '">' + esc(p) + '</span>').join("") +
          it.scenes.map(s => '<span class="food-dish-chip">' + esc(s) + '</span>').join("") +
        '</div>' +
        '<div class="food-dishes">' + it.signature_dishes.map(d => '<span class="food-dish-chip">🥢 ' + esc(d) + '</span>').join("") + '</div>' +
        '<blockquote class="food-excerpt"><b>门店口碑参考（' + esc(it.source_platform) + '）：</b>' + esc(it.source_excerpt) + '</blockquote>' +
        '<div class="st-muted">📍 <b>地址：</b>' + esc(it.address_hint) + '</div>' +
        '<div class="st-muted">💡 <b>学生经验：</b>' + esc(it.student_tip) + '</div>' +
        '<div class="food-actions">' +
          '<a class="food-src-btn" href="' + esc(it.local_source_url) + '" target="_blank" rel="noopener noreferrer">📋 门店档案与实况核验 ↗</a>' +
          it.source_links.filter(lk => lk.platform !== "高德地图").slice(0,2).map(lk => '<a class="food-ext-link" href="' + esc(lk.url) + '" target="_blank" rel="noopener noreferrer">搜' + esc(lk.platform) + ' ↗</a>').join("") +
          it.source_links.filter(lk => lk.platform === "高德地图").slice(0,1).map(lk => '<a class="food-ext-link" href="' + esc(lk.url) + '" target="_blank" rel="noopener noreferrer">📍 高德查实况 ↗</a>').join("") +
          '<button class="food-ext-link" data-ask-food="' + esc(it.name) + '" data-food-camp="' + esc(it.campus) + '">💬 问云小助攻略</button>' +
          '<button class="food-ext-link" data-love-food="' + esc(it.campus) + '">💘 约会联动</button>' +
        '</div>' +
      '</article>';
    }

    function bindCardActions(){
      const grid = container.querySelector("#fdGrid");
      grid.querySelectorAll("[data-ask-food]").forEach(b => b.onclick = () => {
        const q = "推荐介绍一下" + b.dataset.foodCamp + "的「" + b.dataset.askFood + "」，小红书评价和招牌菜是什么？";
        hooks.onAskChat && hooks.onAskChat(q);
      });
      grid.querySelectorAll("[data-love-food]").forEach(b => b.onclick = () => {
        hooks.onOpenFeature && hooks.onOpenFeature("love");
      });
    }

    async function refreshList(reset = true, loadAll = false){
      const grid = container.querySelector("#fdGrid");
      const lbl = container.querySelector("#fdCountLabel");
      const pager = container.querySelector("#fdPager");
      if (reset){ curOffset = 0; loadedItems = []; }
      const reqLimit = loadAll ? 150 : PAGE_SIZE;
      const reqOffset = loadAll ? 0 : curOffset;

      try {
        const res = await apiJson("/api/food/recommend", {
          method:"POST", headers:{"Content-Type":"application/json"},
          body: JSON.stringify({
            campus: selCampus,
            area: selArea,
            scene: selScene,
            category: selCategory,
            platform: selPlatform,
            max_price: selBudget ? Number(selBudget) : null,
            query: searchQuery,
            sort_by: selSort,
            offset: reqOffset,
            limit: reqLimit,
          })
        });
        lastMatched = res.matched;
        if (loadAll || reset) loadedItems = res.items;
        else loadedItems = loadedItems.concat(res.items);

        lbl.textContent = (res.fallback_used ? "未精确命中，已为你精选同区高分店铺：" : "全库 " + res.total + " 家中共命中 ") +
          res.matched + " 家口碑店 · 当前展示 " + loadedItems.length + " 家";
        grid.innerHTML = loadedItems.map(cardHtml).join("");
        bindCardActions();

        if (res.has_more){
          const left = res.matched - loadedItems.length;
          pager.hidden = false;
          pager.innerHTML =
            '<span class="st-muted">还有 <b>' + esc(left) + '</b> 家符合条件的宝藏店铺</span>' +
            '<button class="st-btn food-primary sm" id="fdLoadMore">➕ 加载下 12 家</button>' +
            '<button class="st-btn sm" id="fdLoadAll">📚 全部展开 (' + esc(res.matched) + '家)</button>';
          pager.querySelector("#fdLoadMore").onclick = () => { curOffset = loadedItems.length; refreshList(false, false); };
          pager.querySelector("#fdLoadAll").onclick = () => refreshList(true, true);
        } else if (loadedItems.length > PAGE_SIZE){
          pager.hidden = false;
          pager.innerHTML = '<span class="st-muted">✓ 已展示全部 ' + esc(res.matched) + ' 家匹配口碑门店</span>';
        } else {
          pager.hidden = true;
          pager.innerHTML = "";
        }
      } catch(e){
        grid.innerHTML = '<div class="err">' + esc(e.message) + '</div>';
      }
    }

    container.querySelectorAll("[data-fgrp]:not(#fdAreaGrp) .pill-btn").forEach(btn => btn.onclick = () => {
      const grp = btn.closest("[data-fgrp]");
      grp.querySelectorAll(".pill-btn").forEach(x => x.classList.remove("active"));
      btn.classList.add("active");
      const k = grp.dataset.fgrp;
      if (k === "campus"){
        selCampus = btn.dataset.v;
        selArea = "全部";
        renderAreaPills();
      } else if (k === "scene") selScene = btn.dataset.v;
      else if (k === "platform") selPlatform = btn.dataset.v;
      refreshList(true);
    });
    container.querySelector("#fdCat").onchange = e => { selCategory = e.target.value; refreshList(true); };
    container.querySelector("#fdBudget").onchange = e => { selBudget = e.target.value; refreshList(true); };
    container.querySelector("#fdSort").onchange = e => { selSort = e.target.value; refreshList(true); };
    container.querySelector("#fdSearchBtn").onclick = () => {
      searchQuery = container.querySelector("#fdSearch").value.trim();
      refreshList(true);
    };
    container.querySelector("#fdSearch").addEventListener("keydown", e => {
      if (e.key === "Enter"){ searchQuery = e.target.value.trim(); refreshList(true); }
    });

    container.querySelector("#fdSpinBtn").onclick = async () => {
      const box = container.querySelector("#fdSlotBox");
      const title = container.querySelector("#fdSlotTitle");
      const sub = container.querySelector("#fdSlotSub");
      box.classList.remove("spinning");
      void box.offsetWidth;
      try {
        const res = await apiJson("/api/food/spin", {
          method:"POST", headers:{"Content-Type":"application/json"},
          body: JSON.stringify({
            campus: selCampus,
            area: selArea,
            scene: selScene,
            category: selCategory,
            platform: selPlatform,
            max_price: selBudget ? Number(selBudget) : null,
          })
        });
        box.classList.add("spinning");
        const pk = res.picked;
        title.innerHTML = '🎉 从 ' + esc(res.pool_size) + ' 家候选中抽中：' + esc(pk.name) + '（' + esc(pk.area) + ' · 人均 ¥' + esc(pk.avg_price) + '）';
        sub.innerHTML = esc(res.nudge) + ' <a href="' + esc(pk.local_source_url) + '" target="_blank" rel="noopener noreferrer" style="color:var(--food);font-weight:700;margin-left:6px">📖 立即查看社媒原文 ↗</a>';
      } catch(e){
        title.textContent = "抽取失败：" + e.message;
      }
    };

    renderAreaPills();
    refreshList(true);
  }

  window.YNUStudios = Object.assign(window.YNUStudios || {}, {
    renderFoodStudio,
  });
})();
