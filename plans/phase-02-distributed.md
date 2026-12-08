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
- [x] 06 恢复 Celery + Redis
- [x] 07 Kurigram 生命周期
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

### 06 验收记录

- Celery 5.6.3，JSON-only、downloads 队列、发布超时和明确错误，无 fakeredis 故障回退。使用本机 Redis 16399 端口及两个独立 solo Python 进程执行 10 个模拟任务，两进程均消费；发布 10 项耗时 0.05 秒。停止 Redis 后报 OperationalError，重启后提交成功。未使用真实媒体或 Telegram。
- `uv sync --locked`、`PYTHONPATH=src .venv/bin/python -m unittest discover -s tests`（13 项）、`ruff check .`、`ruff format --check .` 通过。任务早确认、无上传自动重试，崩溃丢任务及不确定交付策略见 README，持久可靠性留 Phase 3。

### 07 实现及待验收

- 每个 solo Worker 独立内存 Session、独立事件循环；进程入口初始化，warm shutdown 后 finally 关闭。下载前 get_chat 解析 peer，FloodWait 明确失败，不自动重复上传。生命周期 mock 验收通过。
- 缺少已确认的授权测试 chat ID，尚未执行两个 Worker 真实登录、发送文件、无 session 锁及连接退出检查，07 保持未验收。
- 当前沿用环境模型 Sol；基线 188f301，未切换模型。已知风险仍包括任务 04 未验收及本阶段真实 Telegram/部署验证缺口。

### 07 真实验收补充

- 用户授权 chat `260260121`；同一 Phase 2 镜像启动两个独立容器，分别 runtime.start → get_chat → send_document（本地文本）→ runtime.stop。两个进程均输出 UPLOAD_OK / CLOSED，退出码 0。均使用 in_memory Session，无共享 session 文件及锁冲突。未测试实际 FloodWait，分支采用明确失败且不重试上传。

### 08 实现及待验收

- 同镜像 `role.py` 支持 bot/worker；单机 Compose 含两个角色、认证 Redis/MySQL，未映射服务端口，保留已有数据目录；远程 Compose 仅启动 Worker。README 记录 VPN/private/TLS、旧数据库用户迁移及停止宽限期要求。
- `docker build -t ytdlbot-phase2-check .` 通过；`docker compose --env-file .env.example config --quiet` 和 `docker compose -f compose.worker.yml --env-file .env.example config --quiet` 通过；该镜像的两个独立容器已通过真实 Telegram Session 上传测试。
- 未对已有数据库启动完整 Compose（避免将验收写入用户数据），未提供远程受保护网络端点，未完成单机全服务及远程 Worker 启动验收，08 保持未验收。当前阶段只完成 05–07，不能标记 Phase 2 完成。

### 后续范围调整：SQLite 与功能精简

- 用户要求改用 SQLite 并移除支付/额度、aria2/rclone、M3U8 开关、临时目录、浏览器 cookie 和 PO Token 配置。Compose 移除 MySQL 服务，Bot 持久化 SQLite，远程 Worker 使用任务内的用户设置。旧数据库未迁移或删除，历史支付/额度表列保留。此变更覆盖前文 MySQL/额度相关部署说明，08 仍待完整部署验收。
- 13 项测试（含 SQLite 跨进程持久化）、Ruff、锁文件同步及两份 Compose 解析通过；未重新构建镜像或启动完整部署。

### 07 持久化 Session 修订（2026-12-07）

- 用户要求减少验收中重复登录；基线 `6f5fdd1`，沿用 Sol。Worker 改为独立磁盘 Session，Compose 使用本地持久卷和自动 slot 文件锁；可指定唯一 ID，重复占用拒绝启动。进程退出释放锁但保留会话，启动失败释放事件循环和会话锁。此修订覆盖前文内存 Session 设计，历史真实上传不能代替新版持久化登录验收。
- `PYTHONPATH=src uv run --locked python -m unittest discover -s tests`：35 项通过；Ruff check、format check（49 文件）、两份 Compose config 和 git diff --check 通过。使用真实 Kurigram 本地 SQLite storage 验证关闭重开、slot 隔离、跨进程重复 ID 拒绝、失败清理及 ID 校验；未发起 Telegram 连接。
- 真实授权重启复用、两个持久化 Worker 上传待限流结束后验收；不据此勾选其他阶段，04、08 风险保留。

### 07 线程池修订（2026-12-08）

- Worker 默认用 Celery `threads`，`WORKER_CONCURRENCY` 默认 2；每个进程复用一个持久化 Kurigram Session。每个任务的看门狗仍终止整个进程，超时时同一 Worker 的其他任务也会中断。
- 44 项本地测试通过。用本地 Redis 和真实 Celery Worker 验证两个任务并发处理，并用模拟 Telegram 调用验证进度回调、上传消息 ID、正常退出及会话锁释放。真实 Telegram 并发上传和部署待验收。
