/* ─────────────────────────────────────────────────────────────
   云小助 · 🎮 校园摸鱼小游戏厅（GitHub MIT 开源灵感三合一）
   1. 云大版 2048  (gabrielecirulli/2048 · MIT)
   2. 霓虹贪吃蛇   (JDStraughan/html5-snake & mazipan/mini-games · MIT)
   3. 经典扫雷     (zuramai/minesweeper-html5 & tvanas/html5-games · MIT)
   4. 摸鱼排行榜 & 每日挑战
   挂载到 window.YNUStudios.renderGamesStudio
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

  let gamesMetaCache = null;

  async function renderGamesStudio(container, hooks){
    if (!gamesMetaCache){
      try { gamesMetaCache = await apiJson("/api/games/meta"); }
      catch(e){
        container.innerHTML = '<div class="studio-wrap games"><button class="feature-back" id="gmBack">← 返回全部功能</button><div class="err">' + esc(e.message) + '</div></div>';
        container.querySelector("#gmBack").onclick = hooks.onBack;
        return;
      }
    }
    const meta = gamesMetaCache;
    let activeTab = "2048";
    let keyHandler = null;
    let snakeTimer = null;
    let msTimer = null;
    let reactTimer = null;
    let schulteTimer = null;

    const cleanup = () => {
      if (snakeTimer){ clearInterval(snakeTimer); snakeTimer = null; }
      if (msTimer){ clearInterval(msTimer); msTimer = null; }
      if (reactTimer){ clearTimeout(reactTimer); reactTimer = null; }
      if (schulteTimer){ clearInterval(schulteTimer); schulteTimer = null; }
      if (keyHandler){ window.removeEventListener("keydown", keyHandler); keyHandler = null; }
    };

    const setGlobalKeys = fn => {
      if (keyHandler){ window.removeEventListener("keydown", keyHandler); }
      keyHandler = e => {
        if (!document.body.contains(wrapEl)){ cleanup(); return; }
        const ae = document.activeElement;
        if (ae && /^(INPUT|TEXTAREA|SELECT)$/.test(ae.tagName)) return;
        fn(e);
      };
      window.addEventListener("keydown", keyHandler);
    };

    container.innerHTML =
      '<div class="studio-wrap games" id="gmWrap">' +
        '<button class="feature-back" id="gmBack">← 返回全部功能</button>' +
        '<section class="studio-hero games">' +
          '<div><span class="studio-eyebrow">🎮 GitHub MIT 开源灵感 · 课间 5 分钟纯本地脑力解压</span>' +
          '<h2>云小助 · 校园摸鱼小游戏厅</h2>' +
          '<p>精选 GitHub 经典开源小游戏复刻融合（2048 · 霓虹贪吃蛇 · 经典扫雷），零广告零外部脚本、适配手机与电脑端快捷键（在下方聊天框打字时自动让出方向键）。</p></div>' +
          '<div class="studio-emblem">🎮</div>' +
        '</section>' +
        '<div class="studio-tabs" id="gmTabs">' +
          '<button class="studio-tab active" data-t="2048">🔢 云大版 2048</button>' +
          '<button class="studio-tab" data-t="snake">🐍 霓虹贪吃蛇</button>' +
          '<button class="studio-tab" data-t="minesweeper">💣 经典扫雷</button>' +
          '<button class="studio-tab" data-t="tests">⚡ 脑力 &amp; 校情测试</button>' +
          '<button class="studio-tab" data-t="rank">🏆 摸鱼榜 &amp; GitHub 致谢</button>' +
        '</div>' +
        '<div id="gmBody"></div>' +
      '</div>';

    const wrapEl = container.querySelector("#gmWrap");
    const body = container.querySelector("#gmBody");
    container.querySelector("#gmBack").onclick = () => { cleanup(); hooks.onBack(); };
    container.querySelectorAll("#gmTabs .studio-tab").forEach(b => b.onclick = () => {
      cleanup();
      container.querySelectorAll("#gmTabs .studio-tab").forEach(x=>x.classList.remove("active"));
      b.classList.add("active"); activeTab = b.dataset.t; drawTab();
    });

    async function submitScoreInline(gameId, scoreVal, detailText, msgEl){
      const nickInp = body.querySelector("#gmNick");
      const nick = nickInp ? nickInp.value : "匿名云大同学";
      msgEl.textContent = "正在提交成绩…";
      try {
        const res = await apiJson("/api/games/score", {
          method:"POST", headers:{"Content-Type":"application/json"},
          body: JSON.stringify({ game_id: gameId, nickname: nick, score: Number(scoreVal || 0), detail: detailText })
        });
        msgEl.textContent = "✅ 已上榜！当前第 " + res.rank + " 名（" + res.entry.nickname + " · " + res.entry.score + " 分）";
      } catch(e){
        msgEl.textContent = "提交失败：" + e.message;
      }
    }

    function drawTab(){
      if (activeTab === "2048") draw2048();
      else if (activeTab === "snake") drawSnake();
      else if (activeTab === "minesweeper") drawMinesweeper();
      else if (activeTab === "tests") drawBrainTests();
      else drawRank();
    }

    /* ── 1. 云大版 2048 ── */
    function draw2048(){
      let skin = "ynu";
      let score = 0;
      let best = Number(localStorage.getItem("yxy_best_2048") || 0);
      let board = [[0,0,0,0],[0,0,0,0],[0,0,0,0],[0,0,0,0]];
      let undoStack = [];
      let touchStart = null;

      const cloneBoard = b => b.map(r => r.slice());
      const spawnTile = b => {
        const empties = [];
        for (let r=0; r<4; r++) for (let c=0; c<4; c++) if (b[r][c] === 0) empties.push([r,c]);
        if (!empties.length) return false;
        const [rr, cc] = empties[Math.floor(Math.random()*empties.length)];
        b[rr][cc] = Math.random() < 0.9 ? 2 : 4;
        return true;
      };
      const compressRow = row => {
        const nz = row.filter(v => v > 0);
        const out = []; let g = 0;
        for (let i=0; i<nz.length; i++){
          if (i+1 < nz.length && nz[i] === nz[i+1]){
            const nv = nz[i]*2; out.push(nv); g += nv; i++;
          } else out.push(nz[i]);
        }
        while (out.length < 4) out.push(0);
        return [out, g];
      };
      const canMove = b => {
        for (let r=0; r<4; r++) for (let c=0; c<4; c++){
          if (b[r][c] === 0) return true;
          if (r<3 && b[r][c]===b[r+1][c]) return true;
          if (c<3 && b[r][c]===b[r][c+1]) return true;
        }
        return false;
      };
      const maxTile = b => Math.max(...b.flat());

      const initGame = () => {
        board = [[0,0,0,0],[0,0,0,0],[0,0,0,0],[0,0,0,0]];
        score = 0; undoStack = [];
        spawnTile(board); spawnTile(board);
      };

      const stepMove = dir => {
        const prev = cloneBoard(board), prevScore = score;
        let next = cloneBoard(board), gained = 0;
        const slideLeft = mat => mat.map(row => {
          const [nr, g] = compressRow(row); gained += g; return nr;
        });
        if (dir === "left") next = slideLeft(next);
        else if (dir === "right") next = slideLeft(next.map(r=>r.slice().reverse())).map(r=>r.reverse());
        else if (dir === "up"){
          const t = [0,1,2,3].map(c => [0,1,2,3].map(r => next[r][c]));
          const sl = slideLeft(t);
          next = [0,1,2,3].map(r => [0,1,2,3].map(c => sl[c][r]));
        } else {
          const t = [0,1,2,3].map(c => [0,1,2,3].map(r => next[3-r][c]));
          const sl = slideLeft(t);
          next = [0,1,2,3].map(r => [0,1,2,3].map(c => sl[c][3-r]));
        }
        if (JSON.stringify(next) === JSON.stringify(prev)) return false;
        undoStack.push({board: prev, score: prevScore});
        if (undoStack.length > 15) undoStack.shift();
        board = next; score += gained;
        if (score > best){ best = score; localStorage.setItem("yxy_best_2048", String(best)); }
        spawnTile(board);
        renderBoard();
        return true;
      };

      initGame();
      body.innerHTML =
        '<div class="st-card">' +
          '<div class="game-hud">' +
            '<div class="game-stat-pair">' +
              '<div class="game-stat"><span>当前得分</span><b id="g20Score">0</b></div>' +
              '<div class="game-stat"><span>本地最高</span><b id="g20Best">' + best + '</b></div>' +
              '<div class="game-stat"><span>最高合成</span><b id="g20Max">早八</b></div>' +
            '</div>' +
            '<div class="st-btn-row" style="margin-top:0">' +
              '<button class="pill-btn active" id="g20SkinYnu">🎓 云大皮肤</button>' +
              '<button class="pill-btn" id="g20SkinNum">🔢 经典数字</button>' +
              '<button class="st-btn sm" id="g20Undo">↩ 撤销</button>' +
              '<button class="st-btn games-primary sm" id="g20New">↻ 新开局</button>' +
            '</div>' +
          '</div>' +
          '<div class="g2048-stage">' +
            '<div class="g2048-board" id="g20Board"></div>' +
            '<div id="g20Status" class="st-muted" style="text-align:center;margin-top:9px">方向键 / WASD 或滑动即可合并方块</div>' +
            '<div class="dpad-wrap"><div class="dpad-grid">' +
              '<span></span><button class="dpad-btn" data-dir="up" aria-label="上">↑</button><span></span>' +
              '<button class="dpad-btn" data-dir="left" aria-label="左">←</button>' +
              '<button class="dpad-btn" data-dir="down" aria-label="下">↓</button>' +
              '<button class="dpad-btn" data-dir="right" aria-label="右">→</button>' +
            '</div></div>' +
          '</div>' +
          '<div class="score-submit-bar">' +
            '<input class="st-input" id="gmNick" placeholder="你的校园昵称（如：泽湖散步客）" value="云大摸鱼选手" />' +
            '<button class="st-btn games-primary sm" id="g20Sub">🏆 提交到摸鱼榜</button>' +
            '<span class="st-muted" id="g20SubMsg"></span>' +
          '</div>' +
        '</div>';

      const boardEl = body.querySelector("#g20Board");
      const statusEl = body.querySelector("#g20Status");

      function renderBoard(){
        const mt = maxTile(board);
        const ynuLabel = meta.ynu_2048_skin[String(mt)] || String(mt);
        body.querySelector("#g20Score").textContent = String(score);
        body.querySelector("#g20Best").textContent = String(best);
        body.querySelector("#g20Max").textContent = skin === "ynu" ? ynuLabel : String(mt);

        boardEl.innerHTML = board.flat().map(val => {
          const cls = val === 0 ? "t0" : (val <= 2048 ? "t" + val : "tbig");
          const lbl = skin === "ynu" && val > 0 ? (meta.ynu_2048_skin[String(val)] || String(val)) : (val || "");
          const sub = skin === "ynu" && val > 0 ? '<span class="g-sub">' + val + '</span>' : "";
          return '<div class="g2048-tile ' + cls + '"><span class="g-main">' + esc(lbl) + '</span>' + sub + '</div>';
        }).join("");

        if (!canMove(board)){
          statusEl.innerHTML = '<b style="color:var(--destructive)">暂无可移动步数！可点「↩ 撤销」或提交成绩。</b>';
        } else if (mt >= 2048){
          statusEl.innerHTML = '<b style="color:var(--success)">🎉 恭喜合成 2048 · 云大传奇！可继续冲更高分。</b>';
        } else {
          statusEl.textContent = "方向键 / WASD 或滑动即可合并方块";
        }
      }

      renderBoard();
      body.querySelectorAll("[data-dir]").forEach(btn => btn.onclick = () => stepMove(btn.dataset.dir));
      body.querySelector("#g20New").onclick = () => { initGame(); renderBoard(); };
      body.querySelector("#g20Undo").onclick = () => {
        if (!undoStack.length) return;
        const last = undoStack.pop(); board = last.board; score = last.score; renderBoard();
      };
      body.querySelector("#g20SkinYnu").onclick = () => {
        skin = "ynu"; body.querySelector("#g20SkinYnu").classList.add("active");
        body.querySelector("#g20SkinNum").classList.remove("active"); renderBoard();
      };
      body.querySelector("#g20SkinNum").onclick = () => {
        skin = "num"; body.querySelector("#g20SkinNum").classList.add("active");
        body.querySelector("#g20SkinYnu").classList.remove("active"); renderBoard();
      };
      body.querySelector("#g20Sub").onclick = () => {
        const mt = maxTile(board);
        const det = "合出 " + (meta.ynu_2048_skin[String(mt)] || mt) + "(" + mt + ")";
        submitScoreInline("2048", score, det, body.querySelector("#g20SubMsg"));
      };

      boardEl.addEventListener("touchstart", e => {
        if (e.touches.length) touchStart = [e.touches[0].clientX, e.touches[0].clientY];
      }, {passive:true});
      boardEl.addEventListener("touchend", e => {
        if (!touchStart || !e.changedTouches.length) return;
        const dx = e.changedTouches[0].clientX - touchStart[0];
        const dy = e.changedTouches[0].clientY - touchStart[1];
        touchStart = null;
        if (Math.max(Math.abs(dx), Math.abs(dy)) < 24) return;
        stepMove(Math.abs(dx) > Math.abs(dy) ? (dx > 0 ? "right" : "left") : (dy > 0 ? "down" : "up"));
      }, {passive:true});

      setGlobalKeys(e => {
        const km = {
          ArrowLeft:"left", a:"left", A:"left",
          ArrowRight:"right", d:"right", D:"right",
          ArrowUp:"up", w:"up", W:"up",
          ArrowDown:"down", s:"down", S:"down",
        };
        if (km[e.key]){ e.preventDefault(); stepMove(km[e.key]); }
      });
    }

    /* ── 2. 霓虹贪吃蛇 ── */
    function drawSnake(){
      const GRID = 18, CELL = 20;
      let speedMs = 105;
      let wrapWalls = false;
      let snake = [{x:9,y:9},{x:8,y:9},{x:7,y:9}];
      let dir = {x:1,y:0};
      let dirQueue = [];
      let food = {x:14,y:9,gold:false};
      let normalEaten = 0;
      let score = 0;
      let best = Number(localStorage.getItem("yxy_best_snake") || 0);
      let running = false;
      let gameOver = false;

      body.innerHTML =
        '<div class="st-card">' +
          '<div class="game-hud">' +
            '<div class="game-stat-pair">' +
              '<div class="game-stat"><span>当前得分</span><b id="snScore">0</b></div>' +
              '<div class="game-stat"><span>历史最佳</span><b id="snBest">' + best + '</b></div>' +
              '<div class="game-stat"><span>状态</span><b id="snState">待发车</b></div>' +
            '</div>' +
            '<div class="st-btn-row" style="margin-top:0">' +
              '<select class="st-select" id="snSpeed" style="width:auto;padding:5px 9px;font-size:12px">' +
                '<option value="145">悠闲慢走</option><option value="105" selected>标准手感</option><option value="72">期末冲刺</option>' +
              '</select>' +
              '<label style="display:flex;align-items:center;gap:4px;font-size:12px"><input type="checkbox" id="snWrap" /> 穿墙</label>' +
              '<button class="st-btn games-primary sm" id="snToggle">▶ 开始</button>' +
              '<button class="st-btn sm" id="snReset">↻ 重来</button>' +
            '</div>' +
          '</div>' +
          '<div class="snake-stage">' +
            '<canvas class="snake-canvas" id="snCanvas" width="360" height="360"></canvas>' +
            '<div class="st-muted">吃红果 +10 分；每吃 5 颗刷出「银杏金果」(+30 分) · 空格暂停</div>' +
            '<div class="dpad-wrap" style="margin-top:2px"><div class="dpad-grid">' +
              '<span></span><button class="dpad-btn" data-sd="up">↑</button><span></span>' +
              '<button class="dpad-btn" data-sd="left">←</button>' +
              '<button class="dpad-btn" data-sd="down">↓</button>' +
              '<button class="dpad-btn" data-sd="right">→</button>' +
            '</div></div>' +
          '</div>' +
          '<div class="score-submit-bar">' +
            '<input class="st-input" id="gmNick" placeholder="你的校园昵称" value="云大摸鱼选手" />' +
            '<button class="st-btn games-primary sm" id="snSub">🏆 提交战绩</button>' +
            '<span class="st-muted" id="snSubMsg"></span>' +
          '</div>' +
        '</div>';

      const cv = body.querySelector("#snCanvas");
      const ctx = cv.getContext("2d");

      const placeFood = isGold => {
        const occ = new Set(snake.map(s => s.x + "," + s.y));
        const free = [];
        for (let x=0; x<GRID; x++) for (let y=0; y<GRID; y++) if (!occ.has(x+","+y)) free.push({x,y});
        if (!free.length) return;
        const p = free[Math.floor(Math.random()*free.length)];
        food = {x:p.x, y:p.y, gold: Boolean(isGold)};
      };

      const renderCanvas = () => {
        ctx.fillStyle = "#0f172a";
        ctx.fillRect(0, 0, 360, 360);
        ctx.strokeStyle = "rgba(148,163,184,0.08)";
        ctx.lineWidth = 1;
        for (let i=1; i<GRID; i++){
          ctx.beginPath(); ctx.moveTo(i*CELL,0); ctx.lineTo(i*CELL,360); ctx.stroke();
          ctx.beginPath(); ctx.moveTo(0,i*CELL); ctx.lineTo(360,i*CELL); ctx.stroke();
        }
        // Food
        ctx.fillStyle = food.gold ? "#fbbf24" : "#f43f5e";
        ctx.beginPath();
        ctx.arc(food.x*CELL + CELL/2, food.y*CELL + CELL/2, food.gold ? 8 : 6.8, 0, Math.PI*2);
        ctx.fill();

        // Snake
        snake.forEach((seg, idx) => {
          ctx.fillStyle = idx === 0 ? "#a78bfa" : (idx % 2 === 0 ? "#34d399" : "#10b981");
          ctx.beginPath();
          ctx.roundRect ? ctx.roundRect(seg.x*CELL+1.5, seg.y*CELL+1.5, CELL-3, CELL-3, 5)
                        : ctx.rect(seg.x*CELL+1.5, seg.y*CELL+1.5, CELL-3, CELL-3);
          ctx.fill();
        });

        if (gameOver){
          ctx.fillStyle = "rgba(15,23,42,0.72)";
          ctx.fillRect(0, 0, 360, 360);
          ctx.fillStyle = "#f8fafc";
          ctx.font = "bold 20px sans-serif"; ctx.textAlign = "center";
          ctx.fillText("撞停了 · 得分 " + score, 180, 170);
          ctx.font = "13px sans-serif"; ctx.fillStyle = "#cbd5e1";
          ctx.fillText("点击「重来」或直接提交战绩", 180, 198);
        }
      };

      const stopLoop = () => {
        if (snakeTimer){ clearInterval(snakeTimer); snakeTimer = null; }
        running = false;
        body.querySelector("#snToggle").textContent = "▶ 继续";
        if (!gameOver) body.querySelector("#snState").textContent = "已暂停";
      };

      const stepSnake = () => {
        if (dirQueue.length) dir = dirQueue.shift();
        let nx = snake[0].x + dir.x, ny = snake[0].y + dir.y;
        if (wrapWalls){
          nx = (nx + GRID) % GRID; ny = (ny + GRID) % GRID;
        } else if (nx < 0 || nx >= GRID || ny < 0 || ny >= GRID){
          gameOver = true; stopLoop(); body.querySelector("#snState").textContent = "撞墙结束"; renderCanvas(); return;
        }
        const hitSelf = snake.some((s, i) => i < snake.length - 1 && s.x === nx && s.y === ny);
        if (hitSelf){
          gameOver = true; stopLoop(); body.querySelector("#snState").textContent = "咬到自己"; renderCanvas(); return;
        }
        snake.unshift({x:nx, y:ny});
        if (nx === food.x && ny === food.y){
          score += food.gold ? 30 : 10;
          if (score > best){ best = score; localStorage.setItem("yxy_best_snake", String(best)); }
          body.querySelector("#snScore").textContent = String(score);
          body.querySelector("#snBest").textContent = String(best);
          normalEaten += 1;
          placeFood(normalEaten % 5 === 0);
        } else {
          snake.pop();
        }
        renderCanvas();
      };

      const startLoop = () => {
        if (gameOver) resetGame();
        if (running) return;
        speedMs = Number(body.querySelector("#snSpeed").value || 105);
        wrapWalls = body.querySelector("#snWrap").checked;
        running = true;
        body.querySelector("#snToggle").textContent = "⏸ 暂停";
        body.querySelector("#snState").textContent = "飞驰中";
        snakeTimer = setInterval(stepSnake, speedMs);
      };

      const resetGame = () => {
        if (snakeTimer){ clearInterval(snakeTimer); snakeTimer = null; }
        running = false; gameOver = false; score = 0; normalEaten = 0; dirQueue = [];
        snake = [{x:9,y:9},{x:8,y:9},{x:7,y:9}]; dir = {x:1,y:0};
        placeFood(false);
        body.querySelector("#snScore").textContent = "0";
        body.querySelector("#snState").textContent = "待发车";
        body.querySelector("#snToggle").textContent = "▶ 开始";
        renderCanvas();
      };

      const queueDir = (nx, ny) => {
        const last = dirQueue.length ? dirQueue[dirQueue.length - 1] : dir;
        if (last.x + nx === 0 && last.y + ny === 0) return;
        if (dirQueue.length < 2) dirQueue.push({x:nx, y:ny});
        if (!running && !gameOver) startLoop();
      };

      renderCanvas();
      body.querySelector("#snToggle").onclick = () => running ? stopLoop() : startLoop();
      body.querySelector("#snReset").onclick = resetGame;
      body.querySelector("#snWrap").onchange = e => { wrapWalls = e.target.checked; };
      body.querySelector("#snSpeed").onchange = () => { if (running){ stopLoop(); startLoop(); } };
      body.querySelectorAll("[data-sd]").forEach(btn => btn.onclick = () => {
        const m = {up:[0,-1], down:[0,1], left:[ -1,0], right:[1,0]}[btn.dataset.sd];
        if (m) queueDir(m[0], m[1]);
      });
      body.querySelector("#snSub").onclick = () => {
        submitScoreInline("snake", score, (wrapWalls ? "穿墙模式" : "标准边界"), body.querySelector("#snSubMsg"));
      };

      setGlobalKeys(e => {
        const dm = {
          ArrowUp:[0,-1], w:[0,-1], W:[0,-1],
          ArrowDown:[0,1], s:[0,1], S:[0,1],
          ArrowLeft:[-1,0], a:[-1,0], A:[-1,0],
          ArrowRight:[1,0], d:[1,0], D:[1,0],
        };
        if (e.key === " "){ e.preventDefault(); running ? stopLoop() : startLoop(); }
        else if (dm[e.key]){ e.preventDefault(); queueDir(dm[e.key][0], dm[e.key][1]); }
      });
    }

    /* ── 3. 经典扫雷 ── */
    function drawMinesweeper(){
      const presets = { easy:{r:9,c:9,m:10,label:"初级 9×9",base:800}, medium:{r:12,c:12,m:22,label:"中级 12×12",base:1200}, hard:{r:16,c:16,m:40,label:"硬核 16×16",base:1800} };
      let diff = "easy";
      let flagMode = false;
      let grid = [];
      let firstClick = true;
      let finished = false;
      let won = false;
      let elapsed = 0;
      let finalScore = 0;

      body.innerHTML =
        '<div class="st-card">' +
          '<div class="game-hud">' +
            '<div class="game-stat-pair">' +
              '<div class="game-stat"><span>剩余雷数</span><b id="msMines">10</b></div>' +
              '<div class="game-stat"><span>用时</span><b id="msTime">0s</b></div>' +
              '<div class="game-stat"><span>战局</span><b id="msState">待开局</b></div>' +
            '</div>' +
            '<div class="st-btn-row" style="margin-top:0">' +
              '<select class="st-select" id="msDiff" style="width:auto;padding:5px 9px;font-size:12px">' +
                '<option value="easy">初级 9×9 (10雷)</option><option value="medium">中级 12×12 (22雷)</option><option value="hard">硬核 16×16 (40雷)</option>' +
              '</select>' +
              '<button class="pill-btn" id="msFlagBtn">🚩 插旗模式：关</button>' +
              '<button class="st-btn games-primary sm" id="msNew">↻ 新一局</button>' +
            '</div>' +
          '</div>' +
          '<div class="ms-board-scroll"><div class="ms-grid" id="msGrid"></div></div>' +
          '<div class="st-muted" id="msTip" style="text-align:center;margin-top:8px">第一格点击受安全保护不会踩雷 · 右键或切换「🚩插旗模式」标记地雷</div>' +
          '<div class="score-submit-bar">' +
            '<input class="st-input" id="gmNick" placeholder="你的校园昵称" value="云大摸鱼选手" />' +
            '<button class="st-btn games-primary sm" id="msSub">🏆 提交扫雷分</button>' +
            '<span class="st-muted" id="msSubMsg"></span>' +
          '</div>' +
        '</div>';

      const gridEl = body.querySelector("#msGrid");

      const initBoard = () => {
        if (msTimer){ clearInterval(msTimer); msTimer = null; }
        const cfg = presets[diff];
        firstClick = true; finished = false; won = false; elapsed = 0; finalScore = 0;
        grid = Array.from({length: cfg.r}, () => Array.from({length: cfg.c}, () => ({mine:false, open:false, flag:false, adj:0})));
        body.querySelector("#msTime").textContent = "0s";
        body.querySelector("#msState").textContent = "待开局";
        body.querySelector("#msTip").textContent = "第一格点击受安全保护不会踩雷 · 右键或切换「🚩插旗模式」标记地雷";
        renderGrid();
      };

      const placeMinesSafe = (safeR, safeC) => {
        const cfg = presets[diff];
        const cand = [];
        for (let r=0; r<cfg.r; r++) for (let c=0; c<cfg.c; c++){
          if (Math.abs(r-safeR)<=1 && Math.abs(c-safeC)<=1) continue;
          cand.push([r,c]);
        }
        for (let i=cand.length-1; i>0; i--){
          const j = Math.floor(Math.random()*(i+1));
          [cand[i], cand[j]] = [cand[j], cand[i]];
        }
        for (let k=0; k<Math.min(cfg.m, cand.length); k++){
          const [mr, mc] = cand[k]; grid[mr][mc].mine = true;
        }
        for (let r=0; r<cfg.r; r++) for (let c=0; c<cfg.c; c++){
          if (grid[r][c].mine) continue;
          let cnt = 0;
          for (let dr=-1; dr<=1; dr++) for (let dc=-1; dc<=1; dc++){
            const nr=r+dr, nc=c+dc;
            if (nr>=0 && nr<cfg.r && nc>=0 && nc<cfg.c && grid[nr][nc].mine) cnt++;
          }
          grid[r][c].adj = cnt;
        }
      };

      const openCell = (sr, sc) => {
        const cfg = presets[diff];
        if (finished) return;
        const cell = grid[sr][sc];
        if (cell.open || cell.flag) return;
        if (firstClick){
          firstClick = false;
          placeMinesSafe(sr, sc);
          body.querySelector("#msState").textContent = "扫雷中";
          msTimer = setInterval(() => {
            elapsed += 1;
            const el = body.querySelector("#msTime");
            if (el) el.textContent = elapsed + "s";
          }, 1000);
        }
        if (cell.mine){
          finished = true; won = false;
          if (msTimer){ clearInterval(msTimer); msTimer = null; }
          for (let r=0; r<cfg.r; r++) for (let c=0; c<cfg.c; c++) if (grid[r][c].mine) grid[r][c].open = true;
          body.querySelector("#msState").textContent = "触雷💥";
          body.querySelector("#msTip").innerHTML = '<b style="color:var(--destructive)">踩到地雷了，点「↻ 新一局」立刻重开！</b>';
          renderGrid();
          return;
        }
        // BFS 泛洪展开零值安全区域
        const q = [[sr, sc]];
        while (q.length){
          const [r, c] = q.shift();
          const cur = grid[r][c];
          if (cur.open || cur.flag) continue;
          cur.open = true;
          if (cur.adj === 0){
            for (let dr=-1; dr<=1; dr++) for (let dc=-1; dc<=1; dc++){
              const nr=r+dr, nc=c+dc;
              if (nr>=0 && nr<cfg.r && nc>=0 && nc<cfg.c && !grid[nr][nc].open && !grid[nr][nc].mine){
                q.push([nr, nc]);
              }
            }
          }
        }
        // Check win
        let closedSafe = 0;
        for (let r=0; r<cfg.r; r++) for (let c=0; c<cfg.c; c++) if (!grid[r][c].mine && !grid[r][c].open) closedSafe++;
        if (closedSafe === 0){
          finished = true; won = true;
          if (msTimer){ clearInterval(msTimer); msTimer = null; }
          finalScore = Math.max(100, cfg.base - elapsed * 4);
          body.querySelector("#msState").textContent = "通关🎉";
          body.querySelector("#msTip").innerHTML = '<b style="color:var(--success)">🎉 成功排清全部地雷！用时 ' + elapsed + ' 秒 · 折算得分 ' + finalScore + ' 分</b>';
        }
        renderGrid();
      };

      const renderGrid = () => {
        const cfg = presets[diff];
        let flags = 0;
        grid.forEach(row => row.forEach(c => { if (c.flag) flags++; }));
        body.querySelector("#msMines").textContent = String(Math.max(0, cfg.m - flags));
        gridEl.style.gridTemplateColumns = "repeat(" + cfg.c + ", auto)";
        let html = "";
        for (let r=0; r<cfg.r; r++) for (let c=0; c<cfg.c; c++){
          const cell = grid[r][c];
          let cls = "ms-cell"; let txt = "";
          if (cell.open){
            cls += " open";
            if (cell.mine){ cls += " mine"; txt = "💣"; }
            else if (cell.adj > 0){ cls += " n" + cell.adj; txt = String(cell.adj); }
          } else if (cell.flag){
            cls += " flagged"; txt = "🚩";
          }
          html += '<button class="' + cls + '" data-r="' + r + '" data-c="' + c + '">' + txt + '</button>';
        }
        gridEl.innerHTML = html;
      };

      initBoard();
      gridEl.onclick = e => {
        const btn = e.target.closest("[data-r]"); if (!btn || finished) return;
        const r = Number(btn.dataset.r), c = Number(btn.dataset.c);
        if (flagMode && !grid[r][c].open){ grid[r][c].flag = !grid[r][c].flag; renderGrid(); return; }
        openCell(r, c);
      };
      gridEl.oncontextmenu = e => {
        const btn = e.target.closest("[data-r]"); if (!btn || finished) return;
        e.preventDefault();
        const r = Number(btn.dataset.r), c = Number(btn.dataset.c);
        if (!grid[r][c].open){ grid[r][c].flag = !grid[r][c].flag; renderGrid(); }
      };
      body.querySelector("#msDiff").onchange = e => { diff = e.target.value; initBoard(); };
      body.querySelector("#msNew").onclick = initBoard;
      body.querySelector("#msFlagBtn").onclick = () => {
        flagMode = !flagMode;
        const b = body.querySelector("#msFlagBtn");
        b.classList.toggle("active", flagMode);
        b.textContent = flagMode ? "🚩 插旗模式：开" : "🚩 插旗模式：关";
      };
      body.querySelector("#msSub").onclick = () => {
        const sc = won ? finalScore : Math.max(10, grid.flat().filter(x => x.open).length * 3);
        const det = presets[diff].label + (won ? (" · " + elapsed + "秒通关") : " · 阶段推进分");
        submitScoreInline("minesweeper", sc, det, body.querySelector("#msSubMsg"));
      };
    }

    /* ── 4. ⚡ 脑力专注与校情闯关测试 ── */
    function drawBrainTests(){
      let subMode = "reaction";
      body.innerHTML =
        '<div class="st-card">' +
          '<div class="pill-group" id="btPills" style="margin-bottom:12px">' +
            '<button class="pill-btn active" data-bm="reaction">⚡ 毫秒反应力 (3 轮)</button>' +
            '<button class="pill-btn" data-bm="schulte">🧠 舒尔特专注方格</button>' +
            '<button class="pill-btn" data-bm="quiz">🏫 云大校情与反诈闯关</button>' +
          '</div>' +
          '<div id="btStage"></div>' +
        '</div>';

      const stage = body.querySelector("#btStage");
      const stopSubTimers = () => {
        if (reactTimer){ clearTimeout(reactTimer); reactTimer = null; }
        if (schulteTimer){ clearInterval(schulteTimer); schulteTimer = null; }
      };

      const renderSub = () => {
        stopSubTimers();
        if (subMode === "reaction") renderReaction();
        else if (subMode === "schulte") renderSchulte();
        else renderQuiz();
      };

      function renderReaction(){
        let state = "idle"; // idle | wait | go | done
        let rounds = [];
        let tGo = 0;

        stage.innerHTML =
          '<div class="game-hud">' +
            '<div class="game-stat-pair">' +
              '<div class="game-stat"><span>已完成轮次</span><b id="rcRounds">0 / 3</b></div>' +
              '<div class="game-stat"><span>历史样本 (ms)</span><b id="rcList" style="font-size:13px">-</b></div>' +
            '</div>' +
            '<button class="st-btn sm" id="rcReset">↻ 重新测</button>' +
          '</div>' +
          '<div class="react-box" id="rcBox" role="button" tabindex="0">' +
            '<div class="rb-big">点击这里开始第 1 轮反应力测试</div>' +
            '<div class="rb-sub">变红后请忍住，看到绿色一瞬间立刻点击（连续测 3 轮）</div>' +
          '</div>' +
          '<div id="rcOut"></div>';

        const box = stage.querySelector("#rcBox");
        const out = stage.querySelector("#rcOut");

        const startWait = () => {
          stopSubTimers();
          state = "wait";
          box.className = "react-box wait";
          box.innerHTML = '<div class="rb-big">等待变绿…… 别提前点！</div><div class="rb-sub">第 ' + (rounds.length + 1) + ' / 3 轮准备中</div>';
          const delay = 1100 + Math.floor(Math.random() * 1400);
          reactTimer = setTimeout(() => {
            state = "go";
            tGo = performance.now();
            box.className = "react-box go";
            box.innerHTML = '<div class="rb-big">就是现在！点我！</div><div class="rb-sub">点击越快反应分越高</div>';
          }, delay);
        };

        box.onclick = async () => {
          if (state === "idle" || state === "done"){
            if (rounds.length >= 3){ rounds = []; out.innerHTML = ""; stage.querySelector("#rcRounds").textContent = "0 / 3"; stage.querySelector("#rcList").textContent = "-"; }
            startWait();
          } else if (state === "wait"){
            stopSubTimers(); state = "idle";
            box.className = "react-box";
            box.innerHTML = '<div class="rb-big">⚠️ 抢跑啦！太早点了</div><div class="rb-sub">点击重新开始这一轮</div>';
          } else if (state === "go"){
            const ms = Math.max(60, Math.round(performance.now() - tGo));
            rounds.push(ms);
            stage.querySelector("#rcRounds").textContent = rounds.length + " / 3";
            stage.querySelector("#rcList").textContent = rounds.join(" / ");
            if (rounds.length < 3){
              state = "idle";
              box.className = "react-box";
              box.innerHTML = '<div class="rb-big">本轮：' + ms + ' ms</div><div class="rb-sub">点击继续第 ' + (rounds.length + 1) + ' 轮</div>';
            } else {
              state = "done";
              box.className = "react-box";
              box.innerHTML = '<div class="rb-big">🎉 3 轮测定完成！</div><div class="rb-sub">点击可再来一组</div>';
              try {
                const ev = await apiJson("/api/games/reaction/eval", {
                  method:"POST", headers:{"Content-Type":"application/json"},
                  body: JSON.stringify({ samples_ms: rounds })
                });
                out.innerHTML =
                  '<div class="st-card" style="margin-top:10px"><h3>' + esc(ev.tier) + ' · 折算 ' + ev.score + ' 分</h3>' +
                  '<div class="st-muted">均值 <b>' + ev.avg_ms + ' ms</b> · 最佳 <b>' + ev.best_ms + ' ms</b> · 超越约 <b>' + ev.percentile + '%</b> 校园玩家</div>' +
                  '<div class="score-submit-bar"><input class="st-input" id="gmNick" value="云大摸鱼选手" placeholder="昵称" />' +
                  '<button class="st-btn games-primary sm" id="btSub">🏆 提交到脑力榜</button><span class="st-muted" id="btSubMsg"></span></div></div>';
                out.querySelector("#btSub").onclick = () => {
                  submitScoreInline("brain_test", ev.score, "反应均值 " + ev.avg_ms + "ms", out.querySelector("#btSubMsg"));
                };
              } catch(e){ out.innerHTML = '<div class="err">' + esc(e.message) + '</div>'; }
            }
          }
        };
        stage.querySelector("#rcReset").onclick = () => { rounds = []; out.innerHTML = ""; state = "idle"; renderReaction(); };
      }

      function renderSchulte(){
        let size = 3;
        let nextNum = 1;
        let mistakes = 0;
        let startTs = 0;
        let finished = false;

        stage.innerHTML =
          '<div class="game-hud">' +
            '<div class="game-stat-pair">' +
              '<div class="game-stat"><span>下一目标</span><b id="scNext">1</b></div>' +
              '<div class="game-stat"><span>用时</span><b id="scTime">0.0s</b></div>' +
              '<div class="game-stat"><span>点错</span><b id="scErr">0</b></div>' +
            '</div>' +
            '<div class="st-btn-row" style="margin-top:0">' +
              '<select class="st-select" id="scSize" style="width:auto;padding:5px 9px;font-size:12px">' +
                '<option value="3" selected>热身 3×3 (1–9)</option><option value="4">标准 4×4 (1–16)</option><option value="5">专注 5×5 (1–25)</option>' +
              '</select>' +
              '<button class="st-btn games-primary sm" id="scNew">↻ 洗牌重开</button>' +
            '</div>' +
          '</div>' +
          '<div class="schulte-grid" id="scGrid"></div>' +
          '<div id="scOut"></div>';

        const gridEl = stage.querySelector("#scGrid");
        const out = stage.querySelector("#scOut");

        const initGrid = () => {
          stopSubTimers();
          nextNum = 1; mistakes = 0; startTs = 0; finished = false;
          out.innerHTML = "";
          stage.querySelector("#scNext").textContent = "1";
          stage.querySelector("#scTime").textContent = "0.0s";
          stage.querySelector("#scErr").textContent = "0";
          const total = size * size;
          const nums = Array.from({length: total}, (_, i) => i + 1);
          for (let i = nums.length - 1; i > 0; i--){
            const j = Math.floor(Math.random() * (i + 1));
            [nums[i], nums[j]] = [nums[j], nums[i]];
          }
          gridEl.style.gridTemplateColumns = "repeat(" + size + ", minmax(0,1fr))";
          gridEl.innerHTML = nums.map(n => '<button class="schulte-cell" data-sn="' + n + '">' + n + '</button>').join("");
        };

        initGrid();
        gridEl.onclick = async e => {
          const btn = e.target.closest("[data-sn]"); if (!btn || finished) return;
          if (!startTs){
            startTs = performance.now();
            schulteTimer = setInterval(() => {
              const el = stage.querySelector("#scTime");
              if (el) el.textContent = ((performance.now() - startTs) / 1000).toFixed(1) + "s";
            }, 100);
          }
          const val = Number(btn.dataset.sn);
          if (val === nextNum){
            btn.classList.add("done");
            nextNum += 1;
            const total = size * size;
            if (nextNum > total){
              finished = true;
              const elapsedMs = Math.max(500, Math.round(performance.now() - startTs));
              stopSubTimers();
              stage.querySelector("#scNext").textContent = "完成";
              stage.querySelector("#scTime").textContent = (elapsedMs / 1000).toFixed(2) + "s";
              try {
                const ev = await apiJson("/api/games/schulte/eval", {
                  method:"POST", headers:{"Content-Type":"application/json"},
                  body: JSON.stringify({ size, elapsed_ms: elapsedMs, mistakes })
                });
                out.innerHTML =
                  '<div class="st-card" style="margin-top:10px"><h3>' + esc(ev.rating) + ' · ' + ev.score + ' 分</h3>' +
                  '<div class="st-muted">' + size + '×' + size + ' 方格 · 用时 <b>' + ev.elapsed_sec + 's</b> · 失误 <b>' + ev.mistakes + '</b> 次</div>' +
                  '<div class="score-submit-bar"><input class="st-input" id="gmNick" value="云大摸鱼选手" placeholder="昵称" />' +
                  '<button class="st-btn games-primary sm" id="btSub">🏆 提交到脑力榜</button><span class="st-muted" id="btSubMsg"></span></div></div>';
                out.querySelector("#btSub").onclick = () => {
                  submitScoreInline("brain_test", ev.score, "舒尔特 " + size + "×" + size + " · " + ev.elapsed_sec + "s", out.querySelector("#btSubMsg"));
                };
              } catch(err){ out.innerHTML = '<div class="err">' + esc(err.message) + '</div>'; }
            } else {
              stage.querySelector("#scNext").textContent = String(nextNum);
            }
          } else if (val > nextNum){
            mistakes += 1;
            stage.querySelector("#scErr").textContent = String(mistakes);
            btn.classList.add("wrong");
            setTimeout(() => btn.classList.remove("wrong"), 280);
          }
        };
        stage.querySelector("#scSize").onchange = e => { size = Number(e.target.value || 4); initGrid(); };
        stage.querySelector("#scNew").onclick = initGrid;
      }

      async function renderQuiz(){
        stage.innerHTML = '<div class="st-muted">正在抽取 5 道云大校情、反诈与脑力挑战题…</div>';
        try {
          const qz = await apiJson("/api/games/quiz?count=5");
          const chosen = {};
          stage.innerHTML =
            qz.questions.map((q, idx) =>
              '<div class="quiz-card" data-qid="' + esc(q.id) + '">' +
                '<div style="font-weight:700;margin-bottom:8px">' + (idx + 1) + '. [' + esc(q.topic) + '] ' + esc(q.question) + '</div>' +
                q.options.map((opt, oi) => '<button class="quiz-opt" data-qi="' + esc(q.id) + '" data-oi="' + oi + '">' + esc(opt) + '</button>').join("") +
              '</div>'
            ).join("") +
            '<div class="st-btn-row"><button class="st-btn games-primary" id="qzSubmit">📝 交卷评分</button><button class="st-btn" id="qzReload">🔄 换一批题目</button></div>' +
            '<div id="qzOut" style="margin-top:12px"></div>';

          stage.querySelectorAll(".quiz-opt").forEach(btn => btn.onclick = () => {
            const qid = btn.dataset.qi;
            chosen[qid] = Number(btn.dataset.oi);
            stage.querySelectorAll('.quiz-opt[data-qi="' + qid + '"]').forEach(x => x.classList.remove("picked"));
            btn.classList.add("picked");
          });
          stage.querySelector("#qzReload").onclick = renderQuiz;
          stage.querySelector("#qzSubmit").onclick = async () => {
            const out = stage.querySelector("#qzOut");
            try {
              const g = await apiJson("/api/games/quiz/grade", {
                method:"POST", headers:{"Content-Type":"application/json"},
                body: JSON.stringify({ answers: chosen })
              });
              out.innerHTML =
                '<div class="st-card"><h3>🏆 ' + esc(g.title) + ' · ' + g.correct + '/' + g.total + ' (' + g.score + '分)</h3>' +
                g.results.map(r => '<div class="quiz-card ' + (r.correct ? "quiz-res-ok" : "quiz-res-bad") + '"><b>' + esc(r.id) + ' ' + (r.correct ? "✅ 正确" : "❌ 错误") + '</b><div class="st-muted" style="margin-top:4px">' + esc(r.explain) + '</div></div>').join("") +
                '<div class="score-submit-bar"><input class="st-input" id="gmNick" value="云大摸鱼选手" placeholder="昵称" />' +
                '<button class="st-btn games-primary sm" id="btSub">🏆 提交闯关分到脑力榜</button><span class="st-muted" id="btSubMsg"></span></div></div>';
              out.querySelector("#btSub").onclick = () => {
                submitScoreInline("brain_test", g.score, "校情与反诈闯关 " + g.correct + "/" + g.total, out.querySelector("#btSubMsg"));
              };
            } catch(err){ out.innerHTML = '<div class="err">' + esc(err.message) + '</div>'; }
          };
        } catch(e){ stage.innerHTML = '<div class="err">' + esc(e.message) + '</div>'; }
      }

      body.querySelectorAll("#btPills [data-bm]").forEach(btn => btn.onclick = () => {
        body.querySelectorAll("#btPills [data-bm]").forEach(x => x.classList.remove("active"));
        btn.classList.add("active"); subMode = btn.dataset.bm; renderSub();
      });
      renderSub();
    }

    /* ── 5. 摸鱼排行榜 & 每日挑战 & GitHub 致谢 ── */
    async function drawRank(){
      body.innerHTML = '<div class="st-card"><div class="st-muted">正在加载每日挑战与全校摸鱼榜…</div></div>';
      try {
        const [daily, lb] = await Promise.all([apiJson("/api/games/daily"), apiJson("/api/games/leaderboard")]);
        let currentGame = "2048";

        const renderTable = () => {
          const rows = (lb.leaderboards && lb.leaderboards[currentGame]) || [];
          body.querySelector("#rkTableBody").innerHTML = rows.map((r, i) =>
            '<tr><td><b>#' + (i+1) + '</b></td><td>' + esc(r.nickname) + '</td><td><b style="color:var(--game)">' + r.score + '</b></td><td class="st-muted">' + esc(r.detail) + '</td><td class="st-muted">' + esc(r.recorded_at) + '</td></tr>'
          ).join("");
        };

        body.innerHTML =
          '<div class="st-card"><h3>📅 今日摸鱼挑战 · ' + esc(daily.date) + '</h3>' +
            '<div class="st-grid-3">' + daily.challenges.map(c => '<div class="sig-item"><b>' + esc(c.game_id.toUpperCase()) + '</b><div class="st-muted">' + esc(c.goal) + '</div></div>').join("") + '</div>' +
            '<div class="st-muted" style="margin-top:8px">💡 ' + esc(daily.tip) + '</div>' +
          '</div>' +
          '<div class="st-card"><h3>🏆 校园摸鱼排行榜</h3>' +
            '<div class="pill-group" id="rkPills" style="margin-bottom:10px">' +
              '<button class="pill-btn active" data-rg="2048">🔢 云大版 2048</button>' +
              '<button class="pill-btn" data-rg="snake">🐍 霓虹贪吃蛇</button>' +
              '<button class="pill-btn" data-rg="minesweeper">💣 经典扫雷</button>' +
              '<button class="pill-btn" data-rg="brain_test">⚡ 脑力与校情测试</button>' +
            '</div>' +
            '<div style="overflow-x:auto"><table class="rank-table"><thead><tr><th>排名</th><th>校园昵称</th><th>得分</th><th>战局高光</th><th>时间</th></tr></thead><tbody id="rkTableBody"></tbody></table></div>' +
          '</div>' +
          '<div class="st-card"><h3>🔗 GitHub MIT 开源灵感来源与致谢</h3>' +
            '<div class="st-grid-3">' + meta.games.map(g =>
              '<div class="gh-repo-card"><b>' + esc(g.name) + '</b><span class="st-muted" style="font-size:11.5px">' + esc(g.license) + '</span>' +
              '<a href="' + esc(g.repo_url) + '" target="_blank" rel="noopener noreferrer">' + esc(g.repo) + ' ↗</a>' +
              '<div class="st-muted" style="font-size:11.5px">' + esc(g.subtitle) + '</div></div>'
            ).join("") + '</div>' +
          '</div>';

        renderTable();
        body.querySelectorAll("#rkPills [data-rg]").forEach(btn => btn.onclick = () => {
          body.querySelectorAll("#rkPills [data-rg]").forEach(x=>x.classList.remove("active"));
          btn.classList.add("active"); currentGame = btn.dataset.rg; renderTable();
        });
      } catch(e){
        body.innerHTML = '<div class="err">' + esc(e.message) + '</div>';
      }
    }

    drawTab();
  }

  window.YNUStudios = window.YNUStudios || {};
  window.YNUStudios.renderGamesStudio = renderGamesStudio;
})();
