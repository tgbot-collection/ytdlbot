# ytdlbot v2.0 — Renaissance

## 执行约定

以当前 master 为基础，参考历史 Celery 实现，不回退旧版本。保留 Kurigram/MTProto、Redis、SQLAlchemy、yt-dlp、FFmpeg；恢复 Bot/Worker 分布式模式。模型名称沿用用户的 Luna/Terra/Sol 分档，属于任务分配建议，不保证具体额度或模型能力。默认 Terra，简单任务 Luna，复杂并发与最终审查 Sol。每项独立提交，完成验收后勾选；发现与实际源码不符时先记录再调整，不凭空实现。

不设置 YouTube 下载成功率门槛，不研究 IP 封锁，不引入代理绕过方案。不做 Prometheus/Grafana、Kubernetes、自研后台、全量异步重写、大规模测试或运行时 AI。允许必要的小型回归测试和本地模拟验收。不得提交真实 token、session、cookie、密码或 `.env`。不默认升级数据库主版本，不删除现有用户数据。

## 阶段索引

| Phase | 详细计划 | 推荐主模型 | 任务 | 状态 |
|---|---|---|---|---|
| 1 | [基础整理](plans/phase-01-foundation.md) | Terra Medium | 01–04 | 进行中（04 未验收） |
| 2 | [恢复分布式架构](plans/phase-02-distributed.md) | Sol（建议 Medium 或 High） | 05–08 | 进行中（05–07 已验收；08 待部署验收，04 风险保留） |
| 3 | [调度与可靠性](plans/phase-03-reliability.md) | Sol（建议 Medium） | 09–12 | 已完成本地验收（04、08 部署风险保留） |
| 4 | [构建与部署](plans/phase-04-deployment.md) | Terra Medium | 13–15 | 进行中（实现及部分本地验证；部署验收未完成） |
| 5 | [收尾与发布](plans/phase-05-release.md) | Terra Medium；最终审查建议 Sol | 16–17 | 进行中（验收未完成） |

## 执行方式

一句话：请自主完成 Phase 1，按计划逐项实现和验收，更新进度，不要进入下一阶段。

每个阶段独立执行；阶段内无需人工逐项确认。模型切换仅在运行环境确实支持时执行，否则沿用当前模型。不得自动 push 或发布。

## 依赖顺序

01–04 → 05 → 06–07 → 08 → 09–12 → 13–15 → 16–17。13 可提前准备，10–12 在核心链路稳定后并行。P0 为发布阻塞项，P1 可经用户确认延期。

本计划基于此前对仓库的审查摘要，未在本次重新读取源码或执行测试。所有具体缺陷、版本及接口应由执行模型对实际 checkout 复核。

## 独立任务

- [x] 18：跨用户缓存复用（2026-12-08 本地验收）。缓存键移除 chat_id/user_id，使用 v4-shared 命名空间，保留 URL、画质、发送方式和 AUDIO_FORMAT；旧缓存不迁移。缓存测试 7 项、Phase 1 回归 8 项及修改文件 Ruff 检查通过，覆盖跨用户 file_id 重发、配置隔离、本地 Redis 并发去重及失效回退。未执行真实 Telegram 跨聊天/Worker Session 验收。
- [x] 19：个人 `/usage` 使用统计（2026-12-08 本地验收）。Bot 英文输出，SQLite 增量迁移；今日/本周/本月/本年/累计请求数、文件数及交付大小，累计缓存命中与首次交付日期。UTC+8、周一起算。Worker 通过共享 Redis 待落库事件交接给 Bot，task_id 幂等，落库提交后确认；校准群聊发起用户。专项测试 8 项通过，全量 54 项中 52 项通过；2 项既有失败已用 HEAD 源码单独复现（test_producer_failure_is_explicit 的提示次数断言、test_worker_branch_does_not_create_bot_client 的默认并发断言）。Ruff、compileall 及 git diff --check 通过。未执行真实 Telegram、多机部署、重启持久化及真实 Redis 故障验收；Telegram 已交付但尚未写入 Redis 的崩溃窗口仍可能漏计。
- [x] 20：启动自动同步 Telegram 命令菜单（2026-12-08 本地验收）。main.py 在 Bot 登录后通过 set_bot_commands 同步 10 个命令及英文说明，默认 scope/language；Worker 不同步。菜单失败不中断服务，下次启动重试，日志不包含异常正文。专项测试 3 项通过，覆盖完整菜单、启动顺序及失败继续服务；全量 57 项中 55 项通过，仍为任务 19 已确认的 2 项既有失败。Ruff、compileall、git diff --check 通过。未使用真实 Telegram token 验收；已有专属聊天/语言菜单仍优先于默认菜单。

- [x] 21：Demo 每日下载额度（2026-12-08 本地验收）。增加 DEMO_MODE / DAILY_DOWNLOAD_LIMIT，示例与本地配置 true / 3；关闭时跳过额度 Redis 操作。按发起用户、Redis UTC 日统计非缓存成功交付，Lua 原子预占/结算/释放，在途预占跨日保留，明确失败释放，缓存命中免费。专项 6 项通过（含本地 Redis 30 并发最多成功 3 次）；全量 unittest 63 项中 62 项通过，剩余为任务 19 已记录的默认并发断言失败。Ruff、compileall、git diff --check 通过。未验收真实 Telegram 和多机部署；不确定交付或进程崩溃保留预占待人工核对；未命中缓存可能先下载再被限额拒绝上传。未提交、推送或发布。
