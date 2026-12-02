// O'quv yo'li konstruktori: qo'shish, sudrab tartiblash (sichqoncha va barmoq), majburiy/ixtiyoriy, o'chirish.
(function () {
  'use strict';
  const data = JSON.parse(document.getElementById('builderData').textContent);
  const META = {
    book: { label: 'Kitob', icon: 'bi-book', cls: 'ico-indigo' },
    material: { label: 'Material', icon: 'bi-file-earmark-richtext', cls: 'ico-teal' },
    lab: { label: 'Laboratoriya', icon: 'bi-cpu', cls: 'ico-amber' },
    assignment: { label: 'Vazifa', icon: 'bi-journal-check', cls: 'ico-rose' },
  };
  const byKey = {};
  Object.entries(data.catalog).forEach(([t, arr]) => arr.forEach((it) => { byKey[t + ':' + it.id] = it; }));
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  let rows = data.steps.filter((s) => byKey[s.type + ':' + s.target]).map((s) => ({ id: s.id, type: s.type, target: s.target, required: s.required }));
  let tab = 'book';
  const list = document.getElementById('builderList');
  const empty = document.getElementById('builderEmpty');
  const picker = document.getElementById('pickerList');
  const search = document.getElementById('pickerSearch');
  const withChildren = document.getElementById('withChildren');

  const has = (t, id) => rows.some((r) => r.type === t && String(r.target) === String(id));
  function add(t, id, required = true) {
    if (has(t, id) || !byKey[t + ':' + id]) return false;
    rows.push({ id: '', type: t, target: id, required });
    return true;
  }

  function renderRows() {
    list.innerHTML = rows.map((r, i) => {
      const it = byKey[r.type + ':' + r.target], m = META[r.type];
      return `<li class="builder-row" draggable="true" data-i="${i}">
        <span class="handle" title="Sudrang"><i class="bi bi-grip-vertical"></i></span>
        <span class="num">${i + 1}</span>
        <span class="type-ico ${m.cls}"><i class="bi ${m.icon}"></i></span>
        <span class="title">${esc(it.title)}${it.draft ? ' <span class="badge-custom badge-amber">qoralama</span>' : ''}<small>${m.label} · ${esc(it.sub)}</small></span>
        <label class="req"><input type="checkbox" class="form-check-input js-req" ${r.required ? 'checked' : ''}> Majburiy</label>
        <span class="d-flex gap-1">
          <button type="button" class="btn btn-sm btn-outline-secondary js-up" aria-label="Yuqoriga" ${i === 0 ? 'disabled' : ''}><i class="bi bi-arrow-up"></i></button>
          <button type="button" class="btn btn-sm btn-outline-secondary js-down" aria-label="Pastga" ${i === rows.length - 1 ? 'disabled' : ''}><i class="bi bi-arrow-down"></i></button>
          <button type="button" class="btn btn-sm btn-outline-danger js-del" aria-label="Olib tashlash"><i class="bi bi-x-lg"></i></button>
        </span>
      </li>`;
    }).join('');
    empty.style.display = rows.length ? 'none' : '';
    document.getElementById('stepCount').textContent = rows.length ? `(${rows.length} ta)` : '';
  }

  function renderPicker() {
    const q = search.value.trim().toLowerCase();
    const arr = (data.catalog[tab] || []).filter((it) => !q || (it.title + ' ' + it.sub).toLowerCase().includes(q));
    document.getElementById('withChildrenWrap').style.display = tab === 'book' ? '' : 'none';
    picker.innerHTML = arr.length ? arr.map((it) => {
      const added = has(tab, it.id);
      const kids = tab === 'book' && it.children.length ? ` · ${it.children.length} ta lab/vazifa` : '';
      return `<div class="picker-item ${added ? 'added' : ''}">
        <span class="type-ico ${META[tab].cls}" style="width:30px;height:30px;border-radius:9px;display:grid;place-items:center;color:#fff"><i class="bi ${META[tab].icon}"></i></span>
        <span class="t">${esc(it.title)}${it.draft ? ' <span class="badge-custom badge-amber">qoralama</span>' : ''}<small>${esc(it.sub)}${kids}</small></span>
        <button type="button" class="btn btn-sm ${added ? 'btn-outline-success' : 'btn-orange'} js-add" data-id="${it.id}" ${added ? 'disabled' : ''}>
          ${added ? '<i class="bi bi-check2"></i> Qo\'shilgan' : '<i class="bi bi-plus-lg"></i> Qo\'shish'}</button>
      </div>`;
    }).join('') : '<div class="text-muted small p-3 text-center">Hech narsa topilmadi.</div>';
  }

  const render = () => { renderRows(); renderPicker(); };

  picker.addEventListener('click', (e) => {
    const b = e.target.closest('.js-add'); if (!b) return;
    const id = +b.dataset.id;
    add(tab, id);
    if (tab === 'book' && withChildren.checked) {
      (byKey['book:' + id].children || []).forEach(([t, cid]) => add(t, cid));
    }
    render();
  });
  list.addEventListener('click', (e) => {
    const li = e.target.closest('.builder-row'); if (!li) return;
    const i = +li.dataset.i;
    if (e.target.closest('.js-del')) rows.splice(i, 1);
    else if (e.target.closest('.js-up') && i > 0) [rows[i - 1], rows[i]] = [rows[i], rows[i - 1]];
    else if (e.target.closest('.js-down') && i < rows.length - 1) [rows[i + 1], rows[i]] = [rows[i], rows[i + 1]];
    else return;
    render();
  });
  list.addEventListener('change', (e) => {
    if (!e.target.classList.contains('js-req')) return;
    rows[+e.target.closest('.builder-row').dataset.i].required = e.target.checked;
  });
  document.querySelectorAll('.picker-tabs button').forEach((b) => b.addEventListener('click', () => {
    document.querySelectorAll('.picker-tabs button').forEach((x) => x.classList.toggle('active', x === b));
    tab = b.dataset.tab; renderPicker();
  }));
  search.addEventListener('input', renderPicker);
  document.getElementById('clearSteps').addEventListener('click', () => {
    if (rows.length && confirm("Barcha qadamlar ro'yxatdan olib tashlansinmi? (Saqlamaguningizcha hech narsa o'chmaydi)")) { rows = []; render(); }
  });

  // --- Sichqoncha bilan sudrash (HTML5) ---
  let dragFrom = null;
  list.addEventListener('dragstart', (e) => { const li = e.target.closest('.builder-row'); if (!li) return; dragFrom = +li.dataset.i; li.classList.add('dragging'); e.dataTransfer.effectAllowed = 'move'; });
  list.addEventListener('dragend', () => { dragFrom = null; list.querySelectorAll('.dragging,.drop-target').forEach((x) => x.classList.remove('dragging', 'drop-target')); });
  list.addEventListener('dragover', (e) => { e.preventDefault(); const li = e.target.closest('.builder-row'); list.querySelectorAll('.drop-target').forEach((x) => x.classList.remove('drop-target')); if (li) li.classList.add('drop-target'); });
  list.addEventListener('drop', (e) => {
    e.preventDefault(); const li = e.target.closest('.builder-row'); if (!li || dragFrom === null) return;
    const to = +li.dataset.i; const [m] = rows.splice(dragFrom, 1); rows.splice(to, 0, m); render();
  });
  // --- Barmoq bilan sudrash (telefon) ---
  let touchFrom = null;
  list.addEventListener('touchstart', (e) => { const h = e.target.closest('.handle'); if (!h) return; touchFrom = +h.closest('.builder-row').dataset.i; }, { passive: true });
  list.addEventListener('touchmove', (e) => {
    if (touchFrom === null) return; e.preventDefault();
    const t = e.touches[0]; const el = document.elementFromPoint(t.clientX, t.clientY);
    list.querySelectorAll('.drop-target').forEach((x) => x.classList.remove('drop-target'));
    const li = el && el.closest('.builder-row'); if (li) li.classList.add('drop-target');
  }, { passive: false });
  list.addEventListener('touchend', () => {
    const li = list.querySelector('.drop-target');
    if (touchFrom !== null && li) { const to = +li.dataset.i; const [m] = rows.splice(touchFrom, 1); rows.splice(to, 0, m); render(); }
    touchFrom = null; list.querySelectorAll('.drop-target').forEach((x) => x.classList.remove('drop-target'));
  });

  // --- Yuborishda qadamlarni yashirin maydonlarga yozish ---
  document.getElementById('pathForm').addEventListener('submit', function () {
    this.querySelectorAll('.js-row-input').forEach((x) => x.remove());
    document.getElementById('builderFlag').value = '1';
    rows.forEach((r) => {
      [['row_id', r.id || ''], ['row_type', r.type], ['row_target', r.target], ['row_req', r.required ? '1' : '0']].forEach(([n, v]) => {
        const inp = document.createElement('input');
        inp.type = 'hidden'; inp.name = n; inp.value = v; inp.className = 'js-row-input';
        this.appendChild(inp);
      });
    });
  });

  render();
})();
