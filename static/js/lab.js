/**
 * PySphere Laboratoriya Interaktiv Ijro Skripti
 */

document.addEventListener('DOMContentLoaded', function () {
  const codeEditor = document.getElementById('codeEditor');
  const btnRun = document.getElementById('btnRun');
  const btnSubmit = document.getElementById('btnSubmit');
  const btnReset = document.getElementById('btnReset');
  const fontSizeSelect = document.getElementById('fontSizeSelect');
  
  const tabMasala = document.getElementById('tabMasala');
  const tabNamuna = document.getElementById('tabNamuna');
  const contentMasala = document.getElementById('contentMasala');
  const contentNamuna = document.getElementById('contentNamuna');
  
  const tabBtnTests = document.getElementById('tabBtnTests');
  const tabBtnResults = document.getElementById('tabBtnResults');
  const panelTests = document.getElementById('panelTests');
  const panelResults = document.getElementById('panelResults');
  
  const terminalOutput = document.getElementById('terminalOutput');
  const customStdinInput = document.getElementById('customStdinInput');

  // Font size change
  if (fontSizeSelect && codeEditor) {
    fontSizeSelect.addEventListener('change', function () {
      codeEditor.style.fontSize = this.value;
    });
  }

  // Reset starter code
  if (btnReset && codeEditor) {
    btnReset.addEventListener('click', function () {
      if (confirm("Kodni boshlang'ich holatga qaytarishni xohlaysizmi?")) {
        const starter = codeEditor.getAttribute('data-starter') || '';
        codeEditor.value = starter;
      }
    });
  }

  // Left panel tabs (Masala vs Namuna yechim)
  if (tabMasala && tabNamuna) {
    tabMasala.addEventListener('click', function () {
      tabMasala.classList.add('active');
      tabNamuna.classList.remove('active');
      contentMasala.classList.remove('d-none');
      contentNamuna.classList.add('d-none');
    });

    tabNamuna.addEventListener('click', function () {
      tabNamuna.classList.add('active');
      tabMasala.classList.remove('active');
      contentNamuna.classList.remove('d-none');
      contentMasala.classList.add('d-none');
    });
  }

  // Right panel tabs (Testlar vs Natijalar)
  function showResultsTab() {
    if (tabBtnResults && tabBtnTests) {
      tabBtnResults.classList.add('active');
      tabBtnTests.classList.remove('active');
      panelResults.classList.remove('d-none');
      panelTests.classList.add('d-none');
    }
  }

  function showTestsTab() {
    if (tabBtnResults && tabBtnTests) {
      tabBtnTests.classList.add('active');
      tabBtnResults.classList.remove('active');
      panelTests.classList.remove('d-none');
      panelResults.classList.add('d-none');
    }
  }

  if (tabBtnTests) tabBtnTests.addEventListener('click', showTestsTab);
  if (tabBtnResults) tabBtnResults.addEventListener('click', showResultsTab);

  // CSRF token helper
  function getCookie(name) {
    let cookieValue = null;
    if (document.cookie && document.cookie !== '') {
      const cookies = document.cookie.split(';');
      for (let i = 0; i < cookies.length; i++) {
        const cookie = cookies[i].trim();
        if (cookie.substring(0, name.length + 1) === (name + '=')) {
          cookieValue = decodeURIComponent(cookie.substring(name.length + 1));
          break;
        }
      }
    }
    return cookieValue;
  }

  function getCsrfToken() {
    const input = document.querySelector('[name=csrfmiddlewaretoken]');
    if (input && input.value) return input.value;
    return getCookie('csrftoken') || '';
  }

  // Execute function (Run or Submit)
  async function executeCode(action) {
    if (!codeEditor) return;
    const code = codeEditor.value;
    const taskSlug = codeEditor.getAttribute('data-slug');
    const customStdin = customStdinInput ? customStdinInput.value : '';

    if (!code.trim()) {
      alert("Iltimos, kod yozing.");
      return;
    }

    // Set buttons loading state
    const activeBtn = (action === 'submit') ? btnSubmit : btnRun;
    const originalText = activeBtn.innerHTML;
    activeBtn.disabled = true;
    btnRun.disabled = true;
    if (btnSubmit) btnSubmit.disabled = true;
    activeBtn.innerHTML = `<span class="spinner-border spinner-border-sm me-1"></span> ${action === 'submit' ? 'Tekshirilmoqda...' : 'Yuritilmoqda...'}`;

    showResultsTab();
    terminalOutput.innerHTML = `<div class="text-muted"><span class="spinner-border spinner-border-sm me-2"></span>Kod izolyatsiyalangan muhitda bajarilmoqda...</div>`;

    try {
      const token = getCsrfToken();
      const response = await fetch(`/lab/${taskSlug}/execute/`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': token
        },
        body: JSON.stringify({
          code: code,
          action: action,
          custom_stdin: customStdin
        })
      });

      const data = await response.json();
      renderExecutionResult(data, action);

    } catch (err) {
      terminalOutput.innerHTML = `<div class="terminal-error"><i class="bi bi-x-circle me-1"></i>Server bilan bog'lanishda xatolik yuz berdi: ${err.message}</div>`;
    } finally {
      activeBtn.disabled = false;
      btnRun.disabled = false;
      if (btnSubmit) btnSubmit.disabled = false;
      activeBtn.innerHTML = originalText;
    }
  }

  function renderExecutionResult(data, action) {
    if (!data.ok) {
      terminalOutput.innerHTML = `<div class="terminal-error"><i class="bi bi-exclamation-triangle me-1"></i>Xatolik: ${data.error || 'Noma\'lum xatolik'}</div>`;
      return;
    }

    let html = '';

    // Status header badge
    let statusClass = 'terminal-info';
    let statusLabel = data.status;
    let statusIcon = 'bi-info-circle';

    if (data.status === 'accepted') {
      statusClass = 'terminal-success';
      statusLabel = 'Qabul qilindi (Muvaffaqiyatli)';
      statusIcon = 'bi-check-circle-fill';
    } else if (data.status === 'compilation_error') {
      statusClass = 'terminal-error';
      statusLabel = 'Kompilyatsiya xatosi';
      statusIcon = 'bi-x-octagon-fill';
    } else if (data.status === 'runtime_error') {
      statusClass = 'terminal-error';
      statusLabel = 'Bajarilish xatosi (Runtime error)';
      statusIcon = 'bi-exclamation-octagon-fill';
    } else if (data.status === 'time_limit_exceeded') {
      statusClass = 'text-warning';
      statusLabel = 'Vaqt chegarasidan oshdi (Time Limit)';
      statusIcon = 'bi-stopwatch-fill';
    } else if (data.status === 'runtime_unavailable') {
      statusClass = 'text-warning';
      statusLabel = 'Ijro muhiti o\'rnatilmagan';
      statusIcon = 'bi-gear-wide-connected';
    } else if (data.status === 'wrong_answer') {
      statusClass = 'terminal-error';
      statusLabel = 'Noto\'g\'ri natija';
      statusIcon = 'bi-x-circle-fill';
    }

    html += `<div class="d-flex justify-content-between align-items-center pb-2 mb-2 border-bottom border-secondary">
      <div class="${statusClass} fw-bold fs-6">
        <i class="bi ${statusIcon} me-1"></i> ${statusLabel}
      </div>
      <div class="text-muted small">
        <i class="bi bi-stopwatch me-1"></i> ${data.execution_time_ms} ms &nbsp;|&nbsp; 
        Testlar: <span class="${data.is_passed ? 'text-success' : 'text-danger'} fw-bold">${data.passed_count}/${data.total_count}</span>
      </div>
    </div>`;

    // C++ Compiler output (if present)
    if (data.compiler_output) {
      html += `<div class="mb-3">
        <div class="text-muted small fw-bold mb-1"><i class="bi bi-file-earmark-code me-1"></i>Kompilyator xabari:</div>
        <pre class="p-2 rounded bg-dark border border-secondary text-info mb-0 small">${escapeHtml(data.compiler_output)}</pre>
      </div>`;
    }

    // Error message (if runtime error or unavailable)
    if (data.error_message) {
      html += `<div class="terminal-error mb-2 p-2 rounded bg-dark border border-danger small">
        <i class="bi bi-exclamation-triangle me-1"></i>${escapeHtml(data.error_message)}
      </div>`;
    }

    // SQL Table Output
    if (data.table_columns && data.table_columns.length > 0) {
      html += `<div class="mb-2">
        <div class="text-muted small fw-bold mb-1"><i class="bi bi-table me-1"></i>Natija jadvali (${data.table_rows.length} qator):</div>
        <div class="sql-table-container">
          <table>
            <thead>
              <tr>${data.table_columns.map(c => `<th>${escapeHtml(c)}</th>`).join('')}</tr>
            </thead>
            <tbody>
              ${data.table_rows.map(row => `<tr>${row.map(cell => `<td>${escapeHtml(cell)}</td>`).join('')}</tr>`).join('')}
            </tbody>
          </table>
        </div>
      </div>`;
    }

    // Standard stdout
    if (data.stdout && (!data.table_columns || data.table_columns.length === 0)) {
      html += `<div class="mb-2">
        <div class="text-muted small fw-bold mb-1">Dastur chiqishi (stdout):</div>
        <pre class="p-2 rounded bg-black text-light border border-secondary mb-0 small">${escapeHtml(data.stdout)}</pre>
      </div>`;
    }

    // Stderr
    if (data.stderr) {
      html += `<div class="mb-2">
        <div class="terminal-error small fw-bold mb-1">Xatolik (stderr):</div>
        <pre class="p-2 rounded bg-black text-danger border border-danger mb-0 small">${escapeHtml(data.stderr)}</pre>
      </div>`;
    }

    // Test cases breakdown
    if (data.details && data.details.length > 0) {
      html += `<div class="mt-3 pt-2 border-top border-secondary">
        <div class="text-muted small fw-bold mb-2">Test keyslar tafsiloti:</div>
        <div class="d-flex flex-column gap-2">`;
      data.details.forEach(d => {
        const passBadge = d.passed
          ? `<span class="badge bg-success"><i class="bi bi-check-lg"></i> O'tdi</span>`
          : `<span class="badge bg-danger"><i class="bi bi-x-lg"></i> Xato</span>`;
        html += `<div class="p-2 rounded bg-dark border ${d.passed ? 'border-success' : 'border-danger'} small">
          <div class="d-flex justify-content-between mb-1">
            <span class="fw-bold">Test #${d.test_idx} ${d.is_hidden ? '(Yashirin)' : ''}</span>
            ${passBadge}
          </div>
          ${!d.is_hidden ? `<div class="text-muted">Kirish: <code>${escapeHtml(d.stdin || '(bo\'sh)')}</code> | Kutilgan: <code>${escapeHtml(d.expected)}</code></div>` : ''}
          ${d.actual_stdout ? `<div>Chiqish: <code>${escapeHtml(d.actual_stdout)}</code></div>` : ''}
        </div>`;
      });
      html += `</div></div>`;
    }

    terminalOutput.innerHTML = html;

    // Check if sample solution unlocked
    if (data.sample_solution_unlocked && data.sample_solution) {
      const solutionContainer = document.getElementById('namunaSolutionBox');
      if (solutionContainer) {
        solutionContainer.innerHTML = `
          <div class="alert alert-success border-success bg-dark text-success small mb-3">
            <i class="bi bi-unlock-fill me-1"></i> Namuna yechim ochildi!
          </div>
          <pre class="p-3 rounded bg-black text-light border border-secondary font-code">${escapeHtml(data.sample_solution)}</pre>
        `;
      }
    }
  }

  function escapeHtml(text) {
    if (text === null || text === undefined) return '';
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
  }

  if (btnRun) btnRun.addEventListener('click', () => executeCode('run'));
  if (btnSubmit) btnSubmit.addEventListener('click', () => executeCode('submit'));
});
