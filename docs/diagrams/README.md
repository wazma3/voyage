# SmartVoyage 结构图集

由 GitNexus 索引（repo `smartvoyage`，commit `9480127`，1014 符号 / 1780 关系 / 61 执行流）分析生成。

| 文件 | 内容 |
|---|---|
| `01-architecture` | 六层总体架构（客户端 → 网关 → 主 Agent → A2A → MCP → 数据） |
| `02-module-deps` | 文件级依赖图（67 条 IMPORT，含循环导入标注） |
| `03-chat-sequence` | `/api/chat` 端到端时序（缓存 → 意图 → 单/多意图 → 落库） |
| `04-data-model` | MySQL 10 表 + Milvus 2 collection + Redis 及读写方 |
| `05-deploy` | Docker 部署拓扑（10 容器 + 中间件栈 + 环境变量覆盖） |
| `06-intent-routing` | 意图识别 → 单意图路由 / 多意图 ReAct 决策流 |
| `07-structure-findings` | 结构优点 5 项 + 缺陷 4 项及影响面 |

## 重新生成

```bash
cd docs/diagrams
node render.mjs 01-architecture.mmd 01-architecture.png
```

渲染说明：本机 mermaid MCP 服务器自带的 Chromium 因 ICU 数据句柄错误无法启动
（`base\i18n\icu_util.cc:243 Invalid file descriptor to ICU data`），
`render.mjs` 复用同一套 mermaid 12.3.0 + puppeteer，但改用系统 Chrome 启动，
输出流程与 MCP 的 `renderMermaid` 等价（`mermaid.render` + 自适应截图画布）。
