# 开发与验证

## 代码结构

- `backend/routers/` 提供项目管理和五阶段 API，`backend/services/` 负责论文处理、模型请求和成果生成。
- `backend/agent/` 从项目状态和审批记录生成任务计划，执行显式确认的工具调用，并保存调用记录。阶段任务由对应路由交给后台任务管理器。
- `backend/database.py` 用 SQLite 保存项目状态，`backend/websocket/` 推送任务事件。
- `frontend/src/pages/` 对应项目首页和五个阶段，`frontend/src/store/` 管理会话和成果恢复，D3 负责知识图谱展示。

## 开发启动

首次运行请按[快速启动](../README.md#windows-快速启动)安装 Python 依赖。需要热更新时按[前端开发说明](../frontend/README.md)分别运行 FastAPI 和 Vite。安装或更新前端依赖后请保留 `frontend/package-lock.json`。

## 提交前验证

在项目根目录运行后端测试。

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v
```

在 `frontend/` 运行前端测试与生产构建。

```powershell
npm ci
npm test
npm run build
```

[流程集成测试](../backend/tests/test_project_flow.py)使用临时数据库、测试生成的 PDF 和模拟模型响应，覆盖选文、审批、手工录入实验结果、成稿、导出和重新选文。[持续集成](../.github/workflows/verify.yml)对推送和拉取请求执行后端测试、前端测试与构建。实际模型服务和在线检索需要有效配置与网络，可用自备材料单独验收。

## 发布

源码以项目根目录为 Git 仓库入口。发布 Windows ZIP 时，从同一版本重新构建 `frontend/dist/`，在源码之外附上该目录。应排除真实 `.env`、本地数据库、论文和会话、日志及依赖目录。解压后按 README 启动并检查首页、健康接口和停止脚本。
