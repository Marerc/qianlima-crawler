# 计划（plan.md）

目标：把 `test.py` 重构为可维护的项目，提供界面用于账户管理、定时设置、任务管理；保留现有爬虫能力并模块化。

## 约束与原则
- 复用 `test.py` 现有逻辑，逐步拆分为模块。
- 采用本地可部署、零外部服务依赖的方案（SQLite + 本地文件）。
- 界面优先做 Web UI（本机启动访问），避免重量级前端工具链。
- 先保证核心功能闭环，再做体验优化。

## 拟定技术方案
- 后端：Python + FastAPI（提供 API 与页面路由）。
- UI：Jinja2 + HTMX（轻量表单/表格交互），无需单独打包前端。
- 数据：SQLite（账号、任务、执行记录、调度配置）。
- 定时：APScheduler（按 cron/interval 触发任务）。
- 任务执行：复用 `QianlimaSession/QianlimaCrawler`，封装为服务层。

## 目录结构（草案）
- `app/`
- `app/main.py`（FastAPI 入口）
- `app/db.py`（SQLite 连接与初始化）
- `app/models.py`（SQLAlchemy 或 sqlite3 + 简单模型）
- `app/services/`
- `app/services/crawler.py`（从 test.py 拆出的核心逻辑）
- `app/services/scheduler.py`（任务调度与执行）
- `app/services/account.py`（账号/cookie 管理）
- `app/templates/`（Jinja2 页面）
- `app/static/`（少量样式）
- `logs/`（日志）
- `plan.md`

## 功能拆解
1. 账户管理
- 扫码添加账户，保存uid, openid，token，
- 按照openid保存cookie，支持启用/停用/删除/更新cookie, 
- uid 和 openid 能用来更新token
- cookie自动维护有效期，过期自动更新
- 显示账号状态（最近一次验证、当日用量）。

2. 任务管理
- 创建任务：关键词、区域、时间选项、信息类型、通知阶段、下载目录等。
- 任务列表：启用/停用、手动触发、查看最近执行结果。

3. 定时设置
- 每个任务绑定 schedule（cron 或 interval）。
- 可编辑/暂停/恢复。

4. 执行与记录
- 执行日志、最近 N 次记录（成功/失败、耗时、下载数）。
- 可查看单次执行详情（关键错误）。

5. 系统设置
- 目录：日志目录，下载目录

## 迁移步骤
1. 从 `test.py` 抽离：
- `QianlimaSession` / `QianlimaCrawler` 移至 `app/services/crawler.py`。
- 统一日志初始化与配置读取。

2. 引入数据库：
- 建表：`accounts`、`tasks`、`schedules`、`runs`。
- 编写 CRUD：账号、任务、调度。

3. 调度器：
- APScheduler 启动时加载启用任务。
- 支持手动触发任务。

4. Web UI：
- 页面：登录（可选）、账号列表、任务列表、任务详情（含调度）、运行记录。
- 表单：新增/编辑账号与任务。

5. 整合：
- 任务执行调用 crawler，写入 `runs`。
- 下载目录、CSV/附件逻辑保持。

## 验收标准
- Web UI 可运行并完成账号/任务/定时配置。
- 任务按 schedule 自动执行，支持手动触发。
- 运行记录可查看，日志落盘。
- 兼容现有 `test.py` 的核心功能（增量搜索、下载、CSV）。

