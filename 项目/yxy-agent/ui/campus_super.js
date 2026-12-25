/* ─────────────────────────────────────────────────────────────
   campus_super.js · 🧭 校园全能百事通 (#8) & 🌸 云南周末穷游指南 (#9)
   暴露 window.YNUStudios.renderCampusKitStudio / renderTravelStudio
   ───────────────────────────────────────────────────────────── */
(function(){
  "use strict";

  const esc = s => String(s ?? "")
    .replace(/&/g,"&amp;").replace(/</g,"&lt;")
    .replace(/>/g,"&gt;").replace(/"/g,"&quot;");

  function loadLocalProfile(){
    try { return JSON.parse(localStorage.getItem("ynu_profile_v1") || "{}") || {}; }
    catch(_e){ return {}; }
  }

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

  function copyText(btn, text){
    if (navigator.clipboard && navigator.clipboard.writeText){
      navigator.clipboard.writeText(text).catch(()=>{});
    }
    const prev = btn.textContent;
    btn.textContent = "已复制 ✓";
    btn.disabled = true;
    setTimeout(()=>{ btn.textContent = prev; btn.disabled = false; }, 1400);
  }

  /* ═══════════════════════════════════════════════════════════
     8. 🧭 校园全能百事通（跨校区交通 / 办事清单 / 考证日历 / 组队与二手防坑）
     ═══════════════════════════════════════════════════════════ */
  let kitMetaCache = null;

  async function renderCampusKitStudio(container, hooks){
    if (!kitMetaCache){
      try { kitMetaCache = await apiJson("/api/toolkit/meta"); }
      catch(e){
        container.innerHTML = '<div class="studio-wrap kit"><button class="feature-back" id="ktBack">← 返回全部功能</button><div class="err">' + esc(e.message) + '</div></div>';
        container.querySelector("#ktBack").onclick = hooks.onBack;
        return;
      }
    }
    const meta = kitMetaCache;
    const prof = loadLocalProfile();
    let activeTab = "commute";

    container.innerHTML =
      '<div class="studio-wrap kit">' +
        '<button class="feature-back" id="ktBack">← 返回全部功能</button>' +
        '<section class="studio-hero kit">' +
          '<div>' +
            '<span class="studio-eyebrow">🧭 双校区地铁/校车 · 办事核对清单 · 考证日历 · 组队二手避坑</span>' +
            '<h2>云大校园全能百事通工作站</h2>' +
            '<p>聚合呈贡 ↔ 东陆跨校区轨交算时与末班车预警、校医院医保/一卡通/充磁/离校可勾选 Checklist、高频考证倒计时 `.ics` 导出、以及竞赛组队招人卡与二手交易验货防坑指南。</p>' +
          '</div>' +
          '<div class="studio-emblem">🧭</div>' +
        '</section>' +
        '<div class="studio-tabs" id="ktTabs">' +
          '<button class="studio-tab active" data-t="commute">🚇 跨校区交通 &amp; 返站</button>' +
          '<button class="studio-tab" data-t="checklist">📋 办事 Checklist</button>' +
          '<button class="studio-tab" data-t="exams">📆 考证与竞赛倒计时</button>' +
          '<button class="studio-tab" data-t="team">🤝 组队与二手防坑</button>' +
        '</div>' +
        '<div id="ktBody"></div>' +
      '</div>';

    container.querySelector("#ktBack").onclick = hooks.onBack;
    const body = container.querySelector("#ktBody");
    container.querySelectorAll("#ktTabs .studio-tab").forEach(b => b.onclick = () => {
      container.querySelectorAll("#ktTabs .studio-tab").forEach(x => x.classList.remove("active"));
      b.classList.add("active");
      activeTab = b.dataset.t;
      drawTab();
    });

    function drawTab(){
      if (activeTab === "commute") drawCommute();
      else if (activeTab === "checklist") drawChecklists();
      else if (activeTab === "exams") drawExams();
      else drawTeamSecondhand();
    }

    function drawCommute(){
      const defOrig = prof.campus === "东陆校区" ? "东陆校区" : "呈贡校区";
      const defDest = defOrig === "东陆校区" ? "呈贡校区" : "东陆校区";
      body.innerHTML =
        '<div class="st-card"><h3>🚇 呈贡 ↔ 东陆 / 高铁南站 / 长水机场交通算时</h3>' +
          '<div class="st-grid-3">' +
            '<div class="st-field"><label class="st-label">出发地</label><select class="st-select" id="cmOrig">' +
              ["呈贡校区", "东陆校区", "呈贡校内通行"].map(o => '<option'+(o===defOrig?' selected':'')+'>'+esc(o)+'</option>').join("") +
            '</select></div>' +
            '<div class="st-field"><label class="st-label">目的地</label><select class="st-select" id="cmDest">' +
              ["东陆校区", "呈贡校区", "昆明南站（高铁站）", "昆明长水国际机场", "昆明站 / 昆明南站 / 长水机场", "呈贡各园区与教学区"].map(d => '<option'+(d===defDest?' selected':'')+'>'+esc(d)+'</option>').join("") +
            '</select></div>' +
            '<div class="st-field"><label class="st-label">计划出发时刻（可选，如 18:30）</label><input class="st-input" id="cmTime" placeholder="例如 18:30 或留空" value="18:30" /></div>' +
          '</div>' +
          '<button class="st-btn kit-primary" id="cmGo">生成精准交通动线与末班车预警</button>' +
        '</div><div id="cmOut"></div>';

      async function runCommute(){
        const out = body.querySelector("#cmOut");
        try {
          const r = await apiJson("/api/toolkit/commute", {
            method:"POST", headers:{"Content-Type":"application/json"},
            body: JSON.stringify({
              origin: body.querySelector("#cmOrig").value,
              destination: body.querySelector("#cmDest").value,
              depart_time: body.querySelector("#cmTime").value,
            })
          });
          out.innerHTML =
            '<div class="st-card">' +
              '<div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap">' +
                '<h3 style="margin:0">' + esc(r.origin) + ' → ' + esc(r.destination) + '</h3>' +
                '<span class="exam-days">约 ' + esc(r.duration_min) + ' 分钟 · ' + esc(r.cost_range) + '</span>' +
              '</div>' +
              '<p style="margin:8px 0;font-weight:700;color:var(--kit)">' + esc(r.headline) + '</p>' +
              (r.time_estimate ? '<div class="catch-box" style="border-left-color:var(--kit);background:var(--kit-soft)"><b>⏱️ 出行时间估算：</b>' + esc(r.time_estimate) + '</div>' : '') +
              '<div class="st-grid-3" style="margin:12px 0">' +
                r.steps.map((s, idx) => '<div class="sig-item"><b>' + (idx+1) + '. ' + esc(s.mode) + '（' + esc(s.time) + '）</b><div class="st-muted" style="margin-top:4px">' + esc(s.detail) + '</div></div>').join("") +
              '</div>' +
              '<div class="redline-box" style="border-color:var(--kit-border);background:var(--kit-soft);color:var(--foreground)"><b style="color:var(--kit)">⏰ 末班车预警</b>' + esc(r.last_metro_alert) + '</div>' +
              '<ul class="st-muted" style="padding-left:18px;margin:10px 0 0">' + r.pitfalls.map(p => '<li>' + esc(p) + '</li>').join("") + '</ul>' +
              (r.suggested_food_campus ? '<div class="st-btn-row"><button class="st-btn sm" id="cmFoodBtn">🍜 顺便看看「' + esc(r.suggested_food_campus) + '」吃什么</button></div>' : '') +
            '</div>';
          const fb = out.querySelector("#cmFoodBtn");
          if (fb) fb.onclick = () => hooks.onOpenFeature && hooks.onOpenFeature("food_hub");
        } catch(e){ out.innerHTML = '<div class="err">' + esc(e.message) + '</div>'; }
      }
      body.querySelector("#cmGo").onclick = runCommute;
      runCommute();
    }

    function drawChecklists(){
      let checkedMap = {};
      try { checkedMap = JSON.parse(localStorage.getItem("ynu_checklists_v1") || "{}") || {}; } catch(_e){}
      const lists = meta.checklists || [];
      let curId = lists[0]?.id || "medicare";

      function renderChk(){
        const cur = lists.find(x => x.id === curId) || lists[0];
        const doneCount = cur.steps.filter(s => checkedMap[s.step_id]).length;
        body.innerHTML =
          '<div class="st-card">' +
            '<div class="st-field"><label class="st-label">选择办事事项（进度自动保存到本地浏览器）</label>' +
              '<div class="pill-group" id="chkPills">' +
                lists.map(c => '<button class="pill-btn'+(c.id===curId?' active':'')+'" data-id="'+esc(c.id)+'">'+esc(c.title.split("（")[0])+'</button>').join("") +
              '</div>' +
            '</div>' +
          '</div>' +
          '<div class="st-card">' +
            '<div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">' +
              '<h3 style="margin:0">' + esc(cur.title) + '</h3>' +
              '<span class="exam-days">已完成 ' + doneCount + ' / ' + cur.steps.length + '</span>' +
            '</div>' +
            '<p class="st-muted" style="margin:6px 0 12px">📍 <b>办理渠道：</b>' + esc(cur.office_hint) + ' ｜ ⏱️ <b>周期：</b>' + esc(cur.est_time) + '</p>' +
            '<div class="st-grid-2" style="margin-bottom:12px">' +
              '<div class="sig-item"><b>📦 必带材料清点</b><ul style="margin:6px 0 0;padding-left:18px;font-size:12.3px">' + cur.materials.map(m => '<li>' + esc(m) + '</li>').join("") + '</ul></div>' +
              '<div class="sig-item"><b>⚠️ 高发踩坑提醒</b><ul style="margin:6px 0 0;padding-left:18px;font-size:12.3px">' + cur.pitfalls.map(p => '<li>' + esc(p) + '</li>').join("") + '</ul></div>' +
            '</div>' +
            '<div>' +
              cur.steps.map(s =>
                '<label class="chk-step'+(checkedMap[s.step_id]?' done':'')+'">' +
                  '<input type="checkbox" data-sid="'+esc(s.step_id)+'"'+(checkedMap[s.step_id]?' checked':'')+' />' +
                  '<span style="font-size:13px">' + esc(s.text) + '</span>' +
                '</label>'
              ).join("") +
            '</div>' +
            '<div class="st-btn-row"><button class="st-btn sm" id="chkReset">↺ 重置本项勾选</button></div>' +
          '</div>';

        body.querySelectorAll("#chkPills .pill-btn").forEach(b => b.onclick = () => { curId = b.dataset.id; renderChk(); });
        body.querySelectorAll("[data-sid]").forEach(inp => inp.onchange = () => {
          checkedMap[inp.dataset.sid] = inp.checked;
          try { localStorage.setItem("ynu_checklists_v1", JSON.stringify(checkedMap)); } catch(_e){}
          renderChk();
        });
        body.querySelector("#chkReset").onclick = () => {
          cur.steps.forEach(s => { delete checkedMap[s.step_id]; });
          try { localStorage.setItem("ynu_checklists_v1", JSON.stringify(checkedMap)); } catch(_e){}
          renderChk();
        };
      }
      renderChk();
    }

    function drawExams(){
      const cal = meta.exam_calendar;
      const compCal = meta.competitions_calendar || {reference_date: cal.reference_date, catalog_total: 0, detailed_count: 0, tier_counts: {}, competitions: [], ics_content: ""};
      let compTier = "详细赛程";
      let compQuery = "";

      function tierBadgeColor(tier){
        if (tier === "一类") return "#dc2626";
        if (tier === "二类") return "#ea580c";
        if (tier === "三类") return "#0284c7";
        return "#64748b";
      }

      body.innerHTML =
        /* Section 1: 🏆 2026版云大认定学科竞赛实时倒计时 */
        '<div class="st-card" style="border:1.5px solid #0f766e">' +
          '<div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap">' +
            '<div>' +
              '<h3 style="margin:0">🏆 2026 版云大认定本科生学科竞赛实时倒计时（基准日：' + esc(compCal.reference_date) + '）</h3>' +
              '<p class="st-muted" style="margin:4px 0 0">对照《学校认定本科生学科竞赛目录（2026版）》全 <b>' + esc(compCal.catalog_total) + ' 项</b>（一类 2 / 二类 17 / 三类 63 / 四类 29），已核查 <b>' + esc(compCal.detailed_count) + ' 项核心赛事各赛道具体时间</b>并实时计算剩余天数。</p>' +
            '</div>' +
            '<div style="display:flex;gap:8px;flex-wrap:wrap">' +
              '<button class="st-btn kit-primary sm" id="cpDownloadIcs">📅 导出竞赛倒计时 (.ics)</button>' +
              '<a class="st-btn sm" style="text-decoration:none" href="/api/downloads/file/competition-list-2026" download>⬇ 2026目录原件PDF</a>' +
              '<a class="st-btn sm" style="text-decoration:none" href="/api/downloads/file/competition-schedule-2026-2027" download>⬇ 各赛道赛程总表</a>' +
            '</div>' +
          '</div>' +
          '<div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-top:12px">' +
            '<input class="st-input" id="cpSearch" style="flex:1;min-width:220px" placeholder="🔍 搜索竞赛名 / 赛道 / 承办学院（如：数学建模、三创赛、蓝桥杯、挑战杯、数统、软件…）" />' +
            '<span class="st-muted" id="cpCount" style="font-size:12.5px"></span>' +
          '</div>' +
          '<div class="studio-tabs" id="cpTabs" style="margin:10px 0 0">' +
            '<button class="studio-tab active" data-tier="详细赛程">🔥 有实时倒计时 (' + esc(compCal.detailed_count) + ')</button>' +
            '<button class="studio-tab" data-tier="全部">全部目录 (' + esc(compCal.catalog_total) + ')</button>' +
            '<button class="studio-tab" data-tier="一类">一类 (' + esc((compCal.tier_counts||{})["一类"]||2) + ')</button>' +
            '<button class="studio-tab" data-tier="二类">二类 (' + esc((compCal.tier_counts||{})["二类"]||17) + ')</button>' +
            '<button class="studio-tab" data-tier="三类">三类 (' + esc((compCal.tier_counts||{})["三类"]||63) + ')</button>' +
            '<button class="studio-tab" data-tier="四类">四类 (' + esc((compCal.tier_counts||{})["四类"]||29) + ')</button>' +
          '</div>' +
        '</div>' +
        '<div id="cpGrid" class="st-grid-2" style="margin-bottom:18px"></div>' +

        /* Section 2: 📆 大学生高频考证倒计时 */
        '<div class="st-card">' +
          '<div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap">' +
            '<div><h3 style="margin:0">📆 大学生必考证书与节点倒计时（参考基准日：' + esc(cal.reference_date) + '）</h3>' +
            '<p class="st-muted" style="margin:4px 0 0">覆盖四六级 CET、教资 NTCE、计算机二级、普通话、驾校与考研关键节点；点击一键写入手机日历。</p></div>' +
            '<button class="st-btn kit-primary" id="exDownload">📅 一键导出考证提醒 (.ics)</button>' +
          '</div>' +
        '</div>' +
        '<div class="st-grid-2">' +
          cal.exams.map(e =>
            '<article class="exam-card">' +
              '<div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px"><b>' + esc(e.name) + '</b><span class="exam-days">还有 ' + esc(e.days_left) + ' 天 · ' + esc(e.urgency) + '</span></div>' +
              '<div style="font-size:12px;color:var(--kit)">📅 参考时间：' + esc(e.next_date) + ' ｜ 📝 ' + esc(e.reg_window) + '</div>' +
              '<div class="st-muted">💡 <b>云大贴士：</b>' + esc(e.campus_tip) + '</div>' +
              '<div class="st-muted">🎯 <b>冲刺重点：</b>' + esc(e.prep_focus) + '</div>' +
            '</article>'
          ).join("") +
        '</div>';

      const cpGrid = body.querySelector("#cpGrid");
      const cpCount = body.querySelector("#cpCount");

      function renderCompetitions(){
        const q = compQuery.trim().toLowerCase();
        const rows = (compCal.competitions || []).filter(c => {
          if (compTier === "详细赛程" && !c.has_detailed_schedule) return false;
          if (compTier !== "全部" && compTier !== "详细赛程" && c.tier !== compTier) return false;
          if (!q) return true;
          const hay = [c.name, c.college, c.tier, c.tip, (c.tracks||[]).map(t => t.track + " " + t.stage + " " + t.window).join(" ")].join(" ").toLowerCase();
          return q.split(/\s+/).every(tok => hay.includes(tok));
        });
        cpCount.textContent = "匹配 " + rows.length + " 项竞赛";
        if (!rows.length){
          cpGrid.innerHTML = '<div class="st-card" style="grid-column:1/-1;text-align:center">未匹配到竞赛，试试换个关键词或切换「全部目录」。</div>';
          return;
        }
        cpGrid.innerHTML = rows.map(c => {
          const tc = tierBadgeColor(c.tier);
          const daysBadge = (c.days_left !== null && c.days_left !== undefined)
            ? '<span class="exam-days" style="' + (c.days_left <= 30 ? 'background:#dc2626;color:#fff' : '') + '">距下一节点还有 ' + esc(c.days_left) + ' 天 · ' + esc(c.urgency) + '</span>'
            : '<span class="exam-days" style="background:rgba(100,116,139,0.14);color:#475569">查承办学院通知</span>';
          const tracksHtml = (c.tracks && c.tracks.length)
            ? '<div style="margin:6px 0;display:flex;flex-direction:column;gap:5px">' +
                c.tracks.map(t =>
                  '<div style="font-size:12px;padding:6px 8px;border-radius:8px;background:rgba(15,118,110,0.06);border-left:3px solid ' + tc + '">' +
                    '<div style="display:flex;justify-content:space-between;gap:6px;flex-wrap:wrap">' +
                      '<b>赛道：' + esc(t.track) + '</b>' +
                      (t.days_left !== null && t.days_left !== undefined
                        ? '<span style="color:' + (t.days_left <= 30 ? '#dc2626;font-weight:700' : '#0f766e;font-weight:600') + '">⏱ 还有 ' + esc(t.days_left) + ' 天（' + esc(t.date) + ' · ' + esc(t.stage) + '）</span>'
                        : '') +
                    '</div>' +
                    '<div class="st-muted" style="margin-top:2px">' + esc(t.window) + '</div>' +
                  '</div>'
                ).join("") +
              '</div>'
            : '<div class="st-muted" style="font-size:12.5px;margin:4px 0">' + esc(c.cycle) + '</div>';
          return (
            '<article class="exam-card">' +
              '<div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px;flex-wrap:wrap">' +
                '<div>' +
                  '<span style="display:inline-block;font-size:11px;font-weight:700;padding:1px 7px;border-radius:6px;background:' + tc + '18;color:' + tc + ';margin-right:6px">#' + esc(c.seq) + ' ' + esc(c.tier) + '</span>' +
                  '<b>' + esc(c.name) + '</b>' +
                '</div>' +
                daysBadge +
              '</div>' +
              '<div style="font-size:12px;color:var(--kit)">🏛 校内承办：' + esc(c.college) + (c.official_site ? ' ｜ <a href="' + esc(c.official_site) + '" target="_blank" rel="noopener" style="color:#0f766e">赛事官网 ↗</a>' : '') + '</div>' +
              tracksHtml +
              '<div class="st-muted" style="font-size:12.5px">💡 ' + esc(c.tip) + '</div>' +
            '</article>'
          );
        }).join("");
      }

      body.querySelectorAll("#cpTabs .studio-tab").forEach(b => {
        b.onclick = () => {
          body.querySelectorAll("#cpTabs .studio-tab").forEach(x => x.classList.remove("active"));
          b.classList.add("active");
          compTier = b.dataset.tier || "详细赛程";
          renderCompetitions();
        };
      });
      body.querySelector("#cpSearch").addEventListener("input", e => {
        compQuery = e.target.value || "";
        renderCompetitions();
      });
      renderCompetitions();

      body.querySelector("#cpDownloadIcs").onclick = () => {
        const blob = new Blob(["\uFEFF", compCal.ics_content], {type:"text/calendar;charset=utf-8"});
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url; a.download = "云大2026学科竞赛倒计时日历.ics";
        document.body.appendChild(a); a.click(); a.remove();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      };

      body.querySelector("#exDownload").onclick = () => {
        const blob = new Blob(["\uFEFF", cal.ics_content], {type:"text/calendar;charset=utf-8"});
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url; a.download = "云小助考证倒计时日历.ics";
        document.body.appendChild(a); a.click(); a.remove();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      };
    }

    function drawTeamSecondhand(){
      body.innerHTML =
        '<div class="st-grid-2">' +
          '<div class="st-card"><h3>🤝 竞赛 / 大创招队友卡片生成器</h3>' +
            '<div class="st-field"><label class="st-label">竞赛名称</label><select class="st-select" id="tmComp">' +
              meta.competition_presets.map(c => '<option>'+esc(c)+'</option>').join("") +
            '</select></div>' +
            '<div class="st-grid-2">' +
              '<div class="st-field"><label class="st-label">我的擅长分工</label><input class="st-input" id="tmRole" value="代码实现与模型调优" /></div>' +
              '<div class="st-field"><label class="st-label">所在校区</label><select class="st-select" id="tmCamp"><option>呈贡校区</option><option'+(prof.campus==="东陆校区"?' selected':'')+'>东陆校区</option></select></div>' +
            '</div>' +
            '<div class="st-field"><label class="st-label">急需队友岗位</label><input class="st-input" id="tmNeed" value="数学建模推演 + 英文论文写作/美赛排版各 1 名" /></div>' +
            '<div class="st-field"><label class="st-label">预期目标</label><input class="st-input" id="tmGoal" value="冲省一及以上奖项，认真写代码不放鸽子" /></div>' +
            '<button class="st-btn kit-primary" id="tmGo">生成朋友圈/校园集市招募卡</button>' +
            '<div id="tmOut" style="margin-top:10px"></div>' +
          '</div>' +
          '<div class="st-card"><h3>🛡️ 校园二手交易验货防坑 &amp; 砍价助手</h3>' +
            '<div class="st-field"><label class="st-label">交易品类</label><select class="st-select" id="shType">' +
              meta.secondhand_types.map(t => '<option>'+esc(t)+'</option>').join("") +
            '</select></div>' +
            '<button class="st-btn kit-primary" id="shGo">加载验货安检清单与礼貌话术</button>' +
            '<div id="shOut" style="margin-top:10px"></div>' +
          '</div>' +
        '</div>';

      body.querySelector("#tmGo").onclick = async () => {
        const out = body.querySelector("#tmOut");
        try {
          const r = await apiJson("/api/toolkit/team-card", {
            method:"POST", headers:{"Content-Type":"application/json"},
            body: JSON.stringify({
              competition: body.querySelector("#tmComp").value,
              my_role: body.querySelector("#tmRole").value,
              needed_roles: body.querySelector("#tmNeed").value,
              campus: body.querySelector("#tmCamp").value,
              goal: body.querySelector("#tmGoal").value,
            })
          });
          out.innerHTML = '<div class="reply-text" style="white-space:pre-line">' + esc(r.card_text) + '</div>' +
            '<div class="st-btn-row"><button class="st-btn sm" id="tmCopy">📋 一键复制招募文案</button></div>';
          out.querySelector("#tmCopy").onclick = e => copyText(e.target, r.card_text);
        } catch(e){ out.innerHTML = '<div class="err">' + esc(e.message) + '</div>'; }
      };

      async function loadSh(){
        const out = body.querySelector("#shOut");
        try {
          const r = await apiJson("/api/toolkit/secondhand", {
            method:"POST", headers:{"Content-Type":"application/json"},
            body: JSON.stringify({ item_type: body.querySelector("#shType").value })
          });
          out.innerHTML =
            '<div class="redline-box" style="margin-bottom:8px"><b>⚠️ 常见高发坑</b>' + esc(r.risk_summary) + '</div>' +
            '<ul style="margin:6px 0;padding-left:18px;font-size:12.3px">' + r.checks.map(c => '<li>' + esc(c) + '</li>').join("") + '</ul>' +
            '<div class="reply-text" style="margin:8px 0">' + esc(r.bargain_script) + '</div>' +
            '<button class="st-btn sm" id="shCopy">📋 复制礼貌砍价/验机话术</button>';
          out.querySelector("#shCopy").onclick = e => copyText(e.target, r.bargain_script);
        } catch(e){ out.innerHTML = '<div class="err">' + esc(e.message) + '</div>'; }
      }
      body.querySelector("#shGo").onclick = loadSh;
      loadSh();
    }

    drawTab();
  }

  /* ═══════════════════════════════════════════════════════════
     9. 🌸 云南周末学生党穷游攻略站（12 线 · 学生证优惠 · 美食雷达联动）
     ═══════════════════════════════════════════════════════════ */
  let travelMetaCache = null;

  async function renderTravelStudio(container, hooks){
    if (!travelMetaCache){
      try { travelMetaCache = await apiJson("/api/travel/meta"); }
      catch(e){
        container.innerHTML = '<div class="studio-wrap trv"><button class="feature-back" id="tvBack">← 返回全部功能</button><div class="err">' + esc(e.message) + '</div></div>';
        container.querySelector("#tvBack").onclick = hooks.onBack;
        return;
      }
    }
    const meta = travelMetaCache;
    const prof = loadLocalProfile();
    let selRegion = "全部";
    let selCampus = prof.campus === "东陆校区" ? "东陆校区" : "呈贡校区";
    let selBudget = "";
    let selDuration = "全部";
    let searchQuery = "";

    container.innerHTML =
      '<div class="studio-wrap trv">' +
        '<button class="feature-back" id="tvBack">← 返回全部功能</button>' +
        '<section class="studio-hero trv">' +
          '<div>' +
            '<span class="studio-eyebrow">🌸 昆明半日/一日 × 动车2小时周末圈 × 50家美食联动</span>' +
            '<h2>云南周末学生党穷游攻略站（共 ' + esc(meta.total) + ' 条精选路线）</h2>' +
            '<p>专为云大学生设计低预算省钱路线：标注学生证半价羊毛、呈贡/东陆出发接驳交通与最佳拍照时段，每条线自动匹配附近 50 家云大美食雷达店铺（可直接回社媒原文）。</p>' +
          '</div>' +
          '<div class="studio-emblem">🌸</div>' +
        '</section>' +
        '<div class="st-card">' +
          '<div class="st-grid-2">' +
            '<div class="st-field"><label class="st-label">出发范围</label><div class="pill-group" data-tgrp="region">' +
              meta.regions.map(r => '<button class="pill-btn'+(r===selRegion?' active':'')+'" data-v="'+esc(r)+'">'+esc(r)+'</button>').join("") +
            '</div></div>' +
            '<div class="st-field"><label class="st-label">出发校区（已自动读取本地画像）</label><div class="pill-group" data-tgrp="campus">' +
              meta.campuses.map(c => '<button class="pill-btn'+(c===selCampus?' active':'')+'" data-v="'+esc(c)+'">'+esc(c)+'</button>').join("") +
            '</div></div>' +
          '</div>' +
          '<div class="st-grid-3">' +
            '<div class="st-field"><label class="st-label">单人预算上限</label><select class="st-select" id="tvBudget">' +
              '<option value="">不限预算</option><option value="100">100 元以内（超省微游）</option><option value="250">250 元以内（近郊/高铁当日）</option><option value="500">500 元以内（跨城周末两日）</option>' +
            '</select></div>' +
            '<div class="st-field"><label class="st-label">时长偏好</label><select class="st-select" id="tvDur">' +
              '<option value="全部">全部时长</option><option value="半日">半日逛逛</option><option value="一日">一日暴走</option><option value="两日">周末两日游</option>' +
            '</select></div>' +
            '<div class="st-field"><label class="st-label">关键词搜索（如 海鸥/抚仙湖/建水/弥勒）</label><input class="st-input" id="tvQuery" placeholder="搜景点名、动物或城市..." /></div>' +
          '</div>' +
          '<button class="st-btn trv-primary" id="tvGo">🔍 筛选穷游路线与美食联动</button>' +
        '</div>' +
        '<div id="tvDetailOut"></div>' +
        '<div class="trv-grid" id="tvGrid"></div>' +
      '</div>';

    container.querySelector("#tvBack").onclick = hooks.onBack;

    async function refreshTravel(){
      const grid = container.querySelector("#tvGrid");
      try {
        const res = await apiJson("/api/travel/recommend", {
          method:"POST", headers:{"Content-Type":"application/json"},
          body: JSON.stringify({
            region: selRegion,
            max_budget: selBudget ? Number(selBudget) : null,
            duration: selDuration,
            campus: selCampus,
            query: searchQuery,
          })
        });
        grid.innerHTML = res.routes.map(r =>
          '<article class="trv-card">' +
            '<div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px">' +
              '<b style="font-size:15.5px">' + esc(r.title) + '</b>' +
              '<span class="trv-badge">约 ¥' + esc(r.budget_pp) + '/人</span>' +
            '</div>' +
            '<div class="st-muted">' + esc(r.region) + ' · ' + esc(r.duration) + '</div>' +
            '<div style="font-size:12.3px;color:var(--trv)"><b>🎫 学生证优惠：</b>' + esc(r.student_discount) + '</div>' +
            '<div class="st-muted">🚇 <b>交通：</b>' + esc(r.transit) + '</div>' +
            '<div class="st-muted">📸 <b>黄金出片：</b>' + esc(r.golden_hour) + '</div>' +
            '<div style="display:flex;flex-wrap:wrap;gap:6px">' +
              (r.linked_food || []).map(f => '<a class="trv-food-chip" href="' + esc(f.local_source_url) + '" target="_blank" rel="noopener noreferrer">🍜 ' + esc(f.name) + ' · ¥' + esc(f.avg_price) + ' ↗</a>').join("") +
            '</div>' +
            '<div class="st-btn-row" style="margin-top:auto">' +
              '<button class="st-btn sm trv-primary" data-plan-id="' + esc(r.id) + '">📋 生成双人预算与出发清单</button>' +
              '<button class="st-btn sm" data-love-trv="1">💘 变成约会计划</button>' +
            '</div>' +
          '</article>'
        ).join("");

        grid.querySelectorAll("[data-plan-id]").forEach(btn => btn.onclick = async () => {
          const out = container.querySelector("#tvDetailOut");
          try {
            const p = await apiJson("/api/travel/plan", {
              method:"POST", headers:{"Content-Type":"application/json"},
              body: JSON.stringify({ route_id: btn.dataset.planId, campus: selCampus, people: 2 })
            });
            out.innerHTML =
              '<div class="st-card" style="border-color:var(--trv-border)">' +
                '<div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px">' +
                  '<h3 style="margin:0">🧳 「' + esc(p.title) + '」双人出发攻略包</h3>' +
                  '<span class="trv-badge">双人预估总花费约 ¥' + esc(p.total_group_budget) + '</span>' +
                '</div>' +
                '<div class="st-grid-2" style="margin-top:10px">' +
                  '<div class="sig-item"><b>✨ 精选亮点体验</b><ul style="margin:6px 0 0;padding-left:18px;font-size:12.3px">' + p.highlights.map(x => '<li>' + esc(x) + '</li>').join("") + '</ul></div>' +
                  '<div class="sig-item"><b>🎒 证件与避坑清单</b><ul style="margin:6px 0 0;padding-left:18px;font-size:12.3px">' + p.packing_checklist.concat(p.pitfalls).map(x => '<li>' + esc(x) + '</li>').join("") + '</ul></div>' +
                '</div>' +
              '</div>';
            out.scrollIntoView({ behavior:"smooth", block:"nearest" });
          } catch(e){ out.innerHTML = '<div class="err">' + esc(e.message) + '</div>'; }
        });
        grid.querySelectorAll("[data-love-trv]").forEach(btn => btn.onclick = () => hooks.onOpenFeature && hooks.onOpenFeature("love"));
      } catch(e){
        grid.innerHTML = '<div class="err">' + esc(e.message) + '</div>';
      }
    }

    container.querySelectorAll("[data-tgrp] .pill-btn").forEach(btn => btn.onclick = () => {
      const g = btn.closest("[data-tgrp]");
      g.querySelectorAll(".pill-btn").forEach(x => x.classList.remove("active"));
      btn.classList.add("active");
      if (g.dataset.tgrp === "region") selRegion = btn.dataset.v;
      else selCampus = btn.dataset.v;
      refreshTravel();
    });
    container.querySelector("#tvBudget").onchange = e => { selBudget = e.target.value; refreshTravel(); };
    container.querySelector("#tvDur").onchange = e => { selDuration = e.target.value; refreshTravel(); };
    container.querySelector("#tvGo").onclick = () => { searchQuery = container.querySelector("#tvQuery").value.trim(); refreshTravel(); };
    container.querySelector("#tvQuery").addEventListener("keydown", e => {
      if (e.key === "Enter"){ searchQuery = e.target.value.trim(); refreshTravel(); }
    });

    refreshTravel();
  }

  window.YNUStudios = Object.assign(window.YNUStudios || {}, {
    renderCampusKitStudio,
    renderTravelStudio,
  });
})();
