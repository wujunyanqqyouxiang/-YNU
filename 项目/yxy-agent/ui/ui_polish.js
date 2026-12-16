/* ─────────────────────────────────────────────────────────────
   ui_polish.js · 轻量级光标聚光与按钮微反馈波纹（Zero-Dependency）
   ───────────────────────────────────────────────────────────── */
(function(){
  "use strict";

  const reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const finePointer = window.matchMedia && window.matchMedia("(hover: hover) and (pointer: fine)").matches;
  const root = document.getElementById("app") || document.body;
  if (!root || reduced) return;

  if (finePointer){
    let rafPending = false;
    let lastTarget = null;
    let lastX = 0;
    let lastY = 0;

    root.addEventListener("pointermove", e => {
      const card = e.target && e.target.closest ? e.target.closest(".feature-card, .food-card") : null;
      if (!card) return;
      lastTarget = card;
      lastX = e.clientX;
      lastY = e.clientY;
      if (rafPending) return;
      rafPending = true;
      requestAnimationFrame(() => {
        rafPending = false;
        if (!lastTarget) return;
        const rect = lastTarget.getBoundingClientRect();
        lastTarget.style.setProperty("--mx", Math.round(lastX - rect.left) + "px");
        lastTarget.style.setProperty("--my", Math.round(lastY - rect.top) + "px");
      });
    }, { passive: true });
  }

  root.addEventListener("pointerdown", e => {
    const btn = e.target && e.target.closest
      ? e.target.closest(".send, .st-btn, .smart-studio-btn, .feature-action.primary, .food-src-btn")
      : null;
    if (!btn || btn.disabled) return;
    const rect = btn.getBoundingClientRect();
    const dot = document.createElement("span");
    dot.className = "ynu-ripple-dot";
    dot.style.left = Math.round(e.clientX - rect.left) + "px";
    dot.style.top = Math.round(e.clientY - rect.top) + "px";
    btn.appendChild(dot);
    setTimeout(() => dot.remove(), 480);
  }, { passive: true });
})();
