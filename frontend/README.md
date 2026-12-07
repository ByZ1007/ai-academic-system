# AI 科研辅助系统前端

日常使用请按[项目说明](../README.md)启动。开发时先停止一体化服务，避免同时占用 1040 端口。

在项目根目录启动后端。

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 1049
```

另开终端，在本目录使用 Node.js 24 和 npm 启动前端。

```powershell
npm ci
npm run dev -- --host 127.0.0.1 --strictPort
```

打开 [开发首页](http://127.0.0.1:1040/)。Vite 将 `/api` 与 `/ws` 转发到本机 1049。模型密钥只放在项目根目录的后端配置中。

`src/pages/` 包含项目列表和五阶段界面，`src/store/project.ts` 负责恢复项目。运行 `npm test` 检查时间线逻辑，运行 `npm run build` 执行 TypeScript 检查并更新 `dist/`。一体化启动时会复用现有构建，修改源码后请重新构建。
