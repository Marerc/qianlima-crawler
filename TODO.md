# TODO

## P0（必须先修，影响正确性与稳定性）

- [x] 修复详情接口返回值契约不一致
  - 现状：`QianlimaSession._request()` 已返回 `data` 字段，但 `download_detail()` 仍按 `{"code":200,"data":...}` 结构解析。
  - 风险：详情抓取可能被误判失败，导致下载链路中断。
  - 位置：`app/services/crawler.py`
  - 建议：统一接口契约，`get_zbdetail()` 只返回业务数据对象，调用方不再二次判断 `code`。

- [x] 去除生产调试输出 `print(params)`
  - 现状：搜索请求参数直接打印到 stdout。
  - 风险：污染日志、可能泄漏敏感检索条件。
  - 位置：`app/services/crawler.py`
  - 建议：改为结构化 logger debug，并支持开关。

- [x] 增加扫码会话过期清理机制
  - 现状：`SESSIONS` 常驻内存，缺少 TTL 清理。
  - 风险：内存泄漏、僵尸会话累积。
  - 位置：`app/services/scan_login.py`
  - 建议：增加定时清理与最大会话数限制。

- [x] 防止扫码重复创建账号
  - 现状：扫码成功后直接插入 `accounts`，未按 `uid/openid` 幂等处理。
  - 风险：重复账号数据，调度选号和额度统计失真。
  - 位置：`app/services/scan_login.py`, `app/services/account.py`, `app/db.py`
  - 建议：对 `(uid, openid)` 建唯一约束并改为 upsert。

- [x] 明确下载根目录与任务目录的路径语义
  - 现状：`download_root`、`download_dir`、`output_dir` 的传递与相对路径基准容易混淆。
  - 风险：附件路径记录不一致，文件访问链接异常。
  - 位置：`app/services/scheduler.py`, `app/services/crawler.py`, `app/main.py`
  - 建议：统一“绝对根目录 + 任务相对目录”约定，集中封装路径解析。

## P1（结构重构，提升拓展性）

- [ ] 重构项目分层
  - 目标结构建议：
    - `app/api`：仅 HTTP 路由与请求校验
    - `app/application`：任务编排与用例服务
    - `app/domain`：领域模型与规则
    - `app/infrastructure`：DB、第三方站点客户端、文件系统
  - 收益：降低模块耦合，便于替换站点接入实现。

- [x] 引入 Repository/DAO 层
  - 现状：SQL 分散在多个 service 文件。
  - 风险：查询逻辑重复，变更成本高。
  - 建议：按聚合拆分仓储（AccountRepo/TaskRepo/RunRepo/...）。
  - 进展：已新增 `app/repositories`，并完成 `account/tasks/runs/search_results/downloads/detail_state/attachment_state/downloaded_*` 主链路迁移。

- [x] 引入统一配置模型
  - 建议使用 `pydantic-settings` 或同等方案：
    - 环境变量
    - 数据库配置
    - 下载与日志目录
    - 调度线程数、超时、重试参数

- [ ] 将爬虫流程拆分为可替换阶段
  - 阶段建议：`search -> deduplicate -> detail_fetch -> render -> attachment_download -> persist`
  - 收益：后续可扩展“只抓取不下载”、“只补附件”、“并发下载”等模式。

- [x] 为任务执行引入显式状态机
  - 现状：`running/stopping/stopped/failed/success` 由多处写入。
  - 风险：状态跃迁不一致。
  - 建议：定义合法跃迁表与统一状态更新入口。

## P1（可靠性与并发）

- [ ] 统一异常处理与错误分类
  - 分类建议：认证错误、网络错误、数据错误、存储错误、业务中断（stop requested）。
  - 要求：错误可观测、可重试、可定位。

- [ ] 控制数据库连接与提交频率
  - 现状：大量小函数内部频繁 `get_db()` + `commit()`。
  - 风险：I/O 放大、并发性能下降。
  - 建议：按任务批次事务提交，减少碎片化写入。

- [ ] 增加下载与请求重试策略
- [x] 增加下载与请求重试策略
  - 建议：指数退避 + 最大重试次数 + 可配置超时。

- [x] 增强 APScheduler 作业管理
  - 建议：作业 ID 命名规范、刷新差异更新（而非全删全建）、启动恢复策略。

## P2（可观测性与运维）

- [ ] 改造日志为结构化日志
  - 字段建议：`task_id/run_id/account_id/content_id/stage/status/cost_ms/error_code`

- [x] 增加运行指标
  - 建议：每次任务抓取数、下载成功率、平均耗时、失败原因 TopN。

- [x] 增加健康检查接口
  - 建议：`/health/live`、`/health/ready`，检查 DB 与调度器状态。

## P2（安全与合规）

- [ ] 敏感信息治理
  - 不在日志中记录完整 Cookie/Token
  - 页面展示做掩码
  - 错误回显避免敏感字段

- [ ] 文件访问安全加固
  - 现有 `/files/{path}` 已做路径前缀校验，建议补充：
    - 白名单扩展名
    - 下载权限控制（若后续多用户）
  - 进展：已完成白名单扩展名校验；多用户权限控制待后续引入认证体系后接入。

## P2（测试与质量）

- [x] 建立最小测试集（优先级从高到低）
  - `crawler`：增量判重、详情解析、附件下载失败回退
  - `scheduler`：并发执行与重复触发保护
  - `account`：日额度重置与扣减
  - `main`：关键路由集成测试

- [ ] 引入静态检查与格式化
  - 建议：`ruff` + `black` + `mypy`（逐步启用）。

## P3（功能增强）

- [ ] 多账号调度策略
  - 轮询、最小负载优先、失败熔断。

- [ ] 任务模板化
  - 预置行业/地区模板，一键创建任务。

- [ ] 下载任务队列化
  - 将检索与下载解耦，支持断点续跑与失败重放。

- [ ] 导出能力
  - 检索结果与下载记录导出 CSV/Excel。

## 里程碑建议

- [x] M1（1-2 天）
  - 完成全部 P0 修复
  - 补最小回归测试

- [ ] M2（3-5 天）
  - 完成 P1 分层重构第一阶段（Repo + 应用服务）
  - 统一配置与异常处理

- [ ] M3（5-10 天）
  - 完成可观测性与测试体系
  - 启动 P3 功能增强
