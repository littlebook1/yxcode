"""
WebFetchTool — 抓取指定 URL 的网页内容，转换为纯文本供 LLM 使用。
策略：先尝试 Jina Reader API，失败后降级为 httpx + readability-lxml 本地解析。
"""
import html
import json
import re
from typing import Any, Optional
from urllib.parse import urlparse

import httpx

from .base import BaseTool

USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_7_2) AppleWebKit/537.36"
MAX_REDIRECTS = 5
_DEFAULT_MAX_CHARS = 50_000


def _strip_tags(text: str) -> str:
    """移除 HTML 标签并解码实体。"""
    text = re.sub(r'<script[\s\S]*?</script>', '', text, flags=re.I)
    text = re.sub(r'<style[\s\S]*?</style>', '', text, flags=re.I)
    text = re.sub(r'<[^>]+>', '', text)
    return html.unescape(text).strip()


def _normalize(text: str) -> str:
    """规范化空白字符。"""
    text = re.sub(r'[ \t]+', ' ', text)
    return re.sub(r'\n{3,}', '\n\n', text).strip()


def _validate_url(url: str) -> tuple[bool, str]:
    try:
        p = urlparse(url)
        if p.scheme not in ('http', 'https'):
            return False, f"仅支持 http/https，得到 '{p.scheme or 'none'}'"
        if not p.netloc:
            return False, "缺少域名"
        return True, ""
    except Exception as e:
        return False, str(e)


def _to_markdown(html_content: str) -> str:
    """将 HTML 简单转换为 Markdown 格式。"""
    text = re.sub(r'<a\s+[^>]*href=["\'](^"\']+)["\'][^>]*>([\s\S]*?)</a>',
                  lambda m: f'[{_strip_tags(m.group(2))}]({m.group(1)})', html_content, flags=re.I)
    text = re.sub(r'<h([1-6])[^>]*>([\s\S]*?)</h\1>',
                  lambda m: f'\n{"#" * int(m.group(1))} {_strip_tags(m.group(2))}\n', text, flags=re.I)
    text = re.sub(r'<li[^>]*>([\s\S]*?)</li>', lambda m: f'\n- {_strip_tags(m.group(1))}', text, flags=re.I)
    text = re.sub(r'</(p|div|section|article)>', '\n\n', text, flags=re.I)
    text = re.sub(r'<(br|hr)\s*/?>', '\n', text, flags=re.I)
    return _normalize(_strip_tags(text))


class WebFetchTool(BaseTool):
    """抓取指定 URL 的网页内容。"""

    @property
    def name(self) -> str:
        return "web_fetch"

    @property
    def schema(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": "web_fetch",
                "description": (
                    "抓取指定 URL 的网页内容，提取正文文本供 LLM 阅读。"
                    "优先使用 Jina Reader API，降级用本地 readability 解析。"
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "url": {
                            "type": "string",
                            "description": "要抓取的 URL（http 或 https）",
                        },
                        "max_chars": {
                            "type": "integer",
                            "description": f"最大返回字符数，默认 {_DEFAULT_MAX_CHARS}",
                        },
                    },
                    "required": ["url"],
                },
            },
        }

    async def execute(self, **kwargs) -> str:
        url: str = kwargs["url"]
        max_chars: int = int(kwargs.get("max_chars") or _DEFAULT_MAX_CHARS)

        is_valid, err = _validate_url(url)
        if not is_valid:
            return f"错误：URL 无效 — {err}"

        # 先尝试 Jina Reader
        result = await self._fetch_jina(url, max_chars)
        if result is not None:
            return result

        # 降级：本地 readability 解析
        return await self._fetch_readability(url, max_chars)

    async def _fetch_jina(self, url: str, max_chars: int) -> Optional[str]:
        """通过 Jina Reader API 抓取内容，失败返回 None。"""
        try:
            headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
            async with httpx.AsyncClient(timeout=20.0) as client:
                r = await client.get(f"https://r.jina.ai/{url}", headers=headers)
                if r.status_code == 429:
                    return None  # rate limited，降级
                r.raise_for_status()

            data = r.json().get("data", {})
            title = data.get("title", "")
            text = data.get("content", "")
            if not text:
                return None

            if title:
                text = f"# {title}\n\n{text}"
            truncated = len(text) > max_chars
            if truncated:
                text = text[:max_chars] + "\n\n（内容已截断）"

            return json.dumps({
                "url": url,
                "extractor": "jina",
                "truncated": truncated,
                "text": text,
            }, ensure_ascii=False, indent=2)
        except Exception:
            return None

    async def _fetch_readability(self, url: str, max_chars: int) -> str:
        """本地 httpx 抓取 + readability-lxml 解析，作为降级方案。"""
        try:
            async with httpx.AsyncClient(
                follow_redirects=True,
                max_redirects=MAX_REDIRECTS,
                timeout=30.0,
            ) as client:
                r = await client.get(url, headers={"User-Agent": USER_AGENT})
                r.raise_for_status()

            ctype = r.headers.get("content-type", "")

            if "application/json" in ctype:
                text = json.dumps(r.json(), indent=2, ensure_ascii=False)
                extractor = "json"
            elif "text/html" in ctype or r.text[:256].lower().startswith(("<!doctype", "<html")):
                try:
                    from readability import Document
                    doc = Document(r.text)
                    content = _to_markdown(doc.summary())
                    title = doc.title() or ""
                    text = f"# {title}\n\n{content}" if title else content
                    extractor = "readability"
                except ImportError:
                    # readability 未安装，回退到简单 strip_tags
                    text = _normalize(_strip_tags(r.text))
                    extractor = "strip_tags"
            else:
                text = r.text
                extractor = "raw"

            truncated = len(text) > max_chars
            if truncated:
                text = text[:max_chars] + "\n\n（内容已截断）"

            return json.dumps({
                "url": url,
                "final_url": str(r.url),
                "extractor": extractor,
                "truncated": truncated,
                "text": text,
            }, ensure_ascii=False, indent=2)

        except Exception as e:
            return f"错误：抓取失败 — {e}（URL: {url}）"
