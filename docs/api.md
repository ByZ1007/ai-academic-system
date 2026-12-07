## API 概览

一体化服务使用 `http://127.0.0.1:1040`。开发模式可直连 1049。请求结构与必填字段见 [OpenAPI 文档](http://127.0.0.1:1040/docs)。

### 项目管理

| 方法 | 端点 | 说明 |
|------|------|------|
| `GET` | `/api/health` | 服务和模型配置状态 |
| `GET` | `/api/projects` | 列出本机项目、上传数量和阶段进度 |
| `GET` | `/api/projects/{session_id}` | 读取已保存的项目与可恢复的阶段 |
| `GET` | `/api/projects/{session_id}/export` | 下载当前项目的 Markdown 和 JSON 成果包 |

### 会话管理

| 方法 | 端点 | 说明 |
|------|------|------|
| `POST` | `/api/session/create` | 创建新会话（可选 `name` 参数） |
| `GET` | `/api/session/{session_id}` | 获取会话信息 |
| `POST` | `/api/session/{session_id}/advance` | 推进到下一阶段 |

### 阶段一：论文搜索与下载

| 方法 | 端点 | 说明 |
|------|------|------|
| `POST` | `/api/stage1/{session_id}/upload` | 上传 PDF 论文 |
| `POST` | `/api/stage1/{session_id}/verify-metadata` | AI 自动提取/矫正元数据 |
| `POST` | `/api/stage1/{session_id}/cluster` | 主题聚类 |
| `GET` | `/api/stage1/{session_id}/cluster/{job_id}/status` | 聚类任务状态 |
| `GET` | `/api/stage1/{session_id}/cluster/{job_id}/result` | 聚类任务结果 |
| `POST` | `/api/stage1/{session_id}/search` | 多源检索论文 |
| `GET` | `/api/stage1/{session_id}/search/{job_id}/status` | 检索任务状态 |
| `GET` | `/api/stage1/{session_id}/search/{job_id}/result` | 检索任务结果 |
| `POST` | `/api/stage1/{session_id}/select-papers` | 勾选最终论文 |
| `POST` | `/api/stage1/{session_id}/download-paper` | 下载单篇论文PDF |
| `GET` | `/api/stage1/{session_id}/download-folder` | 获取下载文件夹路径 |
| `POST` | `/api/stage1/{session_id}/open-download-folder` | 打开下载文件夹 |

### 阶段二：论文分析与综述

| 方法 | 端点 | 说明 |
|------|------|------|
| `POST` | `/api/stage2/{session_id}/knowledge-graph` | 提取并构建知识图谱 |
| `GET` | `/api/stage2/{session_id}/knowledge-graph/{job_id}/status` | 图谱任务状态 |
| `GET` | `/api/stage2/{session_id}/knowledge-graph/{job_id}/result` | 图谱任务结果 |
| `POST` | `/api/stage2/{session_id}/literature-review` | 撰写文献综述 |
| `GET` | `/api/stage2/{session_id}/literature-review/{job_id}/status` | 综述任务状态 |
| `GET` | `/api/stage2/{session_id}/literature-review/{job_id}/result` | 综述任务结果 |
| `GET` | `/api/stage2/{session_id}/literature-review/download` | 下载文献综述 |

### 阶段三：研究方案撰写

| 方法 | 端点 | 说明 |
|------|------|------|
| `POST` | `/api/stage3/{session_id}/research-gaps` | 识别研究空白 |
| `GET` | `/api/stage3/{session_id}/research-gaps/{job_id}/status` | 空白识别状态 |
| `GET` | `/api/stage3/{session_id}/research-gaps/{job_id}/result` | 空白识别结果 |
| `POST` | `/api/stage3/{session_id}/experiment-ideas` | 生成实验思路 |
| `GET` | `/api/stage3/{session_id}/experiment-ideas/{job_id}/status` | 思路生成状态 |
| `GET` | `/api/stage3/{session_id}/experiment-ideas/{job_id}/result` | 思路生成结果 |
| `POST` | `/api/stage3/{session_id}/research-proposal` | 撰写研究方案 |
| `GET` | `/api/stage3/{session_id}/research-proposal/{job_id}/status` | 方案撰写状态 |
| `GET` | `/api/stage3/{session_id}/research-proposal/{job_id}/result` | 方案撰写结果 |
| `GET` | `/api/stage3/{session_id}/research-proposal/download` | 下载研究方案 |
| `GET` | `/api/stage3/{session_id}/research-proposal/approval` | 查询研究方案审批状态 |
| `POST` | `/api/stage3/{session_id}/research-proposal/approval` | 批准研究方案 |

### 阶段四：实验

| 方法 | 端点 | 说明 |
|------|------|------|
| `POST` | `/api/stage4/{session_id}/experiment-plan` | 生成实验计划（含代码） |
| `GET` | `/api/stage4/{session_id}/experiment-plan/approval` | 查询实验代码审批状态 |
| `POST` | `/api/stage4/{session_id}/experiment-plan/approval` | 批准实验代码 |
| `GET` | `/api/stage4/{session_id}/experiment-plan/{job_id}/status` | 计划任务状态 |
| `GET` | `/api/stage4/{session_id}/experiment-plan/{job_id}/result` | 计划任务结果 |
| `POST` | `/api/stage4/{session_id}/experiment-plan/{job_id}/cancel` | 取消计划生成 |
| `POST` | `/api/stage4/{session_id}/experiment-design` | 生成实验设计文档 |
| `GET` | `/api/stage4/{session_id}/experiment-design/{job_id}/status` | 设计文档状态 |
| `GET` | `/api/stage4/{session_id}/experiment-design/{job_id}/result` | 设计文档结果 |
| `POST` | `/api/stage4/{session_id}/experiment-design/{job_id}/cancel` | 取消设计文档生成 |
| `GET` | `/api/stage4/{session_id}/experiment-design/download` | 下载实验设计文档 |
| `POST` | `/api/stage4/{session_id}/manual-result` | 计划获批后提交 `{"output":"实验实际输出"}`，最多 100000 字符 |
| `POST` | `/api/stage4/{session_id}/run-experiment` | 自动执行需审批并启用 `ALLOW_LOCAL_EXPERIMENTS` |
| `GET` | `/api/stage4/{session_id}/run-experiment/{job_id}/status` | 执行状态 |
| `GET` | `/api/stage4/{session_id}/run-experiment/{job_id}/result` | 执行结果 |
| `POST` | `/api/stage4/{session_id}/run-experiment/{job_id}/cancel` | 取消执行 |

### 阶段五：论文撰写

| 方法 | 端点 | 说明 |
|------|------|------|
| `POST` | `/api/stage5/{session_id}/outline` | 生成论文大纲 |
| `GET` | `/api/stage5/{session_id}/outline/{job_id}/status` | 大纲状态 |
| `GET` | `/api/stage5/{session_id}/outline/{job_id}/result` | 大纲结果 |
| `POST` | `/api/stage5/{session_id}/write-paper` | 撰写论文全文（有序生成） |
| `GET` | `/api/stage5/{session_id}/write-paper/{job_id}/status` | 撰写状态 |
| `GET` | `/api/stage5/{session_id}/write-paper/{job_id}/result` | 撰写结果 |
| `GET` | `/api/stage5/{session_id}/write-paper/download` | 下载论文 |
| `POST` | `/api/stage5/{session_id}/peer-review` | 同行评审 |
| `GET` | `/api/stage5/{session_id}/peer-review/{job_id}/status` | 评审状态 |
| `GET` | `/api/stage5/{session_id}/peer-review/{job_id}/result` | 评审结果 |
| `POST` | `/api/stage5/{session_id}/rewrite-section` | 单节重写（以其他章节为上下文） |
| `GET` | `/api/stage5/{session_id}/rewrite-section/{job_id}/status` | 重写状态 |
| `GET` | `/api/stage5/{session_id}/rewrite-section/{job_id}/result` | 重写结果 |
| `POST` | `/api/stage5/{session_id}/backtrack` | 回溯到指定阶段 |

### 智能对话

| 方法 | 端点 | 说明 |
|------|------|------|
| `POST` | `/api/chat/{session_id}/message` | 发送消息（8策略智能路由） |
| `GET` | `/api/chat/{session_id}/message/{job_id}/status` | 对话任务状态 |
| `GET` | `/api/chat/{session_id}/message/{job_id}/result` | 对话任务结果 |
| `GET` | `/api/chat/{session_id}/history` | 读取持久化的多轮对话历史（默认最近 20 条） |
| `DELETE` | `/api/chat/{session_id}/history` | 清空该会话的对话历史（不影响阶段产物） |

### Agent 编排与工具执行

| 方法 | 端点 | 说明 |
|------|------|------|
| `GET` | `/api/agent/tools` | 列出 18 个 StructuredTool 的真实入口、参数签名与可执行范围 |
| `POST` | `/api/agent/plan` | 按 goal 生成 TaskPlan、工具绑定与审批关卡；传 `session_id` 时按真实会话进度推导步骤状态（只读） |
| `GET` | `/api/agent/tool-calls` | 查询真实发生过的工具调用日志（按会话，含耗时与成功标记） |
| `POST` | `/api/agent/execute` | 显式执行一个具名工具，请求体需 `confirm=true` + `tool` + `payload`；禁止执行本地实验代码 |

### 文件服务与存储

| 方法 | 端点 | 说明 |
|------|------|------|
| `GET` | `/api/sessions/{session_id}/files/{kind}/{filename}` | 文件访问（PDF 预览/下载，含路径穿越防护） |
| `GET` | `/api/sessions/stats` | 会话存储统计（磁盘占用、文件计数） |
| `POST` | `/api/sessions/cleanup` | 清理会话数据 |
| `POST` | `/api/sessions/{session_id}/open-outputs` | 打开会话输出文件夹（资源管理器） |

### WebSocket

| 端点 | 说明 |
|------|------|
| `ws://127.0.0.1:1040/ws/{session_id}` | 实时事件推送（心跳保活，按会话广播，7种事件类型） |

---

## Agent 编排层（Task Planning / Tool Calling）

后端使用 `langchain-core` 根据项目状态规划步骤、绑定可用工具并记录执行结果。以下示例中的 `YOUR_SESSION_ID` 需替换为已有项目的会话 ID。

| 文件 | 职责 |
|------|------|
| `planner.py` | `build_task_plan()` 生成 `TaskPlan`：11 个步骤、5 个阶段、依赖关系、状态（ready / blocked / awaiting_approval / done）与 3 个人工审批点 |
| `state.py` | `derive_progress()` 把真实 `sessions.state_json` 中的阶段产物与审批标志映射为 `completed` / `approved`，让计划反映当前会话进度而非固定模板 |
| `tools.py` | `TOOL_REGISTRY` 把 `backend/services/*` 与阶段路由中的 18 个真实函数注册为 LangChain `StructuredTool`；统一入参 `payload`（JSON 字符串）+ `session_id` |
| `executor.py` | `execute_tool()` 通过 `StructuredTool.ainvoke()` 真实调用具名工具，写入 `agent_tool_calls` 日志并广播 `tool_call` 事件；禁止执行本地实验代码 |
| `workflow.py` | `AGENT_WORKFLOW` 是 `RunnableSequence`，串起规划 → 工具绑定 → 审批关卡 → 汇总，输出计划、绑定关系、可观测的调用日志与事件轨迹 |

**编排链默认只读，工具执行需显式确认**：`GET /tools`、`GET /tool-calls`、`POST /plan` 都不产生副作用；通用执行入口要求 `POST /api/agent/execute` 带 `confirm=true`。执行结果落库并广播到仪表盘，`POST /plan` 会把它回灌为 `tool_calls_observed` / `tool_call_log`，形成「计划 → 执行 → 可观测」的闭环。五阶段产物的生成仍由原有 `/api/stageN` 路由与 JobManager 负责。

**人工审批点**与现有实现一致：`selected_topic`（方向选择）、`research_proposal_approved`（方案审批）、`experiment_plan_approved`（实验计划审批）。未批准的步骤不会进入 `ready`，下游任务保持 `blocked`；审批状态从真实会话读取。

```bash
curl http://127.0.0.1:1040/api/agent/tools
curl -X POST http://127.0.0.1:1040/api/agent/plan \
  -H "Content-Type: application/json" \
  -d '{"goal": "群体智能与大模型协同优化", "session_id": "YOUR_SESSION_ID"}'
curl -X POST http://127.0.0.1:1040/api/agent/execute \
  -H "Content-Type: application/json" \
  -d '{"tool": "prepare_llm_messages", "confirm": true, "session_id": "YOUR_SESSION_ID", "payload": "{\"system_prompt\": \"基础指令\", \"user_content\": \"你好\"}"}'
curl "http://127.0.0.1:1040/api/agent/tool-calls?session_id=YOUR_SESSION_ID"
```

回归测试：`backend/tests/test_agent_layer.py`（17 项，计划/工具/LCEL/审批/只读端点）与 `backend/tests/test_interaction_upgrade.py`（13 项，多轮历史、反馈透传、真实工具调用与状态驱动计划）。
