"""
WebSearchTool — 使用 DuckDuckGo 搜索互联网，供 Agent tool-call loop 调用。
"""
import asyncio
from typing import Any

from .base import BaseTool


class WebSearchTool(BaseTool):
    """使用 DuckDuckGo 搜索互联网，返回标题、URL 和摘要。"""

    @property
    def name(self) -> str:
        return "web_search"

    @property
    def schema(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": "web_search",
                "description": (
                    "搜索互联网获取最新信息。适用于查询 Python 库文档、"
                    "错误解决方案、API 用法等实时信息。返回标题、URL 和摘要。"
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "搜索关键词",
                        },
                        "max_results": {
                            "type": "integer",
                            "default": 5,
                            "description": "返回结果数量，最大 20",
                        },
                    },
                    "required": ["query"],
                },
            },
        }

    async def execute(self, query: str, max_results: int = 5) -> Any:
        """
        执行文本搜索，返回格式化字符串结果。
        优先 DuckDuckGo，失败时降级到 Bing HTML 解析。

        参数
        ----
        query       : 搜索关键词
        max_results : 最多返回条数（上限 20）

        返回
        ----
        格式化搜索结果字符串，或错误/空结果说明。
        """
        max_results = min(int(max_results), 20)

        def _search_ddg() -> list[dict]:
            try:
                from ddgs import DDGS
            except ImportError:
                from duckduckgo_search import DDGS
            return list(DDGS().text(query, max_results=max_results))

        def _search_bing() -> list[dict]:
            """Bing HTML 降级搜索（无需 API Key）"""
            import urllib.request
            import urllib.parse
            import html
            import re as _re
            url = "https://www.bing.com/search?q=" + urllib.parse.quote(query) + f"&count={max_results}"
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=10) as resp:
                body = resp.read().decode("utf-8", errors="replace")
            # 提取搜索结果：<li class="b_algo">
            items = _re.findall(r'<h2><a[^>]+href="([^"]+)"[^>]*>(.*?)</a></h2>.*?<p[^>]*>(.*?)</p>', body, _re.DOTALL)
            results = []
            for href, title, snippet in items[:max_results]:
                results.append({
                    "href": href,
                    "title": html.unescape(_re.sub(r"<[^>]+>", "", title)).strip(),
                    "body": html.unescape(_re.sub(r"<[^>]+>", "", snippet)).strip(),
                })
            return results

        # 尝试 DuckDuckGo，失败时降级 Bing
        results = None
        last_error = None
        for search_fn in [_search_ddg, _search_bing]:
            try:
                results = await asyncio.to_thread(search_fn)
                if results:
                    break
            except Exception as exc:
                last_error = exc
                results = None

        if results is None:
            return f"搜索失败：{last_error}"

        if not results:
            return "未找到相关结果"

        lines: list[str] = []
        for idx, item in enumerate(results, start=1):
            title = item.get("title", "（无标题）")
            url = item.get("href", "")
            snippet = item.get("body", "")
            lines.append(f"[{idx}] {title}")
            lines.append(f"URL: {url}")
            lines.append(f"摘要: {snippet}")
            if idx < len(results):
                lines.append("")   # 条目间空行

        return "\n".join(lines)
