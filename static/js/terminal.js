(function () {
  'use strict';
  const root = document.getElementById('termRoot');
  if (!root) return;

  const LANGS = JSON.parse(document.getElementById('termLanguages').textContent);
  const byCode = Object.fromEntries(LANGS.map(l => [l.code, l]));
  const runUrl = root.dataset.runUrl;
  const maxCode = parseInt(root.dataset.maxCode || '20000', 10);
  const storeKey = code => `pysphere:terminal:${root.dataset.user}:${code}`;

  const $ = id => document.getElementById(id);
  const langSel = $('termLang'), out = $('termOut'), stdinEl = $('termStdin');
  const runBtn = $('termRun'), offNote = $('termOffNote');

  const esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const csrf = () => {
    const el = document.querySelector('[name=csrfmiddlewaretoken]');
    if (el) return el.value;
    const m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
    return m ? decodeURIComponent(m[1]) : '';
  };

  let editor = null;
  const ta = $('termCode');
  if (window.CodeMirror) {
    editor = CodeMirror.fromTextArea(ta, {
      lineNumbers: true, theme: 'material-darker', indentUnit: 4, tabSize: 4,
      matchBrackets: true, autoCloseBrackets: true, lineWrapping: false,
      extraKeys: {
        'Ctrl-Enter': () => run(), 'Cmd-Enter': () => run(),
        Tab: cm => cm.somethingSelected() ? cm.indentSelection('add') : cm.replaceSelection(cm.getOption('indentWithTabs') ? '\t' : ' '.repeat(cm.getOption('indentUnit')), 'end'),
      },
    });
  }
  const getCode = () => editor ? editor.getValue() : ta.value;
  const setCode = v => { editor ? editor.setValue(v) : (ta.value = v); updateCount(); };

  function updateCount() {
    const n = getCode().length;
    $('termCharCount').textContent = `${n} / ${maxCode}`;
    $('termCharCount').classList.toggle('text-danger', n > maxCode);
  }

  let current = null;
  function saveDraft() {
    if (!current) return;
    try { localStorage.setItem(storeKey(current), getCode()); } catch (e) { /* xotira to'la */ }
  }
  function selectLang(code) {
    saveDraft();
    const l = byCode[code] || LANGS[0];
    current = l.code;
    langSel.value = l.code;
    $('termFileName').textContent = l.file;
    if (editor) {
      editor.setOption('mode', l.mode);
      editor.setOption('indentWithTabs', l.code === 'go');
    }
    let saved = null;
    try { saved = localStorage.getItem(storeKey(l.code)); } catch (e) { saved = null; }
    setCode(saved !== null && saved.trim() ? saved : l.sample);
    if (!l.available) {
      offNote.querySelector('span').textContent = `${l.name} uchun serverda ijro muhiti o'rnatilmagan yoki administrator tomonidan o'chirilgan. Kod yozishingiz mumkin, lekin ishga tushmaydi.`;
      offNote.classList.remove('d-none');
    } else {
      offNote.classList.add('d-none');
    }
    const url = new URL(window.location.href);
    url.searchParams.set('til', l.code);
    history.replaceState(null, '', url);
  }

  function print(html) {
    out.insertAdjacentHTML('beforeend', html);
    out.scrollTop = out.scrollHeight;
  }

  function renderTable(cols, rows) {
    if (!cols.length) return '<span class="t-dim">(so\'rov bajarildi, natija jadvali yo\'q)</span>\n';
    let h = '<table><thead><tr>' + cols.map(c => `<th>${esc(c)}</th>`).join('') + '</tr></thead><tbody>';
    h += rows.map(r => '<tr>' + r.map(c => `<td>${esc(c)}</td>`).join('') + '</tr>').join('');
    return h + `</tbody></table><span class="t-dim">${rows.length} ta qator</span>\n`;
  }

  const STATUS_TEXT = {
    accepted: ['t-ok', 'Dastur muvaffaqiyatli yakunlandi'],
    runtime_error: ['t-err', 'Bajarilish xatosi'],
    compilation_error: ['t-err', 'Kompilyatsiya xatosi'],
    time_limit_exceeded: ['t-warn', 'Vaqt chegarasidan oshdi'],
    memory_limit_exceeded: ['t-warn', 'Xotira chegarasidan oshdi'],
    runtime_unavailable: ['t-warn', 'Ijro muhiti mavjud emas'],
  };

  let busy = false;
  async function run() {
    if (busy) return;
    const code = getCode();
    if (!code.trim()) { print('<span class="t-warn">Kod bo\'sh.</span>\n'); return; }
    if (code.length > maxCode) { print(`<span class="t-err">Kod juda uzun (maksimal ${maxCode} belgi).</span>\n`); return; }
    const l = byCode[current];
    const stdin = stdinEl.value;
    busy = true;
    runBtn.disabled = true;
    if (fab) fab.classList.add('busy');
    runBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span> Bajarilmoqda...';
    saveDraft();
    if (out.querySelector('.t-dim') && out.childElementCount === 1 && !out.dataset.used) out.innerHTML = '';
    out.dataset.used = '1';
    if (isMobile()) out.closest('.term-window').scrollIntoView({ behavior: 'smooth', block: 'start' });
    print(`<span class="t-prompt">$</span> <span class="t-cmd">${esc(l.cmd)}</span>\n`);
    if (stdin.trim()) print(`<span class="t-in">${esc(stdin.replace(/\s+$/, ''))}</span>\n<span class="t-dim">─── chiqish ───</span>\n`);
    const pending = document.createElement('span');
    pending.className = 'term-cursor';
    out.appendChild(pending);
    try {
      const resp = await fetch(runUrl, {
        method: 'POST', credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf() },
        body: JSON.stringify({ language: l.code, code, stdin }),
      });
      let data;
      try { data = await resp.json(); } catch (e) { data = { ok: false, error: `Server javobi noto'g'ri (HTTP ${resp.status}).` }; }
      pending.remove();
      if (!data.ok) {
        print(`<span class="t-err">${esc(data.error || 'Xatolik')}</span>\n\n`);
        return;
      }
      if (data.compiler_output && data.status === 'compilation_error') print(`<span class="t-err">${esc(data.compiler_output)}</span>\n`);
      if (l.code === 'sql' && data.status === 'accepted') print(renderTable(data.columns || [], data.rows || []));
      else if (data.stdout) print(esc(data.stdout) + (data.stdout.endsWith('\n') ? '' : '\n'));
      if (data.stderr) print(`<span class="t-err">${esc(data.stderr)}</span>` + (data.stderr.endsWith('\n') ? '' : '\n'));
      if (data.error && !(data.stderr && data.stderr.includes(data.error))) print(`<span class="t-err">${esc(data.error)}</span>\n`);
      const [cls, label] = STATUS_TEXT[data.status] || ['t-dim', data.status];
      print(`<span class="${cls}">[${esc(label)}]</span> <span class="t-dim">${data.time_ms} ms</span>\n\n`);
    } catch (e) {
      pending.remove();
      print('<span class="t-err">Server bilan aloqa uzildi. Internetni tekshiring.</span>\n\n');
    } finally {
      busy = false;
      runBtn.disabled = false;
      if (fab) fab.classList.remove('busy');
      runBtn.innerHTML = '<i class="bi bi-play-fill"></i> Ishga tushirish <span class="d-none d-md-inline opacity-75 small">(Ctrl+Enter)</span>';
    }
  }

  langSel.addEventListener('change', () => selectLang(langSel.value));
  runBtn.addEventListener('click', run);
  const fab = $('termFab');
  if (fab) fab.addEventListener('click', () => { run(); });
  // Telefonda natija ko'rinishi uchun terminal oynasiga suriladi
  const isMobile = () => window.matchMedia('(max-width: 991.98px)').matches;
  $('termClear').addEventListener('click', () => { out.innerHTML = ''; });
  $('termSample').addEventListener('click', () => {
    if (getCode().trim() && !confirm('Joriy kod namunaviy kod bilan almashtirilsinmi?')) return;
    setCode(byCode[current].sample);
    saveDraft();
  });
  $('termDownload').addEventListener('click', () => {
    const blob = new Blob([getCode()], { type: 'text/plain;charset=utf-8' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = byCode[current].file;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  });
  stdinEl.addEventListener('keydown', e => { if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); run(); } });
  if (editor) {
    let t = null;
    editor.on('change', () => { updateCount(); clearTimeout(t); t = setTimeout(saveDraft, 600); });
  } else {
    ta.addEventListener('input', updateCount);
  }
  window.addEventListener('beforeunload', saveDraft);

  selectLang(root.dataset.initial);
})();
