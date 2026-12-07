# Phase 5 — 收尾与发布

推荐阶段主模型：Terra Medium；最终审查建议 Sol。

阅读根目录 AGENTS.md、PLAN.md、ARCHITECTURE.md；确认前置阶段已验收。按下表顺序自主完成整个阶段，无需逐项等待确认。任务模型仅为建议；当前环境不能切换模型时继续使用当前模型，不假装已切换。

| ID | 任务名称 | 推荐模型 | 优先级 | 要做什么 | 不要做什么 | 验收标准 |
|---|---|---|---|---|---|---|
| 16 | 文档与迁移 | Luna | P1 | 更新 README、.env.example、单机/远程部署、升级及回滚说明；记录 YouTube 上游限制。 | 不承诺所有平台永久可用；不编写冗长运维手册。 | 按文档可启动测试环境；配置项与源码一致；迁移步骤可复现。 |
| 17 | 最终审查与发布 | Sol | P0 | 审查跨模块改动、任务状态、Session、权限、秘密泄漏和数据兼容性；用本地媒体或授权测试 URL 做端到端冒烟；准备 v2.0 release。 | 不做大规模测试矩阵；不要求 YouTube 下载成功；不未经确认推送或发布。 | Bot→Redis→Worker→Telegram 流程通过；两个 Worker 可运行；关键失败路径通过；记录未解决问题及发布候选提交。 |


## 阶段进度

- [ ] 16 文档与迁移
- [ ] 17 最终审查与发布

## 执行记录

- 16：已按当前源码更新 README 和 `.env.example`，说明单机、远程、升级回滚和上游限制；`docker compose --env-file .env.example config --quiet` 及远程配置检查通过，`UV_CACHE_DIR=/tmp/ytdl-uv PYTHONPATH=src uv run --locked python -m unittest discover -s tests` 29 项通过。尚未按文档实际启动 Telegram 角色，也没有 MySQL 到 SQLite 的自动迁移工具或可复现迁移验收，故未勾选。

- 17：审查基线 `f6edfb7`；当前模型沿用运行环境，未切换模型。`UV_CACHE_DIR=/tmp/ytdl-uv uv run --locked ruff check src tests` 通过；`UV_CACHE_DIR=/tmp/ytdl-uv uv run --locked python tests/celery_routing_probe.py` 使用本地 Redis 和两个独立 solo Celery 测试 Worker 分别消费对应队列，不能证明两个实际应用 Worker 已启动。上述 29 项测试覆盖重复认领、上传断线变 uncertain、Redis AOF 重启及看门狗；不能代替真实端到端。
- 审查：Worker 使用独立内存 Session，Bot 使用独立本地 Session；状态通过共享 Redis 认领和记录，不确定交付需人工核查。`AUTHORIZED_USER` 只检查下载处理器，其他命令及设置回调不受此检查约束；群组设置回调按聊天 ID 修改共享设置。日志仍有记录原始异常的路径（如 `engine/base.py`、`engine/helper.py`），完整脱敏未验收。已跟踪的敏感文件名检查仅发现示例配置，不能证明仓库历史、任意文件内容或日志不存在秘密。`create_all` 不迁移现有架构，MySQL 数据不自动导入 SQLite；项目版本仍为 1.0.0。
- 发布阻塞：尚未用本地媒体或授权资源完成真实 Bot→Redis→Worker→Telegram 冒烟，也未验证两个实际 Worker、部署健康、受保护网络和远程 Redis；04 的出口隔离、磁盘配额、完整总时限及日志脱敏仍未验收，08、13–15 亦未完成。没有已验收的 v2.0 发布候选提交，不发布、不推送、不打标签。任务 16、17 均保持未勾选。

## 阶段验收

逐项执行表中验收，记录命令、结果及未验证项。仅在全部必要验收通过后标记阶段完成；缺少凭据或环境时标记阻塞，不伪造通过。更新本文件及根 PLAN.md，汇报提交、风险和遗留问题。完成本阶段后停止，不自动进入下一阶段。
