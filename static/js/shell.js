// Ilova qobig'i: kun/tun mavzusi, yig'iladigan sidebar, suzuvchi pastki navigatsiya.
(function () {
  'use strict';
  const root = document.documentElement;

  /* ---------- 1. Mavzu (Kun / Tun rejimi) ---------- */
  function syncThemeUI(t) {
    const isLight = t === 'light';
    const nextLabel = isLight ? "Tungi mavzuga o'tish" : "Yorug' mavzuga o'tish";
    const btn = document.getElementById('themeToggle');
    if (btn) {
      btn.setAttribute('aria-label', nextLabel);
      btn.setAttribute('title', nextLabel);
      btn.setAttribute('aria-pressed', isLight ? 'true' : 'false');
    }
    document.querySelectorAll('.js-theme-sheet-label').forEach((el) => {
      el.textContent = nextLabel;
    });
  }

  function applyTheme(t) {
    const next = t === 'light' ? 'light' : 'dark';
    root.setAttribute('data-theme', next);
    root.setAttribute('data-bs-theme', next);
    const m = document.getElementById('metaThemeColor');
    if (m) m.setAttribute('content', next === 'light' ? '#f4f6fb' : '#0a0f1e');
    try { localStorage.setItem('km-theme', next); } catch (e) { /* xususiy rejim */ }
    syncThemeUI(next);
    document.dispatchEvent(new CustomEvent('km:theme', { detail: next }));
  }

  const toggleTheme = () => {
    const cur = root.getAttribute('data-theme') === 'light' ? 'light' : 'dark';
    applyTheme(cur === 'light' ? 'dark' : 'light');
  };

  syncThemeUI(root.getAttribute('data-theme') || 'dark');

  document.addEventListener('click', (e) => {
    const trigger = e.target.closest('#themeToggle, .js-theme-toggle');
    if (trigger) {
      e.preventDefault();
      toggleTheme();
    }
  });

  /* ---------- 2. Sidebar yig'ish (kompyuterda) ---------- */
  document.getElementById('sbCollapse')?.addEventListener('click', () => {
    const c = root.classList.toggle('sb-collapsed');
    try { localStorage.setItem('km-sidebar', c ? 'collapsed' : 'open'); } catch (e) { /* */ }
    window.dispatchEvent(new Event('resize'));
  });

  /* ---------- 3. Pastki suzuvchi navigatsiya: faol kapsula animatsiyasi ---------- */
  const nav = document.getElementById('bottomNav');
  if (nav) {
    const ind = nav.querySelector('.bn-indicator');
    const items = [...nav.querySelectorAll('a')];
    const current = nav.querySelector('.active');
    const moveTo = (el, instant) => {
      if (!ind || !el || !el.offsetWidth) {
        nav.classList.remove('ready');
        return;
      }
      if (instant) ind.style.transition = 'none';
      ind.style.width = el.offsetWidth + 'px';
      ind.style.transform = `translateX(${el.offsetLeft}px)`;
      if (instant) {
        void ind.offsetWidth;
        ind.style.transition = '';
      }
      nav.classList.add('ready');
    };
    requestAnimationFrame(() => moveTo(current, true));
    items.forEach((el) => el.addEventListener('click', () => {
      items.forEach((x) => x.classList.remove('active'));
      el.classList.add('active');
      moveTo(el, false);
    }));
    window.addEventListener('resize', () => moveTo(nav.querySelector('.active'), true));
    window.addEventListener('pageshow', () => {
      items.forEach((x) => x.classList.toggle('active', x === current));
      moveTo(current, true);
    });
  }

  /* ---------- 4. Faqat ekran klaviaturasi ochilganda pastki menyuni vaqtincha yashirish (skrollda har doim joyida turadi!) ---------- */
  const mobile = window.matchMedia('(max-width: 991.98px)');
  const isField = (el) => Boolean(el && (
    el.matches('input:not([type=checkbox]):not([type=radio]):not([type=button]):not([type=submit]):not([type=file]), textarea, [contenteditable="true"]') ||
    el.closest('.CodeMirror')
  ));
  let kbTimer = null;

  const updateKbState = () => {
    if (!mobile.matches) {
      document.body.classList.remove('kb-open');
      return;
    }
    const active = isField(document.activeElement);
    const vv = window.visualViewport;
    const shrunk = vv ? (window.innerHeight - vv.height > 140) : true;
    document.body.classList.toggle('kb-open', active && shrunk);
  };

  document.addEventListener('focusin', (e) => {
    if (!mobile.matches || !isField(e.target)) return;
    clearTimeout(kbTimer);
    setTimeout(updateKbState, 80);
  });
  document.addEventListener('focusout', () => {
    clearTimeout(kbTimer);
    kbTimer = setTimeout(() => {
      if (!isField(document.activeElement)) document.body.classList.remove('kb-open');
    }, 120);
  });
  if (window.visualViewport) {
    window.visualViewport.addEventListener('resize', updateKbState);
  }

  /* ---------- 5. Parolni ko'rsatish / yashirish tugmalari ---------- */
  document.addEventListener('click', (e) => {
    const btn = e.target.closest('.js-pw-toggle');
    if (!btn) return;
    const group = btn.closest('.input-group');
    const inp = group ? group.querySelector('input') : null;
    if (!inp) return;
    const show = inp.type === 'password';
    inp.type = show ? 'text' : 'password';
    const ico = btn.querySelector('i');
    if (ico) ico.className = show ? 'bi bi-eye-slash' : 'bi bi-eye';
    btn.setAttribute('aria-label', show ? 'Parolni yashirish' : "Parolni ko'rsatish");
  });
})();
