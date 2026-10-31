/* 语法校验：把 ui/index.html 里的内联脚本抽出来交给 vm 编译。
   不执行 DOM 代码，只做语法解析 —— node --check 做不到这一层（它只认 .js 文件）。
   用法： node yxy-agent/tools/_ui_syntax_check.js yxy-agent/ui/index.html  */
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const file = process.argv[2] || path.join(__dirname, "..", "ui", "index.html");
const html = fs.readFileSync(file, "utf8");

const m = html.match(/<script>([\s\S]*?)<\/script>/);
if (!m) { console.error("✗ 未找到内联 <script> 块"); process.exit(2); }
const code = m[1];

try {
  new vm.Script(code, { filename: "index.html:<script>" });
} catch (e) {
  console.error("✗ 语法错误：" + e.message);
  process.exit(1);
}

// 顺手做几个「改造必须成立」的静态断言 —— 防止学号绑定悄悄回流
const problems = [];
if (/student_id\s*:\s*["'`]/.test(code)) problems.push("send() 里出现了硬编码 student_id");
if (!/student_id:\s*null/.test(code)) problems.push("send() 未显式传 student_id: null");
for (const bad of ["学号2023001", "学号2023002", "我在哪个学院", "我是困难生吗"]) {
  if (code.includes(bad)) problems.push("残留旧问句：" + bad);
}
if (!/id="btnSelf"/.test(html) && !/btnSelf/.test(code)) problems.push("找不到「条件自测」入口 btnSelf");

/* ── [hidden] 守卫 ────────────────────────────────────────────────
   [hidden] 只活在**浏览器默认样式表**里，而默认样式表的优先级永远低于作者
   样式表。所以只要某个 class 无条件写了 display，hidden 属性就彻底失效：
   弹层一打开页面就常显，closeModal() 也关不掉。
   这里对每个「带 hidden 属性的元素」检查它是否被兜住。 */
const css = [...html.matchAll(/<style>([\s\S]*?)<\/style>/g)].map(x => x[1]).join("\n");
const markup = html.replace(/<style>[\s\S]*?<\/style>/g, "");   // 只看标签，别被 CSS 里的 overflow:hidden 干扰
const globalGuard = /\[hidden\]\s*\{[^}]*display\s*:\s*none/.test(css);
for (const tag of markup.match(/<[^>]*\shidden(\s[^>]*)?>/g) || []) {
  const cls = ((tag.match(/class="([^"]*)"/) || [, ""])[1] || "").split(/\s+/).filter(Boolean);
  for (const c of cls) {
    const setsDisplay = new RegExp("\\." + c + "\\s*(,[^{]*)?\\{[^}]*display\\s*:").test(css);
    if (!setsDisplay) continue;
    const guarded = new RegExp("\\." + c + "\\[hidden\\]\\s*(,[^{]*)?\\{[^}]*display\\s*:\\s*none").test(css);
    if (!guarded && !globalGuard) {
      problems.push("." + c + " 设了 display 但没有对应 [hidden] 兜底规则 —— " +
        "hidden 属性会失效（弹层常显 / 关不掉），需补 ." + c + "[hidden]{display:none}");
    }
  }
}
if (/class="modal"/.test(markup) && !/\.modal\[hidden\]/.test(css) && !globalGuard) {
  problems.push("条件自测弹层缺少 .modal[hidden]{display:none}");
}

if (problems.length) {
  console.error("✗ 静态检查未通过：\n  - " + problems.join("\n  - "));
  process.exit(1);
}
console.log("✓ 语法通过；静态断言通过（无身份绑定、快捷问句已更新、hidden 属性有兜底）");
