// Fayl yuklash zonasi: sudrab tashlash, tanlangan fayllar ro'yxati va taxminiy turi.
// Haqiqiy tur serverda fayl ichidagi "imzo" bo'yicha aniqlanadi.
(function () {
  'use strict';
  const TYPES = {
    pdf: ['PDF', 'bi-file-earmark-pdf-fill', '#ef4444'],
    pptx: ['Slaydlar', 'bi-file-earmark-slides-fill', '#f59e0b'], ppt: ['Slaydlar (eski)', 'bi-file-earmark-slides-fill', '#f59e0b'],
    docx: ['Word', 'bi-file-earmark-word-fill', '#3b82f6'], doc: ['Word (eski)', 'bi-file-earmark-word-fill', '#3b82f6'],
    html: ['HTML sahifa', 'bi-filetype-html', '#0ea5e9'], htm: ['HTML sahifa', 'bi-filetype-html', '#0ea5e9'],
    md: ['Markdown matn', 'bi-markdown-fill', '#8b5cf6'], txt: ['Matn', 'bi-file-earmark-text-fill', '#64748b'],
    mp4: ['Video', 'bi-file-earmark-play-fill', '#ec4899'], webm: ['Video', 'bi-file-earmark-play-fill', '#ec4899'],
    mov: ['Video', 'bi-file-earmark-play-fill', '#ec4899'], m4v: ['Video', 'bi-file-earmark-play-fill', '#ec4899'], ogg: ['Video', 'bi-file-earmark-play-fill', '#ec4899'],
  };
  const fmtSize = (b) => b > 1048576 ? (b / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(b / 1024)) + ' KB';
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  document.querySelectorAll('[data-dropzone]').forEach((zone) => {
    const input = zone.querySelector('input[type=file]');
    const list = zone.querySelector('.dz-list');
    const render = () => {
      list.innerHTML = '';
      [...input.files].forEach((f) => {
        const ext = (f.name.split('.').pop() || '').toLowerCase();
        const [label, icon, color] = TYPES[ext] || ['Yuklab olinadigan fayl', 'bi-file-earmark-arrow-down-fill', '#64748b'];
        list.insertAdjacentHTML('beforeend',
          `<li><i class="bi ${icon}" style="color:${color}"></i><span class="dz-name">${esc(f.name)}</span>` +
          `<span class="dz-type">${label}</span><span class="dz-size">${fmtSize(f.size)}</span></li>`);
      });
      zone.classList.toggle('has-files', input.files.length > 0);
    };
    input.addEventListener('change', render);
    ['dragenter', 'dragover'].forEach((ev) => zone.addEventListener(ev, (e) => { e.preventDefault(); zone.classList.add('drag'); }));
    ['dragleave', 'drop'].forEach((ev) => zone.addEventListener(ev, (e) => { e.preventDefault(); zone.classList.remove('drag'); }));
    zone.addEventListener('drop', (e) => {
      if (!e.dataTransfer.files.length) return;
      const dt = new DataTransfer();
      const files = input.multiple ? [...e.dataTransfer.files] : [e.dataTransfer.files[0]];
      files.forEach((f) => dt.items.add(f));
      input.files = dt.files;
      render();
    });
  });
})();
