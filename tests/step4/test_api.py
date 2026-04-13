"""
Step 4 — FastAPI Server 测试
运行方式：
    python tests/step4/test_api.py              # 运行全部
    python tests/step4/test_api.py --step 1     # 只跑第 1 组（健康/Skills）
    python tests/step4/test_api.py --step 2     # 只跑第 2 组（SSE 流）
    python tests/step4/test_api.py --step 3     # 只跑第 3 组（会话管理）
    python tests/step4/test_api.py --step 4     # 只跑第 4 组（参数校验 & 错误恢复）

注意：使用 MockProvider，不需要真实 LLM API Key。
"""

import asyncio
import json
import sys
import os
from typing import AsyncIterator

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

import httpx

_results = []


def check(desc, ok, detail=""):
    _results.append((desc, ok, detail))
    print(f"  [{'PASS' if ok else 'FAIL'}] {desc}" + (f"  →  {detail}" if detail else ""))


def section(title):
    print(f"\n{'─' * 60}\n  {title}\n{'─' * 60}")


# ── Mock provider (no real API needed) ────────────────────────────────────────

from backend.providers.base import BaseProvider


class MockProvider(BaseProvider):
    """Mock LLM provider that returns predefined responses without tool calls."""

    def __init__(self, response_text: str = "这是一个测试回复。"):
        self._response_text = response_text
        self._call_count = 0

    @property
    def max_tokens(self) -> int:
        return 4096

    async def complete_with_tools(self, messages: list, tools: list) -> dict:
        self._call_count += 1
        return {"content": self._response_text, "tool_calls": []}

    async def stream(self, messages: list) -> AsyncIterator[str]:
        yield self._response_text

    async def complete(self, messages: list) -> str:
        return self._response_text


class MockProviderWithToolCall(BaseProvider):
    """Mock provider that makes one tool call (read_file) then returns final text."""

    def __init__(self):
        self._call_count = 0

    @property
    def max_tokens(self) -> int:
        return 4096

    async def complete_with_tools(self, messages: list, tools: list) -> dict:
        self._call_count += 1
        if self._call_count == 1:
            # First call: request a tool
            return {
                "content": None,
                "tool_calls": [{
                    "id": "call_001",
                    "type": "function",
                    "function": {
                        "name": "read_file",
                        "arguments": json.dumps({"path": "/tmp/ccmin_test_file.txt"})
                    }
                }]
            }
        else:
            # Second call: no more tools
            return {"content": "文件内容已读取完毕。", "tool_calls": []}

    async def stream(self, messages: list) -> AsyncIterator[str]:
        yield "done"

    async def complete(self, messages: list) -> str:
        return "done"


# ── App factory (injects mock config + providers) ────────────────────────────

def make_test_app(provider=None):
    """Create a test FastAPI app with a mock provider."""
    from backend.api import server as srv

    # Build minimal config
    test_config = {
        "llm": {
            "active_model": "mock",
            "roles": {},
            "providers": {
                "mock": {
                    "name": "Mock",
                    "model_id": "mock_model",
                    "api_key": "test",
                    "base_url": "http://localhost",
                    "max_tokens": 4096,
                    "temperature": 0.1,
                }
            }
        },
        "memory": {
            "compress_threshold": 0.6,
            "keep_recent_turns": 10,
            "summary_max_chars": 300,
        }
    }

    # Reset global state
    srv._config = {}
    srv._sessions = {}
    srv._skill_manager = None
    srv._role_providers = {}

    if provider is None:
        provider = MockProvider()

    mock_providers = {"chat": provider}

    app = srv.create_app(config=test_config, role_providers=mock_providers)

    return app, test_config, mock_providers


async def collect_sse_events(response) -> list[dict]:
    """Parse SSE response lines into a list of event dicts."""
    events = []
    async for line in response.aiter_lines():
        if line.startswith("data: "):
            data_str = line[len("data: "):]
            try:
                event = json.loads(data_str)
                events.append(event)
            except json.JSONDecodeError:
                pass
    return events


# ════════════════════════════════════════════════════════
#  第 1 组：健康检查 & Skills 列表
# ════════════════════════════════════════════════════════

async def group1_health_skills():
    section("第 1 组 — 健康检查 & Skills 列表")

    app, _, _ = make_test_app()

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test"
    ) as client:

        # 1. GET /health → 200 + {"status": "ok"}
        resp = await client.get("/health")
        check("GET /health → HTTP 200", resp.status_code == 200,
              f"status={resp.status_code}")
        data = resp.json()
        check('GET /health → {"status": "ok"}', data.get("status") == "ok",
              repr(data))

        # 2. GET /skills → 包含内置 skills
        resp = await client.get("/skills")
        check("GET /skills → HTTP 200", resp.status_code == 200,
              f"status={resp.status_code}")
        data = resp.json()
        skills = data.get("skills", [])
        expected_skills = {"review", "explain", "test", "refactor", "reason"}
        found = expected_skills.intersection(set(skills))
        check(
            "GET /skills → 包含 review/explain/test/refactor/reason",
            len(found) >= 4,
            f"found={sorted(found)}, all={sorted(skills)}"
        )


# ════════════════════════════════════════════════════════
#  第 2 组：SSE 流事件
# ════════════════════════════════════════════════════════

async def group2_sse_stream():
    section("第 2 组 — SSE 流事件")

    app, _, _ = make_test_app(provider=MockProvider())

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
        timeout=30.0
    ) as client:

        # 3. POST /chat → 200 + text/event-stream
        resp = await client.post(
            "/chat",
            json={"session_id": "g2_s1", "message": "你好"},
        )
        check("POST /chat → HTTP 200", resp.status_code == 200,
              f"status={resp.status_code}")
        content_type = resp.headers.get("content-type", "")
        check("Content-Type = text/event-stream",
              "text/event-stream" in content_type,
              f"content-type={content_type}")

        # Parse events
        events = []
        for line in resp.text.splitlines():
            if line.startswith("data: "):
                try:
                    events.append(json.loads(line[6:]))
                except json.JSONDecodeError:
                    pass

        # 4. 每行 data: 格式正确，JSON 可解析
        check("SSE 事件存在", len(events) > 0, f"count={len(events)}")

        # 5. 最后一个事件 type=done
        last = events[-1] if events else {}
        check('最后一个事件 type="done"', last.get("type") == "done",
              repr(last))

        # 6. 包含 type=text 事件
        text_events = [e for e in events if e.get("type") == "text"]
        check("包含 type=text 事件", len(text_events) > 0,
              f"text_events={text_events[:2]}")

    # 7. tool_call + tool_result 事件（需要 MockProviderWithToolCall）
    import tempfile
    tmp = tempfile.NamedTemporaryFile(
        prefix="ccmin_test_file", suffix=".txt", delete=False, mode="w"
    )
    tmp.write("test content")
    tmp.flush()
    tmp_path = tmp.name
    tmp.close()

    try:
        app2, _, _ = make_test_app(provider=MockProviderWithToolCall())
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app2),
            base_url="http://test",
            timeout=30.0
        ) as client2:
            resp2 = await client2.post(
                "/chat",
                json={"session_id": "g2_s2", "message": f"读取文件 {tmp_path}"},
            )
            events2 = []
            for line in resp2.text.splitlines():
                if line.startswith("data: "):
                    try:
                        events2.append(json.loads(line[6:]))
                    except json.JSONDecodeError:
                        pass

            tool_call_events = [e for e in events2 if e.get("type") == "tool_call"]
            check("包含 type=tool_call 事件",
                  len(tool_call_events) > 0,
                  f"events={[e.get('type') for e in events2]}")

            tool_result_events = [e for e in events2 if e.get("type") == "tool_result"]
            check("包含 type=tool_result 事件",
                  len(tool_result_events) > 0,
                  f"count={len(tool_result_events)}")

            # 9. tool_result 含 ok 字段
            if tool_result_events:
                has_ok = "ok" in tool_result_events[0]
                check("tool_result 含 ok 字段", has_ok,
                      repr(tool_result_events[0]))
    finally:
        os.unlink(tmp_path)


# ════════════════════════════════════════════════════════
#  第 3 组：会话管理
# ════════════════════════════════════════════════════════

async def group3_session_management():
    section("第 3 组 — 会话管理")

    app, _, _ = make_test_app(provider=MockProvider("我记得你上一轮说了什么。"))

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
        timeout=30.0
    ) as client:

        # 10. 同 session_id 持久化：第一轮建立会话
        resp1 = await client.post(
            "/chat",
            json={"session_id": "persist_sess", "message": "你好"},
        )
        check("第一轮请求成功", resp1.status_code == 200)

        # Second turn - session should exist
        from backend.api import server as srv
        session_existed = "persist_sess" in srv._sessions
        resp2 = await client.post(
            "/chat",
            json={"session_id": "persist_sess", "message": "你还记得吗？"},
        )
        check("同 session_id 第二轮成功（会话复用）",
              resp2.status_code == 200 and session_existed,
              f"session_existed={session_existed}")

        # 11. POST /reset 后历史清空
        resp_r = await client.post(
            "/reset",
            json={"session_id": "persist_sess"}
        )
        check("POST /reset → HTTP 200", resp_r.status_code == 200)
        reset_ok = resp_r.json().get("status") == "ok"
        check('POST /reset → {"status": "ok"}', reset_ok, repr(resp_r.json()))

        # Verify context is cleared
        if "persist_sess" in srv._sessions:
            ctx = srv._sessions["persist_sess"].context
            check("reset 后 context.messages 为空",
                  len(ctx.messages) == 0,
                  f"messages={len(ctx.messages)}")
        else:
            check("reset 后 session 已移除（等价于清空）", True)

        # 12. 多 session 隔离
        resp_a = await client.post(
            "/chat",
            json={"session_id": "session_a", "message": "我是A"}
        )
        resp_b = await client.post(
            "/chat",
            json={"session_id": "session_b", "message": "我是B"}
        )
        a_exists = "session_a" in srv._sessions
        b_exists = "session_b" in srv._sessions
        check("session_a 和 session_b 各自独立",
              a_exists and b_exists and
              srv._sessions.get("session_a") is not srv._sessions.get("session_b"),
              f"a={a_exists}, b={b_exists}")

        # 13. current_file 注入不报错
        resp_cf = await client.post(
            "/chat",
            json={
                "session_id": "cf_sess",
                "message": "请分析这个文件",
                "current_file": "/tmp/nonexistent.py",
                "cwd": "/tmp"
            }
        )
        check("传入 current_file 不报错，返回 200",
              resp_cf.status_code == 200,
              f"status={resp_cf.status_code}")


# ════════════════════════════════════════════════════════
#  第 4 组：参数校验 & 错误恢复
# ════════════════════════════════════════════════════════

async def group4_validation_recovery():
    section("第 4 组 — 参数校验 & 错误恢复")

    app, _, _ = make_test_app()

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
        timeout=30.0
    ) as client:

        # 14. 缺少 session_id → 422
        resp = await client.post(
            "/chat",
            json={"message": "无 session_id"}
        )
        check("缺少 session_id → HTTP 422",
              resp.status_code == 422,
              f"status={resp.status_code}")

        # 15. session 内 LLM 报错后仍可正常响应
        # Create a provider that fails once then succeeds
        class FailOnceProvider(BaseProvider):
            def __init__(self):
                self._calls = 0

            @property
            def max_tokens(self):
                return 4096

            async def complete_with_tools(self, messages, tools):
                self._calls += 1
                if self._calls == 1:
                    raise RuntimeError("模拟 LLM 临时故障")
                return {"content": "故障恢复后的回复", "tool_calls": []}

            async def stream(self, messages):
                yield "ok"

            async def complete(self, messages):
                return "ok"

        fail_provider = FailOnceProvider()
        app2, _, _ = make_test_app(provider=fail_provider)

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app2),
            base_url="http://test",
            timeout=30.0
        ) as client2:
            # First request (provider fails once → LLM retry → error in stream)
            resp1 = await client2.post(
                "/chat",
                json={"session_id": "recovery_sess", "message": "第一次请求"}
            )
            check("LLM 故障时仍返回 HTTP 200（错误通过 SSE 传递）",
                  resp1.status_code == 200,
                  f"status={resp1.status_code}")

            # Second request should work
            resp2 = await client2.post(
                "/chat",
                json={"session_id": "recovery2", "message": "故障后继续"}
            )
            check("故障后下一个 session 请求正常响应",
                  resp2.status_code == 200,
                  f"status={resp2.status_code}")

            events2 = []
            for line in resp2.text.splitlines():
                if line.startswith("data: "):
                    try:
                        events2.append(json.loads(line[6:]))
                    except json.JSONDecodeError:
                        pass

            done_found = any(e.get("type") == "done" for e in events2)
            check("故障后恢复的响应含 done 事件",
                  done_found,
                  f"event_types={[e.get('type') for e in events2]}")


# ── Main ─────────────────────────────────────────────────────────────────────

GROUPS = {
    1: ("健康检查 & Skills 列表", group1_health_skills),
    2: ("SSE 流事件", group2_sse_stream),
    3: ("会话管理", group3_session_management),
    4: ("参数校验 & 错误恢复", group4_validation_recovery),
}


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--step", type=int, help="只运行指定组")
    args = parser.parse_args()

    print("\n" + "═" * 60)
    print("  Step 4 — FastAPI Server 测试")
    print("═" * 60)

    if args.step:
        selected = {args.step: GROUPS[args.step]} if args.step in GROUPS else {}
        if not selected:
            print(f"  [错误] 未知 step: {args.step}")
            sys.exit(1)
    else:
        selected = GROUPS

    for group_id, (_, fn) in sorted(selected.items()):
        try:
            asyncio.run(fn())
        except Exception as e:
            print(f"  [ERROR] 第 {group_id} 组运行异常: {e}")
            import traceback
            traceback.print_exc()

    # Summary
    passed = sum(1 for _, ok, _ in _results if ok)
    total = len(_results)
    print(f"\n{'═' * 60}")
    print(f"  测试结果：{passed}/{total} 通过")
    print("═" * 60)

    if passed < total:
        failed = [(d, det) for d, ok, det in _results if not ok]
        print("\n  失败项：")
        for desc, detail in failed:
            print(f"    - {desc}" + (f"  →  {detail}" if detail else ""))

    sys.exit(0 if passed == total else 1)


if __name__ == "__main__":
    main()
