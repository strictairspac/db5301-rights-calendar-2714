# 潮幕影展·放映授权排期

用 PostgreSQL SQL 合并相接授权窗口，输出每场未授权分钟和权益缺口。面向演示数据和本地复现，场景、操作剧本和业务边界见 [BUSINESS.md](BUSINESS.md)。

## 业务模块

- 影片台账
- 授权窗口
- 排片校核
- 缺口单
- 开幕串映（片段授权）

### 开幕串映

多部影片的片段接成一场，逐播出分钟核对：该分钟对应的原片分钟与播出时刻必须同时落入同一份串映授权。同一片段重复播出时按各自播出时刻分别核对。剪辑以版本登记；已核准版本保持可发，新剪辑另起版本并单独核准。发布按版本幂等，未收到回执时重试返回原回执且不重复登记。「开幕串映」页列出每个剪辑版本的授权依据与卡住发布的分钟，已发布回执的授权依据按发布时快照存档。片段与授权的时间均为带偏移整分钟，原片分钟为非负整数，播出时长须等于原片分钟数。

## 本地运行

```sh
cp -n .env.example .env
docker compose up -d --build --wait
```

- 工作台 `http://127.0.0.1:18290`
- FastAPI 文档 `http://127.0.0.1:19290/docs`
- PostgreSQL 16 端口 `127.0.0.1:17790`，账号 `app`，演示库 `workflow`
- `docker compose exec -T backend python -m scripts.seed_demo` 手动重跑演示数据
- `docker compose logs -f backend worker` 查看运行情况
- `docker compose down` 停容器并保留演示卷
- `cd backend && python -m pytest` 运行测试；纯计算用例无需数据库，流程与接口用例在数据库不可达时自动跳过

### 演示账号

统一密码 `Demo-Walkthrough-2026`。

| 账号 | 角色 | 能执行的操作 |
|---|---|---|
| `operator` | 经办员 | 读取档案、创建实验输入、提交执行、导出结果 |
| `reviewer` | 复核员 | 读取、导出和签署结果 |
| `viewer` | 观察员 | 读取、导出已有结果 |

`SEED_DEMO=true` 启动时生成账号与一个业务样例。工作台新建档案会预填样例。可编辑表单中的数值、文本和结构化 JSON 后提交。业务说明中的原始文件是上游示例，演示数据通过表单录入。角色枚举位于后端 `src/constants/workflow.py` 与前端 `src/constants/workflow.js`。执行状态枚举也位于这两个文件，使用于队列、列表和执行详情。证据校验码是报告 JSON 按 UTF-8、键排序且省略多余空格序列化后的 SHA-256。

## 工程结构

| 服务 | 实现 |
|---|---|
| frontend | Nginx 与原生 HTML、CSS、JavaScript |
| backend | Python 3.11、FastAPI、SQLAlchemy |
| worker | Python 持久队列执行与 Redis 唤醒信号 |
| db | PostgreSQL 16，持久卷保存档案、执行、证据及审计 |
| redis | Redis 7，追加日志卷保存队列唤醒信号 |

编辑 `backend/src/services/domain.py` 可修改试算方法与业务表单说明。开幕串映的核对规则位于 `backend/src/services/montage.py`（纯计算）与 `backend/src/services/montage_store.py`（版本、核准与发布）。API 路由、数据定义和页面位于 `backend/src/routes/`、`backend/src/models/` 与 `frontend/src/pages/`。开发时更新源文件后重新构建对应服务。

`.env.example` 提供 `FRONTEND_PORT`、`BACKEND_PORT`、`DB_PORT`、`DB_PASSWORD`、`AUTH_KEY` 、`SEED_DEMO` 与 `NETWORK_SUBNET`。修改 `NETWORK_SUBNET` 可避开本机现有容器网段。所有发布的端口绑定本机回环地址。接入独立部署前需配置自己的凭据并按业务范围做独立验收。

[MIT License](LICENSE)
