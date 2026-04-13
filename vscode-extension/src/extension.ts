/**
 * extension.ts — 弈星Code VSCode Extension Entry Point
 *
 * Responsibilities:
 *  - Register command `yxcode.openPanel`
 *  - Auto-open panel and start Backend on activation
 *  - Manage Backend process lifecycle (start / health-check / stop)
 *  - Track the currently active file in the editor
 */

import * as vscode from 'vscode';
import * as cp from 'child_process';
import * as http from 'http';
import * as path from 'path';
import * as fs from 'fs';
import { ChatPanel } from './chat_panel';

// ─────────────────────────────────────────────────────────────────────────────
// Module-level state
// ─────────────────────────────────────────────────────────────────────────────

let backendManager: BackendManager | undefined;
let currentFile: string | undefined;
let outputChannel: vscode.OutputChannel | undefined;

// ─────────────────────────────────────────────────────────────────────────────
// Public API consumed by chat_panel.ts
// ─────────────────────────────────────────────────────────────────────────────

/** Returns the absolute path of the file currently open in the active editor. */
export function getCurrentFile(): string | undefined {
    return currentFile;
}

/** Returns the configured backend port. */
export function getPort(): number {
    return vscode.workspace
        .getConfiguration('yxcode')
        .get<number>('port', 8000);
}

// ─────────────────────────────────────────────────────────────────────────────
// BackendManager
// ─────────────────────────────────────────────────────────────────────────────

class BackendManager {
    private process: cp.ChildProcess | undefined;
    private _isRunning = false;
    private readonly channel: vscode.OutputChannel;

    constructor(channel: vscode.OutputChannel) {
        this.channel = channel;
    }

    isRunning(): boolean {
        return this._isRunning;
    }

    /**
     * Start the Backend uvicorn server.
     *
     * Steps:
     *  1. Resolve workspace root (or `yxcode.backendDir`).
     *  2. Verify that `backend/` sub-directory exists.
     *  3. Check if server is already up via GET /health.
     *  4. Spawn `conda run -n <env> uvicorn …`.
     *  5. Poll /health every 1 s for up to 30 s.
     */
    async start(): Promise<void> {
        const config = vscode.workspace.getConfiguration('yxcode');
        const port = config.get<number>('port', 8000);
        const condaEnv = config.get<string>('condaEnv', 'ccmin');
        const backendDirSetting = config.get<string>('backendDir', '');

        // Resolve working directory
        const workspaceRoot = this.resolveWorkspaceRoot();
        if (!workspaceRoot) {
            this.channel.appendLine('[Backend] No workspace folder open — skipping Backend start.');
            return;
        }

        const cwd = backendDirSetting.trim()
            ? backendDirSetting.trim()
            : workspaceRoot;

        // Check backend/ directory exists
        const backendSubdir = path.join(cwd, 'backend');
        if (!fs.existsSync(backendSubdir)) {
            this.channel.appendLine(
                `[Backend] backend/ directory not found in "${cwd}" — skipping Backend start.`
            );
            return;
        }

        // Already healthy?
        const alreadyUp = await this.healthCheck(port);
        if (alreadyUp) {
            this.channel.appendLine(
                `[Backend] Server already running on port ${port} — skipping spawn.`
            );
            this._isRunning = true;
            return;
        }

        // Spawn Backend process
        const cmd = 'conda';
        const args = [
            'run', '-n', condaEnv,
            'uvicorn', 'backend.api.server:app',
            '--host', '127.0.0.1',
            '--port', String(port),
        ];

        this.channel.appendLine(`[Backend] Spawning: ${cmd} ${args.join(' ')}`);
        this.channel.appendLine(`[Backend] CWD: ${cwd}`);

        this.process = cp.spawn(cmd, args, {
            cwd,
            // Detach stdio so we can pipe it to the output channel
            stdio: ['ignore', 'pipe', 'pipe'],
            // Use shell on Windows for conda; on Linux/Mac shell is not needed
            shell: process.platform === 'win32',
        });

        this.process.stdout?.on('data', (chunk: Buffer) => {
            this.channel.append(chunk.toString());
        });

        this.process.stderr?.on('data', (chunk: Buffer) => {
            this.channel.append(chunk.toString());
        });

        this.process.on('error', (err: Error) => {
            this.channel.appendLine(`[Backend] Process error: ${err.message}`);
            this._isRunning = false;
        });

        this.process.on('exit', (code: number | null) => {
            this.channel.appendLine(`[Backend] Process exited with code ${code}`);
            this._isRunning = false;
        });

        // Poll /health for up to 30 s
        this.channel.appendLine('[Backend] Waiting for server to become healthy…');
        const healthy = await this.pollHealth(port, 30, 1000);
        if (healthy) {
            this._isRunning = true;
            this.channel.appendLine(`[Backend] Server is healthy on port ${port}.`);
        } else {
            this._isRunning = false;
            this.channel.appendLine('[Backend] Server failed to start within 30 s.');
            vscode.window.showErrorMessage(
                '弈星Code Backend 启动失败，请检查 "弈星Code Backend" 输出通道中的日志。'
            );
        }
    }

    /** Gracefully terminate the Backend process. */
    stop(): void {
        if (this.process && !this.process.killed) {
            this.channel.appendLine('[Backend] Stopping Backend process…');
            this.process.kill('SIGTERM');
            this.process = undefined;
        }
        this._isRunning = false;
    }

    // ── Private helpers ──────────────────────────────────────────────────────

    private resolveWorkspaceRoot(): string | undefined {
        const folders = vscode.workspace.workspaceFolders;
        if (!folders || folders.length === 0) {
            return undefined;
        }
        // Use the first workspace folder's filesystem path (works with Remote-SSH)
        return folders[0].uri.fsPath;
    }

    /**
     * Single GET /health attempt.
     * Resolves `true` on HTTP 200, `false` on any error or non-200 response.
     */
    private healthCheck(port: number): Promise<boolean> {
        return new Promise((resolve) => {
            const req = http.get(
                { host: '127.0.0.1', port, path: '/health', timeout: 2000 },
                (res) => {
                    resolve(res.statusCode === 200);
                    // Consume the response body to free the socket
                    res.resume();
                }
            );
            req.on('error', () => resolve(false));
            req.on('timeout', () => {
                req.destroy();
                resolve(false);
            });
        });
    }

    /**
     * Poll /health every `intervalMs` for up to `maxAttempts` attempts.
     * Returns `true` as soon as the server responds with 200.
     */
    private async pollHealth(
        port: number,
        maxAttempts: number,
        intervalMs: number
    ): Promise<boolean> {
        for (let i = 0; i < maxAttempts; i++) {
            const ok = await this.healthCheck(port);
            if (ok) {
                return true;
            }
            await delay(intervalMs);
        }
        return false;
    }
}

// ─────────────────────────────────────────────────────────────────────────────
// Helpers
// ─────────────────────────────────────────────────────────────────────────────

function delay(ms: number): Promise<void> {
    return new Promise((resolve) => setTimeout(resolve, ms));
}

// ─────────────────────────────────────────────────────────────────────────────
// Extension lifecycle
// ─────────────────────────────────────────────────────────────────────────────

export async function activate(context: vscode.ExtensionContext): Promise<void> {
    // Create a shared output channel for backend logs
    outputChannel = vscode.window.createOutputChannel('弈星Code Backend');
    context.subscriptions.push(outputChannel);

    backendManager = new BackendManager(outputChannel);

    // ── Track active file ────────────────────────────────────────────────────
    // Set initial value
    currentFile = vscode.window.activeTextEditor?.document.uri.fsPath;

    context.subscriptions.push(
        vscode.window.onDidChangeActiveTextEditor((editor) => {
            if (editor && editor.document.uri.scheme === 'file') {
                currentFile = editor.document.uri.fsPath;
            }
            // If editor is undefined (e.g. all tabs closed), keep the last known file
        })
    );

    // ── Commands ─────────────────────────────────────────────────────────────

    // Register chat view as WebviewViewProvider (shows in activity bar sidebar)
    const chatPanel = new ChatPanel(context);
    context.subscriptions.push(
        vscode.window.registerWebviewViewProvider(ChatPanel.viewType, chatPanel, {
            webviewOptions: { retainContextWhenHidden: true },
        })
    );

    // Open (or focus) the chat view
    context.subscriptions.push(
        vscode.commands.registerCommand('yxcode.openPanel', () => {
            vscode.commands.executeCommand(`${ChatPanel.viewType}.focus`);
        })
    );

    // New session — delegate to ChatPanel if it exists
    context.subscriptions.push(
        vscode.commands.registerCommand('yxcode.newSession', () => {
            vscode.commands.executeCommand(`${ChatPanel.viewType}.focus`);
            ChatPanel.instance?.newSession();
        })
    );

    // ── Auto-start Backend ───────────────────────────────────────────────────
    backendManager.start().catch((err: unknown) => {
        outputChannel?.appendLine(
            `[Backend] Unhandled error during start: ${String(err)}`
        );
    });
}

export function deactivate(): void {
    backendManager?.stop();
    backendManager = undefined;
}
