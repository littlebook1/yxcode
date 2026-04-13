// 弈星Code Webview 主脚本
// ───────────────────────────────────────────────────────────────────────────
// vscode API & state
// ───────────────────────────────────────────────────────────────────────────
const vscode = acquireVsCodeApi();
vscode.postMessage({ type: 'debug', msg: 'JS_STARTED' });

let sessionId = '';
let sessionReady = false;
let port = 8000;
let workspaceRoot = '';
let currentFilePath = '';
let attachedFiles = [];
let skillsList = [];
let isStreaming = false;
let currentAiBubble = null;
let currentAiTextSpan = null;
let currentAiText = '';
let selectedModel = '';
let selectedMode = 'auto';

// ───────────────────────────────────────────────────────────────────────────
// DOM refs
// ───────────────────────────────────────────────────────────────────────────
const msgContainer = document.getElementById('messages');
const inputEl = document.getElementById('input');
const btnSend = document.getElementById('btn-send');
const btnAbort = document.getElementById('btn-abort');
const btnSettings = document.getElementById('btn-settings');
const btnCollapse = document.getElementById('btn-collapse');
const btnClose = document.getElementById('btn-close');
const btnHistory = document.getElementById('btn-history');
const btnNew = document.getElementById('btn-new');
const cmdPanel = document.getElementById('cmd-panel');
const historyPanel = document.getElementById('history-panel');
const attachedFilesEl = document.getElementById('attached-files');
const skillChipsEl = document.getElementById('skill-chips');
const inputArea = document.getElementById('input-area');
const statusModel = document.getElementById('status-model');
const statusFile = document.getElementById('status-file');
const statusTokens = document.getElementById('status-tokens');
const statusModeBadge = document.getElementById('status-mode-badge');

vscode.postMessage({ type: 'debug', msg: 'DOM_REFS_OK btnSend=' + (!!btnSend) + ' btnSettings=' + (!!btnSettings) });

// ───────────────────────────────────────────────────────────────────────────
// Extension → Webview messages
// ───────────────────────────────────────────────────────────────────────────
window.addEventListener('message', (event) => {
  const msg = event.data;
  switch (msg.type) {
    case 'init':
      sessionId = msg.session_id;
      port = msg.port || 8000;
      workspaceRoot = msg.workspace_root || '';
      sessionReady = true;
      vscode.postMessage({ type: 'debug', msg: 'init_received session=' + sessionId + ' workspace=' + workspaceRoot });
      break;
    case 'new_session':
      sessionId = msg.session_id;
      clearMessages();
      attachedFiles = [];
      renderAttachedFiles();
      break;
    case 'session_switched':
      sessionId = msg.session_id;
      clearMessages();
      attachedFiles = [];
      renderAttachedFiles();
      if (msg.messages && msg.messages.length > 0) {
        for (const m of msg.messages) {
          if (m.role === 'user') {
            addUserMsg(m.content);
          } else if (m.role === 'assistant') {
            currentAiBubble = createAiBubble();
            currentAiText = '';
            currentAiTextSpan = null;
            appendToAiBubble(m.content);
            finalizeAiBubble();
            currentAiBubble = null;
            currentAiText = '';
            currentAiTextSpan = null;
          }
        }
      } else {
        addSystemMsg('已切换到历史会话');
      }
      closeAllDropdowns();
      break;
    case 'session_deleted':
      const delEl = document.querySelector('.history-item[data-sid="' + msg.session_id + '"]');
      if (delEl) delEl.remove();
      break;
    case 'current_file':
      currentFilePath = msg.path || '';
      statusFile.textContent = msg.name ? '· ' + msg.name : '·';
      break;
    case 'skills_list':
      skillsList = msg.skills || [];
      renderSkillList();
      renderSkillChips();
      break;
    case 'files_attached':
      for (const f of (msg.files || [])) {
        if (!attachedFiles.find(x => x.path === f.path)) {
          attachedFiles.push(f);
        }
      }
      renderAttachedFiles();
      closeAllDropdowns();
      break;
    case 'system_notice':
      addSystemMsg(msg.content);
      break;
    case 'sessions_list':
      renderHistoryPanel(msg.sessions || []);
      break;
  }
});

// ───────────────────────────────────────────────────────────────────────────
// Ready
// ───────────────────────────────────────────────────────────────────────────
vscode.postMessage({ type: 'ready' });

// ───────────────────────────────────────────────────────────────────────────
// Send message
// ───────────────────────────────────────────────────────────────────────────
async function sendMessage() {
  const text = inputEl.value.trim();
  if (!text || isStreaming) return;
  if (!sessionReady) {
    addSystemMsg('正在初始化连接，请稍候重试…');
    return;
  }

  addUserMsg(text);
  inputEl.value = '';
  autoResize();
  skillChipsEl.classList.remove('visible');

  setStreaming(true);
  currentAiBubble = createAiBubble();
  currentAiText = '';

  // Compute cwd: use file dir if available, else workspace root, else '/'
  let cwd = workspaceRoot || '/';
  if (currentFilePath) {
    const lastSep = Math.max(currentFilePath.lastIndexOf('/'), currentFilePath.lastIndexOf('\\'));
    cwd = lastSep > 0 ? currentFilePath.substring(0, lastSep) : (workspaceRoot || '/');
    cwd = cwd.replace(/\\/g, '/');
  }

  const body = JSON.stringify({
    session_id: sessionId,
    message: text,
    cwd,
    current_file: currentFilePath || null,
    attached_files: attachedFiles.map(f => f.path),
    model_override: selectedModel || null,
    mode: selectedMode,
  });

  attachedFiles = [];
  renderAttachedFiles();

  try {
    const resp = await fetch('http://127.0.0.1:' + port + '/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body,
    });

    if (!resp.ok || !resp.body) {
      appendToAiBubble('[错误] 无法连接后端，请确认 Backend 已启动。');
      finalizeAiBubble();
      setStreaming(false);
      return;
    }

    const reader = resp.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split('\n');
      buffer = lines.pop() || '';
      for (const line of lines) {
        if (line.startsWith('data: ')) {
          try {
            const ev = JSON.parse(line.slice(6));
            handleSSEEvent(ev);
          } catch { }
        }
      }
    }
    if (isStreaming) {
      finalizeAiBubble();
      setStreaming(false);
    }
  } catch (err) {
    appendToAiBubble('[网络错误] ' + String(err));
    finalizeAiBubble();
    setStreaming(false);
  }
}

function handleSSEEvent(ev) {
  switch (ev.type) {
    case 'text': appendToAiBubble(ev.content || ''); break;
    case 'tool_label': addToolLabel(ev.content || ''); break;
    case 'tool_call': break;
    case 'tool_result': addToolResult(ev.tool || '', ev.result || '', ev.ok !== false); break;
    case 'tool_confirm': addConfirmCard(ev.confirm_id, ev.tool, ev.path); break;
    case 'subagent_start': addSubagentLabel('▶ SubAgent: ' + (ev.task || JSON.stringify(ev.tasks || []))); break;
    case 'subagent_done': addSubagentLabel('✓ SubAgent 完成'); break;
    case 'skill_triggered': addSystemMsg('技能触发: /' + ev.skill); break;
    case 'system': addSystemMsg(ev.content || ''); break;
    case 'error': appendToAiBubble('\n\n**[错误]** ' + (ev.content || '')); break;
    case 'done':
      finalizeAiBubble();
      if (ev.token_count) statusTokens.textContent = ev.token_count + ' tok';
      setStreaming(false);
      break;
  }
}

// ───────────────────────────────────────────────────────────────────────────
// Message rendering
// ───────────────────────────────────────────────────────────────────────────
function addUserMsg(text) {
  const div = document.createElement('div');
  div.className = 'msg';
  const bubble = document.createElement('div');
  bubble.className = 'msg-user';
  bubble.textContent = text;
  div.appendChild(bubble);
  msgContainer.appendChild(div);
  scrollToBottom();
}

function createAiBubble() {
  const wrap = document.createElement('div');
  wrap.className = 'msg msg-ai';
  const content = document.createElement('div');
  content.className = 'msg-ai-content';
  content.innerHTML = '<div class="typing"><span></span><span></span><span></span></div>';
  wrap.appendChild(content);
  msgContainer.appendChild(wrap);
  scrollToBottom();
  return content;
}

function appendToAiBubble(text) {
  if (!currentAiBubble) return;
  const typing = currentAiBubble.querySelector('.typing');
  if (typing) typing.remove();
  currentAiText += text;
  if (!currentAiTextSpan) {
    currentAiTextSpan = document.createElement('span');
    currentAiTextSpan.className = 'ai-text-stream';
    currentAiBubble.appendChild(currentAiTextSpan);
  }
  currentAiTextSpan.textContent = currentAiText;
  scrollToBottom();
}

function finalizeAiBubble() {
  if (!currentAiBubble) return;
  if (currentAiText.trim()) {
    if (currentAiTextSpan) {
      try {
        const rendered = document.createElement('div');
        rendered.className = 'ai-text-rendered';
        rendered.innerHTML = marked.parse(currentAiText);
        currentAiBubble.replaceChild(rendered, currentAiTextSpan);
      } catch {
        if (currentAiTextSpan) currentAiTextSpan.textContent = currentAiText;
      }
    } else {
      try {
        const rendered = document.createElement('div');
        rendered.className = 'ai-text-rendered';
        rendered.innerHTML = marked.parse(currentAiText);
        currentAiBubble.appendChild(rendered);
      } catch { }
    }
  } else {
    if (!currentAiBubble.textContent.trim() && !currentAiBubble.querySelector('.tool-label, .tool-result-wrap, .confirm-card')) {
      currentAiBubble.closest('.msg')?.remove();
    }
  }
  currentAiBubble = null;
  currentAiTextSpan = null;
  currentAiText = '';
  scrollToBottom();
}

function addToolLabel(label) {
  if (!currentAiBubble) return;
  const typing = currentAiBubble.querySelector('.typing');
  if (typing) typing.remove();
  const el = document.createElement('div');
  el.className = 'tool-label';
  el.textContent = label;
  currentAiBubble.appendChild(el);
  scrollToBottom();
}

function addToolResult(toolName, result, ok) {
  if (!currentAiBubble) return;
  const wrap = document.createElement('div');
  wrap.className = 'tool-result-wrap';
  const toggle = document.createElement('div');
  toggle.className = 'tool-result-toggle';
  toggle.textContent = (ok ? '▶ 结果' : '▶ 错误') + (toolName ? ' (' + toolName + ')' : '');
  const body = document.createElement('div');
  body.className = 'tool-result-body';
  body.textContent = result;
  toggle.addEventListener('click', () => {
    body.classList.toggle('open');
    toggle.textContent = toggle.textContent.replace(body.classList.contains('open') ? '▶' : '▼', body.classList.contains('open') ? '▼' : '▶');
  });
  wrap.appendChild(toggle);
  wrap.appendChild(body);
  currentAiBubble.appendChild(wrap);
  scrollToBottom();
}

function addConfirmCard(confirmId, toolName, filePath) {
  if (!currentAiBubble) return;
  const card = document.createElement('div');
  card.className = 'confirm-card';
  card.innerHTML =
    '<div class="confirm-title">⚠ 确认写操作</div>' +
    '<div class="confirm-path">' + escHtml(toolName) + ' → ' + escHtml(filePath) + '</div>' +
    '<div class="confirm-btns">' +
    '<button class="btn-cancel">取消</button>' +
    '<button class="btn-approve">确认执行</button>' +
    '</div>';
  const doConfirm = (approved) => {
    fetch('http://127.0.0.1:' + port + '/confirm', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_id: sessionId, confirm_id: confirmId, approved }),
    }).catch(() => {});
    card.innerHTML = '<div style="opacity:0.5;font-size:12px">' + (approved ? '✓ 已确认执行' : '✗ 已取消') + '</div>';
  };
  card.querySelector('.btn-approve').addEventListener('click', () => doConfirm(true));
  card.querySelector('.btn-cancel').addEventListener('click', () => doConfirm(false));
  currentAiBubble.appendChild(card);
  scrollToBottom();
}

function addSubagentLabel(text) {
  if (!currentAiBubble) return;
  const el = document.createElement('div');
  el.className = 'subagent-label';
  el.textContent = text;
  currentAiBubble.appendChild(el);
  scrollToBottom();
}

function addSystemMsg(text) {
  const el = document.createElement('div');
  el.className = 'msg-system';
  el.textContent = text;
  msgContainer.appendChild(el);
  scrollToBottom();
}

function clearMessages() {
  msgContainer.innerHTML = '';
  currentAiBubble = null;
  currentAiTextSpan = null;
  currentAiText = '';
}

function scrollToBottom() {
  msgContainer.scrollTop = msgContainer.scrollHeight;
}

// ───────────────────────────────────────────────────────────────────────────
// Streaming state
// ───────────────────────────────────────────────────────────────────────────
function setStreaming(on) {
  isStreaming = on;
  if (btnSend) btnSend.disabled = on;
  if (btnAbort) {
    if (on) btnAbort.classList.add('visible');
    else btnAbort.classList.remove('visible');
  }
}

// ───────────────────────────────────────────────────────────────────────────
// Button handlers
// ───────────────────────────────────────────────────────────────────────────
if (btnAbort) btnAbort.addEventListener('click', () => {
  fetch('http://127.0.0.1:' + port + '/abort', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ session_id: sessionId }),
  }).catch(() => {});
  setStreaming(false);
  finalizeAiBubble();
});

if (btnSend) btnSend.addEventListener('click', sendMessage);

if (inputEl) inputEl.addEventListener('keydown', (e) => {
  if (e.key === 'Enter' && e.ctrlKey) {
    e.preventDefault();
    sendMessage();
  }
});

if (btnNew) btnNew.addEventListener('click', () => {
  vscode.postMessage({ type: 'new_session' });
  closeAllDropdowns();
});

if (btnClose) btnClose.addEventListener('click', () => {
  vscode.postMessage({ type: 'close_panel' });
});

if (btnCollapse) btnCollapse.addEventListener('click', () => {
  inputArea.style.display = inputArea.style.display === 'none' ? '' : 'none';
  btnCollapse.classList.toggle('active', inputArea.style.display === 'none');
});

if (btnSettings) btnSettings.addEventListener('click', (e) => {
  e.stopPropagation();
  historyPanel.classList.remove('open');
  cmdPanel.classList.toggle('open');
});

if (btnHistory) btnHistory.addEventListener('click', (e) => {
  e.stopPropagation();
  cmdPanel.classList.remove('open');
  const wasOpen = historyPanel.classList.contains('open');
  historyPanel.classList.toggle('open');
  if (!wasOpen) {
    vscode.postMessage({ type: 'get_sessions' });
  }
});

document.getElementById('cmd-attach')?.addEventListener('click', () => {
  vscode.postMessage({ type: 'attach_file' });
  closeAllDropdowns();
});

document.getElementById('cmd-mention')?.addEventListener('click', () => {
  vscode.postMessage({ type: 'mention_file' });
  closeAllDropdowns();
});

document.getElementById('cmd-clear')?.addEventListener('click', () => {
  vscode.postMessage({ type: 'new_session' });
  closeAllDropdowns();
});

document.getElementById('cmd-clear-memory')?.addEventListener('click', () => {
  vscode.postMessage({ type: 'reset_memory' });
  closeAllDropdowns();
});

document.getElementById('cmd-open-config')?.addEventListener('click', () => {
  vscode.postMessage({ type: 'open_config' });
  closeAllDropdowns();
});

document.getElementById('cmd-skills-toggle')?.addEventListener('click', () => {
  const list = document.getElementById('skill-list');
  const arrow = document.getElementById('skills-arrow');
  const opening = !list.classList.contains('open');
  if (opening) renderSkillList();
  list.classList.toggle('open');
  arrow.textContent = list.classList.contains('open') ? '▼' : '▶';
});

document.querySelectorAll('input[name="model"]').forEach(radio => {
  radio.addEventListener('change', () => {
    selectedModel = radio.value;
    statusModel.textContent = radio.value
      ? radio.closest('.cmd-item').querySelector('label').textContent
      : '混合模型';
  });
});

document.querySelectorAll('input[name="mode"]').forEach(radio => {
  radio.addEventListener('change', () => {
    selectedMode = radio.value;
    if (radio.value === 'auto') {
      statusModeBadge.style.display = 'none';
    } else if (radio.value === 'confirm') {
      statusModeBadge.textContent = '询问确认';
      statusModeBadge.className = 'status-badge badge-confirm';
      statusModeBadge.style.display = '';
    } else if (radio.value === 'plan') {
      statusModeBadge.textContent = '仅计划';
      statusModeBadge.className = 'status-badge badge-plan';
      statusModeBadge.style.display = '';
    }
  });
});

document.addEventListener('click', (e) => {
  if (!cmdPanel.contains(e.target) && e.target !== btnSettings) {
    cmdPanel.classList.remove('open');
  }
  if (!historyPanel.contains(e.target) && e.target !== btnHistory) {
    historyPanel.classList.remove('open');
  }
});

function closeAllDropdowns() {
  cmdPanel.classList.remove('open');
  historyPanel.classList.remove('open');
}

// ───────────────────────────────────────────────────────────────────────────
// Attached files
// ───────────────────────────────────────────────────────────────────────────
function renderAttachedFiles() {
  attachedFilesEl.innerHTML = '';
  for (const f of attachedFiles) {
    const chip = document.createElement('div');
    chip.className = 'file-chip';
    chip.innerHTML = escHtml(f.name) + '<button title="移除">×</button>';
    chip.querySelector('button').addEventListener('click', () => {
      attachedFiles = attachedFiles.filter(x => x.path !== f.path);
      renderAttachedFiles();
    });
    attachedFilesEl.appendChild(chip);
  }
}

// ───────────────────────────────────────────────────────────────────────────
// Skill chips
// ───────────────────────────────────────────────────────────────────────────
function renderSkillChips() {
  skillChipsEl.innerHTML = '';
  const names = skillsList.length > 0 ? skillsList : ['review', 'explain', 'test', 'refactor', 'reason'];
  for (const s of names) {
    const chip = document.createElement('button');
    chip.className = 'skill-chip';
    chip.textContent = '/' + s;
    chip.addEventListener('click', () => {
      inputEl.value = '/' + s + ' ';
      inputEl.focus();
      skillChipsEl.classList.remove('visible');
    });
    skillChipsEl.appendChild(chip);
  }
}

if (inputEl) inputEl.addEventListener('input', () => {
  autoResize();
  const val = inputEl.value;
  if (val === '/' || val.startsWith('/')) {
    skillChipsEl.classList.add('visible');
  } else {
    skillChipsEl.classList.remove('visible');
  }
});

// ───────────────────────────────────────────────────────────────────────────
// Skill list in command panel
// ───────────────────────────────────────────────────────────────────────────
const BUILTIN_SKILL_DESC = {
  review: '代码 Review',
  explain: '代码解释',
  test: '生成测试用例',
  refactor: '重构建议',
  reason: '深度推理',
};

function renderSkillList() {
  const listEl = document.getElementById('skill-list');
  listEl.innerHTML = '';
  const all = skillsList.length > 0 ? skillsList : Object.keys(BUILTIN_SKILL_DESC);
  const builtin = all.filter(s => BUILTIN_SKILL_DESC[s]);
  const external = all.filter(s => !BUILTIN_SKILL_DESC[s]);
  for (const s of builtin) {
    listEl.appendChild(makeSkillEntry(s, BUILTIN_SKILL_DESC[s] || ''));
  }
  if (external.length > 0) {
    const sep = document.createElement('div');
    sep.className = 'divider';
    listEl.appendChild(sep);
    for (const s of external) {
      listEl.appendChild(makeSkillEntry(s, '外部 Skill'));
    }
  }
}

function makeSkillEntry(name, desc) {
  const el = document.createElement('div');
  el.className = 'skill-entry';
  el.innerHTML =
    '<span class="skill-name">/' + escHtml(name) + '</span>' +
    '<span class="skill-desc">— ' + escHtml(desc) + '</span>';
  el.addEventListener('click', () => {
    inputEl.value = '/' + name + ' ';
    inputEl.focus();
    closeAllDropdowns();
  });
  return el;
}

// ───────────────────────────────────────────────────────────────────────────
// History panel
// ───────────────────────────────────────────────────────────────────────────
function renderHistoryPanel(sessions) {
  historyPanel.innerHTML = '';
  if (!sessions || sessions.length === 0) {
    historyPanel.innerHTML = '<div class="history-empty">暂无历史会话</div>';
    return;
  }
  for (const s of sessions) {
    const item = document.createElement('div');
    item.className = 'history-item';
    item.dataset.sid = s.id;
    item.innerHTML =
      '<div class="history-info">' +
        '<div class="history-preview">' + escHtml(s.preview || '(空)') + '</div>' +
        '<div class="history-meta">' + escHtml(s.created_at || '') + ' · ' + s.message_count + ' 条</div>' +
      '</div>' +
      '<button class="history-del" title="删除">×</button>';
    item.querySelector('.history-del').addEventListener('click', (e) => {
      e.stopPropagation();
      vscode.postMessage({ type: 'delete_session', session_id: s.id });
      item.remove();
    });
    item.addEventListener('click', (e) => {
      if (e.target.classList.contains('history-del')) return;
      vscode.postMessage({ type: 'switch_session', session_id: s.id });
    });
    historyPanel.appendChild(item);
  }
}

// ───────────────────────────────────────────────────────────────────────────
// Input auto-resize
// ───────────────────────────────────────────────────────────────────────────
function autoResize() {
  inputEl.style.height = 'auto';
  inputEl.style.height = Math.min(inputEl.scrollHeight, 160) + 'px';
}

// ───────────────────────────────────────────────────────────────────────────
// Helpers
// ───────────────────────────────────────────────────────────────────────────
function escHtml(s) {
  return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}

// Initial render
renderSkillChips();
