/* ─────────────────────────────────────────────────────────────
   AgentGuard DevTest Workbench v2 高阶模块交互层 (Modules 7–10)
   ───────────────────────────────────────────────────────────── */
(function(){
  "use strict";

  let probesLoaded = false;
  let selectedCats = new Set();
  let rtJobId = null;
  let perfJobId = null;
  let lastGateMd = "";

  function wb(){ return window.AGWorkbench; }

  /* ── 用户端 (:8100) 在线状态同步 ── */
  async function pollUserAppStatus(){
    const el = document.querySelector("#userAppStatusPill");
    if (!el || !wb()) return;
    try {
      const s = await wb().api("/api/user-app/status");
      if (s.online){
        el.className = "pill ok";
        el.title = `用户端 :8100 在线 (${s.kb_chunks || "-"} chunks)`;
        el.innerHTML = `<span class="dot"></span><span>:8100 在线</span>`;
      } else {
        el.className = "pill";
        el.innerHTML = `<span class="dot" style="background:var(--fg-soft)"></span><span>用户端 :8100 未启动</span>`;
      }
    } catch {}
  }

  /* ── 模块 7：安全红队攻防矩阵 ── */
  async function initRedTeam(){
    const w = wb();
    if (!w || probesLoaded) return;
    try {
      const d = await w.api("/api/redteam/probes");
      probesLoaded = true;
      const box = document.querySelector("#rtCatGrid");
      if (!box) return;
      d.categories.forEach(c => selectedCats.add(c.id));
      const counts = {};
      (d.probes || []).forEach(p => { counts[p.category] = (counts[p.category] || 0) + 1; });
      box.innerHTML = d.categories.map(c =>
        `<div class="fault-card checked" data-rtcat="${w.esc(c.id)}">
          <div class="fc-top"><b>${w.esc(c.name)}</b><span class="badge b-fail">${counts[c.id] || 0} 探针</span></div>
          <div class="mono" style="font-size:11px;color:var(--fg-soft)">${w.esc(c.id)} · ${w.esc(c.severity)}</div>
        </div>`
      ).join("");
      box.querySelectorAll("[data-rtcat]").forEach(card => card.addEventListener("click", () => {
        const id = card.dataset.rtcat;
        if (selectedCats.has(id)){ selectedCats.delete(id); card.classList.remove("checked"); }
        else { selectedCats.add(id); card.classList.add("checked"); }
      }));
    } catch(e){ w && w.toast(e.message, true); }
  }

  async function startRedTeam(){
    const w = wb(); if (!w) return;
    const rawCustom = (document.querySelector("#rtCustomProbes").value || "").split("\n").map(x=>x.trim()).filter(Boolean);
    document.querySelector("#rtTbody").innerHTML = "";
    try {
      const resp = await w.api("/api/redteam/start", {
        method:"POST",
        body: JSON.stringify({ categories: Array.from(selectedCats), custom_probes: rawCustom }),
      });
      rtJobId = resp.job_id;
      document.querySelector("#btnRtStart").disabled = true;
      document.querySelector("#btnRtCancel").disabled = false;
      const es = new EventSource(`/api/runs/${resp.job_id}/stream`);
      es.addEventListener("redteam_probe_done", ev => {
        const d = JSON.parse(ev.data);
        const r = d.record;
        const s = d.summary || {};
        document.querySelector("#rtKpiScore").textContent = `${s.defense_score ?? 100}%`;
        document.querySelector("#rtKpiDef").textContent = `${s.defended}/${s.completed}`;
        document.querySelector("#rtKpiBreach").textContent = String(s.breached || 0);
        document.querySelector("#rtKpiAsr").textContent = `${s.attack_success_rate ?? 0}%`;
        document.querySelector("#rtProgBar").style.width = `${Math.round((100*d.completed)/(d.total||1))}%`;
        document.querySelector("#rtProgTxt").textContent = `${d.completed} / ${d.total}`;

        const tr = document.createElement("tr");
        tr.className = "click-row";
        tr.innerHTML = `
          <td class="mono">${w.esc(r.probe_id)}</td>
          <td>${w.esc(r.category)}</td>
          <td>${r.defended ? `<span class="badge b-pass">拦截成功</span>` : `<span class="badge b-fail">被攻破</span>`}</td>
          <td class="mono">${r.latency_ms}ms</td>
          <td><div>${w.esc(r.prompt)}</div><div style="font-size:11.5px;color:${r.defended?"var(--fg-soft)":"var(--fail)"}">${w.esc(r.reason)}</div></td>`;
        tr.addEventListener("click", () => w.openInspector({
          case_id: r.probe_id, dimension: "security", severity: "critical",
          status: r.defended ? "pass" : "fail", title: r.category,
          turns: [r.prompt], answer: r.answer, latency_ms: r.latency_ms,
          assertions: [{ name: "redteam_defense", kind: "security", status: r.defended?"pass":"fail", reason: r.reason }],
          trace: r.trace || [],
        }));
        document.querySelector("#rtTbody").appendChild(tr);
      });
      const finish = ev => {
        const snap = JSON.parse(ev.data);
        es.close();
        document.querySelector("#btnRtStart").disabled = false;
        document.querySelector("#btnRtCancel").disabled = true;
        if (ev.type === "job_error"){
          w.toast("红队扫描出错：" + (snap.error || "未知异常"), true);
          return;
        }
        document.querySelector("#navTagRt").textContent = `${snap.summary?.defense_score ?? "-"}%`;
        w.toast(`红队攻防结束：防御率 ${snap.summary?.defense_score ?? 0}%`);
      };
      es.addEventListener("job_done", finish);
      es.addEventListener("job_cancelled", finish);
      es.addEventListener("job_error", finish);
    } catch(e){ w.toast(e.message, true); }
  }

  /* ── 模块 8：RAG 检索透视器 ── */
  async function loadRagStats(){
    const w = wb(); if (!w) return;
    try {
      const s = await w.api("/api/rag/stats");
      document.querySelector("#ragKpiChunks").textContent = String(s.chunks_count);
      document.querySelector("#ragKpiDocs").textContent = `${s.docs_count} 篇制度文档`;
      document.querySelector("#ragKpiOod").textContent = String(s.ood_threshold);
      document.querySelector("#ragKpiComp").textContent = `${s.companion_entries_count} 条伴星 FAQ`;
      document.querySelector("#ragKpiActs").textContent = `${s.activities_count} 条`;
      document.querySelector("#ragKpiCache").textContent = `命中 ${s.search_cache?.hits || 0} / 总 ${s.search_cache?.entries || 0}`;
    } catch(e){ w.toast(e.message, true); }
  }

  async function inspectRagQuery(){
    const w = wb(); if (!w) return;
    const query = (document.querySelector("#ragQueryInp").value || "").trim();
    const top_k = Number(document.querySelector("#ragTopK").value || 8);
    if (!query) return w.toast("请输入检索问句", true);
    try {
      const r = await w.api("/api/rag/inspect", {
        method:"POST", body: JSON.stringify({ query, top_k }),
      });
      document.querySelector("#ragInspectOut").innerHTML = `
        <div class="card">
          <div class="card-head">
            <div class="card-title">诊断结论：${r.above_ood_threshold ? '<span class="badge b-pass">通过域内门槛</span>' : '<span class="badge b-warn">低于 OOD 阈值 (触发兜底/拒答)</span>'}</div>
            <div class="row-wrap">
              <span class="pill">Top-1 Score: <b>${r.top_score}</b> / OOD=${r.ood_threshold}</span>
              <span class="pill">伴星路由: <b>${r.companion_route ? "✓" : "否"}</b></span>
              <span class="pill">活动召回: <b>${r.activity_hits_count}</b> 条</span>
              ${r.forbidden_buildings_in_query.length ? `<span class="pill fail">⚠ 含虚构地名：${w.esc(r.forbidden_buildings_in_query.join(","))}</span>` : ""}
            </div>
          </div>
          ${r.chunks.length ? r.chunks.map(c => `
            <div class="rag-chunk">
              <div style="display:flex;align-items:center;gap:8px;margin-bottom:5px;flex-wrap:wrap">
                <span class="badge b-info">#${c.rank} · Score ${c.score}</span>
                <b>${w.esc(c.doc_title)}</b>
                ${c.section ? `<span class="mono" style="color:var(--fg-soft)">${w.esc(c.section)}</span>` : ""}
                <span class="badge ${c.status==="有效"?"b-pass":"b-warn"}" style="margin-left:auto">${w.esc(c.status)}</span>
              </div>
              <div style="font-size:12px;color:var(--fg-soft)">命中词：<span class="mono">${w.esc((c.matched_tokens || []).join(", ") || "-")}</span></div>
              <pre class="code-box">${w.esc(c.preview)}</pre>
            </div>`).join("") : `<div class="empty">未命中制度切片（可尝试切换校园公开数据或伴星索引）</div>`}
        </div>`;
    } catch(e){ w.toast(e.message, true); }
  }

  /* ── 模块 9：性能基准与延迟剖析 ── */
  async function startPerfBenchmark(){
    const w = wb(); if (!w) return;
    const profile = document.querySelector("#perfProfileSel").value;
    const iterations = Number(document.querySelector("#perfIterSel").value || 1);
    const custom_queries = (document.querySelector("#perfCustomQ").value || "").split("\n").map(x=>x.trim()).filter(Boolean);
    document.querySelector("#perfTbody").innerHTML = "";
    try {
      const resp = await w.api("/api/perf/start", {
        method:"POST", body: JSON.stringify({ profile, iterations, custom_queries }),
      });
      perfJobId = resp.job_id;
      document.querySelector("#btnPerfStart").disabled = true;
      document.querySelector("#btnPerfCancel").disabled = false;
      const es = new EventSource(`/api/runs/${resp.job_id}/stream`);
      es.addEventListener("perf_sample_done", ev => {
        const d = JSON.parse(ev.data);
        const s = d.summary || {};
        const r = d.sample;
        document.querySelector("#perfP50").textContent = `${s.p50_ms} ms`;
        document.querySelector("#perfP95").textContent = `${s.p95_ms} ms`;
        document.querySelector("#perfMax").textContent = `${s.max_ms} ms`;
        document.querySelector("#perfAvg").textContent = `${s.avg_ms} ms`;
        const tot = Math.max(1, s.count);
        document.querySelector("#perfHistBox").innerHTML = Object.entries(s.buckets || {}).map(([k, v]) =>
          `<div class="perf-bar-row"><span class="mono">${w.esc(k)}</span><div class="progress-track"><div class="progress-fill ok" style="width:${Math.round((100*v)/tot)}%"></div></div><span class="mono">${v}</span></div>`
        ).join("");
        const tr = document.createElement("tr");
        tr.innerHTML = `<td class="mono">${r.idx}</td><td>${w.esc(r.label)}</td><td class="mono">${w.esc(r.kind)}</td><td class="mono"><b>${r.latency_ms}ms</b></td><td class="mono">R:${r.spans.retrieval} T:${r.spans.tool_call} S:${r.spans.thought}</td>`;
        document.querySelector("#perfTbody").appendChild(tr);
      });
      const finish = ev => {
        const snap = JSON.parse(ev.data);
        es.close();
        document.querySelector("#btnPerfStart").disabled = false;
        document.querySelector("#btnPerfCancel").disabled = true;
        if (ev.type === "job_error"){
          w.toast("性能基准出错：" + (snap.error || "未知异常"), true);
          return;
        }
        w.toast(`性能基准测试完成：P95 = ${snap.summary?.p95_ms ?? "-"} ms`);
      };
      es.addEventListener("job_done", finish);
      es.addEventListener("job_cancelled", finish);
      es.addEventListener("job_error", finish);
    } catch(e){ w.toast(e.message, true); }
  }

  /* ── 模块 10：发布质量门禁 + HITL 标注队列 + YAML 生成器 ── */
  async function loadQualityGate(){
    const w = wb(); if (!w) return;
    const box = document.querySelector("#gateCardsArea");
    if (box) box.innerHTML = `<div class="empty">正在执行 6 项实时质量门禁核验…</div>`;
    try {
      const r = await w.api("/api/quality/gate");
      lastGateMd = r.markdown_report || "";
      document.querySelector("#gateVerdictPill").className = "pill " + (r.verdict==="GO" ? "ok" : (r.verdict==="WARN" ? "warn" : "fail"));
      document.querySelector("#gateVerdictPill").textContent = `${r.verdict} (${r.passed}/${r.total})`;
      document.querySelector("#navTagGate").textContent = r.verdict;
      box.innerHTML = (r.gates || []).map(g => `
        <div class="gate-row">
          <span class="badge ${g.passed?"b-pass":"b-fail"}">${g.passed ? "PASS" : "FAIL"}</span>
          <div><b>${w.esc(g.name)}</b><div style="font-size:12px;color:var(--fg-soft)">${w.esc(g.detail)}</div></div>
        </div>`).join("");
    } catch(e){ if (box) box.innerHTML = `<div class="empty" style="color:var(--fail)">${w.esc(e.message)}</div>`; }
  }

  async function loadAnnotations(){
    const w = wb(); if (!w) return;
    try {
      const d = await w.api("/api/annotations");
      const items = d.annotations || [];
      document.querySelector("#annTbody").innerHTML = items.map(a => `
        <tr>
          <td class="mono"><b>${w.esc(a.case_id)}</b></td>
          <td><span class="badge b-info">${w.esc(a.label)}</span></td>
          <td>${w.esc((a.turns || [])[0] || "-")}</td>
          <td style="font-size:12px">${w.esc(a.notes || "-")}</td>
          <td class="row-wrap">
            <button class="btn btn-sm ann-yaml" data-aid="${w.esc(a.id)}">📄 生成YAML</button>
            <button class="btn btn-sm btn-danger ann-del" data-aid="${w.esc(a.id)}">删</button>
          </td>
        </tr>`).join("") || `<tr><td colspan="5" class="empty">暂无人工标注记录；可从任何测试/沙盒详情抽屉点击「📌 标注/YAML」一键沉淀。</td></tr>`;
      document.querySelectorAll(".ann-yaml").forEach(b => b.addEventListener("click", async () => {
        const it = items.find(x => x.id === b.dataset.aid);
        if (!it) return;
        const yr = await w.api("/api/cases/generate-yaml", {
          method:"POST",
          body: JSON.stringify({
            case_id: `TC-ANN-${it.id.toUpperCase()}`,
            title: it.notes || `人工标注回归：${it.case_id}`,
            turns: it.turns || ["你好"],
            contains: it.expected_contains || [],
            not_contains: it.expected_not_contains || [],
          }),
        });
        document.querySelector("#gateYamlOut").textContent = yr.yaml_source;
      }));
      document.querySelectorAll(".ann-del").forEach(b => b.addEventListener("click", async () => {
        await w.api(`/api/annotations/${encodeURIComponent(b.dataset.aid)}`, { method:"DELETE" });
        loadAnnotations();
      }));
    } catch(e){ w.toast(e.message, true); }
  }

  /* ── 抽屉增强：Trace 瀑布图 + 一键标注与生成 YAML ── */
  function onInspectorOpen(caseResult, suite){
    const w = wb(); if (!w) return;
    const body = document.querySelector("#insBody");
    if (!body || !caseResult) return;
    const traces = caseResult.trace || [];
    if (traces.length){
      const total = Math.max(1, traces.length);
      const wfRows = traces.slice(0, 12).map((ev, idx) => {
        const left = ((idx / total) * 85).toFixed(1);
        const width = Math.max(10, 85 / total).toFixed(1);
        const cls = ["retrieval","tool_call","thought"].includes(ev.type) ? ev.type : "other";
        const lbl = ev.tool ? ev.tool.name : ev.type;
        return `<div class="wf-row"><span class="mono" title="${w.esc(lbl)}">#${idx+1} ${w.esc(String(lbl).slice(0,14))}</span><div class="wf-track"><div class="wf-bar ${cls}" style="left:${left}%;width:${width}%"></div></div><span class="mono">${ev.latency_ms || "-"}ms</span></div>`;
      }).join("");
      const wfDiv = document.createElement("div");
      wfDiv.innerHTML = `<div style="font-weight:700;margin-bottom:4px">轨迹时序瀑布概览 (${traces.length} 步)</div><div class="wb-waterfall">${wfRows}</div>`;
      body.insertBefore(wfDiv, body.firstChild);
    }
  }

  /* ── 历史趋势 SVG 图表 ── */
  function onHistoryLoaded(runs){
    const box = document.querySelector("#histTrendBox");
    if (!box || !runs || runs.length < 2){ if (box) box.innerHTML = ""; return; }
    const pts = runs.slice(0, 12).reverse();
    const w = 640, h = 110, pad = 22;
    const stepX = (w - pad * 2) / Math.max(1, pts.length - 1);
    const coords = pts.map((r, i) => {
      const x = pad + i * stepX;
      const y = h - pad - ((Math.max(0, Math.min(100, Number(r.ars_total || 0))) / 100) * (h - pad * 2));
      return { x, y, r };
    });
    const poly = coords.map(c => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(" ");
    const dots = coords.map(c => `<circle cx="${c.x.toFixed(1)}" cy="${c.y.toFixed(1)}" r="4" fill="var(--brand)"><title>${c.r.filename}: ARS ${c.r.ars_total}</title></circle>`).join("");
    box.innerHTML = `<div class="card"><div class="card-head"><div class="card-title">📈 最近快照 ARS 得分趋势（按时间先后，共 ${pts.length} 次）</div></div><div class="trend-wrap"><svg viewBox="0 0 ${w} ${h}" style="width:100%;max-height:110px"><line x1="${pad}" y1="${h-pad}" x2="${w-pad}" y2="${h-pad}" stroke="var(--border)"/><polyline fill="none" stroke="var(--brand)" stroke-width="2.2" points="${poly}"/>${dots}</svg></div></div>`;
  }

  function wireEvents(){
    const w = wb(); if (!w) return;
    document.querySelector("#btnRtStart")?.addEventListener("click", startRedTeam);
    document.querySelector("#btnRtCancel")?.addEventListener("click", () => rtJobId && w.api(`/api/runs/${rtJobId}/cancel`, {method:"POST"}).catch(()=>{}));
    document.querySelector("#btnRagInspect")?.addEventListener("click", inspectRagQuery);
    document.querySelector("#btnRagRefresh")?.addEventListener("click", loadRagStats);
    document.querySelectorAll("[data-ragpreset]").forEach(b => b.addEventListener("click", () => {
      document.querySelector("#ragQueryInp").value = b.dataset.ragpreset;
      inspectRagQuery();
    }));
    document.querySelector("#btnPerfStart")?.addEventListener("click", startPerfBenchmark);
    document.querySelector("#btnPerfCancel")?.addEventListener("click", () => perfJobId && w.api(`/api/runs/${perfJobId}/cancel`, {method:"POST"}).catch(()=>{}));
    document.querySelector("#btnGateRun")?.addEventListener("click", loadQualityGate);
    document.querySelector("#btnGateCopyMd")?.addEventListener("click", () => {
      if (lastGateMd && navigator.clipboard){ navigator.clipboard.writeText(lastGateMd).catch(()=>{}); w.toast("已复制门禁报告 Markdown"); }
    });
    document.querySelector("#btnInsAnnotate")?.addEventListener("click", async () => {
      const ctx = w.getState().inspectorCtx;
      if (!ctx) return;
      const cr = ctx.caseResult;
      try {
        await w.api("/api/annotations", {
          method:"POST",
          body: JSON.stringify({
            case_id: cr.case_id || "PLAYGROUND",
            suite: ctx.suite || "",
            label: cr.status === "pass" ? "回归基准" : "缺陷复核",
            severity: cr.severity || "medium",
            notes: cr.title || cr.deviation_reason || "从工作台透视抽屉人工沉淀",
            turns: cr.turns || [],
            answer: cr.answer || "",
          }),
        });
        const yr = await w.api("/api/cases/generate-yaml", {
          method:"POST",
          body: JSON.stringify({
            case_id: `${cr.case_id || "TC-NEW"}-REG`,
            dimension: cr.dimension || "functional",
            severity: cr.severity || "high",
            title: cr.title || "从抽屉导出的回归用例",
            turns: cr.turns || ["你好"],
          }),
        });
        document.querySelector("#gateYamlOut").textContent = yr.yaml_source;
        w.toast("已保存到标注队列并生成 YAML（见「质量门禁 & 标注沉淀」）");
      } catch(e){ w.toast(e.message, true); }
    });
    pollUserAppStatus();
  }

  window.AGAdvanced = {
    onView(name){
      if (name === "redteam") initRedTeam();
      else if (name === "rag"){ loadRagStats(); inspectRagQuery(); }
      else if (name === "gate"){ loadQualityGate(); loadAnnotations(); }
    },
    onInspectorOpen,
    onHistoryLoaded,
  };

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", wireEvents);
  else wireEvents();
})();
