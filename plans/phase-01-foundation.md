# Phase 1 — 基础整理

推荐阶段主模型：Terra Medium。

阅读根目录 AGENTS.md、PLAN.md、ARCHITECTURE.md；确认前置阶段已验收。按下表顺序自主完成整个阶段，无需逐项等待确认。任务模型仅为建议；当前环境不能切换模型时继续使用当前模型，不假装已切换。

| ID | 任务名称 | 推荐模型 | 优先级 | 要做什么 | 不要做什么 | 验收标准 |
|---|---|---|---|---|---|---|
| 01 | 依赖与工具链 | Luna | P1 | 检查现有锁文件；升级兼容的 Kurigram、yt-dlp 等依赖；PDM 迁移 uv，Black 迁移 Ruff；更新构建命令。 | 不换 Telegram SDK，不盲目升级所有主版本。 | uv sync --locked、ruff check、ruff format --check 通过；旧入口仍可导入。 |
| 02 | dotenv 配置 | Luna | P0 | 检查现有 dotenv 用法；统一配置入口，补 .env.example、.gitignore；本地 python-dotenv 加载，Compose env_file 注入；环境变量优先。校验角色所需配置。 | 不提交真实密钥；不在镜像中复制 .env；不破坏现有环境变量兼容性。 | 空配置给出明确错误；环境变量覆盖 .env；示例覆盖所有配置；git 检查无秘密文件。 |
| 03 | 修复已知缺陷 | Terra | P0 | 逐项复核 generic 格式回退、direct 重命名路径、krakenfiles xpath、Instagram 服务依赖、M3U8 禁用检查、多媒体缓存、临时文件清理及过时 CI 命令。 | 不重写所有 extractor；不假定旧审查结论必然仍成立。 | 每个缺陷有修复或不适用说明；用 mock/本地文件复现关键路径；异常后临时文件清理。 |
| 04 | 安全与资源限制 | Terra | P0 | 统一下载入口授权；限制 URL 协议、内网/metadata 访问及重定向；考虑 DNS 重绑定和 yt-dlp 子请求，配置网络出口隔离；设置超时、文件大小和磁盘限额；日志脱敏。 | 不增加复杂安全平台；不输出 token/cookie；不声称仅入口校验即可防止 SSRF。 | 未授权请求被拒；本地/私网及重定向测试被拦；超限中止；日志无秘密；记录出口隔离要求。 |


## 阶段进度

- [x] 01 依赖与工具链
- [x] 02 dotenv 配置
- [x] 03 修复已知缺陷
- [ ] 04 安全与资源限制

## 阶段验收

逐项执行表中验收，记录命令、结果及未验证项。仅在全部必要验收通过后标记阶段完成；缺少凭据或环境时标记阻塞，不伪造通过。更新本文件及根 PLAN.md，汇报提交、风险和遗留问题。完成本阶段后停止，不自动进入下一阶段。

### 01 验收记录

- Python 3.12：`uv sync --locked`、`ruff check`、`ruff format --check` 和 SQLite 文件配置下导入 `main` / `engine` 通过。Kurigram 2.2.28、yt-dlp 2026.12.6；`docker build -t ytdlbot-phase1-check .` 通过，镜像内以 SQLite 文件配置导入入口通过。Ruff 暂时忽略既存未使用及未定义名称等规则，避免扩大修复范围；后续应逐步清理。Python 3.14 的旧锁版本 Kurigram 导入失败，生产镜像使用 3.12。

### 02 验收记录

- 空环境导入入口提示缺少 APP_ID、APP_HASH、BOT_TOKEN、OWNER、DB_DSN；临时 `.env` 与环境变量覆盖测试通过。启用 VIP 时要求 PROVIDER_TOKEN。`git ls-files` 检查仅有 `.env.example`；Compose 已有 env_file。Docker 构建和真实凭据未验证。

### 03 验收记录

- `PYTHONPATH=src python -m unittest discover -s tests`：6 项通过，覆盖格式回退、重命名、Kraken 表单、M3U8、相册不错误缓存和异常清理。Instagram 入口改用 yt-dlp，移除对未部署服务的运行时依赖；相册暂不缓存。过时远程升级命令改为 Compose；真实 Instagram、Telegram 和远端部署未验证。

### 04 进行中：尚未验收

- 已统一四个入口授权；初始 URL 和直接下载重定向检查公共地址，限制直接流大小及 yt-dlp 文件大小、设置 socket 超时；暂停 aria2 路径。`PYTHONPATH=src python -m unittest discover -s tests`：9 项通过，含私网、重定向、未授权和流超限。
- 未完成：当前同一 Bot 进程既连接 Redis/数据库又运行下载器，Compose 尚无可验证的进程级网络出口隔离；DNS 重绑定、yt-dlp/FFmpeg 子请求仍可绕过应用检查。缺少硬磁盘配额和任务总时限，日志全面脱敏未验收。详见 ARCHITECTURE.md；不得将本项或 Phase 1 标记完成。
