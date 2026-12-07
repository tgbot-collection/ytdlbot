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

Bot 负责接收、授权、缓存查询、任务提交。Worker 独立 MTProto Session，负责下载、处理和直接上传；媒体不经 Bot 节点中转。Redis 用于队列及缓存；数据库负责持久任务状态和额度。远程节点共享必要的 Redis/数据库服务，使用认证与受保护网络。

任务载荷使用 JSON，包含任务 ID、目标 chat/message ID、URL、格式及必要选项；不传 Client/Message 对象或明文凭证。任务状态建议 queued/running/uploading/succeeded/failed/uncertain；具体字段在实现时确认。

Celery pool、事件循环、Session 生命周期和 peer 解析由任务 07 决定；不预设线程池可行。上传与数据库提交无法组成原子事务，必须明确不确定交付的处理策略。

单机和分布式使用同一镜像、不同角色入口；Flower 可选。配置由 dotenv/环境变量提供，示例文件不含真实秘密。
