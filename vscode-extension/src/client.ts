/**
 * client.ts — BackendClient for 弈星Code VSCode Extension
 *
 * Runs on the Node.js extension host side (NOT inside the Webview).
 * Uses the built-in `http` module so there are no extra npm dependencies.
 *
 * Webview-side SSE streaming is handled inline in chat_panel.ts via the
 * browser-native EventSource / fetch APIs.
 */

import * as http from "http";

// ── Public interfaces ─────────────────────────────────────────────────────────

export interface ChatRequest {
  session_id: string;
  message: string;
  cwd: string;
  current_file?: string;
  attached_files?: string[];
  model_override?: string | null;
  mode?: "auto" | "confirm" | "plan";
}

export interface SessionSummary {
  id: string;
  created_at: string;
  message_count: number;
  preview: string;
}

// ── Internal helpers ──────────────────────────────────────────────────────────

/** Parse `http://host:port` into its components. */
function parseBaseUrl(baseUrl: string): { hostname: string; port: number; basePath: string } {
  // Strip trailing slash
  const cleaned = baseUrl.replace(/\/$/, "");
  const url = new URL(cleaned);
  return {
    hostname: url.hostname,
    port: url.port ? parseInt(url.port, 10) : 80,
    basePath: url.pathname === "/" ? "" : url.pathname,
  };
}

interface RequestOptions {
  method: "GET" | "POST" | "DELETE";
  path: string;
  body?: unknown;
  timeoutMs?: number;
}

// ── BackendClient ─────────────────────────────────────────────────────────────

/**
 * Thin HTTP client for the ccmin FastAPI backend.
 *
 * All methods return Promises and throw on non-2xx responses or network errors.
 * Uses Node.js `http.request()` internally — no fetch, no axios.
 */
export class BackendClient {
  private readonly hostname: string;
  private readonly port: number;
  private readonly basePath: string;

  /**
   * @param baseUrl  e.g. "http://127.0.0.1:8000"
   */
  constructor(private readonly baseUrl: string) {
    const parsed = parseBaseUrl(baseUrl);
    this.hostname = parsed.hostname;
    this.port = parsed.port;
    this.basePath = parsed.basePath;
  }

  // ── Private transport layer ────────────────────────────────────────────────

  /** Send a single HTTP request and resolve with the parsed JSON body. */
  private request<T = unknown>(opts: RequestOptions): Promise<T> {
    return new Promise<T>((resolve, reject) => {
      const bodyStr = opts.body !== undefined ? JSON.stringify(opts.body) : undefined;

      const reqOptions: http.RequestOptions = {
        hostname: this.hostname,
        port: this.port,
        path: this.basePath + opts.path,
        method: opts.method,
        headers: {
          Accept: "application/json",
          ...(bodyStr !== undefined
            ? {
                "Content-Type": "application/json",
                "Content-Length": Buffer.byteLength(bodyStr),
              }
            : {}),
        },
      };

      const req = http.request(reqOptions, (res) => {
        const chunks: Buffer[] = [];

        res.on("data", (chunk: Buffer) => chunks.push(chunk));

        res.on("end", () => {
          const raw = Buffer.concat(chunks).toString("utf-8");

          if (res.statusCode === undefined || res.statusCode < 200 || res.statusCode >= 300) {
            reject(
              new Error(
                `BackendClient: HTTP ${res.statusCode} for ${opts.method} ${opts.path} — ${raw}`
              )
            );
            return;
          }

          // Some endpoints return empty body (204) or a non-JSON body.
          if (!raw.trim()) {
            resolve(undefined as unknown as T);
            return;
          }

          try {
            resolve(JSON.parse(raw) as T);
          } catch {
            reject(
              new Error(
                `BackendClient: Failed to parse JSON response for ${opts.method} ${opts.path}: ${raw}`
              )
            );
          }
        });
      });

      req.on("error", (err) => {
        reject(new Error(`BackendClient: Network error for ${opts.method} ${opts.path}: ${err.message}`));
      });

      if (opts.timeoutMs !== undefined) {
        req.setTimeout(opts.timeoutMs, () => {
          req.destroy();
          reject(new Error(`BackendClient: Timeout after ${opts.timeoutMs}ms for ${opts.method} ${opts.path}`));
        });
      }

      if (bodyStr !== undefined) {
        req.write(bodyStr);
      }

      req.end();
    });
  }

  // ── Public API ─────────────────────────────────────────────────────────────

  /**
   * GET /health
   * Returns true if the backend is reachable and healthy, false otherwise.
   * Never throws — safe to call as a polling probe.
   */
  async checkHealth(): Promise<boolean> {
    try {
      const resp = await this.request<{ status: string }>({
        method: "GET",
        path: "/health",
        timeoutMs: 3000,
      });
      return resp?.status === "ok";
    } catch {
      return false;
    }
  }

  /**
   * POST /reset
   * Clears the full conversation history for the given session (including memory).
   */
  async resetSession(sessionId: string): Promise<void> {
    await this.request({
      method: "POST",
      path: "/reset",
      body: { session_id: sessionId },
    });
  }

  /**
   * POST /reset_memory
   * Clears only the compressed-memory summary, keeping recent turns intact.
   */
  async resetMemory(sessionId: string): Promise<void> {
    await this.request({
      method: "POST",
      path: "/reset_memory",
      body: { session_id: sessionId },
    });
  }

  /**
   * POST /abort
   * Signals the backend to abort the currently running agent loop for this session.
   */
  async abortSession(sessionId: string): Promise<void> {
    await this.request({
      method: "POST",
      path: "/abort",
      body: { session_id: sessionId },
    });
  }

  /**
   * POST /confirm
   * Sends the user's approve/reject decision for a pending `tool_confirm` event.
   *
   * @param confirmId   The `confirm_id` field from the `tool_confirm` SSE event.
   * @param approved    true = proceed with the tool call; false = skip it.
   */
  async confirm(sessionId: string, confirmId: string, approved: boolean): Promise<void> {
    await this.request({
      method: "POST",
      path: "/confirm",
      body: { session_id: sessionId, confirm_id: confirmId, approved },
    });
  }

  /**
   * GET /sessions
   * Returns metadata for all live in-memory sessions (not persisted across restarts).
   */
  async getSessions(): Promise<SessionSummary[]> {
    const resp = await this.request<{ sessions: SessionSummary[] }>({
      method: "GET",
      path: "/sessions",
    });
    return resp.sessions ?? [];
  }

  /**
   * DELETE /sessions/{session_id}
   * Removes the session from the backend's in-memory store.
   */
  async deleteSession(sessionId: string): Promise<void> {
    await this.request({
      method: "DELETE",
      path: `/sessions/${encodeURIComponent(sessionId)}`,
    });
  }

  /**
   * GET /skills
   * Returns the list of available skill names (e.g. ["review", "explain", "test"]).
   */
  async listSkills(): Promise<string[]> {
    const resp = await this.request<{ skills: string[] }>({
      method: "GET",
      path: "/skills",
    });
    return resp.skills ?? [];
  }

  /**
   * GET /sessions/{session_id}/messages
   * Returns user/assistant message history for a session.
   */
  async getSessionMessages(sessionId: string): Promise<{role: string; content: string}[]> {
    const resp = await this.request<{ messages: {role: string; content: string}[] }>({
      method: "GET",
      path: `/sessions/${encodeURIComponent(sessionId)}/messages`,
    });
    return resp.messages ?? [];
  }

  // ── Convenience ───────────────────────────────────────────────────────────

  /**
   * Build the full URL for the /chat SSE endpoint.
   * The Webview uses this URL with EventSource or fetch for streaming.
   * (The actual POST + SSE streaming is done client-side in the Webview,
   *  not through this class, because Node.js http streams can't be forwarded
   *  directly into a Webview panel.)
   */
  chatUrl(): string {
    return `${this.baseUrl.replace(/\/$/, "")}/chat`;
  }
}
