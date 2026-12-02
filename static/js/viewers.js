// Material ko'ruvchilari: PDF (PDF.js — telefonda ham ishlaydi), slaydlar, to'liq ekran.
const scriptEl = document.getElementById('viewersScript');

function fullscreen(el) {
  if (!el) return;
  if (document.fullscreenElement) { document.exitFullscreen(); return; }
  const req = el.requestFullscreen || el.webkitRequestFullscreen;
  if (req) req.call(el);
}

/* ---------------- PDF ---------------- */
async function initPdf(root) {
  const wrap = root.querySelector('.js-pages-wrap');
  const pageEl = root.querySelector('.js-page');
  const pagesEl = root.querySelector('.js-pages');
  let pdfjs;
  try {
    pdfjs = await import(scriptEl.dataset.pdfjs);
    pdfjs.GlobalWorkerOptions.workerSrc = root.dataset.worker;
  } catch (e) {
    wrap.innerHTML = '<div class="viewer-loading">PDF ko\'ruvchini yuklab bo\'lmadi. Yuqoridagi tugma orqali yuklab oling.</div>';
    return;
  }
  let doc;
  try {
    doc = await pdfjs.getDocument({ url: root.dataset.pdfSrc, isEvalSupported: false }).promise;
  } catch (e) {
    wrap.innerHTML = '<div class="viewer-loading">Hujjatni ochib bo\'lmadi (fayl buzilgan bo\'lishi mumkin).</div>';
    return;
  }
  pagesEl.textContent = doc.numPages;
  wrap.innerHTML = '';
  let zoom = 1;                      // kenglikka moslashga nisbatan
  const dpr = Math.min(window.devicePixelRatio || 1, 2.5);
  const slots = [];
  const first = await doc.getPage(1);
  const baseVp = first.getViewport({ scale: 1 });
  const ratio = baseVp.height / baseVp.width;

  const fitWidth = () => Math.max(240, wrap.clientWidth - (window.innerWidth < 576 ? 12 : 24));
  function sizeSlot(slot) {
    const w = Math.round(fitWidth() * zoom);
    slot.el.style.width = w + 'px';
    slot.el.style.height = Math.round(w * (slot.ratio || ratio)) + 'px';
  }
  for (let i = 1; i <= doc.numPages; i++) {
    const el = document.createElement('div');
    el.className = 'pdf-page';
    el.dataset.page = i;
    el.innerHTML = `<span class="pg-label">${i}</span>`;
    wrap.appendChild(el);
    const slot = { el, n: i, rendered: 0, ratio: null, task: null };
    slots.push(slot);
    sizeSlot(slot);
  }

  async function render(slot) {
    const want = zoom;
    if (slot.rendered === want || slot.busy) return;
    slot.busy = true;
    try {
      const page = await doc.getPage(slot.n);
      const vp1 = page.getViewport({ scale: 1 });
      slot.ratio = vp1.height / vp1.width;
      sizeSlot(slot);
      const scale = (fitWidth() * zoom) / vp1.width;
      const vp = page.getViewport({ scale: scale * dpr });
      const canvas = document.createElement('canvas');
      canvas.width = Math.floor(vp.width); canvas.height = Math.floor(vp.height);
      canvas.style.width = '100%'; canvas.style.height = '100%';
      await page.render({ canvasContext: canvas.getContext('2d'), viewport: vp }).promise;
      slot.el.querySelector('canvas')?.remove();
      slot.el.prepend(canvas);
      slot.rendered = want;
    } catch (e) { /* sahifa chizilmadi */ }
    slot.busy = false;
    if (slot.rendered !== zoom && slot.visible) render(slot);
  }

  const io = new IntersectionObserver((entries) => {
    for (const en of entries) {
      const slot = slots[+en.target.dataset.page - 1];
      slot.visible = en.isIntersecting;
      if (en.isIntersecting) render(slot);
    }
  }, { rootMargin: '600px 0px' });
  slots.forEach(s => io.observe(s.el));

  const counter = new IntersectionObserver((entries) => {
    for (const en of entries) if (en.isIntersecting) pageEl.textContent = en.target.dataset.page;
  }, { rootMargin: '-45% 0px -50% 0px' });
  slots.forEach(s => counter.observe(s.el));

  function setZoom(z) {
    zoom = Math.min(3, Math.max(0.5, z));
    slots.forEach(s => { sizeSlot(s); if (s.visible) render(s); });
  }
  root.querySelector('.js-zoom-in')?.addEventListener('click', () => setZoom(zoom + 0.25));
  root.querySelector('.js-zoom-out')?.addEventListener('click', () => setZoom(zoom - 0.25));
  let rt = null;
  window.addEventListener('resize', () => { clearTimeout(rt); rt = setTimeout(() => setZoom(zoom), 200); });
}

/* ---------------- Slaydlar ---------------- */
function initDeck(deck) {
  const track = deck.querySelector('.js-track');
  const slides = [...track.querySelectorAll('.slide')];
  const dots = [...deck.querySelectorAll('.js-dot')];
  const cur = deck.querySelector('.js-cur');
  let index = 0;
  const go = (i) => {
    index = Math.max(0, Math.min(slides.length - 1, i));
    track.scrollTo({ left: slides[index].offsetLeft - track.offsetLeft, behavior: 'smooth' });
  };
  const io = new IntersectionObserver((entries) => {
    for (const en of entries) {
      if (en.isIntersecting && en.intersectionRatio > 0.6) {
        index = slides.indexOf(en.target);
        cur.textContent = index + 1;
        dots.forEach((d, k) => d.classList.toggle('active', k === index));
      }
    }
  }, { root: track, threshold: [0.6] });
  slides.forEach(s => io.observe(s));
  deck.querySelector('.js-prev')?.addEventListener('click', () => go(index - 1));
  deck.querySelector('.js-next')?.addEventListener('click', () => go(index + 1));
  deck.querySelector('.js-full')?.addEventListener('click', () => fullscreen(deck));
  dots.forEach((d, k) => d.addEventListener('click', () => go(k)));
  track.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowRight' || e.key === 'PageDown') { e.preventDefault(); go(index + 1); }
    if (e.key === 'ArrowLeft' || e.key === 'PageUp') { e.preventDefault(); go(index - 1); }
  });
  document.addEventListener('keydown', (e) => {
    if (document.fullscreenElement !== deck) return;
    if (e.key === 'ArrowRight' || e.key === ' ') go(index + 1);
    if (e.key === 'ArrowLeft') go(index - 1);
  });
}

document.querySelectorAll('[data-pdf-src]').forEach(initPdf);
document.querySelectorAll('.slide-deck').forEach(initDeck);
const hv = document.getElementById('htmlViewer');
hv?.querySelector('.js-full')?.addEventListener('click', () => fullscreen(hv));
