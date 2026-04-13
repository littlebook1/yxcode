# 弈星Code (ccmin)

<p align="center">
  <img src="vscode-extension/media/yxcode.png" width="120" alt="弈星Code Logo"/>
</p>

<p align="center">
  <strong>极简版 AI 编程助手 · 专注 Python Vibe Coding</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.11-blue" alt="Python 3.11"/>
  <img src="https://img.shields.io/badge/FastAPI-SSE流式-green" alt="FastAPI"/>
  <img src="https://img.shields.io/badge/VSCode-Extension-007ACC" alt="VSCode Extension"/>
  <img src="https://img.shields.io/badge/测试-327%2F327-brightgreen" alt="Tests"/>
  <img src="https://img.shields.io/badge/状态-完成✅-success" alt="Status"/>
</p>

---

## ✨ 项目亮点

| 亮点 | 说明 |
|------|------|
| 🔧 **13个核心工具** | 文件读写编辑、代码搜索、Python执行、Shell、Conda、联网搜索、SubAgent |
| 🤖 **多模型支持** | DeepSeek V3.2 / Qwen 80B / Spark X1 / GLM-4，按角色分配最优模型 |
| 🌊 **全流式 SSE** | 11种结构化事件类型，零延迟体验，支持随时中断 |
| 🧠 **Memory 压缩** | 超过 60% token 阈值自动压缩历史，长对话无感知 |
| 🎯 **Skills 系统** | 5个内置 Skill + 外部 Skill，支持 `/review` 显式和关键词隐式调用 |
| 🚀 **SubAgent 并行** | 主 Agent 可委派子任务给独立 SubAgent（串行 + 并行 asyncio.gather）|
| 🔍 **联网搜索** | DuckDuckGo + Bing 双引擎降级，无需 API Key |
| 📋 **审计日志** | 所有工具调用自动记录，JSON Lines 格式，100MB 自动轮转 |
| 💾 **历史会话** | 持久化到 `~/.ccmin/sessions/`，重启后自动恢复 |
| 🎨 **CC 风格 UI** | `● Read file.py` 友好工具标签，marked.js Markdown 渲染 |

---

## 🏗️ 架构图示

```
┌────────────────────────────────────────────────┐
│  本地 VSCode (Windows/Mac)                      │
│           ↓ Remote-SSH 隧道                     │
├────────────────────────────────────────────────┤
│  VSCode Extension (TypeScript)  [远程服务器]    │
│  ┌─────────────────────────────────────────┐   │
│  │  Webview 对话面板  │  BackendManager    │   │
│  │  marked.js 渲染   │  SSE Client        │   │
│  └──────────────────────┬──────────────────┘   │
│                         │ HTTP SSE localhost    │
├─────────────────────────▼──────────────────────┤
│  FastAPI Backend (Python 3.11)  [远程服务器]    │
│                                                 │
│  ┌──────────────────────────────────────────┐  │
│  │  Agent Core (core.py)                    │  │
│  │  MAX_ITERATIONS=30 · 重试3次 · abort支持 │  │
│  │       ↕                                  │  │
│  │  ContextManager (context.py)             │  │
│  │  tiktoken计数 · 压缩阈值60% · 保留10轮   │  │
│  │       ↕                                  │  │
│  │  SkillManager (skills.py)                │  │
│  │  显式/隐式/外部 · word-boundary正则      │  │
│  └──────────┬───────────────────────────────┘  │
│             │                                   │
│  ┌──────────▼───────────────────────────────┐  │
│  │  ToolRegistry (14个工具)                  │  │
│  │  filesystem · search · python_exec       │  │
│  │  shell_exec · conda_ops · web_search     │  │
│  │  web_fetch · delegate(SubAgent)          │  │
│  └──────────┬───────────────────────────────┘  │
│             │                                   │
│  ┌──────────▼───────────────────────────────┐  │
│  │  Provider Layer (OpenAI兼容格式)          │  │
│  │  DeepSeek · Qwen · Spark · GLM           │  │
│  │  角色分配: chat/memory/reasoning         │  │
│  └──────────────────────────────────────────┘  │
│                                                 │
│  audit.log  ·  ~/.ccmin/sessions/  ·  logs/    │
└────────────────────────────────────────────────┘
```

### SSE 事件流（11种类型）

```
text → tool_call → tool_label → tool_result → tool_confirm
system → error → done → subagent_start → subagent_done → skill_triggered
```

---

## 🚀 快速上手

### 1. 部署 Backend

```bash
# 克隆项目到目标服务器
cd /path/to/cc_minimalist

# 创建 Python 环境（推荐 conda）
conda create -n ccmin python=3.11 -y
conda activate ccmin
pip install -r backend/requirements.txt

# 配置模型（复制示例配置并填写 API Key）
cp config.yaml.example config.yaml
# 编辑 config.yaml，填入 LLM API Key

# 启动 Backend
uvicorn backend.api.server:app --host 127.0.0.1 --port 8000

# 验证
curl http://localhost:8000/health
```

### 2. 安装 VSCode 插件

```bash
# 在 VSCode 中（Remote-SSH 连接到服务器后）
# 通过 Extensions 面板安装 .vsix 文件
# 插件会自动检测并启动 Backend
```

### 3. 开始对话

打开 VSCode，点击侧边栏的 **弈星Code** 图标，即可开始 AI 编程对话。

```
💬 你：帮我优化这段 Python 代码的性能

💬 你：/review  # 对当前文件做 Code Review

💬 你：搜索 numpy 最新文档  # 触发联网搜索

💬 你：启动两个子Agent并行分析这两个模块  # SubAgent 并行
```

---

## 📁 目录结构

```
cc_minimalist/
├── config.yaml              # 主配置（模型 API Key、角色分配）
├── config.yaml.example      # 配置模板
│
├── backend/
│   ├── agent/
│   │   ├── core.py          # Agent loop（tool-call循环，MAX_ITER=30）
│   │   ├── context.py       # 会话历史 + Memory自动压缩
│   │   ├── prompt.py        # Coding专用System Prompt
│   │   └── skills.py        # Skills管理（显式/隐式/外部）
│   ├── providers/
│   │   ├── base.py          # Provider抽象基类
│   │   ├── deepseek.py / qwen.py / spark.py / glm.py
│   │   └── registry.py      # 按config选Provider
│   ├── tools/
│   │   ├── base.py          # BaseTool + ToolRegistry（cast+validate）
│   │   ├── filesystem.py    # read/write/edit/list/find/tree（6个工具）
│   │   ├── search.py        # search_code（grep正则）
│   │   ├── python_exec.py   # execute_python + run_tests
│   │   ├── shell_exec.py    # shell_exec（安全过滤危险命令）
│   │   ├── conda_ops.py     # conda环境全操作
│   │   ├── web_search.py    # 联网搜索（DuckDuckGo+Bing降级）
│   │   ├── web_fetch.py     # 抓取URL内容（Jina+降级）
│   │   └── delegate.py      # delegate_task/tasks（SubAgent）
│   ├── skills/              # 内置Skills（5个Markdown模板）
│   ├── api/
│   │   ├── server.py        # FastAPI + SSE（10个路由）
│   │   └── models.py        # Pydantic模型
│   └── audit.py             # 审计日志（自动轮转）
│
├── vscode-extension/
│   ├── src/
│   │   ├── extension.ts     # 插件入口 + BackendManager
│   │   ├── chat_panel.ts    # Webview对话面板
│   │   └── client.ts        # SSE客户端
│   └── package.json
│
└── tests/                   # 327个自动化测试（Step1-6）
    ├── step1/ ~ step6/
    └── manual/
```

---

## 🛠️ 技术栈

### Backend

| 组件 | 技术 | 说明 |
|------|------|------|
| Web框架 | FastAPI + uvicorn | 异步HTTP + SSE流式 |
| AI接入 | OpenAI SDK（兼容格式） | 统一接入多个国产模型 |
| Token计数 | tiktoken（cl100k_base） | Memory压缩触发条件 |
| 联网搜索 | duckduckgo-search | 无需API Key |
| 数据验证 | Pydantic v2 | 请求/响应模型 |
| 异步 | asyncio + aiofiles | 全异步IO |
| 配置 | PyYAML | 项目级/用户级配置 |
| HTTP客户端 | httpx | 异步HTTP请求 |

### Frontend（VSCode Extension）

| 组件 | 技术 | 说明 |
|------|------|------|
| 语言 | TypeScript | VSCode Extension开发 |
| UI | VSCode Webview API | 对话面板 |
| Markdown渲染 | marked.js（CDN） | 代码高亮、表格 |
| 通信协议 | HTTP SSE | 流式接收事件 |
| 构建 | esbuild | 快速打包 |

### 模型配置

| 模型 | 用途 | 特点 |
|------|------|------|
| DeepSeek V3.2 | 主对话（chat） | 原生tool-call，2.7s，100%稳定 |
| Qwen 80B | Memory压缩（memory） | 2.0s，摘要质量均衡 |
| GLM-4 | 深度推理（reasoning） | 自带reasoning_content |
| Spark X1 | 备用 | 高token上限 |

---

## ⚙️ Skills 命令

| 命令 | 功能 | 隐式关键词触发 |
|------|------|--------------|
| `/review` | Code Review（逻辑/性能/规范） | "帮我review"、"检查代码" |
| `/explain` | 逐段解释代码 | "解释一下"、"这是什么意思" |
| `/test` | 生成 pytest 测试用例 | "生成测试"、"单元测试" |
| `/refactor` | 重构建议（不直接修改） | "重构"、"优化代码结构" |
| `/reason` | GLM-4 深度推理（含思维链） | "深度推理"、"思维链" |

---

## 📊 测试结果

```
Step 1 — LLM Provider层     ✅   8/8   通过
Step 2 — Tools层            ✅ 137/137 通过
Step 3 — Agent Core         ✅  93/93  通过
Step 4 — FastAPI Server     ✅  23/23  通过
Step 5 — SubAgent功能       ✅  23/23  通过
Step 6 — 新功能增强         ✅  51/51  通过
手动端到端测试              ✅  11/11  通过
─────────────────────────────────────────
合计                            338/338  100% ✅
```

---

## 🔒 安全性说明

- **API Key 安全**：所有密钥仅存在于 `config.yaml`，代码中零硬编码
- **Shell 安全过滤**：`shell_exec` 内置 deny_patterns，拦截 `rm -rf`、`shutdown`、fork bomb 等危险命令
- **工具参数校验**：`ToolRegistry` 在执行前自动 cast_params + validate_params
- **审计可追溯**：所有工具调用写入 `audit.log`，满足合规要求

---

## 📝 许可证

MIT License

---

<p align="center">
  <strong>弈星Code</strong> — 为家人的代码添一颗星 🌟
</p>
