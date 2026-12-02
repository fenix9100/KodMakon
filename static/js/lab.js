/**
 * KodMakon Laboratoriya: muharrir, formatlar, Run/Submit, namuna yechim.
 */
document.addEventListener('DOMContentLoaded', function () {
  const root = document.getElementById('labRoot');
  if (!root) return;

  const slug = root.dataset.slug;
  const taskFormat = root.dataset.format;
  const executeUrl = root.dataset.executeUrl;
  const solutionUrl = root.dataset.solutionUrl;
  const draftKey = `pysphere:lab:${root.dataset.user}:${slug}`;

  const textarea = document.getElementById('codeEditor');
  const btnRun = document.getElementById('btnRun');
  const btnSubmit = document.getElementById('btnSubmit');
  const btnReset = document.getElementById('btnReset');
  const fontSizeSelect = document.getElementById('fontSizeSelect');
  const terminalOutput = document.getElementById('terminalOutput');
  const customStdinInput = document.getElementById('customStdinInput');
  const draftStatus = document.getElementById('draftStatus');

  // ---------- Muharrir (CodeMirror, bo'lmasa oddiy textarea) ----------
  const modeMap = {
    python: 'python', sql: 'text/x-sql', cpp: 'text/x-c++src', clike: 'text/x-c++src',
    java: 'text/x-java', go: 'go', javascript: 'javascript', js: 'javascript'
  };
  let cm = null;
  if (textarea && window.CodeMirror) {
    cm = window.CodeMirror.fromTextArea(textarea, {
      mode: modeMap[root.dataset.mode] || 'python',
      theme: 'material-darker',
      lineNumbers: true,
      indentUnit: 4,
      tabSize: 4,
      indentWithTabs: false,
      matchBrackets: true,
      autoCloseBrackets: true,
      viewportMargin: Infinity,
      extraKeys: {
        Tab: (ed) => ed.somethingSelected() ? ed.indentSelection('add') : ed.replaceSelection('    ', 'end'),
        'Shift-Tab': (ed) => ed.indentSelection('subtract'),
        'Ctrl-Enter': () => executeCode('run'),
        'Cmd-Enter': () => executeCode('run'),
        'Shift-Ctrl-Enter': () => executeCode('submit'),
        'Shift-Cmd-Enter': () => executeCode('submit'),
      }
    });
  } else if (textarea) {
    textarea.addEventListener('keydown', function (e) {
      if (e.key === 'Tab') {
        e.preventDefault();
        const s = this.selectionStart, en = this.selectionEnd;
        this.value = this.value.substring(0, s) + '    ' + this.value.substring(en);
        this.selectionStart = this.selectionEnd = s + 4;
      } else if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
        e.preventDefault();
        executeCode(e.shiftKey ? 'submit' : 'run');
      }
    });
  }

  const getCode = () => (cm ? cm.getValue() : (textarea ? textarea.value : ''));
  const setCode = (val) => { if (cm) cm.setValue(val); else if (textarea) textarea.value = val; };
  const starterEl = document.getElementById('starterCode');
  const starterCode = starterEl ? JSON.parse(starterEl.textContent || '""') : '';

  // Qoralamani avtosaqlash (sahifa yangilansa yoki tasodifan yopilsa kod yo'qolmaydi)
  if (textarea) {
    try {
      const draft = localStorage.getItem(draftKey);
      if (draft !== null && draft !== getCode() && draft.trim()) {
        setCode(draft);
        if (draftStatus) draftStatus.textContent = 'Qoralama tiklandi';
      }
    } catch (e) { /* localStorage yopiq bo'lishi mumkin */ }
    let saveTimer = null;
    const scheduleSave = () => {
      clearTimeout(saveTimer);
      saveTimer = setTimeout(() => {
        try { localStorage.setItem(draftKey, getCode()); } catch (e) {}
        if (draftStatus) draftStatus.textContent = 'Saqlandi';
      }, 600);
    };
    if (cm) cm.on('change', scheduleSave); else textarea.addEventListener('input', scheduleSave);
  }

  if (fontSizeSelect) {
    fontSizeSelect.addEventListener('change', function () {
      if (cm) { cm.getWrapperElement().style.fontSize = this.value; cm.refresh(); }
      else if (textarea) textarea.style.fontSize = this.value;
    });
  }

  if (btnReset) {
    btnReset.addEventListener('click', function () {
      if (confirm("Kodni boshlang'ich holatga qaytarasizmi? Joriy kodingiz o'chadi.")) {
        setCode(starterCode);
        try { localStorage.removeItem(draftKey); } catch (e) {}
      }
    });
  }

  // ---------- Tablar ----------
  function bindTabs(aBtn, bBtn, aPanel, bPanel) {
    if (!aBtn || !bBtn) return { showA() {}, showB() {} };
    const showA = () => { aBtn.classList.add('active'); bBtn.classList.remove('active'); aPanel.classList.remove('d-none'); bPanel.classList.add('d-none'); };
    const showB = () => { bBtn.classList.add('active'); aBtn.classList.remove('active'); bPanel.classList.remove('d-none'); aPanel.classList.add('d-none'); if (cm) cm.refresh(); };
    aBtn.addEventListener('click', showA);
    bBtn.addEventListener('click', showB);
    return { showA, showB };
  }
  bindTabs(document.getElementById('tabMasala'), document.getElementById('tabNamuna'),
           document.getElementById('contentMasala'), document.getElementById('contentNamuna'));
  const rightTabs = bindTabs(document.getElementById('tabBtnTests'), document.getElementById('tabBtnResults'),
                             document.getElementById('panelTests'), document.getElementById('panelResults'));

  // ---------- Tartibga sol (reorder) ----------
  const reorderList = document.getElementById('reorderList');
  if (reorderList) {
    reorderList.addEventListener('click', (e) => {
      const item = e.target.closest('.reorder-item');
      if (!item) return;
      if (e.target.closest('.js-up') && item.previousElementSibling) {
        reorderList.insertBefore(item, item.previousElementSibling);
      } else if (e.target.closest('.js-down') && item.nextElementSibling) {
        reorderList.insertBefore(item.nextElementSibling, item);
      }
    });
    let dragged = null;
    reorderList.addEventListener('dragstart', (e) => { dragged = e.target.closest('.reorder-item'); if (dragged) dragged.classList.add('dragging'); });
    reorderList.addEventListener('dragend', () => { if (dragged) dragged.classList.remove('dragging'); dragged = null; });
    reorderList.addEventListener('dragover', (e) => {
      e.preventDefault();
      const over = e.target.closest('.reorder-item');
      if (!dragged || !over || over === dragged) return;
      const rect = over.getBoundingClientRect();
      const after = (e.clientY - rect.top) > rect.height / 2;
      reorderList.insertBefore(dragged, after ? over.nextElementSibling : over);
    });
  }

  function collectAnswer() {
    if (taskFormat === 'predict_output') {
      return document.getElementById('answerInput').value;
    }
    if (taskFormat === 'multiple_choice') {
      return Array.from(document.querySelectorAll('input[name="choice"]:checked')).map(i => parseInt(i.value, 10));
    }
    if (taskFormat === 'reorder') {
      return Array.from(reorderList.querySelectorAll('.reorder-item')).map(li => parseInt(li.dataset.id, 10));
    }
    return null;
  }

  // ---------- CSRF ----------
  function getCsrfToken() {
    const input = document.querySelector('[name=csrfmiddlewaretoken]');
    if (input && input.value) return input.value;
    const m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
    return m ? decodeURIComponent(m[1]) : '';
  }

  async function postJson(url, payload) {
    const response = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': getCsrfToken() },
      credentials: 'same-origin',
      body: JSON.stringify(payload || {})
    });
    let data = null;
    try { data = await response.json(); } catch (e) { data = null; }
    if (!data) {
      const msg = response.status === 403 ? "Sessiya muddati tugagan bo'lishi mumkin. Sahifani yangilang va qayta kiring."
        : `Server xatosi (${response.status}). Birozdan keyin qayta urinib ko'ring.`;
      return { ok: false, error: msg };
    }
    return data;
  }

  // ---------- Run / Submit ----------
  let busy = false;
  async function executeCode(action) {
    if (busy) return;
    const isAnswerFormat = ['predict_output', 'multiple_choice', 'reorder'].includes(taskFormat);
    const payload = { action };
    if (isAnswerFormat) {
      payload.answer = collectAnswer();
    } else {
      payload.code = getCode();
      payload.custom_stdin = (action === 'run' && customStdinInput) ? customStdinInput.value : '';
      if (!payload.code.trim()) { showMessage("Iltimos, avval kod yozing.", 'terminal-error'); return; }
    }

    busy = true;
    const activeBtn = action === 'submit' ? btnSubmit : btnRun;
    const originalHtml = activeBtn ? activeBtn.innerHTML : '';
    [btnRun, btnSubmit].forEach(b => b && (b.disabled = true));
    if (activeBtn) activeBtn.innerHTML = `<span class="spinner-border spinner-border-sm me-1"></span> ${action === 'submit' ? 'Tekshirilmoqda...' : 'Yuritilmoqda...'}`;
    rightTabs.showB();
    terminalOutput.innerHTML = `<div class="text-muted"><span class="spinner-border spinner-border-sm me-2"></span>Kod izolyatsiyalangan muhitda bajarilmoqda...</div>`;

    try {
      const data = await postJson(executeUrl, payload);
      renderExecutionResult(data, action);
    } catch (err) {
      showMessage("Server bilan bog'lanib bo'lmadi. Internet aloqasini tekshiring.", 'terminal-error');
    } finally {
      busy = false;
      [btnRun, btnSubmit].forEach(b => b && (b.disabled = false));
      if (activeBtn) activeBtn.innerHTML = originalHtml;
    }
  }

  function showMessage(text, cls) {
    rightTabs.showB();
    terminalOutput.innerHTML = `<div class="${cls || 'text-muted'}"><i class="bi bi-exclamation-triangle me-1"></i>${escapeHtml(text)}</div>`;
  }

  const STATUS_META = {
    accepted: ['terminal-success', 'bi-check-circle-fill', "To'g'ri! Barcha testlardan o'tdi"],
    wrong_answer: ['terminal-error', 'bi-x-circle-fill', "Noto'g'ri natija"],
    compilation_error: ['terminal-error', 'bi-x-octagon-fill', 'Kompilyatsiya xatosi'],
    runtime_error: ['terminal-error', 'bi-exclamation-octagon-fill', 'Bajarilish xatosi'],
    time_limit_exceeded: ['text-warning', 'bi-stopwatch-fill', 'Vaqt chegarasidan oshdi'],
    memory_limit_exceeded: ['text-warning', 'bi-memory', 'Xotira chegarasidan oshdi'],
    runtime_unavailable: ['text-warning', 'bi-gear-wide-connected', 'Ijro muhiti mavjud emas'],
    no_tests: ['text-warning', 'bi-clipboard-x', 'Test keyslar kiritilmagan'],
  };

  function renderExecutionResult(data, action) {
    if (!data.ok) { showMessage(data.error || "Noma'lum xatolik", 'terminal-error'); return; }

    let [cls, icon, label] = STATUS_META[data.status] || ['terminal-info', 'bi-info-circle', data.status];
    if (data.is_custom_run && data.status === 'accepted') {
      cls = 'terminal-info'; icon = 'bi-play-circle'; label = 'Dastur bajarildi (maxsus kirish bilan)';
    } else if (action === 'run' && data.status === 'accepted') {
      label = "Ochiq testlardan o'tdi — endi «Yuborish»ni bosing";
    }

    let html = `<div class="d-flex justify-content-between align-items-center pb-2 mb-2 border-bottom border-secondary flex-wrap gap-2">
      <div class="${cls} fw-bold fs-6"><i class="bi ${icon} me-1"></i> ${escapeHtml(label)}
        ${data.is_teacher_preview ? '<span class="badge bg-warning text-dark ms-2 small">Sinov rejimi</span>' : ''}
      </div>
      <div class="text-muted small">
        ${data.execution_time_ms ? `<i class="bi bi-stopwatch me-1"></i>${data.execution_time_ms} ms &nbsp;|&nbsp;` : ''}
        ${data.total_count ? `Testlar: <span class="${data.is_passed ? 'text-success' : 'text-danger'} fw-bold">${data.passed_count}/${data.total_count}</span>` : ''}
      </div>
    </div>`;

    if (data.xp_awarded) {
      html += `<div class="alert alert-success py-2 small mb-2"><i class="bi bi-stars me-1"></i>+${data.xp_awarded} XP qo'lga kiritildi!</div>`;
    }
    if (data.notice) {
      html += `<div class="alert alert-secondary py-2 small mb-2">${escapeHtml(data.notice)}</div>`;
    }
    if (data.feedback && data.status !== 'accepted') {
      html += `<div class="terminal-error mb-2 small">${escapeHtml(data.feedback)}</div>`;
    }
    if (data.compiler_output && data.status === 'compilation_error') {
      html += `<div class="mb-3"><div class="text-muted small fw-bold mb-1">Kompilyator xabari:</div>
        <pre class="p-2 rounded bg-black border border-secondary text-info mb-0 small">${escapeHtml(data.compiler_output)}</pre></div>`;
    }
    if (data.error_message && !data.feedback) {
      html += `<div class="terminal-error mb-2 p-2 rounded bg-dark border border-danger small"><i class="bi bi-exclamation-triangle me-1"></i>${escapeHtml(data.error_message)}</div>`;
    }
    if (data.table_columns && data.table_columns.length) {
      html += `<div class="mb-2"><div class="text-muted small fw-bold mb-1">Natija jadvali (${data.table_rows.length} qator):</div>
        <div class="sql-table-container"><table><thead><tr>${data.table_columns.map(c => `<th>${escapeHtml(c)}</th>`).join('')}</tr></thead>
        <tbody>${data.table_rows.map(r => `<tr>${r.map(c => `<td>${escapeHtml(c)}</td>`).join('')}</tr>`).join('')}</tbody></table></div></div>`;
    } else if (data.stdout && (data.is_custom_run || !data.details || !data.details.length)) {
      html += `<div class="mb-2"><div class="text-muted small fw-bold mb-1">Dastur chiqishi:</div>
        <pre class="p-2 rounded bg-black text-light border border-secondary mb-0 small">${escapeHtml(data.stdout)}</pre></div>`;
    }
    if (data.stderr && data.status !== 'compilation_error' && (data.is_custom_run || !data.details || !data.details.length)) {
      html += `<div class="mb-2"><div class="terminal-error small fw-bold mb-1">Xatolik (stderr):</div>
        <pre class="p-2 rounded bg-black text-danger border border-danger mb-0 small">${escapeHtml(data.stderr)}</pre></div>`;
    }

    if (data.details && data.details.length && !data.is_custom_run) {
      html += `<div class="mt-3 pt-2 border-top border-secondary"><div class="text-muted small fw-bold mb-2">Testlar:</div><div class="d-flex flex-column gap-2">`;
      data.details.forEach(d => {
        const badge = d.passed ? `<span class="badge bg-success"><i class="bi bi-check-lg"></i> O'tdi</span>`
                               : `<span class="badge bg-danger"><i class="bi bi-x-lg"></i> Xato</span>`;
        html += `<div class="p-2 rounded bg-black border ${d.passed ? 'border-success' : 'border-danger'} small">
          <div class="d-flex justify-content-between mb-1"><span class="fw-bold">Test #${d.test_idx} ${d.is_hidden ? '(yashirin)' : ''}</span>${badge}</div>`;
        if (!d.is_hidden) {
          html += `<div class="row g-2">
            <div class="col-md-4"><div class="text-muted" style="font-size:.72rem">Kirish</div><pre class="example-pre">${escapeHtml(d.stdin || "(bo'sh)")}</pre></div>
            <div class="col-md-4"><div class="text-muted" style="font-size:.72rem">Kutilgan</div><pre class="example-pre">${escapeHtml(d.expected || '')}</pre></div>
            <div class="col-md-4"><div class="text-muted" style="font-size:.72rem">Sizniki</div><pre class="example-pre" style="color:${d.passed ? '#4ade80' : '#f87171'}">${escapeHtml(d.actual_stdout || '')}</pre></div>
          </div>`;
          if (d.actual_stderr && !d.passed) {
            html += `<pre class="p-2 mt-1 rounded bg-dark text-danger mb-0" style="font-size:.75rem; white-space:pre-wrap">${escapeHtml(d.actual_stderr)}</pre>`;
          }
        } else if (!d.passed && d.error_message) {
          html += `<div class="text-muted">${escapeHtml(d.error_message)}</div>`;
        }
        html += `</div>`;
      });
      html += `</div></div>`;
    }

    terminalOutput.innerHTML = html;

    if (typeof data.attempts_count === 'number') {
      document.querySelectorAll('.js-attempts').forEach(el => el.textContent = data.attempts_count);
    }
    if (action === 'submit' && data.is_passed) {
      const badge = document.getElementById('solvedBadge');
      if (badge) badge.classList.remove('d-none');
      try { localStorage.removeItem(draftKey); } catch (e) {}
    }
    if (data.solution_can_reveal) enableRevealButton();
  }

  // ---------- Namuna yechim ----------
  function enableRevealButton() {
    const box = document.getElementById('namunaSolutionBox');
    if (!box || box.querySelector('pre') || document.getElementById('btnRevealSolution')) return;
    box.innerHTML = `<div class="p-4 rounded bg-dark border border-warning text-center">
      <div class="fs-2 text-warning mb-2"><i class="bi bi-unlock"></i></div>
      <h6 class="fw-bold text-light">Namuna yechimni ochishingiz mumkin</h6>
      <p class="text-muted small mb-3">Masala hali yechilmagan bo'lsa, yechimni ko'rganingizdan keyin XP berilmaydi.</p>
      <button type="button" id="btnRevealSolution" class="btn btn-sm btn-outline-warning"><i class="bi bi-eye me-1"></i> Yechimni ko'rish</button>
    </div>`;
    bindReveal();
  }

  function bindReveal() {
    const btn = document.getElementById('btnRevealSolution');
    if (!btn) return;
    btn.addEventListener('click', async () => {
      btn.disabled = true;
      const data = await postJson(solutionUrl, {});
      const box = document.getElementById('namunaSolutionBox');
      if (data.ok) {
        box.innerHTML = `<pre class="p-3 rounded bg-black text-light border border-secondary font-code small mb-0">${escapeHtml(data.solution)}</pre>`;
      } else {
        btn.disabled = false;
        alert(data.error || "Yechimni ochib bo'lmadi.");
      }
    });
  }
  bindReveal();

  function escapeHtml(text) {
    if (text === null || text === undefined) return '';
    const div = document.createElement('div');
    div.textContent = String(text);
    return div.innerHTML;
  }

  if (btnRun) btnRun.addEventListener('click', () => executeCode('run'));
  if (btnSubmit) btnSubmit.addEventListener('click', () => executeCode('submit'));
});
