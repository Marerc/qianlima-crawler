# qianlima_codex

千里马招标信息抓取与下载管理系统（FastAPI + APScheduler + SQLite）。

## 1. 项目定位
- 提供账户管理（扫码登录/手动更新 Cookie）
- 提供任务管理（关键词、筛选条件、调度策略）
- 定时或手动执行爬取任务
- 下载详情与附件并落库，提供网页端查看

## 2. 当前架构（现状）
- Web 层：`app/main.py`（FastAPI 路由 + 模板渲染）
- 任务调度：`app/services/scheduler.py`（APScheduler + 线程池）
- 业务服务：`app/services/*.py`（账户、任务、扫码、下载、爬虫）
- 数据访问：`app/db.py`（SQLite 初始化 + 设置项）
- 展示层：`app/templates/*` + `app/static/*`

> 当前代码以“单体服务模块化”组织，路由层、业务逻辑、数据访问存在一定耦合，后续建议按分层重构（见 `TODO.md`）。

## 3. 目录结构
```text
app/
  main.py                 # FastAPI 入口与路由
  db.py                   # SQLite 初始化与连接
  logging_utils.py        # 日志初始化
  services/
    account.py            # 账户相关逻辑
    crawler.py            # 千里马会话 + 抓取/下载核心
    downloads.py          # 下载结果聚合
    scan_login.py         # 扫码登录与 Cookie 获取
    scheduler.py          # 调度与任务执行入口
    tasks.py              # 任务与运行记录管理
  templates/              # Jinja2 页面模板
  static/                 # 静态资源

data/
  app.db                  # SQLite 数据库
  qr/                     # 扫码二维码临时文件

logs/                     # 运行日志
downloads/                # 下载产物
```

## 4. 核心业务流程
1. 启动应用：初始化数据库 -> 启动调度器 -> 刷新调度任务
2. 管理账户：扫码登录或手动更新 Cookie
3. 创建任务：配置关键词、区域、时间、过滤条件、调度策略
4. 执行任务：
   - 选择可用账户
   - 根据日额度执行检索
   - 增量识别新内容
   - 下载详情、转 Markdown、下载附件
   - 记录运行状态与下载结果
5. 页面查看：任务详情、运行记录、下载结果、系统设置

## 5. 数据模型（核心表）
- `accounts`：账户与 Cookie、启用状态、日使用量
- `tasks`：任务配置（关键词、过滤参数、下载目录等）
- `schedules`：调度配置（cron / interval）
- `runs`：每次执行记录（状态、计数、停止标记）
- `task_state`：任务最新状态
- `search_results`：检索结果与下载标识
- `detail_state` / `attachment_state`：详情与附件下载状态
- `downloaded_items` / `downloaded_attachments`：下载结果展示数据
- `settings`：全局配置（日志目录、下载目录、日限额）

## 6. 运行与开发
### 6.1 环境依赖
- Python 3.10+
- `requirements.txt` 中依赖

### 6.2 安装与启动
```bash
pip install -r requirements.txt
uvicorn app.main:app --reload
```

### 6.3 访问地址
- 默认：`http://127.0.0.1:8000`
- 主要页面：`/accounts`、`/tasks`、`/downloads`、`/settings`

## 7. 配置项说明
系统配置存储于 `settings` 表：
- `log_dir`：日志目录（默认 `logs`）
- `download_dir`：下载目录（默认 `downloads`）
- `daily_limit`：账户每日下载上限（默认 `30`）

## 8. 已知问题与改进方向
- 结构层次不清晰：路由层直接拼接较多业务逻辑
- 可拓展性不足：缺少统一配置模型、仓储抽象与插件化点
- 稳定性风险：部分逻辑存在返回值约定不一致、并发与状态管理风险

详见：`TODO.md`

## 9. 重构目标（建议）
- 目标 1：分层清晰（API / Application / Domain / Infrastructure）
- 目标 2：任务执行可观测、可恢复、可测试
- 目标 3：对接站点变化时可低成本维护
- 目标 4：支持后续多账号策略、多站点扩展
