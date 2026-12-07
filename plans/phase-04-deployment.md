# Phase 4 — 构建与部署

推荐阶段主模型：Terra Medium。

阅读根目录 AGENTS.md、PLAN.md、ARCHITECTURE.md；确认前置阶段已验收。按下表顺序自主完成整个阶段，无需逐项等待确认。任务模型仅为建议；当前环境不能切换模型时继续使用当前模型，不假装已切换。

| ID | 任务名称 | 推荐模型 | 优先级 | 要做什么 | 不要做什么 | 验收标准 |
|---|---|---|---|---|---|---|
| 13 | Docker 与 CI | Terra | P0 | 更新 Dockerfile、Compose、GitHub Actions；uv 锁定依赖；保留 FFmpeg、aria2、Deno；构建 amd64/arm64；修复旧 Makefile 引用。 | 不引入额外 CI 平台；不把密钥写进镜像层。 | Compose config 通过；双架构构建成功；镜像角色入口可启动；发布标签规则明确。 |
| 14 | 健康检查 | Terra | P0 | Bot 检查进程及必要连接状态；Worker 检查自身消费能力/心跳；设置合理启动宽限期和超时。 | 不把 YouTube 可用性作为健康条件；不引入监控平台。 | 正常实例 healthy；模拟 Redis 断线或进程失效可检测；检查不产生高频外部请求。 |
| 15 | Flower | Luna | P1 | 恢复可选 Flower Compose profile，查看任务、队列和 Worker；配置认证，限制访问。 | 不默认公网暴露；不开发自定义 Dashboard。 | 启动 profile 后能看到测试任务及 Worker；未授权访问被拒；敏感任务参数不展示或已脱敏。 |


## 阶段进度

- [ ] 13 Docker 与 CI
- [ ] 14 健康检查
- [ ] 15 Flower

## 阶段验收

逐项执行表中验收，记录命令、结果及未验证项。仅在全部必要验收通过后标记阶段完成；缺少凭据或环境时标记阻塞，不伪造通过。更新本文件及根 PLAN.md，汇报提交、风险和遗留问题。完成本阶段后停止，不自动进入下一阶段。
