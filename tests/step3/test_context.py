"""
Step 3 — ContextManager 测试
运行方式：
    python tests/step3/test_context.py              # 运行全部
    python tests/step3/test_context.py --step 1     # 只跑第 1 组
    python tests/step3/test_context.py --step 2     # 只跑第 2 组
    python tests/step3/test_context.py --step 3     # 只跑第 3 组
"""
import asyncio
import sys
import os

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.agent.context import ContextManager

_results = []


def check(desc, ok, detail=""):
    _results.append((desc, ok, detail))
    status = "PASS" if ok else "FAIL"
    print(f"  [{status}] {desc}" + (f"  →  {detail}" if detail else ""))


def section(title):
    print(f"\n{'─' * 60}\n  {title}\n{'─' * 60}")


# Mock Provider for testing
class MockProvider:
    def __init__(self, summary_response="这是一段测试摘要", should_fail=False):
        self.summary_response = summary_response
        self.should_fail = should_fail
        self.max_tokens = 10000

    async def complete(self, messages, **kwargs):
        if self.should_fail:
            raise Exception("Mock provider failure")
        return self.summary_response


# ═══ 第 1 组：基础消息管理 ═══
async def group1_basic_messages():
    section("第 1 组 — 基础消息管理")

    provider = MockProvider()
    ctx = ContextManager(max_tokens=10000, provider=provider)

    # 测试 1: 添加 user 消息
    ctx.add_user("Hello")
    check("添加 user 消息", len(ctx.messages) == 1 and ctx.messages[0]["role"] == "user")

    # 测试 2: 添加 assistant 消息
    ctx.add_assistant("Hi there")
    check("添加 assistant 消息", len(ctx.messages) == 2 and ctx.messages[1]["role"] == "assistant")

    # 测试 3: 添加 system 消息
    ctx.add_system("You are a helpful assistant")
    check("添加 system 消息", len(ctx.messages) == 3 and ctx.messages[2]["role"] == "system")

    # 测试 4: 消息内容正确
    check("user 消息内容正确", ctx.messages[0]["content"] == "Hello")
    check("assistant 消息内容正确", ctx.messages[1]["content"] == "Hi there")

    # 测试 5: messages 属性返回副本
    msgs = ctx.messages
    msgs.append({"role": "user", "content": "test"})
    check("messages 返回副本（不影响原数据）", len(ctx.messages) == 3)

    # 测试 6: 清空会话
    ctx.clear()
    check("清空会话", len(ctx.messages) == 0)


# ═══ 第 2 组：Tool Calls 管理 ═══
async def group2_tool_calls():
    section("第 2 组 — Tool Calls 管理")

    provider = MockProvider()
    ctx = ContextManager(max_tokens=10000, provider=provider)

    # 测试 7: 添加单个 tool call
    ctx.add_tool_call("call_1", "read_file", '{"path": "/test.py"}')
    msgs = ctx.messages
    check("添加 tool call 创建 assistant 消息", len(msgs) == 1 and msgs[0]["role"] == "assistant")
    check("tool call 格式正确", "tool_calls" in msgs[0] and len(msgs[0]["tool_calls"]) == 1)
    check("tool call 内容正确", msgs[0]["tool_calls"][0]["function"]["name"] == "read_file")

    # 测试 8: 添加多个 tool calls（同一消息）
    ctx.add_tool_call("call_2", "write_file", '{"path": "/out.py"}')
    msgs = ctx.messages
    check("多个 tool calls 合并到同一消息", len(msgs) == 1 and len(msgs[0]["tool_calls"]) == 2)

    # 测试 9: 添加 tool result
    ctx.add_tool_result("call_1", "File content here")
    msgs = ctx.messages
    check("添加 tool result", len(msgs) == 2 and msgs[1]["role"] == "tool")
    check("tool result 内容正确", msgs[1]["tool_call_id"] == "call_1")

    # 测试 10: 新的 tool call 创建新消息
    ctx.add_user("Next request")
    ctx.add_tool_call("call_3", "list_dir", '{"path": "/"}')
    msgs = ctx.messages
    check("新 tool call 在 user 消息后创建新 assistant 消息", len(msgs) == 4)


# ═══ 第 3 组：Token 计数 ═══
async def group3_token_counting():
    section("第 3 组 — Token 计数")

    provider = MockProvider()
    ctx = ContextManager(max_tokens=10000, provider=provider)

    # 测试 11: 空会话 token 数
    count = ctx._count_tokens()
    check("空会话 token 数为 0", count == 0)

    # 测试 12: 简单消息 token 计数
    ctx.add_user("Hello world")
    count = ctx._count_tokens()
    check("简单消息 token 数 > 0", count > 0, f"count={count}")

    # 测试 13: 多消息 token 累加
    ctx.add_assistant("Hi there, how can I help?")
    count2 = ctx._count_tokens()
    check("多消息 token 数递增", count2 > count, f"count2={count2} > count={count}")

    # 测试 14: 长文本 token 计数
    ctx.clear()
    long_text = "Python " * 1000  # 6000 chars
    ctx.add_user(long_text)
    count = ctx._count_tokens()
    check("长文本 token 计数合理", count > 100, f"count={count}")

    # 测试 15: Token 计数兜底（模拟 tiktoken 失败）
    ctx._encoder = None  # 禁用 encoder
    count_fallback = ctx._count_tokens()
    check("Token 计数兜底机制", count_fallback > 0, f"fallback_count={count_fallback}")


# ═══ 第 4 组：Memory 压缩触发 ═══
async def group4_compression_trigger():
    section("第 4 组 — Memory 压缩触发")

    provider = MockProvider(summary_response="早期对话摘要：讨论了文件读写操作")
    ctx = ContextManager(max_tokens=1000, provider=provider)  # 小 token 限制便于测试

    # 测试 16: 未达阈值不压缩
    ctx.add_user("Short message")
    ctx.add_assistant("OK")
    compressed = await ctx.compress_if_needed()
    check("未达阈值不触发压缩", not compressed)

    # 测试 17: 超过阈值触发压缩
    # 添加大量消息使其超过 60% 阈值
    for i in range(20):
        ctx.add_user(f"This is a longer message number {i} with more content to increase token count")
        ctx.add_assistant(f"Response {i} with additional text to make it longer")

    compressed = await ctx.compress_if_needed()
    check("超过阈值触发压缩", compressed)

    # 测试 18: 压缩后保留最近消息
    msgs = ctx.messages
    recent_count = sum(1 for m in msgs if m["role"] in ["user", "assistant"])
    check("压缩后保留最近消息", recent_count <= ctx.keep_recent_turns * 2, f"recent={recent_count}")

    # 测试 19: 压缩后有摘要消息
    has_summary = any("[对话历史摘要]" in str(m.get("content", "")) for m in msgs)
    check("压缩后包含摘要消息", has_summary)


# ═══ 第 5 组：压缩兜底逻辑 ═══
async def group5_compression_fallback():
    section("第 5 组 — 压缩兜底逻辑")

    # 测试 20: 摘要生成失败兜底
    provider = MockProvider(should_fail=True)
    ctx = ContextManager(max_tokens=500, provider=provider)

    for i in range(15):
        ctx.add_user(f"Message {i} with enough content to trigger compression " * 3)
        ctx.add_assistant(f"Response {i} " * 3)

    compressed = await ctx.compress_if_needed()
    check("摘要生成失败时仍能压缩", compressed)

    msgs = ctx.messages
    has_fallback_summary = any("对话历史摘要" in str(m.get("content", "")) for m in msgs)
    check("使用兜底摘要", has_fallback_summary)

    # 测试 21: 兜底摘要包含统计信息
    summary_msg = next((m for m in msgs if "对话历史摘要" in str(m.get("content", ""))), None)
    if summary_msg:
        content = summary_msg["content"]
        has_stats = "消息" in content or "工具" in content
        check("兜底摘要包含统计信息", has_stats, content[:100])
    else:
        check("兜底摘要包含统计信息", False, "未找到摘要消息")

    # 测试 22: 压缩后 token 数减少
    provider2 = MockProvider()
    ctx2 = ContextManager(max_tokens=800, provider=provider2)

    for i in range(20):
        ctx2.add_user(f"Long message {i} " * 10)
        ctx2.add_assistant(f"Long response {i} " * 10)

    tokens_before = ctx2._count_tokens()
    await ctx2.compress_if_needed()
    tokens_after = ctx2._count_tokens()
    check("压缩后 token 数减少", tokens_after < tokens_before,
          f"before={tokens_before}, after={tokens_after}")


# ═══ 第 6 组：边界情况 ═══
async def group6_edge_cases():
    section("第 6 组 — 边界情况")

    provider = MockProvider()

    # 测试 23: 空会话压缩
    ctx = ContextManager(max_tokens=1000, provider=provider)
    compressed = await ctx.compress_if_needed()
    check("空会话不触发压缩", not compressed)

    # 测试 24: 只有 system 消息
    ctx.add_system("System prompt")
    compressed = await ctx.compress_if_needed()
    check("只有 system 消息不触发压缩", not compressed)

    # 测试 25: 保留 system 消息不被压缩
    ctx.clear()
    ctx.add_system("Important system prompt")
    for i in range(30):
        ctx.add_user(f"Message {i} " * 20)
        ctx.add_assistant(f"Response {i} " * 20)

    await ctx.compress_if_needed()
    msgs = ctx.messages
    system_msgs = [m for m in msgs if m["role"] == "system" and "Important system prompt" in m.get("content", "")]
    check("原始 system 消息被保留", len(system_msgs) > 0)

    # 测试 26: 连续压缩
    compressed1 = await ctx.compress_if_needed()
    compressed2 = await ctx.compress_if_needed()
    check("第二次压缩不触发（token 已降低）", not compressed2)


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--step", type=int, help="只运行指定组的测试 (1-6)")
    args = parser.parse_args()

    groups = {
        1: ("基础消息管理", group1_basic_messages),
        2: ("Tool Calls 管理", group2_tool_calls),
        3: ("Token 计数", group3_token_counting),
        4: ("Memory 压缩触发", group4_compression_trigger),
        5: ("压缩兜底逻辑", group5_compression_fallback),
        6: ("边界情况", group6_edge_cases),
    }

    async def run_tests():
        if args.step:
            if args.step in groups:
                name, func = groups[args.step]
                print(f"\n{'═' * 60}")
                print(f"  运行第 {args.step} 组测试：{name}")
                print(f"{'═' * 60}")
                await func()
            else:
                print(f"错误：测试组 {args.step} 不存在（可用：1-6）")
                return
        else:
            print(f"\n{'═' * 60}")
            print(f"  运行全部测试")
            print(f"{'═' * 60}")
            for _, func in groups.values():
                await func()

        # 汇总结果
        passed = sum(1 for _, ok, _ in _results if ok)
        total = len(_results)
        print(f"\n{'═' * 60}")
        print(f"  测试结果：{passed}/{total} 通过")
        if passed < total:
            print(f"  失败的测试：")
            for desc, ok, detail in _results:
                if not ok:
                    print(f"    - {desc}")
        print(f"{'═' * 60}\n")

        return passed == total

    success = asyncio.run(run_tests())
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
