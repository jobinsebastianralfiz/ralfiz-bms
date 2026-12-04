/* Season greeting effects: snow, sparkles, confetti, lanterns, petals, drawn on a canvas.
   SeasonFx.start(host, effect, {page: bool}) -> stop(). host is the banner (canvas fills it) or,
   with page:true, the canvas covers the window. Nothing runs for people who ask for less motion.
   SeasonFx.lottie(el, url, loop) plays a Lottie .json in el, loading lottie-web once from the CDN. */
(function () {
  var reduce = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
  var TAU = Math.PI * 2;
  var CONFETTI = ['#F43F5E', '#F59E0B', '#10B981', '#3B82F6', '#A855F7', '#FDE047'];
  var PETALS = ['#F97316', '#FACC15', '#FB923C', '#FDE68A', '#EF4444'];

  function rnd(a, b) { return a + Math.random() * (b - a); }

  var KINDS = {
    snow: {
      n: function (w, h) { return Math.min(90, Math.round(w * h / 9000)); },
      make: function (w, h, fresh) { return { x: rnd(0, w), y: fresh ? rnd(-h, 0) : rnd(0, h), r: rnd(1, 3.4), vy: rnd(.35, 1.1), ph: rnd(0, TAU), a: rnd(.55, .95) }; },
      step: function (p, w, h, t) { p.y += p.vy; p.x += Math.sin(t / 900 + p.ph) * .35; return p.y < h + 6; },
      draw: function (c, p, t, page) {
        c.globalAlpha = p.a; c.fillStyle = '#fff'; c.beginPath(); c.arc(p.x, p.y, p.r, 0, TAU); c.fill();
        if (page) { c.globalAlpha = p.a * .55; c.strokeStyle = 'rgba(120,140,175,1)'; c.lineWidth = .8; c.stroke(); }  // shows on white pages too
      }
    },
    sparkles: {
      n: function (w, h) { return Math.min(50, Math.round(w * h / 14000)); },
      make: function (w, h) { return { x: rnd(0, w), y: rnd(0, h), r: rnd(1.5, 3.8), ph: rnd(0, TAU), sp: rnd(.6, 1.6), col: Math.random() < .5 ? '#FFF7C2' : '#ffffff' }; },
      step: function () { return true; },
      draw: function (c, p, t) {
        var a = (Math.sin(t / 500 * p.sp + p.ph) + 1) / 2; if (a < .05) return;
        c.globalAlpha = a; c.fillStyle = p.col; c.beginPath();
        var r = p.r * (0.6 + a * .6);
        c.moveTo(p.x, p.y - r * 2); c.quadraticCurveTo(p.x, p.y, p.x + r * 2, p.y); c.quadraticCurveTo(p.x, p.y, p.x, p.y + r * 2);
        c.quadraticCurveTo(p.x, p.y, p.x - r * 2, p.y); c.quadraticCurveTo(p.x, p.y, p.x, p.y - r * 2); c.fill();
      }
    },
    confetti: {
      n: function (w, h) { return Math.min(70, Math.round(w * h / 10000)); },
      make: function (w, h, fresh) { return { x: rnd(0, w), y: fresh ? rnd(-h, 0) : rnd(0, h), w: rnd(4, 8), h: rnd(7, 12), vy: rnd(.8, 1.8), rot: rnd(0, TAU), vr: rnd(-.08, .08), ph: rnd(0, TAU), col: CONFETTI[Math.floor(Math.random() * CONFETTI.length)] }; },
      step: function (p, w, h, t) { p.y += p.vy; p.x += Math.sin(t / 600 + p.ph) * .6; p.rot += p.vr; return p.y < h + 12; },
      draw: function (c, p) { c.globalAlpha = .95; c.save(); c.translate(p.x, p.y); c.rotate(p.rot); c.scale(1, Math.cos(p.rot * 2)); c.fillStyle = p.col; c.fillRect(-p.w / 2, -p.h / 2, p.w, p.h); c.restore(); }
    },
    lanterns: {
      n: function (w, h) { return Math.min(16, Math.max(6, Math.round(w / 90))); },
      make: function (w, h, fresh) { return { x: rnd(0, w), y: fresh ? rnd(h, h * 1.6) : rnd(0, h), s: rnd(.6, 1.15), vy: rnd(.18, .45), ph: rnd(0, TAU) }; },
      step: function (p, w, h, t) { p.y -= p.vy; p.x += Math.sin(t / 1400 + p.ph) * .25; return p.y > -40; },
      draw: function (c, p, t) {
        var fl = .8 + Math.sin(t / 220 + p.ph) * .12, s = p.s;
        var g = c.createRadialGradient(p.x, p.y, 0, p.x, p.y, 26 * s);
        g.addColorStop(0, 'rgba(255,200,90,' + (.55 * fl) + ')'); g.addColorStop(1, 'rgba(255,170,60,0)');
        c.globalAlpha = 1; c.fillStyle = g; c.beginPath(); c.arc(p.x, p.y, 26 * s, 0, TAU); c.fill();
        c.fillStyle = 'rgba(255,214,120,' + (.95 * fl) + ')';
        c.beginPath(); c.ellipse ? c.ellipse(p.x, p.y, 7 * s, 10 * s, 0, 0, TAU) : c.arc(p.x, p.y, 8 * s, 0, TAU); c.fill();
        c.fillStyle = 'rgba(150,80,20,.8)'; c.fillRect(p.x - 4 * s, p.y + 9 * s, 8 * s, 2.5 * s);
      }
    },
    petals: {
      n: function (w, h) { return Math.min(40, Math.round(w * h / 16000)); },
      make: function (w, h, fresh) { return { x: rnd(0, w), y: fresh ? rnd(-h, 0) : rnd(0, h), s: rnd(4, 8), vy: rnd(.5, 1.2), rot: rnd(0, TAU), vr: rnd(-.03, .03), ph: rnd(0, TAU), col: PETALS[Math.floor(Math.random() * PETALS.length)] }; },
      step: function (p, w, h, t) { p.y += p.vy; p.x += Math.sin(t / 800 + p.ph) * .8; p.rot += p.vr; return p.y < h + 10; },
      draw: function (c, p) { c.globalAlpha = .9; c.save(); c.translate(p.x, p.y); c.rotate(p.rot); c.fillStyle = p.col; c.beginPath();
        if (c.ellipse) c.ellipse(0, 0, p.s, p.s / 2.2, 0, 0, TAU); else c.arc(0, 0, p.s / 1.6, 0, TAU); c.fill(); c.restore(); }
    }
  };

  function start(host, effect, opts) {
    opts = opts || {};
    var kind = KINDS[effect];
    if (!kind || reduce || !host) return function () {};
    var page = !!opts.page;
    var cv = document.createElement('canvas');
    cv.className = page ? 'sg-fx sg-fx-page' : 'sg-fx';
    cv.setAttribute('aria-hidden', 'true');
    (page ? document.body : host).appendChild(cv);
    var c = cv.getContext('2d'), dpr = Math.min(window.devicePixelRatio || 1, 2), w = 0, h = 0, parts = [], raf = 0, alive = true;
    function size() {
      var r = page ? { width: innerWidth, height: innerHeight } : host.getBoundingClientRect();
      w = Math.max(1, r.width); h = Math.max(1, r.height);
      cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr); c.setTransform(dpr, 0, 0, dpr, 0, 0);
      var n = kind.n(w, h) * (page ? .6 : 1);
      while (parts.length < n) parts.push(kind.make(w, h, false));
      parts.length = Math.round(n);
    }
    function frame(t) {
      if (!alive) return;
      c.clearRect(0, 0, w, h);
      for (var i = 0; i < parts.length; i++) {
        if (!kind.step(parts[i], w, h, t)) parts[i] = kind.make(w, h, true);
        kind.draw(c, parts[i], t, page);
      }
      c.globalAlpha = 1;
      raf = requestAnimationFrame(frame);
    }
    size(); raf = requestAnimationFrame(frame);
    var ro = window.ResizeObserver ? new ResizeObserver(size) : null;
    if (ro && !page) ro.observe(host); else addEventListener('resize', size);
    return function stop() { alive = false; cancelAnimationFrame(raf); if (ro) ro.disconnect(); removeEventListener('resize', size); cv.remove(); };
  }

  var lottieReady = null;
  function loadLottie() {
    if (window.lottie) return Promise.resolve(window.lottie);
    if (!lottieReady) lottieReady = new Promise(function (ok, bad) {
      var s = document.createElement('script');
      s.src = 'https://cdn.jsdelivr.net/npm/lottie-web@5.12.2/build/player/lottie.min.js';
      s.onload = function () { ok(window.lottie); }; s.onerror = bad; document.head.appendChild(s);
    });
    return lottieReady;
  }
  function lottie(el, url) {
    if (!el || !url) return function () {};
    var anim = null, gone = false;
    loadLottie().then(function (L) {
      if (gone) return;
      anim = L.loadAnimation({ container: el, renderer: 'svg', loop: true, autoplay: !reduce, path: url,
                               rendererSettings: { preserveAspectRatio: 'xMidYMid meet' } });
      if (reduce) anim.addEventListener('DOMLoaded', function () { anim.goToAndStop(0, true); });
    }).catch(function () { el.hidden = true; });
    return function () { gone = true; if (anim) anim.destroy(); el.innerHTML = ''; };
  }

  window.SeasonFx = { start: start, lottie: lottie };
})();
