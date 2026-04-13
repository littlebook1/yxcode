# 弈星Code

轻量 AI 编程助手，组内自用。基于 Claude API，支持流式对话、工具调用、多会话管理。

## 功能

- **流式对话** — 实时输出，支持中断
- **工具调用** — 读写文件、执行命令、搜索代码，操作前可确认
- **多会话** — 历史会话持久化，重启后恢复
- **Skills** — 内置 `/review` `/explain` `/test` `/refactor` `/reason`，支持外部扩展
- **文件附加** — 对话时附加上下文文件
- **编辑模式** — 自动编辑 / 询问确认 / 仅计划

## 使用

1. 点击左侧活动栏星形图标打开面板
2. 在输入框输入消息，`Ctrl+Enter` 发送
3. 输入 `/` 快速选择 Skill
4. 点击 `⚙` 切换模型、编辑模式、工具设置
5. 点击 `⏱` 查看历史会话

## 配置

| 配置项 | 说明 | 默认值 |
|--------|------|--------|
| `yxcode.port` | Backend 端口 | `8000` |
| `yxcode.condaEnv` | Python conda 环境名 | `ccmin` |
| `yxcode.backendDir` | 项目根目录（留空用工作区） | `""` |

## 依赖

- Python 环境：`conda activate ccmin`
- 启动 backend：`uvicorn backend.api.server:app --host 127.0.0.1 --port 8000`
- `config.yaml` 中配置 Claude API Key
