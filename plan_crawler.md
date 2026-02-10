# 任务执行/可中断与可恢复方案（plan_crawler.md）

目标：
- 任务运行应在后台进行，前端实时看到状态。
- 支持“停止”并可在任何地方继续。
- 下载详情/附件时出现异常或中断后可恢复继续下载。
- 搜索翻页被终止时，下次从头开始以保证数据完整。

## 核心原则
1. **任务进度持久化**：所有运行状态、步骤、计数写入数据库，进程重启可恢复。
2. **可中断点设计**：
   - 搜索翻页：若中断，不保存“分页游标”，下次从头开始（确保完整）。
   - 详情下载：以“每个详情/每个附件”为最小安全单元，完成即落库标记。
3. **可恢复的下载**：
   - 详情 JSON/Markdown 保存后标记已完成。
   - 每个附件单独记录下载状态；若中断，未完成附件下次继续。
4. **后台执行**：任务由后台线程/进程执行，Web 只提交启动/停止/状态查询。
5. **停止语义**：
   - “停止”会设置运行标记，当前下载中的附件/详情完成后尽快退出。
   - 不强杀正在写入的文件，避免损坏。

## 数据结构（SQLite）
新增/调整表：
- `runs`：增加 `status` 取值 `running/paused/stopped/success/failed`，增加 `stop_requested`。
- `task_state`：记录任务级别状态，字段：`task_id`, `status`, `last_run_id`, `updated_at`。
- `detail_state`：记录每条详情的下载状态，字段：
  - `task_id`, `content_id`, `area_id`, `folder_name`, `detail_done`, `md_done`, `updated_at`。
- `attachment_state`：记录每个附件的下载状态，字段：
  - `task_id`, `content_id`, `title`, `url`, `file_path`, `downloaded`, `updated_at`。

## 运行流程（高层）
1. **启动任务**：创建 `run` 记录，设置 `task_state=running`，后台线程开始执行。
2. **增量搜索**：
   - 从 CSV 读取已有 `contentId` 集合。
   - 翻页直到遇到重复 ID 或无结果。
   - 若接到停止请求，立即退出（不记录分页游标）。
3. **写入 CSV**：合并新结果。
4. **详情下载**：
   - 遍历未下载的 `contentId`。
   - 对每条详情：
     - 若 `detail_state.detail_done` 为真则跳过写 detail。
     - 下载详情 JSON/Markdown，完成后标记。
     - 解析附件列表，写入 `attachment_state`。
     - 逐个附件下载，完成后标记。
   - 每完成一个附件或详情，更新数据库。
   - 若接到停止请求：当前附件完成后退出。
5. **结束**：更新 `runs` 状态与统计。

## API/界面调整
- 任务列表/详情显示：`running/stopped` 状态实时刷新。
- 新增按钮：`Start` / `Stop`。
- 前端轮询 `/tasks/{id}/status` 获取运行状态。

## 实现步骤
1. **数据库迁移**：新增 `task_state/detail_state/attachment_state` 表与 `runs.stop_requested` 字段。
2. **后台执行器**：
   - 新增任务执行器模块，维护线程池和任务上下文。
   - 允许通过 DB `stop_requested` 标记安全停止。
3. **Crawler 增强**：
   - 详情/附件下载加入状态表更新。
   - 中断检测：每个附件/详情结束后检查 `stop_requested`。
4. **接口与 UI**：
   - 新增 `start/stop` 路由。
   - 前端轮询状态与按钮禁用逻辑。

## 验收标准
- 停止任务后，附件下载不损坏，状态正确。
- 程序异常退出后，重启可继续未完成附件。
- 搜索翻页中断后，下次从头开始，结果不丢失。

—
