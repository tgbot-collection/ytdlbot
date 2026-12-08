# 目标架构

```mermaid
flowchart TD
    U[Telegram 用户] --> B[Bot / Kurigram]
    B --> R[Redis / Celery]
    R --> W1[Worker A]
    R --> W2[Worker B]
    W1 --> U
    W2 --> U
    B --> D[SQLAlchemy / DB]
    W1 --> D
    W2 --> D
    F[Flower 可选] --> R
```

Bot 负责接收、授权、缓存查询、任务提交。Worker 独立 MTProto Session，负责下载、处理和直接上传；媒体不经 Bot 节点中转。Redis 用于队列及缓存；SQLite 负责 Bot 用户设置；任务持久状态尚待 Phase 3。远程节点共享 Redis，Worker 从任务载荷获得用户设置，不共享 SQLite 文件，使用认证与受保护网络。

任务载荷使用 JSON，包含任务 ID、目标 chat/message ID、URL、格式及必要选项；不传 Client/Message 对象或明文凭证。任务状态建议 queued/running/uploading/succeeded/failed/uncertain；具体字段在实现时确认。

任务状态以 `ytdl:task:<id>` JSON 保存在 Bot 与所有 Worker 共用的 Redis（`TASK_REDIS_URL`，默认 `CACHE_REDIS_URL`）；不得使用节点各自的 SQLite。认领使用 Redis 事务，仅 queued 可进入 running。上传前写 uploading，异常写 uncertain，返回后记录 Telegram 消息 ID；非 queued 状态不自动重放。进程崩溃时 running 或 uploading 可能长期停留，必须先核对 Worker 和目标聊天再人工处理；不可直接重排。发布失败也可能已经入队，应先核对任务和聊天。默认无自动重试。单机 Compose 启用 Redis AOF、每次同步和 noeviction；远程 Redis 必须提供同等持久性、不可淘汰及访问保护，持久存储故障或回滚仍会破坏此保证。状态没有自动过期，运维需要在确认任务已结束后管理存储容量。

Worker 用 `WORKER_QUEUES` 声明消费队列，Bot 用 `QUEUE_DIRECT`、`QUEUE_GENERIC`、`QUEUE_SPECIAL` 指定路由；默认均为 downloads。共享 Redis 中每个 Worker 的队列心跳 30 秒过期，每 10 秒刷新；无心跳时拒绝提交并提示。心跳只代表进程能访问状态 Redis，不证明 Worker 与 broker 或 Telegram 连通。

Celery 使用晚确认和 7200 秒 visibility timeout；应用层自动重试上限为零，不进行退避或自动重发。任一任务达到 `TASK_MAX_SECONDS`（默认 3600，须小于 7200），看门狗都会终止整个 Worker 进程，交由进程管理器重启。同一进程中其他执行中的任务也会中断，下载器子进程可能仍在运行；04 的完整作业总时限仍待验收。通过 `python -m task_state <任务ID>` 查询共享状态；运行或上传状态超过看门狗时限加 60 秒时显示 uncertain，但不修改或重排记录。Bot 排队时显示任务 ID。排队或状态存储故障也可能使交付结果不确定，需检查聊天和共享状态后人工处理。

Worker 默认使用 Celery `threads` 池，`WORKER_CONCURRENCY` 默认 2。每个进程仍只持有一个 Kurigram Client 和持久 Session。Client 在独立线程的 asyncio 循环中启动和关闭；任务线程经 Kurigram 的同步接口提交 Telegram 操作。Worker 正常退出时先等待任务线程完成，再关闭 Client 并释放 Session 的锁。上传与数据库提交无法组成原子事务，必须明确不确定交付的处理策略。

单机和分布式使用同一镜像、不同角色入口；Flower 可选。配置由 dotenv/环境变量提供，示例文件不含真实秘密。

## 下载出口隔离要求（Phase 1 待验收）

URL 和重定向的应用层校验不能约束 DNS 重绑定、yt-dlp/FFmpeg 的子请求或其他下载器的连接。部署时必须在下载进程实际连接的网络出口强制阻止 loopback、私网、链路本地及云 metadata（IPv4 和 IPv6），并阻止经过代理或 DNS 重绑定绕过；同时只允许 Bot 所需的受控数据库、Redis 和 Telegram 连接。当前 Compose 将 Bot、下载器、数据库和 Redis 混在一起，尚未提供可验证的进程级出口隔离，不能视为已满足此要求。下载临时目录还需要实际的文件系统配额和作业总时限；请求超时和进度回调不提供这些保证。部署前应完成并测试这些约束。

## 功能精简（2026-12-07）

按用户要求改用 SQLite，移除支付、额度、aria2/rclone 以及 M3U8、临时目录、浏览器 cookie、PO Token 配置开关。M3U8 由通用下载器处理；临时文件使用系统目录。旧支付/额度表列仅保留历史数据，不再参与业务。此变更不代表 Phase 1 的 04 或 Phase 2 的 08 完成验收。


## 自用数据库结构（2026-12-07）

新部署使用 `chat_settings` 按聊天 ID 保存画质与发送方式，Bot 启动时运行 Alembic 迁移。旧表不删除也不迁移；新设置从默认值开始。Redis 任务状态及缓存不变。

## Worker 持久化 Session（任务 07 更新）

Worker 使用本机 `worker-sessions` 命名卷；`WORKER_SESSION_ID=auto` 在卷中认领独立 slot，每个 slot 含独立 Kurigram Session，运行期间持有文件锁。容器重启或重建后认领空闲 slot 并复用磁盘会话；slot 不依赖容器 hostname。也可指定唯一 ID，重复占用时拒绝启动。仅支持本地 Linux/macOS 文件系统，禁止网络文件系统或跨主机复制复用会话。远程 Worker 各自保留本地卷。旧内存 Session 无法迁出，首次启用仍需登录；现有限流结束前不执行真实登录验收。Bot Session 本次不改动。

## 启动入口修订（2026-12-08）

`src/main.py` 包含启动控制和 Bot 消息处理，使用 `--mode bot|worker`，MODE 环境变量可替代 CLI，默认 bot；ROLE 仅作历史环境配置回退。无 bot.py/role.py，无手动 Session 名称参数。Bot 客户端名为 bot；Worker 客户端名为 worker，并通过独占 slot 目录隔离同名文件。启动 Worker 不创建 Bot 客户端。本节覆盖此前入口及名称描述，持久化卷和文件锁设计不变。

## 跨用户缓存（任务 18，2026-12-08）

同一个 Bot 的用户共享 Redis 媒体缓存，默认所有用户具有相同资源访问权限。v4-shared 缓存键由规范化 URL（保留 query）、画质、发送方式及 AUDIO_FORMAT 生成，不包含聊天或用户 ID；旧缓存不迁移、不删除。同键请求沿用 Redis 锁去重，命中后向当前聊天重发 file_id，引用失效则重新下载。不同 Bot 应使用独立缓存 Redis 数据库。缓存不新增 TTL，同 URL 内容变化可能仍返回已缓存文件。

## Personal usage（任务 19，2026-12-08）

`/usage` 使用英文输出，按发起用户（群聊中也使用用户 ID）统计今日、本周、本月、本年及累计的成功请求数、媒体文件数和交付字节数，并显示累计缓存命中次数、首次记录交付日期。按 UTC+8 自然周期计算，每周从周一开始；一次相册请求算一次，缓存命中也计入交付总量，失败或未确认交付不计入。无历史回填。

Worker 在 Telegram 返回媒体消息后，提取各媒体的 `file_size`，通过 Redis 事务同时更新任务的消息 ID 和 `ytdl:usage:pending` hash 中的待落库事件。缓存失效回退后仅统计实际成功的交付。Bot 每 5 秒将事件写入本机 SQLite `download_usage` 表（Alembic 增量迁移），提交后删除 Redis 事件；以 task_id 主键去重，重复消费和提交后未确认都不会重复累计。Worker 不打开 Bot 数据库，不共享 SQLite 文件。Redis 故障时保留已有待落库记录并重试；Bot 停机期间由 Redis 暂存，仍依赖现有持久化及不淘汰要求。SQLite 应随 Bot 数据卷一起备份。

统计以确认交付为准，随后缓存写入或进度提示失败不会撤销已确认交付的统计；Telegram 已交付、Worker 尚未成功写入 Redis 时崩溃仍可能漏计，不声称与 Telegram 交付组成原子事务。缺少媒体大小或响应不确定时不猜测数据、不自动重传。统计展示从 SQLite 读取，存在数秒延迟。`/stats` 原有系统统计不变。

## Bot command menu（任务 20，2026-12-08）

`main.py` 在 Bot 成功登录后、进入 idle 前，通过当前 Kurigram Client 的 `set_bot_commands` 同步英文默认菜单；命令包括 start/help/settings/usage/direct/spdl/ytdl/stats/ping/about。每次 Bot 启动覆盖默认 scope、默认 language_code 的菜单，无需手动在 BotFather 设置。Worker 不执行同步。失败只记录异常类型、不阻止 Bot 服务，下次启动重新同步。已有特定聊天或语言的专属菜单仍按 Telegram 优先级覆盖默认菜单，不自动清除这些自定义配置。

## Demo quota（任务 21，2026-12-08）

`DEMO_MODE=true` 启用 `DAILY_DOWNLOAD_LIMIT`（默认 3），false 时跳过额度 Redis 操作。与个人 usage 独立，按发起用户及 UTC 日期统计非缓存成功交付，相册一次；缓存命中免费，失效回退收费。在 TrackedClient 的非缓存上传前，通过共享任务 Redis 的 Lua 脚本原子检查成功数 + 在途预占，再预占；确认交付结算，明确 Telegram 拒绝释放。下载阶段失败尚未预占。Redis TIME 决定 UTC 日界，成功数跨日归零，在途预占跨日保留，成功计入交付确认日。额度已满仍可命中缓存，但未命中请求可能先下载再被拒绝上传。

网络超时、Worker 崩溃或 Redis 结算失败保留预占，须核对聊天及任务状态后人工处理，禁止自动到期放行不确定交付。键为 `ytdl:demo:quota:<user_id>`，含 day/success/pending 和 task:<task_id>；无预占时于下个 UTC 零点过期，有预占时持久保留。所有 Worker 必须使用相同配置及共享、持久、不可淘汰的任务 Redis。不能保证 Telegram 与 Redis 的跨系统原子提交。
