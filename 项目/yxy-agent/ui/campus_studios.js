/* ─────────────────────────────────────────────────────────────
   云小助 · 🎓 学业科研 · 💼 求职防骗 · 🌿 宿舍生活 三大工作站
   挂载到 window.YNUStudios
   ───────────────────────────────────────────────────────────── */
(function(){
  "use strict";

  const esc = s => String(s ?? "")
    .replace(/&/g,"&amp;").replace(/</g,"&lt;")
    .replace(/>/g,"&gt;").replace(/"/g,"&quot;");

  async function apiJson(url, opts){
    const res = await fetch(url, opts);
    if (!res.ok){
      let d = "";
      try { const j = await res.json(); d = j.detail || JSON.stringify(j); } catch(e){ d = await res.text(); }
      throw new Error("HTTP " + res.status + (d ? " · " + d : ""));
    }
    return await res.json();
  }

  function copyText(btn, text){
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).catch(()=>{});
    const prev = btn.textContent;
    btn.textContent = "已复制 ✓"; btn.disabled = true;
    setTimeout(()=>{ btn.textContent = prev; btn.disabled = false; }, 1400);
  }

  /* ═══════════════════════════════════════════════════════════
     1. 🎓 学业·绩点·期末复习与科研工作站
     ═══════════════════════════════════════════════════════════ */
  let studyMetaCache = null;

  async function renderStudyStudio(container, hooks){
    if (!studyMetaCache){
      try { studyMetaCache = await apiJson("/api/study/meta"); }
      catch(e){
        container.innerHTML = '<div class="studio-wrap study"><button class="feature-back" id="stBack">← 返回全部功能</button><div class="err">' + esc(e.message) + '</div></div>';
        container.querySelector("#stBack").onclick = hooks.onBack;
        return;
      }
    }
    const meta = studyMetaCache;
    let tab = "gpa";
    let courses = meta.sample_courses.map(x => ({...x}));
    let exams = meta.sample_exams.map(x => ({...x}));

    container.innerHTML =
      '<div class="studio-wrap study">' +
        '<button class="feature-back" id="stBack">← 返回全部功能</button>' +
        '<section class="studio-hero study">' +
          '<div><span class="studio-eyebrow">🎓 学业护航 · GPA 推算 · 期末排期 · 科研成长</span>' +
          '<h2>大学学业与期末冲刺全能工作站</h2>' +
          '<p>支持加权绩点与毕业目标反推、按距考天数与学分动态生成期末复习周（附 .ics 日历一键导出）、论文开题与答辩 Q&amp;A 筹备、以及保研/考研/秋招四轨路径雷达。</p></div>' +
          '<div class="studio-emblem">🎓</div>' +
        '</section>' +
        '<div class="studio-tabs" id="stTabs">' +
          '<button class="studio-tab active" data-t="gpa">📊 绩点计算与目标反推</button>' +
          '<button class="studio-tab" data-t="exam">📅 期末复习周排期 (.ics)</button>' +
          '<button class="studio-tab" data-t="paper">📝 论文与答辩破局</button>' +
          '<button class="studio-tab" data-t="path">🧭 保研/考研/就业路径</button>' +
        '</div>' +
        '<div id="stBody"></div>' +
      '</div>';

    container.querySelector("#stBack").onclick = hooks.onBack;
    const body = container.querySelector("#stBody");
    container.querySelectorAll("#stTabs .studio-tab").forEach(b => b.onclick = () => {
      container.querySelectorAll("#stTabs .studio-tab").forEach(x=>x.classList.remove("active"));
      b.classList.add("active"); tab = b.dataset.t; drawTab();
    });

    function drawTab(){
      if (tab === "gpa") drawGpa();
      else if (tab === "exam") drawExam();
      else if (tab === "paper") drawPaper();
      else drawPath();
    }

    function drawGpa(){
      const drawRows = () => {
        body.querySelector("#gpaRows").innerHTML = courses.map((c, i) =>
          '<div class="dyn-row">' +
            '<input class="st-input" data-ci="'+i+'" data-k="name" value="'+esc(c.name)+'" placeholder="课程名称" />' +
            '<input class="st-input" type="number" step="0.5" data-ci="'+i+'" data-k="credit" value="'+esc(c.credit)+'" placeholder="学分" />' +
            '<input class="st-input" type="number" step="1" max="100" data-ci="'+i+'" data-k="score" value="'+esc(c.score)+'" placeholder="百分制" />' +
            '<button class="st-btn sm" data-cdel="'+i+'">删</button>' +
          '</div>'
        ).join("");
        body.querySelectorAll("[data-ci]").forEach(inp => inp.oninput = () => {
          const i = Number(inp.dataset.ci), k = inp.dataset.k;
          courses[i][k] = k === "name" ? inp.value : Number(inp.value);
        });
        body.querySelectorAll("[data-cdel]").forEach(btn => btn.onclick = () => {
          courses.splice(Number(btn.dataset.cdel), 1); drawRows();
        });
      };

      body.innerHTML =
        '<div class="st-card"><h3>📊 多课程加权 GPA 测算 &amp; 毕业目标反推</h3>' +
          '<div style="display:grid;grid-template-columns:1.8fr .8fr .8fr auto;gap:8px;font-size:11.5px;color:var(--muted-foreground);margin-bottom:4px"><span>课程名称</span><span>学分</span><span>成绩(0-100)</span><span></span></div>' +
          '<div id="gpaRows"></div>' +
          '<div class="st-grid-2" style="margin-top:10px">' +
            '<div class="st-field"><label class="st-label">预期目标 4.0 GPA</label><input class="st-input" id="stTargetGpa" type="number" step="0.05" value="3.6" /></div>' +
            '<div class="st-field"><label class="st-label">剩余未修学分</label><input class="st-input" id="stRemCred" type="number" step="1" value="24" /></div>' +
          '</div>' +
          '<div class="st-btn-row">' +
            '<button class="st-btn sm" id="stAddCourse">+ 添加课程</button>' +
            '<button class="st-btn study-primary" id="stCalcGpa">计算绩点与提分杠杆</button>' +
          '</div>' +
        '</div>' +
        '<div id="stGpaOut"></div>';

      drawRows();
      body.querySelector("#stAddCourse").onclick = () => { courses.push({name:"选修课", credit:2.0, score:85}); drawRows(); };
      body.querySelector("#stCalcGpa").onclick = async () => {
        const out = body.querySelector("#stGpaOut");
        try {
          const r = await apiJson("/api/study/gpa", {
            method:"POST", headers:{"Content-Type":"application/json"},
            body: JSON.stringify({
              courses, target_gpa: Number(body.querySelector("#stTargetGpa").value || 3.7),
              remaining_credits: Number(body.querySelector("#stRemCred").value || 20),
            })
          });
          out.innerHTML =
            '<div class="st-grid-4" style="margin-bottom:14px">' +
              '<div class="kpi-chip"><b style="color:var(--study)">' + r.gpa_4 + '</b><span>加权 4.0 GPA</span></div>' +
              '<div class="kpi-chip"><b>' + r.weighted_score + '</b><span>加权百分制均分</span></div>' +
              '<div class="kpi-chip"><b>' + r.total_credits + ' 学分</b><span>累计有效学分</span></div>' +
              '<div class="kpi-chip"><b>' + r.required_remaining_gpa + '</b><span>剩余学分需均绩</span></div>' +
            '</div>' +
            '<div class="st-card"><h3>🎯 目标可行性与最高性价比提分课程</h3>' +
              '<p style="font-weight:600;margin:0 0 10px">' + esc(r.feasibility) + '</p>' +
              (r.leverage_suggestions.length ? r.leverage_suggestions.map(lv =>
                '<div class="sig-item"><b>' + esc(lv.name) + '（' + lv.credit + ' 学分 · 当前 ' + lv.current_score + ' 分）</b>' +
                '<span style="float:right;color:var(--study);font-weight:700">若冲至 ' + lv.simulated_score + ' 分 → 总绩点 +' + lv.gpa_gain + '</span></div>'
              ).join("") : "") +
              '<p class="st-muted" style="margin:8px 0 0;font-size:11px">' + esc(r.disclaimer) + '</p>' +
            '</div>';
        } catch(e){ out.innerHTML = '<div class="err">' + esc(e.message) + '</div>'; }
      };
    }

    function drawExam(){
      const drawExRows = () => {
        body.querySelector("#exRows").innerHTML = exams.map((x, i) =>
          '<div class="dyn-row exam">' +
            '<input class="st-input" data-ei="'+i+'" data-k="name" value="'+esc(x.name)+'" />' +
            '<input class="st-input" type="date" data-ei="'+i+'" data-k="exam_date" value="'+esc(x.exam_date)+'" />' +
            '<input class="st-input" type="number" step="0.5" data-ei="'+i+'" data-k="credit" value="'+esc(x.credit)+'" title="学分" />' +
            '<input class="st-input" type="number" min="1" max="5" data-ei="'+i+'" data-k="difficulty" value="'+esc(x.difficulty)+'" title="难度1-5" />' +
            '<input class="st-input" type="number" min="1" max="5" data-ei="'+i+'" data-k="mastery" value="'+esc(x.mastery)+'" title="掌握度1-5" />' +
            '<button class="st-btn sm" data-edel="'+i+'">删</button>' +
          '</div>'
        ).join("");
        body.querySelectorAll("[data-ei]").forEach(inp => inp.oninput = () => {
          const i = Number(inp.dataset.ei), k = inp.dataset.k;
          exams[i][k] = (k==="name" || k==="exam_date") ? inp.value : Number(inp.value);
        });
        body.querySelectorAll("[data-edel]").forEach(btn => btn.onclick = () => { exams.splice(Number(btn.dataset.edel),1); drawExRows(); });
      };

      body.innerHTML =
        '<div class="st-card"><h3>📅 期末备考智能排期 &amp; .ics 手机日历导入</h3>' +
          '<div style="display:grid;grid-template-columns:1.5fr 1.1fr .65fr .7fr .7fr auto;gap:8px;font-size:11px;color:var(--muted-foreground);margin-bottom:4px"><span>科目</span><span>考试日期</span><span>学分</span><span>难度(1-5)</span><span>掌握(1-5)</span><span></span></div>' +
          '<div id="exRows"></div>' +
          '<div class="st-grid-2" style="margin-top:10px">' +
            '<div class="st-field"><label class="st-label">每日净有效复习小时数</label><input class="st-input" id="exHours" type="number" min="1" max="14" value="5" /></div>' +
            '<div class="st-field"><label class="st-label">学习节律模式</label><select class="st-select" id="exMode"><option value="pomodoro">25+5 番茄钟抗拖延</option><option value="deep">整块深度学习模式</option></select></div>' +
          '</div>' +
          '<div class="st-btn-row"><button class="st-btn sm" id="exAdd">+ 添加科目</button><button class="st-btn study-primary" id="exGo">生成智能复习表与 .ics 日历</button></div>' +
        '</div><div id="exOut"></div>';

      drawExRows();
      body.querySelector("#exAdd").onclick = () => {
        const d = new Date(Date.now() + 8*86400000).toISOString().slice(0,10);
        exams.push({name:"专业课", exam_date:d, credit:3, difficulty:4, mastery:2}); drawExRows();
      };
      body.querySelector("#exGo").onclick = async () => {
        const out = body.querySelector("#exOut");
        try {
          const r = await apiJson("/api/study/exam-plan", {
            method:"POST", headers:{"Content-Type":"application/json"},
            body: JSON.stringify({ exams, daily_hours: Number(body.querySelector("#exHours").value||5), block_mode: body.querySelector("#exMode").value })
          });
          out.innerHTML =
            '<div class="st-card"><div style="display:flex;align-items:center;gap:10px"><h3 style="margin:0">📆 未来 ' + r.total_study_days + ' 天复习排班表</h3>' +
            '<button class="st-btn sm" id="exDlIcs" style="margin-left:auto">⬇️ 导出 .ics 导入系统日历</button></div>' +
            '<div style="max-height:360px;overflow-y:auto;margin-top:10px">' +
              r.schedule.slice(0,10).map(day =>
                '<div class="sig-item"><b>' + esc(day.date) + ' (' + esc(day.weekday) + ')</b>' +
                  day.blocks.map(b => '<div class="st-muted" style="margin-top:4px">• <b>' + esc(b.course) + '</b> [' + esc(b.pace) + ' · 距考' + b.days_to_exam + '天] — ' + esc(b.focus) + '</div>').join("") +
                '</div>'
              ).join("") +
            '</div></div>';
          out.querySelector("#exDlIcs").onclick = () => {
            const blob = new Blob([r.ics_content], {type:"text/calendar;charset=utf-8"});
            const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = "ynu_exam_plan.ics"; a.click();
          };
        } catch(e){ out.innerHTML = '<div class="err">' + esc(e.message) + '</div>'; }
      };
    }

    function drawPaper(){
      body.innerHTML =
        '<div class="st-card"><h3>📝 论文结构搭建 · 摘要公式 · 口语改学术 · 答辩拆弹</h3>' +
          '<div class="st-grid-3">' +
            '<div class="st-field"><label class="st-label">文稿类型</label><select class="st-select" id="ppType">' + meta.paper_types.map(x=>'<option>'+esc(x)+'</option>').join("") + '</select></div>' +
            '<div class="st-field"><label class="st-label">学科大类</label><select class="st-select" id="ppMajor">' + meta.majors.map(x=>'<option>'+esc(x)+'</option>').join("") + '</select></div>' +
            '<div class="st-field"><label class="st-label">所处阶段</label><select class="st-select" id="ppStage">' + meta.stages.map(x=>'<option>'+esc(x)+'</option>').join("") + '</select></div>' +
          '</div>' +
          '<div class="st-field"><label class="st-label">你的研究题目 / 报告主题</label><input class="st-input" id="ppTopic" value="校园智能问答系统的评测与鲁棒性验证研究" /></div>' +
          '<button class="st-btn study-primary" id="ppGo">生成骨架、摘要套版与高频答辩 Q&amp;A</button>' +
        '</div><div id="ppOut"></div>';

      body.querySelector("#ppGo").onclick = async () => {
        const out = body.querySelector("#ppOut");
        try {
          const r = await apiJson("/api/study/paper-kit", {
            method:"POST", headers:{"Content-Type":"application/json"},
            body: JSON.stringify({
              paper_type: body.querySelector("#ppType").value,
              major: body.querySelector("#ppMajor").value,
              stage: body.querySelector("#ppStage").value,
              topic: body.querySelector("#ppTopic").value.trim(),
            })
          });
          out.innerHTML =
            '<div class="st-grid-2">' +
              '<div class="st-card"><h3>📑 推荐章节大纲</h3><ul style="padding-left:18px;font-size:12.5px">' + r.outline.map(x=>'<li style="margin-bottom:6px">'+esc(x)+'</li>').join("") + '</ul></div>' +
              '<div class="st-card"><h3>✍️ 四句高分摘要套版</h3><div class="reply-text" style="white-space:pre-line">' + esc(r.abstract_template) + '</div><button class="st-btn sm" id="ppCopyAbs" style="margin-top:8px">📋 复制摘要骨架</button></div>' +
            '</div>' +
            '<div class="st-card"><h3>🎓 口语 → 学术书面语对照升级</h3>' + r.wording_upgrades.map(w => '<div class="sig-item"><div class="st-muted"><s>原话：' + esc(w.oral) + '</s></div><div><b>建议：</b>' + esc(w.academic) + '</div></div>').join("") + '</div>' +
            '<div class="st-card"><h3>🛡️ 答辩老师 5 大刁钻追问应对公式</h3>' + r.defense_qas.map(q => '<div class="sig-item"><b>Q：' + esc(q.q) + '</b><div class="st-muted">A 思路：' + esc(q.tip) + '</div></div>').join("") + '</div>';
          out.querySelector("#ppCopyAbs").onclick = e => copyText(e.target, r.abstract_template);
        } catch(e){ out.innerHTML = '<div class="err">' + esc(e.message) + '</div>'; }
      };
    }

    function drawPath(){
      body.innerHTML =
        '<div class="st-card"><h3>🧭 保研 / 考研 / 秋招实习 / 考公 四维适配评估</h3>' +
          '<div class="st-grid-2">' +
            '<div class="st-field"><label class="st-label">当前年级</label><select class="st-select" id="pwGrade">' + meta.grades.map(g=>'<option'+(g==="大三"?" selected":"")+'>'+esc(g)+'</option>').join("") + '</select></div>' +
            '<div class="st-field"><label class="st-label">当前专业前百分比排名 (%)</label><input class="st-input" id="pwRank" type="number" min="1" max="100" value="20" /></div>' +
            '<div class="st-field"><label class="st-label">英语等级</label><select class="st-select" id="pwEng">' + meta.english_levels.map(x=>'<option'+(x.includes("425")?" selected":"")+'>'+esc(x)+'</option>').join("") + '</select></div>' +
            '<div class="st-field"><label class="st-label">个人偏向</label><select class="st-select" id="pwPref">' + meta.preferences.map(x=>'<option>'+esc(x)+'</option>').join("") + '</select></div>' +
          '</div>' +
          '<label style="font-size:12.5px;display:flex;gap:6px;align-items:center;margin-bottom:10px"><input type="checkbox" id="pwRes" /> 已有省级以上竞赛或论文/核心开发项目经历</label>' +
          '<button class="st-btn study-primary" id="pwGo">测算最佳发展路径</button>' +
        '</div><div id="pwOut"></div>';

      body.querySelector("#pwGo").onclick = async () => {
        const out = body.querySelector("#pwOut");
        try {
          const r = await apiJson("/api/study/pathway", {
            method:"POST", headers:{"Content-Type":"application/json"},
            body: JSON.stringify({
              grade: body.querySelector("#pwGrade").value,
              rank_pct: Number(body.querySelector("#pwRank").value||25),
              english_level: body.querySelector("#pwEng").value,
              has_research: body.querySelector("#pwRes").checked,
              preference: body.querySelector("#pwPref").value,
            })
          });
          out.innerHTML =
            '<div class="st-card"><h3>🏆 第一顺位推荐：' + esc(r.top_recommendation) + '</h3>' +
              r.routes.map(rt => '<div class="sig-item"><div style="display:flex;justify-content:space-between"><b>' + esc(rt.name) + '</b><b style="color:var(--study)">适配度 ' + rt.score + '/100</b></div><div class="meter-bar"><div class="meter-fill" style="background:var(--study);width:'+rt.score+'%"></div></div><div class="st-muted" style="margin-top:6px">优势：'+esc(rt.pros)+'<br>风险：'+esc(rt.risks)+'<br><b>行动：</b>'+esc(rt.next_step)+'</div></div>').join("") +
            '</div>';
        } catch(e){ out.innerHTML = '<div class="err">' + esc(e.message) + '</div>'; }
      };
    }

    drawTab();
  }

  /* ═══════════════════════════════════════════════════════════
     2. 💼 求职·简历·面试与防骗工作站
     ═══════════════════════════════════════════════════════════ */
  let careerMetaCache = null;

  async function renderCareerStudio(container, hooks){
    if (!careerMetaCache){
      try { careerMetaCache = await apiJson("/api/career/meta"); }
      catch(e){
        container.innerHTML = '<div class="studio-wrap career"><button class="feature-back" id="crBack">← 返回全部功能</button><div class="err">' + esc(e.message) + '</div></div>';
        container.querySelector("#crBack").onclick = hooks.onBack; return;
      }
    }
    const meta = careerMetaCache;
    let tab = "resume";
    let selTrack = meta.tracks[0];

    container.innerHTML =
      '<div class="studio-wrap career">' +
        '<button class="feature-back" id="crBack">← 返回全部功能</button>' +
        '<section class="studio-hero career">' +
          '<div><span class="studio-eyebrow">💼 求职与社会安全 · STAR 重构 · 反诈护盾</span>' +
          '<h2>求职实习·简历面试·兼职防骗工作站</h2>' +
          '<p>用 HR 视角量化诊断简历 STAR 法则、模拟热门赛道面试打分、一键扫描培训贷/押金/刷单/租房高危诈骗话术，并提供导师套磁与请假等正式邮件模版。</p></div>' +
          '<div class="studio-emblem">💼</div>' +
        '</section>' +
        '<div class="studio-tabs" id="crTabs">' +
          '<button class="studio-tab active" data-t="resume">📄 简历 STAR 量化诊断</button>' +
          '<button class="studio-tab" data-t="interview">🎤 模拟面试与打分</button>' +
          '<button class="studio-tab" data-t="scam">🛡️ 兼职/实习/租房防骗安检</button>' +
          '<button class="studio-tab" data-t="email">✉️ 导师套磁 / 正式邮件生成器</button>' +
        '</div>' +
        '<div id="crBody"></div>' +
      '</div>';

    container.querySelector("#crBack").onclick = hooks.onBack;
    const body = container.querySelector("#crBody");
    container.querySelectorAll("#crTabs .studio-tab").forEach(b => b.onclick = () => {
      container.querySelectorAll("#crTabs .studio-tab").forEach(x=>x.classList.remove("active"));
      b.classList.add("active"); tab = b.dataset.t; drawTab();
    });

    function drawTab(){
      if (tab==="resume") drawResume();
      else if (tab==="interview") drawInterview();
      else if (tab==="scam") drawScam();
      else drawEmail();
    }

    function drawResume(){
      body.innerHTML =
        '<div class="st-card"><h3>📄 简历经历一条一句精修 (STAR + 量化)</h3>' +
          '<div class="st-field"><label class="st-label">目标赛道</label><div class="pill-group" id="crTracks">' +
            meta.tracks.map(t=>'<button class="pill-btn'+(t===selTrack?" active":"")+'" data-v="'+esc(t)+'">'+esc(t)+'</button>').join("") +
          '</div></div>' +
          '<div class="st-field"><label class="st-label">弱经历示例填充</label><div class="pill-group" id="crWeakBtns">' +
            meta.sample_weak_bullets.map((s,i)=>'<button class="pill-btn" data-wi="'+i+'">示例 '+(i+1)+'</button>').join("") +
          '</div></div>' +
          '<div class="st-field"><label class="st-label">粘贴你的原简历一条经历描述</label><textarea class="st-textarea" id="crBulletInp">' + esc(meta.sample_weak_bullets[0]) + '</textarea></div>' +
          '<button class="st-btn career-primary" id="crGoResume">开始诊断并生成 3 版 STAR 重写</button>' +
        '</div><div id="crResOut"></div>';

      body.querySelectorAll("#crTracks .pill-btn").forEach(b => b.onclick = () => {
        body.querySelectorAll("#crTracks .pill-btn").forEach(x=>x.classList.remove("active"));
        b.classList.add("active"); selTrack = b.dataset.v;
      });
      body.querySelectorAll("[data-wi]").forEach(b => b.onclick = () => {
        body.querySelector("#crBulletInp").value = meta.sample_weak_bullets[Number(b.dataset.wi)];
      });
      body.querySelector("#crGoResume").onclick = async () => {
        const out = body.querySelector("#crResOut");
        try {
          const r = await apiJson("/api/career/resume-diagnose", {
            method:"POST", headers:{"Content-Type":"application/json"},
            body: JSON.stringify({ raw_text: body.querySelector("#crBulletInp").value, track: selTrack })
          });
          out.innerHTML =
            '<div class="st-card"><h3>📈 综合含金量：' + r.score + ' / 100（' + esc(r.grade) + '）</h3>' +
              '<ul style="padding-left:18px;font-size:12.5px">' + r.issues.map(x=>'<li>'+esc(x)+'</li>').join("") + '</ul>' +
              '<p class="st-muted">推荐行业强动词：<b>' + esc(r.recommended_verbs.join(" / ")) + '</b></p>' +
              '<div class="st-grid-3">' + r.rewrites.map((rw, idx) => '<div class="reply-card" style="border-color:var(--career-border)"><b>' + esc(rw.style) + '</b><div class="reply-text">' + esc(rw.text) + '</div><button class="st-btn sm" data-rwi="'+idx+'">📋 复制重写版</button></div>').join("") + '</div>' +
            '</div>';
          out.querySelectorAll("[data-rwi]").forEach(cb => cb.onclick = () => copyText(cb, r.rewrites[Number(cb.dataset.rwi)].text));
        } catch(e){ out.innerHTML = '<div class="err">' + esc(e.message) + '</div>'; }
      };
    }

    function drawInterview(){
      body.innerHTML =
        '<div class="st-card"><h3>🎤 高频面试题实战演练与打分反馈</h3>' +
          '<div class="st-field"><label class="st-label">选择经典面试题</label><select class="st-select" id="ivSel">' +
            meta.interview_bank.map(q=>'<option value="'+esc(q.id)+'">['+esc(q.track)+'] '+esc(q.q)+'</option>').join("") +
          '</select></div>' +
          '<div class="st-field"><label class="st-label">输入你的回答草稿（建议按背景-难点-动作-结果写）</label><textarea class="st-textarea" id="ivAns" placeholder="写下你的回答思路…"></textarea></div>' +
          '<button class="st-btn career-primary" id="ivGo">评估面试回答得分与要点缺口</button>' +
        '</div><div id="ivOut"></div>';

      body.querySelector("#ivGo").onclick = async () => {
        const out = body.querySelector("#ivOut");
        try {
          const r = await apiJson("/api/career/mock-interview", {
            method:"POST", headers:{"Content-Type":"application/json"},
            body: JSON.stringify({ question_id: body.querySelector("#ivSel").value, answer_text: body.querySelector("#ivAns").value, track: selTrack })
          });
          out.innerHTML =
            '<div class="st-card"><h3>💯 回答评价：' + r.score + ' / 100 · ' + esc(r.level) + '</h3>' +
              '<div class="st-grid-2"><div><b>改进建议</b><ul style="padding-left:18px;font-size:12.5px">' + r.suggestions.map(s=>'<li>'+esc(s)+'</li>').join("") + '</ul></div>' +
              '<div><b>考官期待必含要点</b><ul style="padding-left:18px;font-size:12.5px">' + r.expected_key_points.map(k=>'<li>'+esc(k)+'</li>').join("") + '</ul></div></div>' +
            '</div>';
        } catch(e){ out.innerHTML = '<div class="err">' + esc(e.message) + '</div>'; }
      };
    }

    function drawScam(){
      body.innerHTML =
        '<div class="st-card"><h3>🛡️ 兼职 · 培训贷 · 付费内推 · 校外租房防骗红线安检</h3>' +
          '<div class="st-field"><label class="st-label">填入常见真实高危套路文案试测</label><div class="pill-group" id="scSamples">' +
            meta.sample_scams.map((s,i)=>'<button class="pill-btn" data-si="'+i+'">高危样本 '+(i+1)+'</button>').join("") +
          '</div></div>' +
          '<div class="st-field"><label class="st-label">粘贴对方发的兼职/招生/租房话术</label><textarea class="st-textarea" id="scTxt">' + esc(meta.sample_scams[0]) + '</textarea></div>' +
          '<button class="st-btn career-primary" id="scGo">立即运行反诈红线扫描</button>' +
        '</div><div id="scOut"></div>';

      body.querySelectorAll("[data-si]").forEach(b => b.onclick = () => { body.querySelector("#scTxt").value = meta.sample_scams[Number(b.dataset.si)]; });
      body.querySelector("#scGo").onclick = async () => {
        const out = body.querySelector("#scOut");
        try {
          const r = await apiJson("/api/career/scam-check", {
            method:"POST", headers:{"Content-Type":"application/json"},
            body: JSON.stringify({ text: body.querySelector("#scTxt").value })
          });
          out.innerHTML =
            '<div class="' + (r.verdict_color==="danger"?"redline-box":"st-card") + '"><b>🚨 风险等级：' + esc(r.risk_level) + '（风险分 ' + r.risk_score + ' / 100）</b>' +
              r.matched_alerts.map(a => '<div class="sig-item"><b>[' + esc(a.rule) + '] 命中：“' + esc(a.hit) + '”</b><div class="st-muted">' + esc(a.advice) + '</div></div>').join("") +
              '<ul style="padding-left:18px;font-size:12px;margin-top:8px">' + r.verification_checklist.map(x=>'<li>'+esc(x)+'</li>').join("") + '</ul>' +
            '</div>';
        } catch(e){ out.innerHTML = '<div class="err">' + esc(e.message) + '</div>'; }
      };
    }

    function drawEmail(){
      body.innerHTML =
        '<div class="st-card"><h3>✉️ 导师套磁 · 请假缓考 · 实习自荐 · 社团外联信生成器</h3>' +
          '<div class="st-grid-2">' +
            '<div class="st-field"><label class="st-label">邮件场景模板</label><select class="st-select" id="emTpl">' + meta.email_templates.map(x=>'<option>'+esc(x)+'</option>').join("") + '</select></div>' +
            '<div class="st-field"><label class="st-label">收件人称呼</label><input class="st-input" id="emRec" value="尊敬的王老师" /></div>' +
            '<div class="st-field"><label class="st-label">你的身份与署名</label><input class="st-input" id="emSnd" value="信息学院计算机2023级 陈同学" /></div>' +
            '<div class="st-field"><label class="st-label">核心事由 / 关注方向</label><input class="st-input" id="emPts" value="智能体评测与自然语言处理" /></div>' +
          '</div>' +
          '<button class="st-btn career-primary" id="emGo">生成得体中文字体模板并支持复制</button>' +
        '</div><div id="emOut"></div>';

      body.querySelector("#emGo").onclick = async () => {
        const out = body.querySelector("#emOut");
        try {
          const r = await apiJson("/api/career/email-gen", {
            method:"POST", headers:{"Content-Type":"application/json"},
            body: JSON.stringify({
              template_type: body.querySelector("#emTpl").value,
              recipient_name: body.querySelector("#emRec").value,
              sender_info: body.querySelector("#emSnd").value,
              key_points: body.querySelector("#emPts").value,
            })
          });
          out.innerHTML =
            '<div class="st-card"><div class="reply-text" style="margin-bottom:8px"><b>邮件主题：</b>' + esc(r.subject) + '</div>' +
              '<div class="reply-text" style="white-space:pre-line">' + esc(r.body) + '</div>' +
              '<div class="st-btn-row"><button class="st-btn sm" id="emCopy">📋 复制整封邮件</button><span class="st-muted">' + esc(r.tips) + '</span></div>' +
            '</div>';
          out.querySelector("#emCopy").onclick = e => copyText(e.target, "主题：" + r.subject + "\n\n" + r.body);
        } catch(e){ out.innerHTML = '<div class="err">' + esc(e.message) + '</div>'; }
      };
    }

    drawTab();
  }

  /* ═══════════════════════════════════════════════════════════
     3. 🌿 宿舍人际·情绪减压与校园生活百宝箱
     ═══════════════════════════════════════════════════════════ */
  let lifeMetaCache = null;

  async function renderLifeStudio(container, hooks){
    if (!lifeMetaCache){
      try { lifeMetaCache = await apiJson("/api/life/meta"); }
      catch(e){
        container.innerHTML = '<div class="studio-wrap life"><button class="feature-back" id="lfBack">← 返回全部功能</button><div class="err">' + esc(e.message) + '</div></div>';
        container.querySelector("#lfBack").onclick = hooks.onBack; return;
      }
    }
    const meta = lifeMetaCache;
    let tab = "dorm";
    let breathTimer = null;

    const stopBreath = () => { if (breathTimer){ clearInterval(breathTimer); breathTimer = null; } };

    container.innerHTML =
      '<div class="studio-wrap life">' +
        '<button class="feature-back" id="lfBack">← 返回全部功能</button>' +
        '<section class="studio-hero life">' +
          '<div><span class="studio-eyebrow">🌿 宿舍边界 · 消费体检 · 呼吸引导 · 云大盲盒</span>' +
          '<h2>宿舍人际与大学生活能量恢复站</h2>' +
          '<p>解决宿舍作息/卫生/空调等难开口的小尴尬、拆解月度生活费与“拿铁因子”、用 4-7-8 动态呼吸引导+CBT认知重构快速降压，还能给选择困难症摇出云大真实食堂与散步地标。</p></div>' +
          '<div class="studio-emblem">🌿</div>' +
        '</section>' +
        '<div class="studio-tabs" id="lfTabs">' +
          '<button class="studio-tab active" data-t="dorm">🛏️ 宿舍人际沟通 &amp; 公约</button>' +
          '<button class="studio-tab" data-t="budget">💰 月度生活费体检</button>' +
          '<button class="studio-tab" data-t="cbt">🌬️ 呼吸减压 &amp; CBT 重构</button>' +
          '<button class="studio-tab" data-t="wheel">🎲 吃什么 / 散步 / 自习轮盘</button>' +
        '</div>' +
        '<div id="lfBody"></div>' +
      '</div>';

    container.querySelector("#lfBack").onclick = () => { stopBreath(); hooks.onBack(); };
    const body = container.querySelector("#lfBody");
    container.querySelectorAll("#lfTabs .studio-tab").forEach(b => b.onclick = () => {
      stopBreath();
      container.querySelectorAll("#lfTabs .studio-tab").forEach(x=>x.classList.remove("active"));
      b.classList.add("active"); tab = b.dataset.t; drawTab();
    });

    function drawTab(){
      if (tab==="dorm") drawDorm();
      else if (tab==="budget") drawBudget();
      else if (tab==="cbt") drawCbt();
      else drawWheel();
    }

    function drawDorm(){
      body.innerHTML =
        '<div class="st-card"><h3>🛏️ 寝室痛点三阶话术 &amp;《寝室友好小公约》生成器</h3>' +
          '<div class="st-grid-3">' +
            '<div class="st-field"><label class="st-label">宿舍磨合场景</label><select class="st-select" id="dmScen">' + meta.dorm_scenarios.map(s=>'<option>'+esc(s)+'</option>').join("") + '</select></div>' +
            '<div class="st-field"><label class="st-label">严重程度</label><select class="st-select" id="dmSev">' + meta.severities.map(s=>'<option>'+esc(s)+'</option>').join("") + '</select></div>' +
            '<div class="st-field"><label class="st-label">对方沟通风格</label><input class="st-input" id="dmSty" value="平时关系还算正常" /></div>' +
          '</div>' +
          '<button class="st-btn life-primary" id="dmGo">生成沟通话术与宿舍公约</button>' +
        '</div><div id="dmOut"></div>';

      body.querySelector("#dmGo").onclick = async () => {
        const out = body.querySelector("#dmOut");
        try {
          const r = await apiJson("/api/life/dorm-coach", {
            method:"POST", headers:{"Content-Type":"application/json"},
            body: JSON.stringify({ scenario: body.querySelector("#dmScen").value, severity: body.querySelector("#dmSev").value, roommate_style: body.querySelector("#dmSty").value })
          });
          out.innerHTML =
            '<div class="st-card"><h3>💬 建议优先使用第 ' + r.recommended_tier + ' 档</h3><p class="st-muted">' + esc(r.golden_rule) + '</p>' +
              '<div class="st-grid-3">' + r.scripts.map((s,i) => '<div class="reply-card" style="border-color:var(--life-border)"><b>第 ' + s.tier + ' 档 · ' + esc(s.title) + '</b><div class="reply-text">' + esc(s.text) + '</div><button class="st-btn sm" data-dmc="'+i+'">📋 复制这句</button></div>').join("") + '</div>' +
              '<div class="reply-text" style="white-space:pre-line;margin-top:12px">' + esc(r.dorm_pact_template) + '</div>' +
              '<button class="st-btn sm" id="dmCopyPact" style="margin-top:8px">📋 复制完整寝室公约进寝室群</button>' +
            '</div>';
          out.querySelectorAll("[data-dmc]").forEach(cb => cb.onclick = () => copyText(cb, r.scripts[Number(cb.dataset.dmc)].text));
          out.querySelector("#dmCopyPact").onclick = e => copyText(e.target, r.dorm_pact_template);
        } catch(e){ out.innerHTML = '<div class="err">' + esc(e.message) + '</div>'; }
      };
    }

    function drawBudget(){
      body.innerHTML =
        '<div class="st-card"><h3>💰 大学生月度生活费健康体检</h3>' +
          '<div class="st-grid-4">' +
            '<div class="st-field"><label class="st-label">月生活费总额(元)</label><input class="st-input" id="bgTot" type="number" value="1500" /></div>' +
            '<div class="st-field"><label class="st-label">食堂正餐</label><input class="st-input" id="bgFood" type="number" value="650" /></div>' +
            '<div class="st-field"><label class="st-label">奶茶零食夜宵</label><input class="st-input" id="bgDrk" type="number" value="320" /></div>' +
            '<div class="st-field"><label class="st-label">社交约会娱乐</label><input class="st-input" id="bgSoc" type="number" value="250" /></div>' +
            '<div class="st-field"><label class="st-label">学习资料考证</label><input class="st-input" id="bgStu" type="number" value="120" /></div>' +
            '<div class="st-field"><label class="st-label">日用通讯网费</label><input class="st-input" id="bgDai" type="number" value="140" /></div>' +
            '<div class="st-field"><label class="st-label">强制应急储蓄</label><input class="st-input" id="bgSav" type="number" value="80" /></div>' +
          '</div>' +
          '<button class="st-btn life-primary" id="bgGo">诊断收支健康与学期储蓄潜力</button>' +
        '</div><div id="bgOut"></div>';

      body.querySelector("#bgGo").onclick = async () => {
        const out = body.querySelector("#bgOut");
        try {
          const r = await apiJson("/api/life/budget", {
            method:"POST", headers:{"Content-Type":"application/json"},
            body: JSON.stringify({
              monthly_total: Number(body.querySelector("#bgTot").value||1500),
              food: Number(body.querySelector("#bgFood").value||0),
              drinks_snacks: Number(body.querySelector("#bgDrk").value||0),
              social: Number(body.querySelector("#bgSoc").value||0),
              study: Number(body.querySelector("#bgStu").value||0),
              daily: Number(body.querySelector("#bgDai").value||0),
              savings: Number(body.querySelector("#bgSav").value||0),
            })
          });
          out.innerHTML =
            '<div class="st-card"><h3>💵 收支健康分：' + r.health_score + '/100 · 月结余 ' + r.remaining_gap + ' 元</h3>' +
              '<div class="st-grid-2">' +
                '<div>' + r.breakdown.map(b => '<div style="font-size:12px;margin-bottom:6px"><div style="display:flex;justify-content:space-between"><span>' + esc(b.name) + '</span><b>' + b.amount + ' 元 (' + b.pct + '%)</b></div><div class="meter-bar"><div class="meter-fill" style="background:var(--life);width:'+Math.min(100,b.pct)+'%"></div></div></div>').join("") + '</div>' +
                '<div>' + r.flags.map(f => '<div class="sig-item">' + esc(f) + '</div>').join("") + '<div class="st-muted" style="font-size:12px">' + r.campus_saving_tips.map(t=>'• '+esc(t)).join("<br>") + '</div></div>' +
              '</div>' +
            '</div>';
        } catch(e){ out.innerHTML = '<div class="err">' + esc(e.message) + '</div>'; }
      };
    }

    function drawCbt(){
      body.innerHTML =
        '<div class="st-grid-2">' +
          '<div class="st-card"><h3>🌬️ 生理快速降噪 · 动态呼吸引导</h3>' +
            '<div class="st-field"><select class="st-select" id="brMode">' + meta.breathing_patterns.map(p=>'<option value="'+esc(p.id)+'">'+esc(p.name)+'</option>').join("") + '</select></div>' +
            '<div class="breath-stage"><div class="breath-orb" id="brOrb">准备</div><div class="st-muted" id="brHint" style="text-align:center">点击开始跟随圆环呼吸引导（12 秒体验一轮）</div>' +
              '<div class="st-btn-row"><button class="st-btn life-primary" id="brStart">▶ 开始呼吸引导</button><button class="st-btn sm" id="brStop">■ 停止</button></div>' +
            '</div>' +
          '</div>' +
          '<div class="st-card"><h3>🧠 CBT 认知情绪解套工作表</h3>' +
            '<div class="st-field"><label class="st-label">主要压力来源</label><select class="st-select" id="cbtStr">' + meta.stressors.map(s=>'<option>'+esc(s)+'</option>').join("") + '</select></div>' +
            '<div class="st-field"><label class="st-label">现在脑海里不停钻牛角尖的想法</label><textarea class="st-textarea" id="cbtInp" placeholder="比如：这次期中没考好，感觉整个大学全完了，大家肯定都觉得我特笨…"></textarea></div>' +
            '<button class="st-btn life-primary" id="cbtGo">识别情绪陷阱并重构视角</button>' +
          '</div>' +
        '</div><div id="cbtOut"></div>';

      body.querySelector("#brStop").onclick = () => {
        stopBreath();
        const orb = body.querySelector("#brOrb");
        orb.className = "breath-orb"; orb.textContent = "已暂停";
      };
      body.querySelector("#brStart").onclick = () => {
        stopBreath();
        const pat = meta.breathing_patterns.find(p => p.id === body.querySelector("#brMode").value) || meta.breathing_patterns[0];
        const orb = body.querySelector("#brOrb"), hint = body.querySelector("#brHint");
        const phases = [
          {cls:"inhale", lbl:"吸气 " + pat.inhale + "s", sec: pat.inhale},
          {cls:"hold", lbl:"屏息 " + pat.hold + "s", sec: pat.hold},
          {cls:"exhale", lbl:"慢呼 " + pat.exhale + "s", sec: pat.exhale},
        ];
        let pi = 0, left = phases[0].sec;
        const tick = () => {
          orb.className = "breath-orb " + phases[pi].cls;
          orb.textContent = phases[pi].lbl.split(" ")[0] + " (" + left + ")";
          hint.textContent = pat.desc;
          left -= 1;
          if (left <= 0){ pi = (pi + 1) % phases.length; left = phases[pi].sec; }
        };
        tick();
        breathTimer = setInterval(tick, 1000);
      };

      body.querySelector("#cbtGo").onclick = async () => {
        const out = body.querySelector("#cbtOut");
        try {
          const r = await apiJson("/api/life/cbt-reframe", {
            method:"POST", headers:{"Content-Type":"application/json"},
            body: JSON.stringify({ negative_thought: body.querySelector("#cbtInp").value, stressor: body.querySelector("#cbtStr").value })
          });
          out.innerHTML =
            (r.distress_alert ? '<div class="redline-box"><b>🆘 暖心支援提示</b>' + esc(r.crisis_note) + '</div>' : '') +
            '<div class="st-card"><h3>🌱 认知失真解码 &amp; 接地微行动</h3>' +
              '<div class="st-grid-2"><div>' + r.distortions.map(d=>'<div class="sig-item"><b>' + esc(d.name) + '</b><div class="st-muted">' + esc(d.cue) + '</div></div>').join("") + '<div class="catch-box" style="border-left-color:var(--life);background:var(--life-soft)"><b>重构平衡视角：</b>' + esc(r.balanced_reframe) + '</div></div>' +
              '<div><b>5-4-3-2-1 感官接地退烧步骤</b><ul style="padding-left:18px;font-size:12.5px">' + r.grounding_54321.map(g=>'<li style="margin-bottom:6px">'+esc(g)+'</li>').join("") + '</ul></div></div>' +
            '</div>';
        } catch(e){ out.innerHTML = '<div class="err">' + esc(e.message) + '</div>'; }
      };
    }

    function drawWheel(){
      body.innerHTML =
        '<div class="st-card"><h3>🎲 选择困难症一键决策轮盘（呈贡 &amp; 东陆真实地标）</h3>' +
          '<div class="st-grid-2">' +
            '<div class="st-field"><label class="st-label">当前校区</label><select class="st-select" id="whCamp">' + meta.campuses.map(c=>'<option>'+esc(c)+'</option>').join("") + '</select></div>' +
            '<div class="st-field"><label class="st-label">决策类型</label><select class="st-select" id="whMode">' + meta.wheel_modes.map(m=>'<option>'+esc(m)+'</option>').join("") + '</select></div>' +
          '</div>' +
          '<div class="st-field"><label class="st-label">额外加入你的备选（每行一个，可选）</label><textarea class="st-textarea" id="whCustom" rows="2" placeholder="如：仕林街豆花米线"></textarea></div>' +
          '<button class="st-btn life-primary" id="whGo">🎲 帮我公平摇一个！</button>' +
        '</div><div id="whOut"></div>';

      body.querySelector("#whGo").onclick = async () => {
        const out = body.querySelector("#whOut");
        try {
          const custom_options = (body.querySelector("#whCustom").value || "").split("\n").map(x=>x.trim()).filter(Boolean);
          const r = await apiJson("/api/life/decision-wheel", {
            method:"POST", headers:{"Content-Type":"application/json"},
            body: JSON.stringify({ campus: body.querySelector("#whCamp").value, mode: body.querySelector("#whMode").value, custom_options })
          });
          const plats = Array.isArray(r.picked.platforms) ? r.picked.platforms : [];
          const extLinks = Array.isArray(r.picked.source_links) ? r.picked.source_links : [];
          out.innerHTML =
            '<div class="st-card" style="text-align:center;border-color:var(--life-border)">' +
              '<div style="font-size:12px;color:var(--life);font-weight:700">' + esc(r.campus) + ' · ' + esc(r.mode) + ' 命运抽取结果（共 ' + r.pool_size + ' 项候选）</div>' +
              '<h2 style="margin:8px 0;font-size:22px">🎉 ' + esc(r.picked.title) + '</h2>' +
              '<div class="sig-badge" style="margin-bottom:8px">' + esc(r.picked.tag) + '</div>' +
              (plats.length ? '<div style="margin-bottom:8px;display:flex;justify-content:center;gap:6px;flex-wrap:wrap">' + plats.map(p => '<span class="sig-badge" style="background:var(--life-soft);color:var(--life)">' + esc(p) + '</span>').join("") + '</div>' : '') +
              '<p class="st-muted" style="max-width:540px;margin:0 auto">' + esc(r.picked.note) + '<br><b>' + esc(r.nudge) + '</b></p>' +
              (r.picked.local_source_url
                ? '<div class="st-btn-row" style="justify-content:center;margin-top:12px">' +
                    '<a class="st-btn sm" style="text-decoration:none" href="' + esc(r.picked.local_source_url) + '" target="_blank" rel="noopener noreferrer">📖 查看原文与社媒出处 ↗</a>' +
                    (extLinks[0] ? '<a class="st-btn sm" style="text-decoration:none" href="' + esc(extLinks[0].url) + '" target="_blank" rel="noopener noreferrer">' + esc(extLinks[0].label) + '</a>' : '') +
                    '<button class="st-btn sm life-primary" id="whFoodRadar">🍜 打开云大美食雷达 →</button>' +
                  '</div>'
                : '') +
            '</div>';
          const whFood = out.querySelector("#whFoodRadar");
          if (whFood) whFood.onclick = () => hooks.onOpenFeature && hooks.onOpenFeature("food_hub");
        } catch(e){ out.innerHTML = '<div class="err">' + esc(e.message) + '</div>'; }
      };
    }

    drawTab();
  }

  window.YNUStudios = Object.assign(window.YNUStudios || {}, {
    renderStudyStudio,
    renderCareerStudio,
    renderLifeStudio,
  });
})();
