/* ============================================================
   Animation d'entrée DataCoach — couleurs de la plateforme
   ============================================================ */
(function () {
  const entrance = document.getElementById('dc-entrance');
  const enterBtn = document.getElementById('dc-enter-btn');
  const skipBtn = document.getElementById('dc-skip-btn');
  const progressBar = document.getElementById('dc-progress-bar');
  const mainContent = document.getElementById('dc-v3');

  if (!entrance) return;

  /* ---------- Compteurs animés ---------- */
  const counters = document.querySelectorAll('.entrance-counter');
  const duration = 2200;

  function formatValue(raw, suffix) {
    const n = Math.round(raw * 10) / 10;
    return n + suffix;
  }

  function startCounters() {
    counters.forEach((el) => {
      const target = +el.getAttribute('data-target');
      const suffix = el.getAttribute('data-suffix') || '';
      const startTime = performance.now();

      function tick(now) {
        const p = Math.min((now - startTime) / duration, 1);
        const ease = 1 - Math.pow(1 - p, 3);
        const value = target * ease;
        el.textContent = formatValue(value, suffix);
        if (p < 1) requestAnimationFrame(tick);
      }
      requestAnimationFrame(tick);
    });
  }

  /* ---------- Sparkline (courbe animée) ---------- */
  const canvas = document.getElementById('dc-spark');
  let ctx = null;
  let sparkFrame = null;
  let animateSpark = null;

  if (canvas) {
    ctx = canvas.getContext('2d');

    function resizeCanvas() {
      const dpr = window.devicePixelRatio || 1;
      const rect = canvas.getBoundingClientRect();
      canvas.width = rect.width * dpr;
      canvas.height = rect.height * dpr;
      ctx.scale(dpr, dpr);
    }
    window.addEventListener('resize', resizeCanvas);
    setTimeout(resizeCanvas, 150);

    // Données simples et réalistes : tendance haussière claire
    const points = 12;
    const data = [];
    for (let i = 0; i < points; i++) {
      const t = i / (points - 1);
      let v = 30 + t * 55;
      if (i === 3) v -= 6;
      if (i === 7) v += 8;
      v += (Math.random() - 0.5) * 3;
      v = Math.min(Math.max(v, 15), 95);
      data.push(v);
    }

    function drawSpark(progress) {
      const dpr = window.devicePixelRatio || 1;
      const w = canvas.width / dpr;
      const h = canvas.height / dpr;
      ctx.clearRect(0, 0, w, h);

      const endIndex = Math.floor((points - 1) * progress);
      if (endIndex < 1) return;

      const pad = 16;
      const step = (w - pad * 2) / (points - 1);

      const grad = ctx.createLinearGradient(0, h, 0, 0);
      grad.addColorStop(0, 'rgba(49, 91, 232, 0.15)');
      grad.addColorStop(1, 'rgba(49, 91, 232, 0.02)');

      ctx.beginPath();
      ctx.moveTo(pad, h - pad);
      for (let i = 0; i <= endIndex; i++) {
        const x = pad + i * step;
        const y = h - pad - (data[i] / 100) * (h - pad * 2);
        ctx.lineTo(x, y);
      }
      ctx.lineTo(pad + endIndex * step, h - pad);
      ctx.closePath();
      ctx.fillStyle = grad;
      ctx.fill();

      ctx.beginPath();
      ctx.moveTo(pad, h - pad - (data[0] / 100) * (h - pad * 2));
      for (let i = 1; i <= endIndex; i++) {
        const x = pad + i * step;
        const y = h - pad - (data[i] / 100) * (h - pad * 2);
        ctx.lineTo(x, y);
      }
      ctx.strokeStyle = '#315be8';
      ctx.lineWidth = 3.5;
      ctx.lineCap = 'round';
      ctx.lineJoin = 'round';
      ctx.stroke();

      ctx.fillStyle = '#ffffff';
      for (let i = 0; i <= endIndex; i++) {
        const x = pad + i * step;
        const y = h - pad - (data[i] / 100) * (h - pad * 2);
        ctx.beginPath();
        ctx.arc(x, y, i === endIndex ? 5 : 3, 0, Math.PI * 2);
        ctx.fill();
        ctx.strokeStyle = '#315be8';
        ctx.lineWidth = 1.5;
        ctx.stroke();
      }
    }

    animateSpark = function () {
      const start = performance.now();
      const dur = 1600;
      function frame(now) {
        const t = Math.min((now - start) / dur, 1);
        const p = 1 - Math.pow(1 - t, 3);
        drawSpark(p);
        if (t < 1) sparkFrame = requestAnimationFrame(frame);
      }
      sparkFrame = requestAnimationFrame(frame);
    };
  }

  /* ---------- Lancement de l'intro ---------- */
  function launchIntro() {
    startCounters();
    if (typeof resizeCanvas === 'function') {
      resizeCanvas();
    }
    if (progressBar) {
      setTimeout(() => { progressBar.style.width = '100%'; }, 100);
    }
    if (typeof animateSpark === 'function') {
      setTimeout(animateSpark, 300);
    }
  }

  /* ---------- Animations de la page de synthèse ---------- */
  function animateDashboard() {
    // Animer les cartes de stats
    document.querySelectorAll('#metrics .v4-score, #metrics .dc-panel').forEach((el, i) => {
      el.classList.add('dc-stat-card', 'dc-animate-in', `delay-${(i % 4) + 1}`);
    });

    // Animer les valeurs numériques
    document.querySelectorAll('.v4-score-value, .v4-score-meta strong').forEach((el) => {
      el.classList.add('dc-count-up');
    });

    // Animer les panneaux de graphiques
    document.querySelectorAll('#charts .v4-card, #charts .dc-panel, .insight-grid > *').forEach((el, i) => {
      el.classList.add('dc-chart-panel', 'dc-animate-in', `delay-${(i % 3) + 1}`);
    });

    // Animer les barres de progression
    document.querySelectorAll('.v4-bar-track b, .v4-table-bar b, .v4-mini-track b, .v4-lead-track b, .dc-track b').forEach((el, i) => {
      el.classList.add('dc-chart-bar', `delay-${(i % 4) + 1}`);
    });

    // Animer les titres de section
    document.querySelectorAll('.v3-dash-heading h1, .v4-card-heading h2, #takeaways h2').forEach((el, i) => {
      el.classList.add('dc-section-title', `delay-${(i % 3) + 1}`);
    });
  }

  /* ---------- Fin d'intro : révèle la plateforme ---------- */
  function finishIntro() {
    entrance.classList.add('fade-out');
    setTimeout(() => {
      entrance.style.display = 'none';
      if (mainContent) {
        mainContent.style.display = '';
      }
    }, 700);

    // Attendre que app.js génère le contenu du dashboard, puis lancer les animations
    let observed = false;
    const observer = new MutationObserver(() => {
      if (observed) return;
      const hasStats = document.querySelector('#metrics .v4-score, #metrics .dc-panel');
      const hasCharts = document.querySelector('#charts .v4-card, #charts .dc-panel, .insight-grid > *');
      if (hasStats || hasCharts) {
        observed = true;
        observer.disconnect();
        setTimeout(animateDashboard, 50);
      }
    });

    observer.observe(mainContent, { childList: true, subtree: true });

    // Fallback : lancer après 3 secondes au pire
    setTimeout(() => {
      if (!observed) {
        observed = true;
        observer.disconnect();
        animateDashboard();
      }
    }, 3000);
  }

  enterBtn.addEventListener('click', finishIntro);
  skipBtn.addEventListener('click', finishIntro);

  launchIntro();
})();
