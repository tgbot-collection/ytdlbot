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

## 阶段验收

逐项执行表中验收，记录命令、结果及未验证项。仅在全部必要验收通过后标记阶段完成；缺少凭据或环境时标记阻塞，不伪造通过。更新本文件及根 PLAN.md，汇报提交、风险和遗留问题。完成本阶段后停止，不自动进入下一阶段。
