/**
 * chat_panel.ts — 弈星Code Webview 对话面板
 *
 * 职责：
 *  - 创建并管理 WebviewPanel（右侧，ViewColumn.Two）
 *  - 生成内联 HTML/CSS/JS（零外部文件依赖，CDN 加载 marked.js）
 *  - 处理 Extension ↔ Webview 消息通信
 *  - SSE 流式渲染（fetch + ReadableStream，Webview 内部实现）
 *  - 命令面板（⚙️）：4个分区（上下文/模型/编辑模式/工具）
 *  - 历史会话下拉（⏱）
 *  - 附加文件 chips
 *  - 工具确认卡片（tool_confirm 事件）
 */

import * as vscode from 'vscode';
import * as path from 'path';
import * as crypto from 'crypto';
import * as fs from 'fs';
import { BackendClient } from './client';
import { getCurrentFile, getPort } from './extension';

// ─────────────────────────────────────────────────────────────────────────────
// 支持的附加文件扩展名
// ─────────────────────────────────────────────────────────────────────────────
const SUPPORTED_EXTS = new Set([
    '.py', '.sh', '.sql', '.c', '.cpp', '.h', '.go', '.rs', '.java',
    '.js', '.ts', '.yaml', '.yml', '.json', '.toml', '.cfg', '.ini',
    '.env', '.md', '.txt', '.log', '.csv', '.html', '.css', '.xml',
]);

// ─────────────────────────────────────────────────────────────────────────────
// ChatPanel
// ─────────────────────────────────────────────────────────────────────────────

export class ChatPanel implements vscode.WebviewViewProvider {
    public static readonly viewType = 'yxcode.chatView';
    public static instance: ChatPanel | undefined;

    private _webview: vscode.Webview | undefined;
    private readonly _client: BackendClient;
    private readonly _context: vscode.ExtensionContext;
    private _sessionId: string;
    private _disposables: vscode.Disposable[] = [];

    // ── Constructor ──────────────────────────────────────────────────────────

    constructor(context: vscode.ExtensionContext) {
        this._context = context;
        this._sessionId = this._newSessionId();
        this._client = new BackendClient(`http://127.0.0.1:${getPort()}`);
        ChatPanel.instance = this;
    }

    // ── WebviewViewProvider ───────────────────────────────────────────────────

    public resolveWebviewView(
        webviewView: vscode.WebviewView,
        _webviewContext: vscode.WebviewViewResolveContext,
        _token: vscode.CancellationToken
    ): void {
        this._log('resolveWebviewView called');
        this._webview = webviewView.webview;

        webviewView.webview.options = {
            enableScripts: true,
            localResourceRoots: [vscode.Uri.joinPath(this._context.extensionUri, 'media')],
        };

        try {
            webviewView.webview.html = this._buildHtml();
            this._log('_buildHtml succeeded');
        } catch (err) {
            this._log('_buildHtml FAILED: ' + String(err));
            vscode.window.showErrorMessage('弈星Code: _buildHtml failed: ' + String(err));
            webviewView.webview.html = `<html><body style="color:red;padding:10px">Error loading UI:<br>${String(err)}</body></html>`;
            return;
        }

        // Handle messages from Webview
        webviewView.webview.onDidReceiveMessage(
            (msg) => this._handleWebviewMessage(msg),
            undefined,
            this._disposables
        );

        // Update current file when active editor changes
        vscode.window.onDidChangeActiveTextEditor(
            (editor) => {
                if (editor && editor.document.uri.scheme === 'file') {
                    this._webview?.postMessage({
                        type: 'current_file',
                        path: editor.document.uri.fsPath,
                        name: path.basename(editor.document.uri.fsPath),
                    });
                }
            },
            undefined,
            this._disposables
        );

        // Send current file on init
        const cf = getCurrentFile();
        if (cf) {
            webviewView.webview.postMessage({
                type: 'current_file',
                path: cf,
                name: path.basename(cf),
            });
        }

        // Load skills list
        this._loadAndSendSkills();
    }

    // ── Public methods ───────────────────────────────────────────────────────

    public newSession(): void {
        this._sessionId = this._newSessionId();
        this._webview?.postMessage({ type: 'new_session', session_id: this._sessionId });
    }

    // ── Private helpers ──────────────────────────────────────────────────────

    private _newSessionId(): string {
        return 'sess_' + crypto.randomBytes(6).toString('hex');
    }

    private async _loadAndSendSkills(): Promise<void> {
        try {
            const skills = await this._client.listSkills();
            this._webview?.postMessage({ type: 'skills_list', skills });
        } catch {
            // non-fatal
        }
    }

    private async _handleWebviewMessage(msg: Record<string, unknown>): Promise<void> {
        const webview = this._webview!;
        switch (msg.type) {
            case 'debug':
                this._log('WEBVIEW_DEBUG: ' + String(msg.msg));
                break;

            case 'close_panel':
                vscode.commands.executeCommand('workbench.action.closeSidebar');
                break;

            case 'ready':
                // Webview is ready, send session id
                this._log('ready received from webview');
                webview.postMessage({
                    type: 'init',
                    session_id: this._sessionId,
                    port: getPort(),
                    workspace_root: vscode.workspace.workspaceFolders?.[0]?.uri.fsPath || '',
                });
                this._loadAndSendSkills();
                break;

            case 'attach_file': {
                // User clicked "附加文件" — open file picker
                const files = await vscode.window.showOpenDialog({
                    canSelectMany: true,
                    openLabel: '附加',
                    filters: {
                        '文本文件': Array.from(SUPPORTED_EXTS).map(e => e.slice(1)),
                    },
                });
                if (files && files.length > 0) {
                    const valid = files.filter(f => SUPPORTED_EXTS.has(path.extname(f.fsPath).toLowerCase()));
                    const invalid = files.filter(f => !SUPPORTED_EXTS.has(path.extname(f.fsPath).toLowerCase()));
                    if (invalid.length > 0) {
                        vscode.window.showWarningMessage(
                            `以下文件类型不支持附加：${invalid.map(f => path.basename(f.fsPath)).join(', ')}`
                        );
                    }
                    if (valid.length > 0) {
                        webview.postMessage({
                            type: 'files_attached',
                            files: valid.map(f => ({ path: f.fsPath, name: path.basename(f.fsPath) })),
                        });
                    }
                }
                break;
            }

            case 'mention_file': {
                // User clicked "@提及项目文件" — open file picker in workspace
                const files = await vscode.window.showOpenDialog({
                    canSelectMany: true,
                    openLabel: '提及',
                    defaultUri: vscode.workspace.workspaceFolders?.[0]?.uri,
                });
                if (files && files.length > 0) {
                    webview.postMessage({
                        type: 'files_attached',
                        files: files.map(f => ({ path: f.fsPath, name: path.basename(f.fsPath) })),
                    });
                }
                break;
            }

            case 'open_config': {
                // Open config.yaml in editor
                const root = vscode.workspace.workspaceFolders?.[0]?.uri;
                if (root) {
                    const configUri = vscode.Uri.joinPath(root, 'config.yaml');
                    vscode.commands.executeCommand('vscode.open', configUri);
                }
                break;
            }

            case 'reset_memory': {
                try {
                    await this._client.resetMemory(this._sessionId);
                    webview.postMessage({ type: 'system_notice', content: 'Memory 已清除' });
                } catch {
                    webview.postMessage({ type: 'system_notice', content: 'Memory 清除失败' });
                }
                break;
            }

            case 'get_sessions': {
                try {
                    const sessions = await this._client.getSessions();
                    webview.postMessage({ type: 'sessions_list', sessions });
                } catch {
                    webview.postMessage({ type: 'sessions_list', sessions: [] });
                }
                break;
            }

            case 'switch_session': {
                const sid = msg.session_id as string;
                if (sid) {
                    this._sessionId = sid;
                    try {
                        const messages = await this._client.getSessionMessages(sid);
                        webview.postMessage({ type: 'session_switched', session_id: sid, messages });
                    } catch {
                        webview.postMessage({ type: 'session_switched', session_id: sid, messages: [] });
                    }
                }
                break;
            }

            case 'delete_session': {
                const sid = msg.session_id as string;
                if (sid) {
                    try {
                        await this._client.deleteSession(sid);
                    } catch { /* ignore */ }
                    webview.postMessage({ type: 'session_deleted', session_id: sid });
                }
                break;
            }

            case 'new_session':
                this.newSession();
                break;

            default:
                break;
        }
    }

    // ── HTML Builder ─────────────────────────────────────────────────────────

    private _log(msg: string): void {
        const logPath = path.join(require('os').homedir(), 'yxcode_debug.log');
        const line = new Date().toISOString() + ' ' + msg + '\n';
        try { fs.appendFileSync(logPath, line); } catch {}
    }

    private _buildHtml(): string {
        const webview = this._webview!;
        const cspSource = webview.cspSource;
        const nonce = crypto.randomBytes(16).toString('base64');
        this._log('v3 nonce=' + nonce.slice(0, 8));

        const markedUri = webview.asWebviewUri(
            vscode.Uri.joinPath(this._context.extensionUri, 'media', 'marked.min.js')
        );
        const mainUri = webview.asWebviewUri(
            vscode.Uri.joinPath(this._context.extensionUri, 'media', 'main.js')
        );
        this._log('markedUri=' + markedUri.toString());
        this._log('mainUri=' + mainUri.toString());

        return `<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta http-equiv="Content-Security-Policy"
  content="default-src 'none';
           script-src ${cspSource} 'nonce-${nonce}';
           style-src 'unsafe-inline';
           connect-src http://127.0.0.1:* ws://127.0.0.1:*;
           img-src ${cspSource} data:;">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>弈星Code</title>
<script src="${markedUri}" nonce="${nonce}"></script>
<style>
*, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }

body {
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', sans-serif;
  font-size: 13px;
  background: var(--vscode-editor-background);
  color: var(--vscode-editor-foreground);
  height: 100vh;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

/* ── Header ── */
.header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 6px 10px;
  border-bottom: 1px solid var(--vscode-panel-border);
  flex-shrink: 0;
  position: relative;
}
.header-title { font-weight: 600; font-size: 13px; }
.header-btns {
  display: flex;
  align-items: center;
  gap: 4px;
}
.btn-icon {
  background: none;
  border: 1px solid transparent;
  color: var(--vscode-foreground);
  cursor: pointer;
  padding: 3px 6px;
  border-radius: 4px;
  font-size: 13px;
  line-height: 1;
  opacity: 0.7;
  transition: opacity 0.15s, background 0.15s;
}
.btn-icon:hover { opacity: 1; background: var(--vscode-toolbar-hoverBackground); }
.btn-icon.active { color: #e8a000; opacity: 1; }
.btn-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 2px;
}

/* ── Command Panel ── */
.cmd-panel {
  position: absolute;
  top: 36px; right: 8px;
  width: 240px;
  background: var(--vscode-menu-background, var(--vscode-editorWidget-background));
  border: 1px solid var(--vscode-menu-border, var(--vscode-panel-border));
  border-radius: 6px;
  z-index: 100;
  box-shadow: 0 4px 16px rgba(0,0,0,0.3);
  display: none;
  overflow: hidden;
}
.cmd-panel.open { display: block; }
.cmd-section { border-bottom: 1px solid var(--vscode-panel-border); }
.cmd-section:last-child { border-bottom: none; }
.cmd-section-title {
  padding: 6px 12px 4px;
  font-size: 11px;
  opacity: 0.5;
  font-weight: 600;
  text-transform: uppercase;
}
.cmd-item {
  display: flex;
  align-items: center;
  padding: 5px 12px;
  cursor: pointer;
  gap: 8px;
  transition: background 0.1s;
}
.cmd-item:hover { background: var(--vscode-list-hoverBackground); }
.cmd-item .cmd-icon { width: 16px; text-align: center; font-size: 12px; }
.cmd-item .cmd-label { flex: 1; }
.cmd-item input[type=radio], .cmd-item input[type=checkbox] {
  margin: 0;
  accent-color: var(--vscode-focusBorder);
}
.skill-list { display: none; }
.skill-list.open { display: block; }
.skill-entry {
  display: flex;
  align-items: center;
  padding: 4px 12px 4px 28px;
  cursor: pointer;
  gap: 8px;
  font-size: 12px;
}
.skill-entry:hover { background: var(--vscode-list-hoverBackground); }
.skill-entry .skill-name { color: var(--vscode-textLink-foreground); font-family: monospace; }
.skill-entry .skill-desc { opacity: 0.5; font-size: 11px; }
.divider { height: 1px; background: var(--vscode-panel-border); margin: 2px 0; }

/* ── History dropdown ── */
.history-panel {
  position: absolute;
  top: 36px; right: 8px;
  width: 280px;
  max-height: 300px;
  overflow-y: auto;
  background: var(--vscode-menu-background, var(--vscode-editorWidget-background));
  border: 1px solid var(--vscode-menu-border, var(--vscode-panel-border));
  border-radius: 6px;
  z-index: 100;
  box-shadow: 0 4px 16px rgba(0,0,0,0.3);
  display: none;
}
.history-panel.open { display: block; }
.history-item {
  display: flex;
  align-items: center;
  padding: 7px 10px;
  gap: 8px;
  cursor: pointer;
  border-bottom: 1px solid var(--vscode-panel-border);
}
.history-item:last-child { border-bottom: none; }
.history-item:hover { background: var(--vscode-list-hoverBackground); }
.history-info { flex: 1; min-width: 0; }
.history-preview { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; font-size: 12px; }
.history-meta { font-size: 11px; opacity: 0.5; }
.history-del {
  background: none; border: none; cursor: pointer;
  opacity: 0.4; color: var(--vscode-foreground);
  padding: 2px 4px; border-radius: 3px; font-size: 14px;
}
.history-del:hover { opacity: 1; background: var(--vscode-errorForeground); color: #fff; }
.history-empty { padding: 16px; text-align: center; opacity: 0.4; font-size: 12px; }

/* ── Messages ── */
.messages {
  flex: 1;
  overflow-y: auto;
  padding: 12px 12px 4px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.msg { display: flex; flex-direction: column; gap: 2px; }
.msg-user {
  align-self: flex-end;
  max-width: 80%;
  background: var(--vscode-button-background);
  color: var(--vscode-button-foreground);
  padding: 8px 12px;
  border-radius: 12px 12px 2px 12px;
  white-space: pre-wrap;
  word-break: break-word;
}
.msg-ai {
  align-self: flex-start;
  max-width: 100%;
}
.msg-ai-content {
  background: var(--vscode-editorWidget-background);
  border: 1px solid var(--vscode-panel-border);
  padding: 10px 12px;
  border-radius: 2px 12px 12px 12px;
  line-height: 1.6;
  word-break: break-word;
}
.msg-ai-content p { margin: 0 0 8px; }
.msg-ai-content p:last-child { margin-bottom: 0; }
.msg-ai-content pre {
  background: var(--vscode-textCodeBlock-background);
  border: 1px solid var(--vscode-panel-border);
  border-radius: 4px;
  padding: 10px 12px;
  overflow-x: auto;
  margin: 8px 0;
  font-size: 12px;
}
.msg-ai-content code {
  font-family: 'Cascadia Code', 'Fira Code', Consolas, monospace;
  font-size: 12px;
  background: var(--vscode-textCodeBlock-background);
  padding: 1px 4px;
  border-radius: 3px;
}
.msg-ai-content pre code { background: none; padding: 0; }
.msg-ai-content h1, .msg-ai-content h2, .msg-ai-content h3 { margin: 10px 0 6px; font-weight: 600; }
.msg-ai-content ul, .msg-ai-content ol { padding-left: 20px; margin: 6px 0; }
.msg-ai-content li { margin: 2px 0; }
.msg-ai-content table { border-collapse: collapse; width: 100%; margin: 8px 0; font-size: 12px; }
.msg-ai-content th, .msg-ai-content td { border: 1px solid var(--vscode-panel-border); padding: 4px 8px; text-align: left; }
.msg-ai-content th { background: var(--vscode-editorWidget-background); font-weight: 600; }
.msg-ai-content blockquote {
  border-left: 3px solid var(--vscode-focusBorder);
  margin: 6px 0; padding: 4px 10px; opacity: 0.8;
}

/* ── Tool labels / results ── */
.tool-label {
  font-size: 12px;
  color: var(--vscode-descriptionForeground);
  padding: 3px 0;
  display: flex;
  align-items: center;
  gap: 6px;
}
.tool-label::before { content: '●'; color: var(--vscode-textLink-foreground); }
.tool-result-wrap { margin: 2px 0; }
.tool-result-toggle {
  font-size: 11px;
  cursor: pointer;
  color: var(--vscode-textLink-foreground);
  user-select: none;
}
.tool-result-body {
  display: none;
  margin-top: 4px;
  background: var(--vscode-textCodeBlock-background);
  border: 1px solid var(--vscode-panel-border);
  border-radius: 4px;
  padding: 6px 10px;
  font-size: 11px;
  font-family: monospace;
  white-space: pre-wrap;
  word-break: break-all;
  max-height: 200px;
  overflow-y: auto;
}
.tool-result-body.open { display: block; }

/* ── Confirm card ── */
.confirm-card {
  border: 1px solid var(--vscode-editorWarning-foreground);
  border-radius: 8px;
  padding: 10px 14px;
  margin: 4px 0;
  background: var(--vscode-editorWidget-background);
}
.confirm-card .confirm-title { font-weight: 600; margin-bottom: 4px; color: var(--vscode-editorWarning-foreground); }
.confirm-card .confirm-path { font-family: monospace; font-size: 11px; margin-bottom: 8px; opacity: 0.8; }
.confirm-btns { display: flex; gap: 8px; }
.confirm-btns button {
  flex: 1; padding: 5px; border-radius: 4px; cursor: pointer; font-size: 12px;
  border: 1px solid var(--vscode-panel-border);
  background: var(--vscode-button-secondaryBackground);
  color: var(--vscode-button-secondaryForeground);
}
.confirm-btns .btn-approve {
  background: var(--vscode-button-background);
  color: var(--vscode-button-foreground);
  border-color: var(--vscode-button-background);
}

/* ── SubAgent ── */
.subagent-label { font-size: 12px; color: var(--vscode-textLink-foreground); padding: 3px 0; opacity: 0.8; }

/* ── System messages ── */
.msg-system { font-size: 11px; opacity: 0.5; font-style: italic; text-align: center; padding: 2px 0; }

/* ── Error ── */
.msg-error {
  color: var(--vscode-errorForeground);
  font-size: 12px; padding: 6px 10px;
  border: 1px solid var(--vscode-errorForeground);
  border-radius: 6px;
  background: rgba(255,0,0,0.05);
}

/* ── Typing indicator ── */
.typing { display: flex; align-items: center; gap: 4px; padding: 4px 0; }
.typing span {
  width: 6px; height: 6px; border-radius: 50%;
  background: var(--vscode-descriptionForeground);
  animation: blink 1.2s infinite;
}
.typing span:nth-child(2) { animation-delay: 0.2s; }
.typing span:nth-child(3) { animation-delay: 0.4s; }
@keyframes blink { 0%,80%,100%{opacity:0.2} 40%{opacity:1} }

/* ── Attached files ── */
.attached-files { display: flex; flex-wrap: wrap; gap: 4px; padding: 4px 10px 0; min-height: 0; }
.file-chip {
  display: flex; align-items: center; gap: 4px;
  background: var(--vscode-badge-background);
  color: var(--vscode-badge-foreground);
  padding: 2px 8px; border-radius: 10px; font-size: 11px;
}
.file-chip button { background: none; border: none; cursor: pointer; color: inherit; font-size: 13px; line-height: 1; opacity: 0.6; padding: 0; }
.file-chip button:hover { opacity: 1; }

/* ── Input area ── */
.input-area { border-top: 1px solid var(--vscode-panel-border); flex-shrink: 0; padding: 8px 10px; }
.input-row { display: flex; gap: 6px; align-items: flex-end; }
.input-box {
  flex: 1; min-height: 36px; max-height: 160px; resize: none;
  padding: 8px 10px; border-radius: 6px;
  border: 1px solid var(--vscode-input-border);
  background: var(--vscode-input-background);
  color: var(--vscode-input-foreground);
  font-family: inherit; font-size: 13px; outline: none;
  overflow-y: auto; line-height: 1.5;
}
.input-box:focus { border-color: var(--vscode-focusBorder); }
.btn-send, .btn-abort {
  padding: 7px 12px; border-radius: 6px; border: none;
  cursor: pointer; font-size: 12px; font-weight: 600; white-space: nowrap;
}
.btn-send { background: var(--vscode-button-background); color: var(--vscode-button-foreground); }
.btn-send:disabled { opacity: 0.4; cursor: default; }
.btn-abort { background: var(--vscode-errorForeground); color: #fff; display: none; }
.btn-abort.visible { display: block; }

/* ── Skill chips ── */
.skill-chips { display: none; flex-wrap: wrap; gap: 4px; padding: 4px 0 0; }
.skill-chips.visible { display: flex; }
.skill-chip {
  padding: 2px 8px; border-radius: 10px;
  border: 1px solid var(--vscode-focusBorder);
  cursor: pointer; font-size: 11px;
  color: var(--vscode-textLink-foreground); background: none;
}
.skill-chip:hover { background: var(--vscode-list-hoverBackground); }

/* ── Status bar ── */
.statusbar {
  background: var(--vscode-statusBar-background, #007acc);
  color: var(--vscode-statusBar-foreground, #fff);
  font-size: 11px; padding: 2px 10px;
  display: flex; align-items: center; gap: 12px; flex-shrink: 0;
}
.statusbar .status-item { opacity: 0.9; }
.statusbar .status-badge { padding: 1px 5px; border-radius: 3px; font-size: 10px; font-weight: 700; }
.statusbar .badge-confirm { background: #e8a000; color: #000; }
.statusbar .badge-plan { background: #8b5cf6; color: #fff; }

/* ── Scrollbar ── */
::-webkit-scrollbar { width: 6px; height: 6px; }
::-webkit-scrollbar-track { background: transparent; }
::-webkit-scrollbar-thumb { background: var(--vscode-scrollbarSlider-background); border-radius: 3px; }
::-webkit-scrollbar-thumb:hover { background: var(--vscode-scrollbarSlider-hoverBackground); }
</style>
</head>
<body>

<!-- ── Header ── -->
<div class="header">
  <span class="header-title">弈星Code</span>
  <div class="header-btns">
    <button class="btn-icon" id="btn-settings" title="命令面板">⚙</button>
    <div class="btn-grid">
      <button class="btn-icon" id="btn-collapse" title="收起/展开输入区">⛶</button>
      <button class="btn-icon" id="btn-close" title="关闭面板">×</button>
      <button class="btn-icon" id="btn-history" title="历史会话">⏱</button>
      <button class="btn-icon" id="btn-new" title="新建对话">↺</button>
    </div>
  </div>
</div>

<!-- ── Command Panel ── -->
<div class="cmd-panel" id="cmd-panel">
  <div class="cmd-section">
    <div class="cmd-section-title">上下文</div>
    <div class="cmd-item" id="cmd-attach"><span class="cmd-icon">📎</span><span class="cmd-label">附加文件</span></div>
    <div class="cmd-item" id="cmd-mention"><span class="cmd-icon">@</span><span class="cmd-label">提及项目文件</span></div>
    <div class="cmd-item" id="cmd-clear"><span class="cmd-icon">🗑</span><span class="cmd-label">清空会话</span></div>
  </div>
  <div class="cmd-section">
    <div class="cmd-section-title">模型</div>
    <div class="cmd-item"><input type="radio" name="model" value="" id="model-mix" checked><label for="model-mix" class="cmd-label">混合模型（默认）</label></div>
    <div class="cmd-item"><input type="radio" name="model" value="deepseek_v32" id="model-ds"><label for="model-ds" class="cmd-label">DeepSeek V3.2</label></div>
    <div class="cmd-item"><input type="radio" name="model" value="qwen" id="model-qwen"><label for="model-qwen" class="cmd-label">Qwen 80B</label></div>
    <div class="cmd-item"><input type="radio" name="model" value="spark_x1" id="model-spark"><label for="model-spark" class="cmd-label">Spark X1</label></div>
  </div>
  <div class="cmd-section">
    <div class="cmd-section-title">编辑模式</div>
    <div class="cmd-item"><input type="radio" name="mode" value="auto" id="mode-auto" checked><label for="mode-auto" class="cmd-label">自动编辑</label></div>
    <div class="cmd-item"><input type="radio" name="mode" value="confirm" id="mode-confirm"><label for="mode-confirm" class="cmd-label">询问确认</label></div>
    <div class="cmd-item"><input type="radio" name="mode" value="plan" id="mode-plan"><label for="mode-plan" class="cmd-label">仅计划</label></div>
  </div>
  <div class="cmd-section">
    <div class="cmd-section-title">工具</div>
    <div class="cmd-item" id="cmd-clear-memory"><span class="cmd-icon">🧹</span><span class="cmd-label">清除 Memory</span></div>
    <div class="cmd-item" id="cmd-skills-toggle"><span class="cmd-icon">/</span><span class="cmd-label">Skills</span><span id="skills-arrow">▶</span></div>
    <div class="skill-list" id="skill-list"></div>
    <div class="cmd-item" id="cmd-open-config"><span class="cmd-icon">⚙</span><span class="cmd-label">打开 config.yaml</span></div>
  </div>
</div>

<!-- ── History Panel ── -->
<div class="history-panel" id="history-panel">
  <div class="history-empty" id="history-empty">暂无历史会话</div>
</div>

<!-- ── Messages ── -->
<div class="messages" id="messages"></div>

<!-- ── Attached Files ── -->
<div class="attached-files" id="attached-files"></div>

<!-- ── Input Area ── -->
<div class="input-area" id="input-area">
  <div class="input-row">
    <textarea class="input-box" id="input" placeholder="输入消息... (Ctrl+Enter 发送, / 展开 Skills)" rows="1"></textarea>
    <button class="btn-abort" id="btn-abort">■ 中断</button>
    <button class="btn-send" id="btn-send">发送</button>
  </div>
  <div class="skill-chips" id="skill-chips"></div>
</div>

<!-- ── Status Bar ── -->
<div class="statusbar">
  <span class="status-item" id="status-model">混合模型</span>
  <span class="status-item" id="status-file">·</span>
  <span class="status-item" id="status-tokens">0 tok</span>
  <span class="status-badge" id="status-mode-badge" style="display:none"></span>
</div>

<script src="${mainUri}" nonce="${nonce}"></script>
</body>
</html>`;
    }
}