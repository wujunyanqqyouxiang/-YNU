/* ─────────────────────────────────────────────────────────────
   云小助 · 💘 恋爱专区 & 🔮 塔罗与玄学专区 模块化交互层
   暴露 window.YNUStudios = { renderLoveStudio, renderOracleStudio }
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
      catch(e){ detail = await res.text(); }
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
     1. 💘 恋爱专区 Studio
     ═══════════════════════════════════════════════════════════ */
  let loveMetaCache = null;

  async function renderLoveStudio(container, hooks){
    if (!loveMetaCache){
      try { loveMetaCache = await apiJson("/api/love/meta"); }
      catch(e){
        container.innerHTML = '<div class="studio-wrap love"><button class="feature-back" id="lvBack">← 返回全部功能</button>' +
          '<div class="err">恋爱专区初始化失败：' + esc(e.message) + '</div></div>';
        container.querySelector("#lvBack").onclick = hooks.onBack;
        return;
      }
    }
    const meta = loveMetaCache;
    let activeTab = "chat";
    let selStage = meta.stages[1]?.id || "日常升温";
    let selMood = meta.moods[2]?.id || "有点忐忑";
    let defCamp = "呈贡校区";
    try {
      const pf = JSON.parse(localStorage.getItem("ynu_profile_v1") || "{}") || {};
      if (pf.campus === "东陆校区" || pf.campus === "呈贡校区") defCamp = pf.campus;
    } catch(_e){}
    let selCampus = defCamp, selDateStage = "暧昧期升温", selBudget = "50-150元日常约会", selVibe = "文艺漫步", selSeason = "四季通用";
    let selTrigger = meta.conflict_triggers[0];
    let quizAnswers = Array(10).fill(3);

    container.innerHTML =
      '<div class="studio-wrap love">' +
        '<button class="feature-back" id="lvBack">← 返回全部功能</button>' +
        '<section class="studio-hero love">' +
          '<div>' +
            '<span class="studio-eyebrow">💘 恋爱专区 · 情绪优先 · 不卑不亢</span>' +
            '<h2>高情商沟通军师 &amp; 云大校园恋爱决策站</h2>' +
            '<p>结合 GitHub 高分开源恋爱军师（goutoujunshi / qingsheng-skill）与非暴力沟通、Gottman 四骑士模型：先安抚情绪、拆解事实与潜台词，再给出可复制的三阶回复；拒绝盲目跪舔，守住边界与尊严。</p>' +
          '</div>' +
          '<div class="studio-emblem">💘</div>' +
        '</section>' +
        '<div class="studio-tabs" id="lvTabs">' +
          '<button class="studio-tab active" data-t="chat">💬 高情商聊天军师</button>' +
          '<button class="studio-tab" data-t="date">🌿 云大约会规划</button>' +
          '<button class="studio-tab" data-t="nvc">🕊️ 吵架 / 冷战 NVC 改写</button>' +
          '<button class="studio-tab" data-t="quiz">🧭 依恋类型 &amp; 爱的语言</button>' +
          '<button class="studio-tab" data-t="ledger">📒 关系备忘录（仅存本地）</button>' +
        '</div>' +
        '<div id="lvBody"></div>' +
      '</div>';

    container.querySelector("#lvBack").onclick = hooks.onBack;
    const body = container.querySelector("#lvBody");
    container.querySelectorAll("#lvTabs .studio-tab").forEach(btn => {
      btn.onclick = () => {
        container.querySelectorAll("#lvTabs .studio-tab").forEach(x => x.classList.remove("active"));
        btn.classList.add("active");
        activeTab = btn.dataset.t;
        drawTab();
      };
    });

    function drawTab(){
      if (activeTab === "chat") renderChatAdvisor();
      else if (activeTab === "date") renderDatePlanner();
      else if (activeTab === "nvc") renderNvcRewriter();
      else if (activeTab === "quiz") renderQuizPanel();
      else renderLocalLedger();
    }

    function renderChatAdvisor(){
      body.innerHTML =
        '<div class="st-card">' +
          '<h3>💬 对话局势诊断与三阶回复生成</h3>' +
          '<div class="st-field"><label class="st-label">一键载入典型校园场景示例</label>' +
            '<div class="pill-group" id="lvPresets">' +
              meta.presets.map(p => '<button class="pill-btn" data-pid="' + esc(p.id) + '">' + esc(p.title) + '</button>').join("") +
            '</div></div>' +
          '<div class="st-grid-2">' +
            '<div class="st-field"><label class="st-label">当前关系阶段</label><div class="pill-group" id="lvStages">' +
              meta.stages.map(s => '<button class="pill-btn' + (s.id===selStage?" active":"") + '" data-v="' + esc(s.id) + '" title="' + esc(s.desc) + '">' + esc(s.label) + '</button>').join("") +
            '</div></div>' +
            '<div class="st-field"><label class="st-label">你此刻的情绪状态</label><div class="pill-group" id="lvMoods">' +
              meta.moods.map(m => '<button class="pill-btn' + (m.id===selMood?" active":"") + '" data-v="' + esc(m.id) + '">' + esc(m.label) + '</button>').join("") +
            '</div></div>' +
          '</div>' +
          '<div class="st-grid-3">' +
            '<div class="st-field"><label class="st-label">你的 MBTI（选填）</label><input class="st-input" id="lvMyMbti" placeholder="如 INFP" /></div>' +
            '<div class="st-field"><label class="st-label">TA 的 MBTI（选填）</label><input class="st-input" id="lvTaMbti" placeholder="如 ENTJ" /></div>' +
            '<div class="st-field"><label class="st-label">补充背景（选填）</label><input class="st-input" id="lvNote" placeholder="如 刚认识两周、准备考试" /></div>' +
          '</div>' +
          '<div class="st-field"><label class="st-label">粘贴微信聊天记录或描述现状</label>' +
            '<textarea class="st-textarea" id="lvChatInput" placeholder="示例：\n我：今天泽湖晚霞超好看！\nTA：刚在图书馆忙完汇报，有点累哈哈"></textarea></div>' +
          '<div class="st-btn-row">' +
            '<button class="st-btn love-primary" id="lvGoAnalyze">开始局势拆解与生成话术</button>' +
            '<label style="display:flex;align-items:center;gap:6px;font-size:12px;color:var(--muted-foreground)">' +
              '<input type="checkbox" id="lvUseLlm" /> 叠加 DeepSeek 补充视角（未配置 Key 时自动保持离线版）</label>' +
          '</div>' +
        '</div>' +
        '<div id="lvAnalyzeOut"></div>';

      body.querySelectorAll("#lvStages .pill-btn").forEach(b => b.onclick = () => {
        body.querySelectorAll("#lvStages .pill-btn").forEach(x=>x.classList.remove("active"));
        b.classList.add("active"); selStage = b.dataset.v;
      });
      body.querySelectorAll("#lvMoods .pill-btn").forEach(b => b.onclick = () => {
        body.querySelectorAll("#lvMoods .pill-btn").forEach(x=>x.classList.remove("active"));
        b.classList.add("active"); selMood = b.dataset.v;
      });
      body.querySelectorAll("#lvPresets .pill-btn").forEach(b => b.onclick = () => {
        const p = meta.presets.find(x => x.id === b.dataset.pid);
        if (!p) return;
        selStage = p.stage; selMood = p.mood;
        body.querySelectorAll("#lvStages .pill-btn").forEach(x=>x.classList.toggle("active", x.dataset.v === selStage));
        body.querySelectorAll("#lvMoods .pill-btn").forEach(x=>x.classList.toggle("active", x.dataset.v === selMood));
        body.querySelector("#lvChatInput").value = p.chat_text;
        body.querySelector("#lvNote").value = p.context_note || "";
      });

      body.querySelector("#lvGoAnalyze").onclick = async () => {
        const out = body.querySelector("#lvAnalyzeOut");
        const chat_text = body.querySelector("#lvChatInput").value.trim();
        if (!chat_text){ out.innerHTML = '<div class="err">请先填写一段聊天对话或选中上方示例。</div>'; return; }
        const btn = body.querySelector("#lvGoAnalyze");
        btn.disabled = true; btn.textContent = "正在拆解潜台词…";
        try {
          const r = await apiJson("/api/love/analyze", {
            method:"POST", headers:{"Content-Type":"application/json; charset=utf-8"},
            body: JSON.stringify({
              chat_text, stage: selStage, mood: selMood,
              my_mbti: body.querySelector("#lvMyMbti").value.trim(),
              target_mbti: body.querySelector("#lvTaMbti").value.trim(),
              context_note: body.querySelector("#lvNote").value.trim(),
              use_llm: body.querySelector("#lvUseLlm").checked,
            })
          });
          out.innerHTML =
            (r.redline_triggered ? '<div class="redline-box"><b>🚨 安全红线 / 边界止损拦截已生效</b>' + esc(r.redline_banner) + '</div>' : '') +
            '<div class="catch-box"><b>💗 军师先接住你的情绪：</b>' + esc(r.emotion_catch) + '</div>' +
            '<div class="st-grid-2">' +
              '<div class="st-card"><h3>🌡️ 互动温度与关系质量（RQI）</h3>' +
                '<div style="display:flex;justify-content:space-between;font-size:13px"><b>当前氛围温度：' + esc(r.temperature_score) + ' / 100</b><span style="color:var(--love);font-weight:700">' + esc(r.temperature_label) + '</span></div>' +
                '<div class="meter-bar"><div class="meter-fill" style="width:' + esc(r.temperature_score) + '%"></div></div>' +
                '<div class="st-grid-2" style="margin-top:12px;font-size:12px">' +
                  '<div>主动对等度：<b>' + esc(r.rqi.initiative_balance) + '%</b><div class="meter-bar"><div class="meter-fill" style="width:' + esc(r.rqi.initiative_balance) + '%"></div></div></div>' +
                  '<div>投入健康度：<b>' + esc(r.rqi.emotional_investment) + '%</b><div class="meter-bar"><div class="meter-fill" style="width:' + esc(r.rqi.emotional_investment) + '%"></div></div></div>' +
                  '<div>安全敬重度：<b>' + esc(r.rqi.safety_index) + '%</b><div class="meter-bar"><div class="meter-fill" style="width:' + esc(r.rqi.safety_index) + '%"></div></div></div>' +
                  '<div>边界清晰度：<b>' + esc(r.rqi.boundary_clarity) + '%</b><div class="meter-bar"><div class="meter-fill" style="width:' + esc(r.rqi.boundary_clarity) + '%"></div></div></div>' +
                '</div>' +
              '</div>' +
              '<div class="st-card"><h3>🔎 潜台词与信号解码</h3>' +
                r.signals.map(s =>
                  '<div class="sig-item"><div class="sig-head"><span class="sig-badge ' + esc(s.category) + '">' + esc(s.badge) + '</span><b>' + esc(s.title) + '</b><span style="margin-left:auto;font-size:11px;color:var(--muted-foreground)">' + esc(s.weight) + '</span></div>' +
                  '<div class="st-muted">' + esc(s.interpretation) + '</div></div>'
                ).join("") +
              '</div>' +
            '</div>' +
            '<div class="st-card"><h3>📋 客观事实 vs 主观脑补分离</h3><div class="st-grid-2">' +
              '<div><b style="font-size:12.5px">已观察到的事实</b><ul style="margin:6px 0 0;padding-left:18px;font-size:12.5px">' + r.facts.map(x => '<li>' + esc(x) + '</li>').join("") + '</ul></div>' +
              '<div><b style="font-size:12.5px">警惕大脑自动脑补</b><ul style="margin:6px 0 0;padding-left:18px;font-size:12.5px">' + r.assumptions_to_check.map(x => '<li>' + esc(x) + '</li>').join("") + '</ul></div>' +
            '</div>' + (r.mbti_hint ? '<p class="st-muted" style="margin:10px 0 0">🧠 <b>MBTI 微调参考：</b>' + esc(r.mbti_hint) + '</p>' : '') + '</div>' +
            '<div class="st-card"><h3>✨ 可直接复制的三阶高情商回复矩阵</h3><div class="st-grid-3">' +
              r.replies.map((rep, idx) =>
                '<div class="reply-card"><div class="reply-head"><span class="reply-tier">' + esc(rep.tier) + '</span><div><b style="font-size:13px">' + esc(rep.title) + '</b><div style="font-size:11px;color:var(--love)">' + esc(rep.style_tag) + '</div></div></div>' +
                  '<div class="reply-text" id="repTxt' + idx + '">' + esc(rep.text) + '</div>' +
                  '<div class="st-muted"><b>原理：</b>' + esc(rep.psychology_principle) + '<br><b>适用：</b>' + esc(rep.when_to_use) + '</div>' +
                  '<button class="st-btn sm" data-copy-idx="' + idx + '">📋 复制这一句</button>' +
                '</div>'
              ).join("") +
            '</div></div>' +
            '<div class="st-card"><h3>🧭 下一步行动与硬性止损边界</h3>' +
              '<ul style="margin:0 0 10px;padding-left:18px;font-size:12.8px">' + r.next_steps.map(x => '<li>' + esc(x) + '</li>').join("") + '</ul>' +
              '<div style="padding:10px 12px;border-radius:9px;background:var(--muted);font-size:12.5px;margin-bottom:8px"><b>⚖️ </b>' + esc(r.stop_loss_rule) + '</div>' +
              '<div class="st-muted">' + r.avoid_list.map(x => esc(x)).join(" ｜ ") + '</div>' +
              (r.llm_insight ? '<div style="margin-top:10px;padding:10px;border-radius:9px;background:var(--brand-soft);font-size:12.5px">' + esc(r.llm_insight) + '</div>' : '') +
              '<p class="st-muted" style="margin:8px 0 0;font-size:11px">' + esc(r.disclaimer) + '</p>' +
            '</div>';

          out.querySelectorAll("[data-copy-idx]").forEach(cbtn => {
            cbtn.onclick = () => copyText(cbtn, r.replies[Number(cbtn.dataset.copyIdx)].text);
          });
        } catch(e){
          out.innerHTML = '<div class="err">' + esc(e.message) + '</div>';
        } finally {
          btn.disabled = false; btn.textContent = "开始局势拆解与生成话术";
        }
      };
    }

    function renderDatePlanner(){
      const opt = meta.date_options;
      body.innerHTML =
        '<div class="st-card">' +
          '<h3>🌿 云南大学实景约会路线生成器</h3>' +
          '<p class="st-muted" style="margin:0 0 12px">仅采用呈贡（泽湖、银杏大道、格物楼外广场、天文台周边、仕林街）与东陆（会泽院、至公堂、东陆银杏道、翠湖公园、文化巷/文林街）等真实校园及周边地标。</p>' +
          '<div class="st-grid-2">' +
            '<div class="st-field"><label class="st-label">活动校区</label><div class="pill-group" data-dp="campus">' + opt.campuses.map(v => '<button class="pill-btn'+(v===selCampus?" active":"")+'" data-v="'+esc(v)+'">'+esc(v)+'</button>').join("") + '</div></div>' +
            '<div class="st-field"><label class="st-label">约会阶段</label><div class="pill-group" data-dp="stage">' + opt.stages.map(v => '<button class="pill-btn'+(v===selDateStage?" active":"")+'" data-v="'+esc(v)+'">'+esc(v)+'</button>').join("") + '</div></div>' +
            '<div class="st-field"><label class="st-label">预算区间</label><div class="pill-group" data-dp="budget">' + opt.budgets.map(v => '<button class="pill-btn'+(v===selBudget?" active":"")+'" data-v="'+esc(v)+'">'+esc(v)+'</button>').join("") + '</div></div>' +
            '<div class="st-field"><label class="st-label">约会调性</label><div class="pill-group" data-dp="vibe">' + opt.vibes.map(v => '<button class="pill-btn'+(v===selVibe?" active":"")+'" data-v="'+esc(v)+'">'+esc(v)+'</button>').join("") + '</div></div>' +
          '</div>' +
          '<div class="st-field"><label class="st-label">季节小贴士</label><div class="pill-group" data-dp="season">' + opt.seasons.map(v => '<button class="pill-btn'+(v===selSeason?" active":"")+'" data-v="'+esc(v)+'">'+esc(v)+'</button>').join("") + '</div></div>' +
          '<button class="st-btn love-primary" id="lvGenDate">生成实景路线与可复制微信邀约</button>' +
        '</div>' +
        '<div id="lvDateOut"></div>';

      body.querySelectorAll("[data-dp] .pill-btn").forEach(b => b.onclick = () => {
        const g = b.closest("[data-dp]");
        g.querySelectorAll(".pill-btn").forEach(x=>x.classList.remove("active"));
        b.classList.add("active");
        const k = g.dataset.dp;
        if (k==="campus") selCampus = b.dataset.v;
        else if (k==="stage") selDateStage = b.dataset.v;
        else if (k==="budget") selBudget = b.dataset.v;
        else if (k==="vibe") selVibe = b.dataset.v;
        else if (k==="season") selSeason = b.dataset.v;
      });

      body.querySelector("#lvGenDate").onclick = async () => {
        const out = body.querySelector("#lvDateOut");
        try {
          const d = await apiJson("/api/love/date-plan", {
            method:"POST", headers:{"Content-Type":"application/json; charset=utf-8"},
            body: JSON.stringify({ campus: selCampus, stage: selDateStage, budget: selBudget, vibe: selVibe, season: selSeason })
          });
          out.innerHTML =
            '<div class="st-card"><h3>📍 ' + esc(d.route_title) + ' <span style="margin-left:auto;font-size:12px;color:var(--love)">' + esc(d.campus) + ' · ' + esc(d.budget) + '</span></h3>' +
              '<div class="reply-text" style="margin:8px 0">' + esc(d.copyable_invite) + '</div>' +
              '<button class="st-btn sm" id="lvCopyInvite">📋 复制高情商约会邀约话术</button>' +
              '<div class="st-grid-3" style="margin-top:14px">' +
                d.timeline.map(t => '<div class="sig-item"><b>' + esc(t.slot) + ' · ' + esc(t.phase) + '</b><div style="color:var(--love);font-size:12px;margin:3px 0">' + esc(t.spot) + '</div><div class="st-muted">' + esc(t.detail) + '</div></div>').join("") +
              '</div>' +
              '<div class="st-grid-2" style="margin-top:10px">' +
                '<div><b style="font-size:12.5px">💬 现场冷场破冰话题</b><ul style="margin:6px 0 0;padding-left:18px;font-size:12.3px">' + d.icebreaker_topics.map(x => '<li>' + esc(x) + '</li>').join("") + '</ul></div>' +
                '<div><b style="font-size:12.5px">💰 预算拆解与避坑指南</b><ul style="margin:6px 0 0;padding-left:18px;font-size:12.3px">' + d.budget_breakdown.concat(d.pitfalls.slice(0,2)).map(x => '<li>' + esc(x) + '</li>').join("") + '</ul></div>' +
              '</div>' +
              '<p class="st-muted" style="margin:10px 0 0">🌧️ <b>雨天/起风备选方案：</b>' + esc(d.backup_rain_plan) + ' ｜ ' + esc(d.season_tip) + '</p>' +
            '</div>' +
            (Array.isArray(d.recommended_food) && d.recommended_food.length
              ? '<div class="st-card" style="border-color:var(--love-border)">' +
                  '<div style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;margin-bottom:8px">' +
                    '<h3 style="margin:0">🍜 顺路约会餐厅推荐（小红书 / 大众点评 / 美团口碑 · 可回原文）</h3>' +
                    '<button class="st-btn sm" id="lvJumpFood">去美食雷达筛选更多 →</button>' +
                  '</div>' +
                  '<div class="st-grid-3">' +
                    d.recommended_food.map(f =>
                      '<div class="sig-item">' +
                        '<div style="display:flex;justify-content:space-between;align-items:center;gap:6px"><b>' + esc(f.name) + '</b><span class="sig-badge">' + esc(f.source_platform) + ' · ¥' + esc(f.avg_price) + '</span></div>' +
                        '<div style="font-size:12px;color:var(--love);margin:4px 0">' + esc(f.area) + ' · 招牌：' + esc((f.signature_dishes||[]).join(' / ')) + '</div>' +
                        '<div class="st-muted" style="margin-bottom:7px">' + esc(f.date_reason) + '</div>' +
                        '<div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">' +
                          '<a class="st-btn sm" style="text-decoration:none" href="' + esc(f.local_source_url) + '" target="_blank" rel="noopener noreferrer">📖 查看社媒原文 ↗</a>' +
                          ((f.source_links && f.source_links[0]) ? '<a style="font-size:11.5px;color:var(--love);font-weight:700;text-decoration:none" href="' + esc(f.source_links[0].url) + '" target="_blank" rel="noopener noreferrer">原平台搜索 ↗</a>' : '') +
                        '</div>' +
                      '</div>'
                    ).join("") +
                  '</div>' +
                '</div>'
              : '');
          out.querySelector("#lvCopyInvite").onclick = e => copyText(e.target, d.copyable_invite);
          const jf = out.querySelector("#lvJumpFood");
          if (jf) jf.onclick = () => hooks.onOpenFeature && hooks.onOpenFeature("food_hub");
        } catch(e){ out.innerHTML = '<div class="err">' + esc(e.message) + '</div>'; }
      };
    }

    function renderNvcRewriter(){
      body.innerHTML =
        '<div class="st-card">' +
          '<h3>🕊️ 吵架 / 冷战 NVC 非暴力沟通翻译器</h3>' +
          '<p class="st-muted" style="margin:0 0 10px">把一时上头想发的抱怨/重话贴进来：自动扫描 Gottman「批评·轻蔑·防御·冷战」关系四骑士，并转化为不卑不亢、有边界且易收场的微信表达。</p>' +
          '<div class="st-field"><label class="st-label">触发矛盾类型</label><div class="pill-group" id="lvTriggers">' +
            meta.conflict_triggers.map(t => '<button class="pill-btn'+(t===selTrigger?" active":"")+'" data-v="'+esc(t)+'">'+esc(t)+'</button>').join("") +
          '</div></div>' +
          '<div class="st-field"><label class="st-label">你想发泄的原话（不用克制，先写出来）</label>' +
            '<textarea class="st-textarea" id="lvNvcRaw" placeholder="例如：你总是这样！每天打游戏打球都没见你回我一句，算了懒得跟你说！"></textarea></div>' +
          '<div class="st-btn-row">' +
            '<button class="st-btn love-primary" id="lvGoNvc">翻译成非暴力沟通与高情商微信版</button>' +
            '<button class="st-btn sm" id="lvNvcDemo">填入冲动原话示例</button>' +
          '</div>' +
        '</div>' +
        '<div id="lvNvcOut"></div>';

      body.querySelectorAll("#lvTriggers .pill-btn").forEach(b => b.onclick = () => {
        body.querySelectorAll("#lvTriggers .pill-btn").forEach(x=>x.classList.remove("active"));
        b.classList.add("active"); selTrigger = b.dataset.v;
      });
      body.querySelector("#lvNvcDemo").onclick = () => {
        body.querySelector("#lvNvcRaw").value = "你每次周末都临时变卦！从来不把我当回事，真无语，算了随便你吧！";
      };
      body.querySelector("#lvGoNvc").onclick = async () => {
        const out = body.querySelector("#lvNvcOut");
        const raw_complaint = body.querySelector("#lvNvcRaw").value.trim();
        if (!raw_complaint){ out.innerHTML = '<div class="err">请先输入一句想修改的话或点右侧示例。</div>'; return; }
        try {
          const r = await apiJson("/api/love/conflict-nvc", {
            method:"POST", headers:{"Content-Type":"application/json; charset=utf-8"},
            body: JSON.stringify({ raw_complaint, trigger_topic: selTrigger })
          });
          out.innerHTML =
            '<div class="st-card"><h3>⚡ Gottman 关系四骑士预警</h3><p class="st-muted">' + esc(r.horsemen_summary) + '</p>' +
              (r.horsemen_detected.length ? r.horsemen_detected.map(h => '<div class="sig-item"><div class="sig-head"><span class="sig-badge REDLINE">' + esc(h.risk) + '</span><b>' + esc(h.name) + '</b></div><div class="st-muted">' + esc(h.hit) + ' —— ' + esc(h.why) + '</div></div>').join("") : '') +
            '</div>' +
            '<div class="st-card"><h3>🕊️ NVC 四步拆解 &amp; 可复制微信版本</h3>' +
              '<div class="st-grid-2" style="margin-bottom:12px">' +
                '<div class="sig-item"><b>1. 客观观察</b><div class="st-muted">' + esc(r.nvc.observation) + '</div></div>' +
                '<div class="sig-item"><b>2. 真实感受</b><div class="st-muted">' + esc(r.nvc.feeling) + '</div></div>' +
                '<div class="sig-item"><b>3. 核心需要</b><div class="st-muted">' + esc(r.nvc.need) + '</div></div>' +
                '<div class="sig-item"><b>4. 具体请求</b><div class="st-muted">' + esc(r.nvc.request) + '</div></div>' +
              '</div>' +
              '<div class="reply-text">' + esc(r.wechat_short_version) + '</div>' +
              '<div class="st-btn-row"><button class="st-btn sm" id="lvCopyNvc">📋 复制这句发送</button><span class="st-muted">' + esc(r.do_not_say[0]) + '</span></div>' +
            '</div>';
          out.querySelector("#lvCopyNvc").onclick = e => copyText(e.target, r.wechat_short_version);
        } catch(e){ out.innerHTML = '<div class="err">' + esc(e.message) + '</div>'; }
      };
    }

    function renderQuizPanel(){
      body.innerHTML =
        '<div class="st-card">' +
          '<h3>🧭 依恋风格与五种爱的语言快速自测（10 题）</h3>' +
          '<p class="st-muted" style="margin:0 0 12px">1 分＝完全不符 / 无感，5 分＝非常符合 / 极其在意。</p>' +
          meta.quiz_questions.map((q, idx) =>
            '<div class="st-field" style="padding-bottom:10px;border-bottom:1px dashed var(--border)">' +
              '<label class="st-label">' + (idx + 1) + '. ' + esc(q.text) + '</label>' +
              '<div class="pill-group" data-qi="' + idx + '">' +
                [1,2,3,4,5].map(v => '<button class="pill-btn' + (quizAnswers[idx]===v?" active":"") + '" data-v="' + v + '">' + v + (v===1?" · "+q.labels[0]:(v===5?" · "+q.labels[1]:"")) + '</button>').join("") +
              '</div>' +
            '</div>'
          ).join("") +
          '<button class="st-btn love-primary" id="lvSubmitQuiz">生成我的亲密关系画像</button>' +
        '</div>' +
        '<div id="lvQuizOut"></div>';

      body.querySelectorAll("[data-qi] .pill-btn").forEach(b => b.onclick = () => {
        const g = b.closest("[data-qi]");
        g.querySelectorAll(".pill-btn").forEach(x=>x.classList.remove("active"));
        b.classList.add("active");
        quizAnswers[Number(g.dataset.qi)] = Number(b.dataset.v);
      });
      body.querySelector("#lvSubmitQuiz").onclick = async () => {
        const out = body.querySelector("#lvQuizOut");
        try {
          const r = await apiJson("/api/love/quiz", {
            method:"POST", headers:{"Content-Type":"application/json; charset=utf-8"},
            body: JSON.stringify({ answers: quizAnswers })
          });
          out.innerHTML =
            '<div class="st-grid-2">' +
              '<div class="st-card"><h3>💗 ' + esc(r.attachment_type) + '</h3>' +
                '<p class="st-muted">' + esc(r.attachment_desc) + '</p>' +
                '<div style="font-size:12px;margin-top:10px">安全感指数：<b>' + r.security_score + '%</b><div class="meter-bar"><div class="meter-fill" style="width:'+r.security_score+'%"></div></div></div>' +
                '<div style="font-size:12px;margin-top:8px">依恋焦虑倾向：<b>' + r.anxiety_score + '%</b><div class="meter-bar"><div class="meter-fill" style="width:'+r.anxiety_score+'%"></div></div></div>' +
                '<div style="font-size:12px;margin-top:8px">亲密回避倾向：<b>' + r.avoidance_score + '%</b><div class="meter-bar"><div class="meter-fill" style="width:'+r.avoidance_score+'%"></div></div></div>' +
                '<p class="st-muted" style="margin-top:10px">⚠️ <b>常见盲区：</b>' + esc(r.blind_spot) + '</p>' +
              '</div>' +
              '<div class="st-card"><h3>💎 主爱语：' + esc(r.primary_love_language) + '</h3>' +
                '<p class="st-muted">次要爱语：<b>' + esc(r.secondary_love_language) + '</b></p>' +
                r.language_breakdown.map(item =>
                  '<div style="font-size:12px;margin-top:7px"><div style="display:flex;justify-content:space-between"><span>' + esc(item.name) + '</span><b>' + item.score + '%</b></div><div class="meter-bar"><div class="meter-fill" style="width:' + item.score + '%"></div></div></div>'
                ).join("") +
                '<div class="catch-box" style="margin-top:12px;margin-bottom:0"><b>🎓 校园恋爱提示：</b>' + esc(r.campus_relationship_tip) + '</div>' +
              '</div>' +
            '</div>';
        } catch(e){ out.innerHTML = '<div class="err">' + esc(e.message) + '</div>'; }
      };
    }

    function renderLocalLedger(){
      const KEY = "ynu_love_ledger_v1";
      const load = () => { try { return JSON.parse(localStorage.getItem(KEY) || "[]"); } catch(e){ return []; } };
      const save = arr => localStorage.setItem(KEY, JSON.stringify(arr.slice(0, 30)));
      const draw = () => {
        const items = load();
        body.innerHTML =
          '<div class="st-card">' +
            '<h3>📒 关系档案与心跳手账（纯本地浏览器存储）</h3>' +
            '<p class="st-muted" style="margin:0 0 12px">🔒 所有心仪对象喜好、雷区与重要日子<b>仅存于你当前浏览器的 localStorage</b>，绝不会上传任何服务端或被测试采样读取。</p>' +
            '<div class="st-grid-3">' +
              '<div class="st-field"><label class="st-label">代号 / 昵称</label><input class="st-input" id="ldName" placeholder="如 泽湖偶遇的摄影系学妹" /></div>' +
              '<div class="st-field"><label class="st-label">TA 的喜好（饮品/食物/兴趣）</label><input class="st-input" id="ldLike" placeholder="如 半糖乌龙、胶片相机" /></div>' +
              '<div class="st-field"><label class="st-label">禁忌雷区 / 注意点</label><input class="st-input" id="ldAvoid" placeholder="如 讨厌迟到、对香菜过敏" /></div>' +
            '</div>' +
            '<div class="st-btn-row"><button class="st-btn love-primary" id="ldAdd">保存到本地备忘录</button><button class="st-btn sm" id="ldClear">清空全部本地档案</button></div>' +
          '</div>' +
          (items.length ? items.map((it, i) =>
            '<div class="st-card"><div style="display:flex;align-items:center;gap:8px"><b>💖 ' + esc(it.name) + '</b><span class="st-muted" style="margin-left:auto">' + esc(it.ts) + '</span><button class="st-btn sm" data-lddel="' + i + '">删除</button></div>' +
            '<p class="st-muted" style="margin:6px 0 0">✨ 喜好：' + esc(it.likes || "暂未记录") + '<br>⚠️ 避坑：' + esc(it.avoid || "暂未记录") + '</p></div>'
          ).join("") : '<div class="st-card"><div class="st-muted">还没有本地记录，添加一条 TA 的小偏好或禁忌吧～</div></div>');

        body.querySelector("#ldAdd").onclick = () => {
          const name = body.querySelector("#ldName").value.trim();
          if (!name) return;
          const list = load();
          list.unshift({
            name,
            likes: body.querySelector("#ldLike").value.trim(),
            avoid: body.querySelector("#ldAvoid").value.trim(),
            ts: new Date().toLocaleDateString(),
          });
          save(list); draw();
        };
        body.querySelector("#ldClear").onclick = () => { localStorage.removeItem(KEY); draw(); };
        body.querySelectorAll("[data-lddel]").forEach(b => b.onclick = () => {
          const list = load(); list.splice(Number(b.dataset.lddel), 1); save(list); draw();
        });
      };
      draw();
    }

    drawTab();
  }

  /* ═══════════════════════════════════════════════════════════
     2. 🔮 塔罗与玄学专区 Studio
     ═══════════════════════════════════════════════════════════ */
  let oracleMetaCache = null;

  async function renderOracleStudio(container, hooks){
    if (!oracleMetaCache){
      try { oracleMetaCache = await apiJson("/api/oracle/meta"); }
      catch(e){
        container.innerHTML = '<div class="studio-wrap oracle"><button class="feature-back" id="orBack">← 返回全部功能</button>' +
          '<div class="err">塔罗玄学专区初始化失败：' + esc(e.message) + '</div></div>';
        container.querySelector("#orBack").onclick = hooks.onBack;
        return;
      }
    }
    const meta = oracleMetaCache;
    let activeTab = "tarot";
    let selSpread = "three_time";
    let selTopic = "综合";
    let pickedSlots = [];

    const HIST_KEY = "ynu_oracle_history_v1";
    const pushOracleHist = rec => {
      try {
        const arr = JSON.parse(localStorage.getItem(HIST_KEY) || "[]");
        arr.unshift({ ...rec, ts: new Date().toLocaleTimeString().slice(0,5) });
        localStorage.setItem(HIST_KEY, JSON.stringify(arr.slice(0, 10)));
      } catch(e){}
    };

    container.innerHTML =
      '<div class="studio-wrap oracle">' +
        '<button class="feature-back" id="orBack">← 返回全部功能</button>' +
        '<section class="studio-hero oracle">' +
          '<div>' +
            '<span class="studio-eyebrow">🔮 塔罗与玄学专区 · 确定性排盘 · 心理觉察</span>' +
            '<h2>韦特塔罗 · 周易六十四卦 · 干支五行 · 赛博灵签</h2>' +
            '<p>灵感汲取自 GitHub 热门赛博玄学项目（YU-Oracle-Desktop / iching-server / milun / destiny-engine）：底层 78 张韦特塔罗、文王 64 卦与三枚铜钱、Julian Day 四柱历法全由纯 Python 精准推演，拒绝模型幻觉。</p>' +
          '</div>' +
          '<div class="studio-emblem">🔮</div>' +
        '</section>' +
        '<div class="studio-tabs" id="orTabs">' +
          '<button class="studio-tab active" data-t="tarot">🃏 韦特塔罗占卜（78张）</button>' +
          '<button class="studio-tab" data-t="iching">☯️ 周易六十四卦</button>' +
          '<button class="studio-tab" data-t="bazi">🌌 生辰五行 &amp; 今日黄历</button>' +
          '<button class="studio-tab" data-t="sticks">🎋 赛博灵签 · 答案之书</button>' +
          '<button class="studio-tab" data-t="ency">📖 78牌 / 64卦图鉴查阅</button>' +
        '</div>' +
        '<div id="orBody"></div>' +
      '</div>';

    container.querySelector("#orBack").onclick = hooks.onBack;
    const body = container.querySelector("#orBody");
    container.querySelectorAll("#orTabs .studio-tab").forEach(btn => {
      btn.onclick = () => {
        container.querySelectorAll("#orTabs .studio-tab").forEach(x=>x.classList.remove("active"));
        btn.classList.add("active");
        activeTab = btn.dataset.t;
        drawTab();
      };
    });

    function drawTab(){
      if (activeTab === "tarot") renderTarotPanel();
      else if (activeTab === "iching") renderIChingPanel();
      else if (activeTab === "bazi") renderBaziPanel();
      else if (activeTab === "ency") renderEncyclopedia();
      else renderSticksAndBook();
    }

    function renderTarotBackSvg(){
      return `<img src="/ui/tarot_cards/card-back.webp" alt="塔罗牌背" loading="eager" />`;
    }

    function renderTarotCardSvg(c){
      const cid = String(c.id || "major-00").replace(/[^a-zA-Z0-9_-]/g, "");
      return `<img src="/ui/tarot_cards/${cid}.webp" alt="${esc(c.full_name)} (${esc(c.name_en)})" loading="eager" />`;
    }

    function renderQuestionVerdictCard(v){
      if (!v) return "";
      const tone = v.tone || "mid";
      const icon = tone === "good" ? "🟢" : (tone === "warn" ? "🟠" : "🟡");
      return `<div class="oracle-verdict-card">
        <div class="oracle-verdict-head">
          <div class="oracle-verdict-q">🎯 所问议题直断：「${esc(v.question)}」</div>
          <span class="oracle-verdict-pill ${esc(tone)}">${icon} ${esc(v.stance)}（${esc(v.score)}%）</span>
        </div>
        <div class="meter-bar" style="margin:4px 0 8px"><div class="oracle-meter-fill" style="width:${esc(v.score)}%"></div></div>
        <div class="oracle-verdict-ans">${esc(v.direct_answer)}</div>
        <div class="oracle-verdict-foot">
          <span>📌 核心依据：<b>${esc(v.anchor_card)}</b></span>
          <span>💡 首选动作：<b>${esc(v.next_step)}</b></span>
        </div>
      </div>`;
    }

    function openTarotModal(c){
      const old = document.querySelector(".tarot-modal-mask");
      if (old) old.remove();
      const mask = document.createElement("div");
      mask.className = "tarot-modal-mask";
      mask.innerHTML =
        `<div class="tarot-modal-box">
          <button class="tarot-modal-close" aria-label="关闭">×</button>
          <div class="tarot-modal-card${c.orientation==="reversed"?" rev":""}">${renderTarotCardSvg(c)}</div>
          <div style="display:flex;flex-direction:column;gap:8px;justify-content:center">
            <div class="tarot-pos-strip"><span>牌位：${esc(c.position)}</span><span class="tarot-orient-tag${c.orientation==="reversed"?" rev":""}">${esc(c.element)}元素 · ${esc(c.orientation_label)}</span></div>
            <h3 style="margin:2px 0 0;font-size:20px">${esc(c.full_name)} <span style="font-size:13px;font-weight:500;color:var(--muted-foreground)">${esc(c.name_en)}</span></h3>
            <div style="display:flex;gap:6px;flex-wrap:wrap">${c.keywords.map(k => `<span class="sig-badge">${esc(k)}</span>`).join("")}</div>
            <p style="margin:4px 0;font-size:13.2px;line-height:1.7">${esc(c.meaning)}</p>
            ${c.topic_hint ? `<p class="st-muted" style="margin:0;font-size:12.5px">🎯 ${esc(c.topic_hint)}</p>` : ""}
            <div style="padding:10px 12px;border-radius:10px;background:var(--oracle-soft);color:var(--oracle);font-size:12.8px"><b>💡 落地行动：</b>${esc(c.advice)}</div>
          </div>
        </div>`;
      mask.onclick = e => { if (e.target === mask || e.target.classList.contains("tarot-modal-close")) mask.remove(); };
      document.body.appendChild(mask);
    }

    function renderTarotPanel(){
      pickedSlots = [];
      const curSpread = () => meta.spreads.find(s => s.id === selSpread) || meta.spreads[1];
      body.innerHTML =
        `<div class="st-card">
          <h3>🃏 默念你的问题，挑选牌阵与抽牌方式</h3>
          <div class="st-field"><label class="st-label">选择经典牌阵</label><div class="pill-group" id="orSpreads">${
            meta.spreads.map(s => `<button class="pill-btn${s.id===selSpread?" active":""}" data-s="${esc(s.id)}" title="${esc(s.desc)}">${esc(s.name)} (${s.count}张)</button>`).join("")
          }</div></div>
          <div class="st-grid-2">
            <div class="st-field"><label class="st-label">想聚焦的议题（选填）</label><input class="st-input" id="orTarotQ" placeholder="如：近期科研节奏/这段暧昧怎么推进？" /></div>
            <div class="st-field"><label class="st-label">议题焦点</label><div class="pill-group" id="orTopics">${
              meta.topics.map(t => `<button class="pill-btn${t===selTopic?" active":""}" data-t="${esc(t)}">${esc(t)}</button>`).join("")
            }</div></div>
          </div>
          <div class="st-btn-row" style="margin-bottom:12px">
            <label style="font-size:12px;display:flex;gap:5px;align-items:center"><input type="checkbox" id="orMinor" checked /> 启用完整 78 张（取消则仅用 22 大阿卡那）</label>
            <label style="font-size:12px;display:flex;gap:5px;align-items:center"><input type="checkbox" id="orRev" checked /> 允许逆位（卡面将真实倒置 180°）</label>
            <label style="font-size:12px;display:flex;gap:5px;align-items:center"><input type="checkbox" id="orTarotLlm" /> 叠加 DeepSeek 串联解牌</label>
          </div>
          <div class="st-label" id="orPickHint">凭直觉从下方 16 张盲盒牌背点选 ${curSpread().count} 张（已选 0/${curSpread().count}），或直接点下方“一键洗牌并揭晓卡面”：</div>
          <div class="tarot-fan" id="orFan">${
            Array.from({length:16}, (_, i) => `<div class="fan-slot" style="--i:${i}" data-slot="${i}"><span>#${i+1}</span></div>`).join("")
          }</div>
          <div class="st-btn-row" style="margin-top:12px">
            <button class="st-btn oracle-primary" id="orDrawGo">✨ 一键洗牌并揭晓卡面</button>
            <button class="st-btn sm" id="orResetPick">🔀 重洗牌背</button>
          </div>
        </div>
        <div id="orTarotOut"></div>`;

      const playShuffleAnim = () => new Promise(resolve => {
        const fan = body.querySelector("#orFan");
        if (!fan){ resolve(); return; }
        fan.classList.remove("shuffling");
        void fan.offsetWidth;
        fan.classList.add("shuffling");
        setTimeout(() => { fan.classList.remove("shuffling"); resolve(); }, 560);
      });

      const refreshHint = () => {
        const need = curSpread().count;
        body.querySelector("#orPickHint").textContent =
          "凭直觉从下方 16 张盲盒牌背点选 " + need + " 张（已选 " + pickedSlots.length + "/" + need + "），或直接点“一键洗牌并揭晓卡面”：";
      };
      body.querySelectorAll("#orSpreads .pill-btn").forEach(b => b.onclick = () => {
        body.querySelectorAll("#orSpreads .pill-btn").forEach(x=>x.classList.remove("active"));
        b.classList.add("active"); selSpread = b.dataset.s;
        pickedSlots = [];
        body.querySelectorAll("#orFan .fan-slot").forEach(x=>x.classList.remove("picked"));
        refreshHint();
      });
      body.querySelectorAll("#orTopics .pill-btn").forEach(b => b.onclick = () => {
        body.querySelectorAll("#orTopics .pill-btn").forEach(x=>x.classList.remove("active"));
        b.classList.add("active"); selTopic = b.dataset.t;
      });
      body.querySelectorAll("#orFan .fan-slot").forEach(slot => slot.onclick = () => {
        const idx = Number(slot.dataset.slot);
        const need = curSpread().count;
        if (pickedSlots.includes(idx)){
          pickedSlots = pickedSlots.filter(x => x !== idx);
          slot.classList.remove("picked");
        } else if (pickedSlots.length < need){
          pickedSlots.push(idx);
          slot.classList.add("picked");
        }
        refreshHint();
        if (pickedSlots.length === need) runTarotDraw();
      });
      body.querySelector("#orResetPick").onclick = async () => {
        pickedSlots = [];
        body.querySelectorAll("#orFan .fan-slot").forEach(x=>x.classList.remove("picked"));
        refreshHint();
        await playShuffleAnim();
      };
      body.querySelector("#orDrawGo").onclick = () => runTarotDraw();

      async function runTarotDraw(){
        const out = body.querySelector("#orTarotOut");
        out.innerHTML = `<div class="tarot-ritual-banner">✨ 正在洗牌并凝聚星轨能量，即将逐张发牌翻转卡面…</div>`;
        try {
          const [r] = await Promise.all([
            apiJson("/api/oracle/tarot/draw", {
              method:"POST", headers:{"Content-Type":"application/json; charset=utf-8"},
              body: JSON.stringify({
                spread_id: selSpread,
                question: body.querySelector("#orTarotQ").value.trim(),
                topic: selTopic,
                include_minor: body.querySelector("#orMinor").checked,
                allow_reversed: body.querySelector("#orRev").checked,
                picked_indices: pickedSlots.length ? pickedSlots : null,
                use_llm: body.querySelector("#orTarotLlm").checked,
              })
            }),
            playShuffleAnim()
          ]);
          const totalEl = r.cards.length || 1;
          const backSvg = renderTarotBackSvg();
          out.innerHTML =
            renderQuestionVerdictCard(r.question_verdict) +
            `<div class="st-card">
              <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap">
                <h3 style="margin:0">🃏 ${esc(r.spread.name)}（3D 翻牌揭示 · 点击卡面可翻转或放大赏析）</h3>
                <button class="st-btn sm" id="orFlipAll" style="margin-left:auto">✨ 全部翻开</button>
                <button class="st-btn sm" id="orCopyMd">📋 复制 Markdown 手账</button>
              </div>
              <div class="tarot-cards-grid">${
                r.cards.map((c, idx) =>
                  `<div class="tarot-result-col" style="--deal-i:${idx}">
                    <div class="tarot-pos-strip"><span>${idx+1}. ${esc(c.position)}</span><span class="tarot-orient-tag${c.orientation==="reversed"?" rev":""}">${esc(c.orientation_label)}</span></div>
                    <div class="tarot-flip-wrap${c.orientation==="reversed"?" reversed":""}" data-flip="${idx}">
                      <div class="tarot-flip-inner">
                        <div class="tarot-face tarot-back">${backSvg}
                          <div class="tarot-back-caption"><b>${esc(c.position)}</b><div style="font-size:10.5px;opacity:.85;margin-top:2px">点击翻转揭示卡面</div></div>
                        </div>
                        <div class="tarot-face tarot-front">
                          <div class="tarot-svg-stage">${renderTarotCardSvg(c)}<div class="tarot-foil"></div></div>
                          <button class="tarot-zoom-chip" type="button" data-zoom="${idx}">🔍 放大卡面</button>
                        </div>
                      </div>
                    </div>
                    <div class="tarot-info-card">
                      <div style="display:flex;align-items:baseline;justify-content:space-between;gap:6px"><b style="font-size:14.5px">${esc(c.full_name)}</b><span style="font-size:11px;color:var(--muted-foreground)">${esc(c.name_en)}</span></div>
                      <div style="display:flex;gap:4px;flex-wrap:wrap">${c.keywords.map(k => `<span class="sig-badge">${esc(k)}</span>`).join("")}</div>
                      <p class="st-muted" style="font-size:12px;margin:2px 0;line-height:1.58">${esc(c.meaning)}</p>
                      <div style="font-size:11.5px;border-top:1px dashed var(--border);padding-top:6px;margin-top:auto;color:var(--oracle)"><b>💡 行动：</b>${esc(c.advice)}</div>
                    </div>
                  </div>`
                ).join("")
              }</div>
            </div>
            <div class="st-grid-2">
              <div class="st-card"><h3>🌀 四元素能量与局势总评</h3>
                <div class="st-grid-2" style="margin-bottom:10px;font-size:12px">${
                  ["火","水","风","土"].map(el => {
                    const pct = Math.round(((r.element_balance[el] || 0) / totalEl) * 100);
                    return `<div>${el}元素：<b>${r.element_balance[el] || 0}</b><div class="meter-bar"><div class="oracle-meter-fill" style="width:${pct}%"></div></div></div>`;
                  }).join("")
                }</div>
                <p class="st-muted" style="margin:0">${esc(r.synthesis)}</p>
                ${r.llm_insight ? `<div style="margin-top:10px;padding:9px;border-radius:9px;background:var(--oracle-soft);font-size:12.5px">${esc(r.llm_insight)}</div>` : ""}
              </div>
              <div class="st-card"><h3>🚀 落地建议</h3>
                <ul style="margin:0;padding-left:18px;font-size:12.8px">${r.action_steps.map(x => `<li style="margin-bottom:6px">${esc(x)}</li>`).join("")}</ul>
                <p class="st-muted" style="margin:10px 0 0;font-size:11px">${esc(r.disclaimer)}<br>卡面图源：1909 Rider-Waite-Smith 经典韦特塔罗（Tarot Cards WebP Collection by Gearberry · CC BY 4.0）。</p>
              </div>
            </div>`;

          const flipWithAura = el => {
            const wasFlipped = el.classList.contains("flipped");
            el.classList.toggle("flipped");
            if (!wasFlipped){
              el.classList.remove("just-flipped");
              void el.offsetWidth;
              el.classList.add("just-flipped");
            }
          };
          out.querySelectorAll("[data-flip]").forEach(el => el.onclick = e => {
            if (e.target.closest("[data-zoom]")) return;
            flipWithAura(el);
          });
          out.querySelectorAll("[data-zoom]").forEach(btn => btn.onclick = e => {
            e.stopPropagation();
            const cardObj = r.cards[Number(btn.dataset.zoom)];
            if (cardObj) openTarotModal(cardObj);
          });
          out.querySelector("#orFlipAll").onclick = () => out.querySelectorAll("[data-flip]").forEach((el, i) => setTimeout(() => {
            if (!el.classList.contains("flipped")) flipWithAura(el);
          }, i * 160));
          out.querySelector("#orCopyMd").onclick = e => copyText(e.target, r.markdown_export);
          setTimeout(() => out.querySelectorAll("[data-flip]").forEach((el, i) => setTimeout(() => flipWithAura(el), i * 320)), 420);
          pushOracleHist({ kind: "塔罗", title: r.spread.name + " · " + r.cards.map(c=>c.name_zh).join("/") });
        } catch(e){ out.innerHTML = `<div class="err">${esc(e.message)}</div>`; }
      }
    }

    function renderIChingPanel(){
      let throwsArr = [];
      body.innerHTML =
        '<div class="st-card">' +
          '<h3>☯️ 周易六十四卦 · 传统三枚铜钱起卦（含本卦 / 之卦 / 互卦 / 综卦）</h3>' +
          '<div class="st-grid-2">' +
            '<div class="st-field"><label class="st-label">所问之事（选填）</label><input class="st-input" id="orYiQ" placeholder="如：科研方案该稳步推进还是换题？" /></div>' +
            '<div class="st-field"><label class="st-label">铜钱交互演卦（初爻自下而上至六爻）</label>' +
              '<div class="st-btn-row" style="margin-top:0"><button class="st-btn oracle-primary" id="orYiQuick">☯️ 一键六爻成卦</button><button class="st-btn" id="orYiStep">🪙 逐爻手摇铜钱 (<span id="orYaoIdx">0</span>/6)</button><button class="st-btn sm" id="orYiReset">重置</button></div>' +
            '</div>' +
          '</div>' +
          '<div class="coin-row" id="orCoins"><div class="coin">背</div><div class="coin">字</div><div class="coin">背</div></div>' +
          '<div class="st-muted" id="orStepLog" style="text-align:center">点击“逐爻手摇铜钱”逐层筑出六爻，或点击“一键六爻成卦”直接演卦。</div>' +
        '</div>' +
        '<div id="orYiOut"></div>';

      const drawBars = (hex, changingSet) => {
        const bits = String(hex.bits || "111111").split("");
        return '<div class="hexagram-box">' + bits.map((b, i) => {
          const lineNum = i + 1;
          const isChg = changingSet && changingSet.has(lineNum);
          const segs = b === "1" ? '<span class="yao-seg"></span>' : '<span class="yao-seg"></span><span class="yao-seg"></span>';
          const mark = isChg ? (b === "1" ? "○" : "×") : "";
          return '<div class="yao-row' + (isChg?" changing":"") + '"><span class="yao-num">' + lineNum + '爻</span><div class="yao-bar">' + segs + '</div><span class="yao-mark">' + mark + '</span></div>';
        }).join("") + '</div>';
      };

      const spinCoins = (vals) => {
        const cs = body.querySelectorAll("#orCoins .coin");
        cs.forEach((c, i) => {
          c.classList.remove("spinning");
          void c.offsetWidth;
          c.classList.add("spinning");
          c.textContent = vals ? vals[i] : (Math.random() > 0.5 ? "背" : "字");
        });
      };

      const finishCast = async (customThrows) => {
        const out = body.querySelector("#orYiOut");
        try {
          const r = await apiJson("/api/oracle/iching/cast", {
            method:"POST", headers:{"Content-Type":"application/json; charset=utf-8"},
            body: JSON.stringify({ question: body.querySelector("#orYiQ").value.trim(), topic: selTopic, throws: customThrows || null })
          });
          const chg = new Set(r.changing_lines || []);
          out.innerHTML =
            renderQuestionVerdictCard(r.question_verdict) +
            '<div class="st-card">' +
              '<div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap"><h3 style="margin:0">☯️ ' + esc(r.primary.symbol) + ' 第' + r.primary.number + '卦 · ' + esc(r.primary.full_name) + '</h3>' +
              '<button class="st-btn sm" id="orYiCopy" style="margin-left:auto">📋 复制卦象手账</button></div>' +
              '<div class="st-grid-2" style="margin-top:12px">' +
                '<div>' + drawBars(r.primary, chg) + '<p class="st-muted" style="margin-top:8px"><b>本卦卦辞：</b>' + esc(r.primary.judgement) + '<br><b>现代解读：</b>' + esc(r.primary.modern_meaning) + '</p></div>' +
                '<div>' +
                  (r.transformed ? drawBars(r.transformed, null) + '<p class="st-muted" style="margin-top:8px"><b>之卦（变卦）' + esc(r.transformed.symbol + ' ' + r.transformed.full_name) + '：</b>' + esc(r.transformed.modern_meaning) + '</p>' :
                    '<div class="sig-item"><b>六爻皆静 · 纯本卦格局</b><div class="st-muted">无动爻流变，可专注依循本卦建议推进。</div></div>') +
                  '<div class="sig-item" style="margin-top:8px"><b>🔍 互卦（过程暗线）：' + esc(r.nuclear.symbol + ' ' + r.nuclear.full_name) + '</b><div class="st-muted">' + esc(r.nuclear.modern_meaning) + '</div></div>' +
                  '<div class="sig-item"><b>🔄 ' + esc(r.inverted_kind) + '：' + esc(r.inverted.symbol + ' ' + r.inverted.full_name) + '</b><div class="st-muted">' + esc(r.inverted.advice) + '</div></div>' +
                '</div>' +
              '</div>' +
              '<div class="catch-box" style="border-left-color:var(--oracle);background:var(--oracle-soft);margin-top:10px;margin-bottom:0"><b>💡 白话断语：</b>' + esc(r.synthesis) + '</div>' +
            '</div>';
          out.querySelector("#orYiCopy").onclick = e => copyText(e.target, r.markdown_export);
          pushOracleHist({ kind: "周易", title: r.primary.symbol + " " + r.primary.full_name + (r.transformed ? " → " + r.transformed.full_name : "") });
        } catch(e){ out.innerHTML = '<div class="err">' + esc(e.message) + '</div>'; }
      };

      body.querySelector("#orYiQuick").onclick = () => {
        spinCoins(null);
        body.querySelector("#orStepLog").textContent = "已完成六爻摇钱演卦！";
        finishCast(null);
      };
      body.querySelector("#orYiStep").onclick = () => {
        if (throwsArr.length >= 6) return;
        const c = [0,1,2].map(() => (Math.random() > 0.5 ? 3 : 2));
        const val = c[0] + c[1] + c[2];
        throwsArr.push(val);
        spinCoins(c.map(x => x === 3 ? "背" : "字"));
        body.querySelector("#orYaoIdx").textContent = String(throwsArr.length);
        const label = {6:"老阴(×变阳)",7:"少阳(—)",8:"少阴(--)",9:"老阳(○变阴)"}[val];
        body.querySelector("#orStepLog").textContent = "已落第 " + throwsArr.length + " 爻：" + label + "（序列：" + throwsArr.join(" · ") + "）";
        if (throwsArr.length === 6) finishCast(throwsArr);
      };
      body.querySelector("#orYiReset").onclick = () => {
        throwsArr = [];
        body.querySelector("#orYaoIdx").textContent = "0";
        body.querySelector("#orStepLog").textContent = "已重置，可重新逐爻起卦。";
        body.querySelector("#orYiOut").innerHTML = "";
      };
    }

    function renderBaziPanel(){
      body.innerHTML =
        '<div class="st-card">' +
          '<h3>🌌 生辰干支排盘 · 五行分布 &amp; 今日校园黄历</h3>' +
          '<div class="st-grid-3">' +
            '<div class="st-field"><label class="st-label">出生公历日期</label><input class="st-input" type="date" id="orBzDate" value="2004-05-20" /></div>' +
            '<div class="st-field"><label class="st-label">出生时辰</label><select class="st-select" id="orBzHour">' +
              meta.hours.map(h => '<option value="'+h.value+'"'+(h.value===12?" selected":"")+'>'+esc(h.label)+'</option>').join("") +
            '</select></div>' +
            '<div class="st-field"><label class="st-label">参考视角</label><select class="st-select" id="orBzGender"><option value="保密">保密 / 通用</option><option value="男">男生视角</option><option value="女">女生视角</option></select></div>' +
          '</div>' +
          '<button class="st-btn oracle-primary" id="orBzGo">排定四柱八字与今日校园宜忌</button>' +
        '</div>' +
        '<div id="orBzOut"></div>';

      body.querySelector("#orBzGo").onclick = async () => {
        const out = body.querySelector("#orBzOut");
        try {
          const r = await apiJson("/api/oracle/bazi/analyze", {
            method:"POST", headers:{"Content-Type":"application/json; charset=utf-8"},
            body: JSON.stringify({
              birth_date: body.querySelector("#orBzDate").value,
              birth_hour: Number(body.querySelector("#orBzHour").value),
              gender: body.querySelector("#orBzGender").value,
            })
          });
          const pNames = [["year","年柱"],["month","月柱"],["day","日柱（日主）"],["hour","时柱"]];
          out.innerHTML =
            '<div class="st-card"><h3>🗓️ 四柱干支与纳音（生肖：' + esc(r.zodiac) + ' · ' + esc(r.western_zodiac) + '）</h3>' +
              '<div class="st-grid-4" style="margin-top:10px">' +
                pNames.map(([k, lbl]) => {
                  const p = r.pillars[k];
                  return '<div class="bazi-pillar"><div style="font-size:11.5px;color:var(--muted-foreground)">' + lbl + '</div><div class="bazi-ganzhi">' + esc(p.ganzhi) + '</div><div style="font-size:12px">' + esc(p.stem_element) + ' / ' + esc(p.branch_element) + '</div><div style="font-size:11px;color:var(--gold);margin-top:3px">' + esc(p.nayin) + '</div></div>';
                }).join("") +
              '</div>' +
            '</div>' +
            '<div class="st-grid-2">' +
              '<div class="st-card"><h3>⚖️ 五行原局分布 &amp; 日主特质</h3>' +
                '<p class="st-muted" style="margin:0 0 10px"><b>日主「' + esc(r.day_master.stem + r.day_master.element) + '」· ' + esc(r.day_master.title) + '：</b>' + esc(r.day_master.summary) + '</p>' +
                ["木","火","土","金","水"].map(el => {
                  const cnt = r.elements[el] || 0;
                  const pct = Math.min(100, Math.round((cnt / 8) * 100));
                  return '<div style="font-size:12px;margin-bottom:6px"><div style="display:flex;justify-content:space-between"><span>' + el + '</span><b>' + cnt + '</b></div><div class="meter-bar"><div class="oracle-meter-fill" style="width:' + pct + '%"></div></div></div>';
                }).join("") +
                '<p class="st-muted" style="margin:8px 0 0">' + esc(r.balance_advice) + '</p>' +
              '</div>' +
              '<div class="st-card"><h3>📜 今日校园流日黄历 · ' + esc(r.almanac.today_ganzhi) + '</h3>' +
                '<div class="sig-item"><b style="color:var(--success)">✅ 今日宜</b><ul style="margin:4px 0 0;padding-left:18px;font-size:12.5px">' + r.almanac.yi.map(x => '<li>' + esc(x) + '</li>').join("") + '</ul></div>' +
                '<div class="sig-item"><b style="color:var(--destructive)">⛔ 今日忌</b><ul style="margin:4px 0 0;padding-left:18px;font-size:12.5px">' + r.almanac.ji.map(x => '<li>' + esc(x) + '</li>').join("") + '</ul></div>' +
                '<div class="st-muted">🎨 幸运色：<b>' + esc(r.almanac.lucky_color) + '</b> ｜ 🔢 幸运数：<b>' + esc(r.almanac.lucky_numbers) + '</b></div>' +
                '<p class="st-muted" style="margin:8px 0 0;font-size:11px">' + esc(r.disclaimer) + '</p>' +
              '</div>' +
            '</div>';
        } catch(e){ out.innerHTML = '<div class="err">' + esc(e.message) + '</div>'; }
      };
    }

    function renderSticksAndBook(){
      const drawHist = () => {
        let hist = [];
        try { hist = JSON.parse(localStorage.getItem(HIST_KEY) || "[]"); } catch(e){}
        const hbox = body.querySelector("#orLocalHist");
        if (!hbox) return;
        hbox.innerHTML = hist.length ? hist.map(h => '<span class="pill-btn">' + esc(h.kind) + ' · ' + esc(h.title) + ' (' + esc(h.ts) + ')</span>').join("")
          : '<span class="st-muted">暂无本机占卜手账</span>';
      };

      body.innerHTML =
        '<div class="st-grid-2">' +
          '<div class="st-card"><h3>🎋 云大赛博灵签（32 支校园签文）</h3>' +
            '<input class="st-input" id="orStickQ" placeholder="心中默问的事（选填）" style="margin-bottom:10px" />' +
            '<button class="st-btn oracle-primary" id="orStickGo">摇一摇求签</button>' +
            '<div id="orStickOut" style="margin-top:12px"></div>' +
          '</div>' +
          '<div class="st-card"><h3>📖 答案之书（80 页自选 / 直觉翻页）</h3>' +
            '<input class="st-input" id="orBookQ" placeholder="输入困扰你的二选一或心动疑问…" style="margin-bottom:10px" />' +
            '<div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:10px;padding:8px 10px;border-radius:10px;background:var(--background);border:1px solid var(--border)">' +
              '<label style="font-size:12px;font-weight:700;color:var(--oracle)" for="orBookPageNum">自选页码 (1–80)：</label>' +
              '<input type="number" id="orBookPageNum" min="1" max="80" value="24" class="st-input" style="width:76px;padding:4px 8px;text-align:center;font-weight:700" />' +
              '<input type="range" id="orBookPageRange" min="1" max="80" value="24" style="flex:1;min-width:120px;accent-color:var(--oracle)" />' +
            '</div>' +
            '<div class="st-btn-row" style="margin-top:0">' +
              '<button class="st-btn oracle-primary" id="orBookGoPage">📖 翻开第 <span id="orBookBtnPg">24</span> 页</button>' +
              '<button class="st-btn" id="orBookGo">🎲 随机直觉翻一页</button>' +
            '</div>' +
            '<div id="orBookOut" style="margin-top:12px"></div>' +
          '</div>' +
        '</div>' +
        '<div class="st-card"><div style="display:flex;align-items:center"><h3>📔 最近本地占卜手账</h3><button class="st-btn sm" id="orClearHist" style="margin-left:auto">清空手账</button></div>' +
          '<div class="pill-group" id="orLocalHist"></div>' +
        '</div>';

      drawHist();
      body.querySelector("#orClearHist").onclick = () => { localStorage.removeItem(HIST_KEY); drawHist(); };

      body.querySelector("#orStickGo").onclick = async () => {
        const out = body.querySelector("#orStickOut");
        try {
          const r = await apiJson("/api/oracle/fortune/draw", {
            method:"POST", headers:{"Content-Type":"application/json; charset=utf-8"},
            body: JSON.stringify({ question: body.querySelector("#orStickQ").value.trim() })
          });
          out.innerHTML =
            '<div class="sig-item" style="border-color:var(--gold)">' +
              '<div class="sig-head"><span class="sig-badge" style="color:var(--gold);border-color:var(--gold)">' + esc(r.level) + '</span><b>' + esc(r.title) + '</b></div>' +
              '<p style="font-weight:600;margin:8px 0">' + esc(r.verse) + '</p>' +
              '<p class="st-muted" style="margin:0">' + esc(r.meaning) + '</p>' +
              '<p style="margin:8px 0 0;font-size:12px;color:var(--oracle)"><b>✨ 今日小行动：</b>' + esc(r.campus_action) + '</p>' +
            '</div>';
          pushOracleHist({ kind: "灵签", title: r.level + " · " + r.title });
          drawHist();
        } catch(e){ out.innerHTML = '<div class="err">' + esc(e.message) + '</div>'; }
      };

      const pgNumInput = body.querySelector("#orBookPageNum");
      const pgRange = body.querySelector("#orBookPageRange");
      const pgBtnSpan = body.querySelector("#orBookBtnPg");
      const syncPageVal = raw => {
        const v = Math.max(1, Math.min(80, parseInt(raw, 10) || 1));
        pgNumInput.value = String(v);
        pgRange.value = String(v);
        pgBtnSpan.textContent = String(v);
        return v;
      };
      pgNumInput.oninput = () => syncPageVal(pgNumInput.value);
      pgRange.oninput = () => syncPageVal(pgRange.value);

      const openBookPage = async (manualPage) => {
        const out = body.querySelector("#orBookOut");
        try {
          const payload = { question: body.querySelector("#orBookQ").value.trim() };
          if (manualPage !== null && manualPage !== undefined) payload.page_number = syncPageVal(manualPage);
          const r = await apiJson("/api/oracle/answer-book", {
            method:"POST", headers:{"Content-Type":"application/json; charset=utf-8"},
            body: JSON.stringify(payload)
          });
          if (r.page_number) syncPageVal(r.page_number);
          const curP = r.page_number || 1;
          const prevP = curP > 1 ? curP - 1 : 80;
          const nextP = curP < 80 ? curP + 1 : 1;
          out.innerHTML =
            '<div class="tarot-result-col" style="padding:18px;border-radius:14px;border:1.5px solid #e4bc69;background:var(--oracle-soft);text-align:center">' +
              (r.question ? '<div style="font-size:12px;color:var(--muted-foreground);margin-bottom:4px">所问：「' + esc(r.question) + '」</div>' : '') +
              '<div style="font-size:11.5px;font-weight:800;color:var(--gold);letter-spacing:1.2px">第 ' + esc(curP) + ' / ' + esc(r.total_pages || 80) + ' 页 · ' + esc(r.page) + ' · 答案之书</div>' +
              '<div style="font-size:17px;font-weight:800;margin:10px 0;line-height:1.55">「' + esc(r.answer) + '」</div>' +
              '<div class="st-muted" style="margin-bottom:10px">' + esc(r.sub) + '</div>' +
              '<div style="display:flex;justify-content:center;gap:8px;flex-wrap:wrap">' +
                '<button class="st-btn sm" id="orBookPrev">← 上一页 (第' + prevP + '页)</button>' +
                '<button class="st-btn sm" id="orBookNext">下一页 (第' + nextP + '页) →</button>' +
              '</div>' +
            '</div>';
          out.querySelector("#orBookPrev").onclick = () => openBookPage(prevP);
          out.querySelector("#orBookNext").onclick = () => openBookPage(nextP);
          pushOracleHist({ kind: "答案之书", title: "第" + curP + "页 · " + r.answer.slice(0,12) });
          drawHist();
        } catch(e){ out.innerHTML = '<div class="err">' + esc(e.message) + '</div>'; }
      };

      body.querySelector("#orBookGoPage").onclick = () => openBookPage(syncPageVal(pgNumInput.value));
      body.querySelector("#orBookGo").onclick = () => openBookPage(null);
    }

    function renderEncyclopedia(){
      let kind = "tarot";
      body.innerHTML =
        '<div class="st-card"><h3>📖 78 张韦特塔罗 &amp; 64 卦全量图鉴百科</h3>' +
          '<div class="st-btn-row" style="margin-bottom:10px">' +
            '<div class="pill-group" id="encKind"><button class="pill-btn active" data-ek="tarot">🃏 韦特塔罗全 78 张</button><button class="pill-btn" data-ek="iching">☯️ 周易完整 64 卦</button></div>' +
            '<input class="st-input" id="encSearch" placeholder="按牌名/卦名/关键词过滤（如：月亮、圣杯、谦）" style="max-width:300px" />' +
          '</div>' +
          '<div id="encCount" class="st-muted" style="margin-bottom:8px"></div>' +
          '<div class="ency-grid" id="encGrid"></div>' +
        '</div>';

      const loadEnc = async () => {
        const q = body.querySelector("#encSearch").value.trim();
        try {
          const r = await apiJson("/api/oracle/encyclopedia?kind=" + encodeURIComponent(kind) + "&q=" + encodeURIComponent(q));
          body.querySelector("#encCount").textContent = "共收录匹配 " + r.total + " 项";
          if (r.kind === "iching"){
            body.querySelector("#encGrid").innerHTML = r.items.map(h =>
              '<div class="ency-card"><b>' + esc(h.symbol) + ' 第' + h.number + '卦 · ' + esc(h.full_name) + '</b><div class="st-muted" style="margin-top:4px">' + esc(h.judgement) + '<br>' + esc(h.modern_meaning) + '</div></div>'
            ).join("");
          } else {
            body.querySelector("#encGrid").innerHTML = r.items.map(c =>
              '<div class="ency-card"><b>' + esc(c.symbol + " " + c.full_name) + ' <span class="sig-badge">' + esc(c.element) + '</span></b><div style="font-size:11px;color:var(--oracle);margin:3px 0">' + esc(c.up_kw.join(" · ")) + '</div><div class="st-muted">' + esc(c.up) + '</div></div>'
            ).join("");
          }
        } catch(e){ body.querySelector("#encGrid").innerHTML = '<div class="err">' + esc(e.message) + '</div>'; }
      };

      body.querySelectorAll("#encKind .pill-btn").forEach(b => b.onclick = () => {
        body.querySelectorAll("#encKind .pill-btn").forEach(x=>x.classList.remove("active"));
        b.classList.add("active"); kind = b.dataset.ek; loadEnc();
      });
      body.querySelector("#encSearch").oninput = loadEnc;
      loadEnc();
    }

    drawTab();
  }

  window.YNUStudios = Object.assign(window.YNUStudios || {}, { renderLoveStudio, renderOracleStudio });
})();
