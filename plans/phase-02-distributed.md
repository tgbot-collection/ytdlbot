# Phase 2 — 恢复分布式架构

推荐阶段主模型：Sol（建议 Medium 或 High）。

阅读根目录 AGENTS.md、PLAN.md、ARCHITECTURE.md；确认前置阶段已验收。按下表顺序自主完成整个阶段，无需逐项等待确认。任务模型仅为建议；当前环境不能切换模型时继续使用当前模型，不假装已切换。

| ID | 任务名称 | 推荐模型 | 优先级 | 要做什么 | 不要做什么 | 验收标准 |
|---|---|---|---|---|---|---|
| 05 | Downloader 解耦 | Terra | P0 | 将 Telegram Message/Client 与下载逻辑分离；定义可序列化任务和下载结果；保留现有 engine 能力。 | 不引入微服务框架或全量 asyncio 重写。 | 任务 JSON 往返一致；engine 可脱离 Telegram 用本地样本测试。 |
| 06 | 恢复 Celery + Redis | Sol | P0 | 参考历史 tasks.py；定义 producer、worker、队列、JSON 序列化；Bot 快速入队；Worker 下载、处理、直接上传；明确 broker 故障行为。 | 不恢复旧代码全部功能；不使用 pickle；不在 Redis 故障时静默切换 fakeredis。 | 模拟任务跨两个独立 Worker 执行；Bot 不阻塞；Redis 断开时明确失败；恢复后可继续提交。 |
| 07 | Kurigram 生命周期 | Sol | P0 | 每个 Worker 进程独立 Session；验证 Celery pool 与事件循环的所有权，避免 fork 后复用连接；初始化/关闭客户端；处理 FloodWait 和 peer 解析。 | 不共享 session 文件；不换 Telethon/aiogram；不默认采用未经验证的线程池。 | 两个 Worker 独立登录测试 bot 并发送授权测试文件；无 session 锁冲突；优雅退出无遗留连接。 |
| 08 | 部署模式 | Terra | P0 | 同一镜像支持 bot、worker 角色；单机 Compose 启动完整服务，远程 Worker 连接共享 Redis/DB；保留配置兼容性。 | 不要求 Kubernetes；不公开裸 Redis/数据库端口。 | 单机及远程 Worker 配置均可解析并启动；文件不经主 Bot 中转；远程连接有认证及受保护网络。 |


## 阶段进度

- [x] 05 Downloader 解耦
- [ ] 06 恢复 Celery + Redis
- [ ] 07 Kurigram 生命周期
- [ ] 08 部署模式

## 阶段验收

逐项执行表中验收，记录命令、结果及未验证项。仅在全部必要验收通过后标记阶段完成；缺少凭据或环境时标记阻塞，不伪造通过。更新本文件及根 PLAN.md，汇报提交、风险和遗留问题。完成本阶段后停止，不自动进入下一阶段。

### 前置条件核查（2026-12-07）

- 基线 `ea9f803`，工作区干净。`PLAN.md` 指定依赖顺序为 01–04 → 05 → 06–07 → 08，且本阶段要求前置阶段已验收；Phase 1 的 04 仍未验收，因此 05–08 均未开始。
- 04 尚缺可验证的下载出口隔离、硬磁盘配额、作业总时限及完整日志脱敏验收，详见 Phase 1 记录及 `ARCHITECTURE.md`。本阶段没有不依赖该前置条件的任务。
- 已检查 `src/engine/base.py`、`src/engine/__init__.py` 和 `src/main.py`：下载流程仍直接使用 Telegram 对象，不能视为 05 已完成。未运行 Phase 2 验收；待 04 验收后按依赖顺序继续。

用户随后明确同意在 04 未验收的情况下继续 Phase 2；04 的未完成项和部署风险仍然保留。

### 05 验收记录

- 独立 `download.py` 定义 JSON 任务、下载结果及无 Telegram 对象的下载核心；generic/direct 适配器复用核心。JSON 往返、本地字节样本及临时目录清理通过，旧格式回退和下载回归通过。
