# Phase 10B 自动化质量门禁

执行日期：2026-07-26。范围仅限测试、质量工具、迁移、部署配置与安全扫描问题；未增加业务功能。

## 结果总览

| # | 门禁 | 命令 | 退出码 | 结果 |
|---|---|---|---:|---|
| 1 | 锁定依赖 | `uv sync --frozen --all-groups` | 0 | Pass |
| 2 | 格式 | `uv run ruff format --check .` | 0 | Pass（68 files） |
| 3 | Lint | `uv run ruff check .` | 0 | Pass |
| 4 | 类型 | `uv run mypy` | 0 | Pass（57 source files） |
| 5 | 全量测试 | `uv run pytest -ra` | 0 | Pass（59 passed） |
| 6 | 覆盖率 | 四组 `pytest --cov=…` | 0 | Pass；见下表 |
| 7 | skip / xfail / deselected | `pytest -ra` 与 `rg` 扫描 | 0 | Pass；0 项 |
| 8 | 空库迁移 | `alembic upgrade head` | 0 | Pass（`0003_nullable_api_token`） |
| 9 | 回滚/再升级 | `downgrade -1`、`upgrade head` | 0 | Pass（`0002_delivery` → `0003_nullable_api_token`） |
| 10 | Bridge 镜像构建 | `docker build …Dockerfile.bridge…` | 0 | Pass |
| 11 | Agent 镜像构建 | `docker build …Dockerfile.agent-runner…` | 0 | Pass |
| 12 | 测试 Compose | `docker compose … up --build --detach` | 0 | Pass |
| 13 | health / ready | 容器 HTTP checks | 0 | Pass |
| 14 | 重启恢复 | `docker compose restart` 与状态检查 | 0 | Pass |
| 15 | 依赖漏洞扫描 | `uv run pip-audit --strict` | 0 | Pass（修复后 0 known vulnerabilities） |
| 16 | Secret 扫描 | `detect-secrets scan`（排除虚拟环境/缓存） | 0 | Pass（0 findings） |
| 17 | Docker/Compose 审查 | `docker compose … config` + 静态审查 | 0 | Pass（见下） |
| 18 | 日志敏感信息 | formatter 回归测试 + 临时受控日志 | 0 | Pass |

## 覆盖率

所有覆盖率命令都执行了全部 59 项测试，未跳过测试。

| 分类 | 覆盖率 | Statements | Missing |
|---|---:|---:|---:|
| domain | 96% | 195 | 8 |
| application | 75% | 497 | 125 |
| adapters / agent backends | 75% | 430 | 107 |
| API | 93% | 116 | 8 |

低覆盖率集中在真实 HTTP/CLI 失败分支与受控 Agent transport；未用 mock 替换真实实现，也未添加 skip 或降低门槛。

## 迁移证据

在独立的 `mktemp` SQLite 文件上执行：

```text
upgrade head       -> 0003_nullable_api_token (head)
downgrade -1      -> 0002_delivery
upgrade head       -> 0003_nullable_api_token (head)
```

最终表：`wechat_users`、`wechat_sessions`、`message_events`、`idempotency_keys`、
`audit_events`、`agent_requests`、`alembic_version`。

## Phase 10B 修复

- 新增并锁定 `pytest-cov`，提供分层覆盖率门禁。
- 新增并锁定 `detect-secrets` 与 `pip-audit`。
- 修复 Bridge 与 agent-runner 的 JSON 日志脱敏：支持 Python dict/JSON 形式的
  Authorization、token、Cookie、context_token 及 question/context 字段。
- 新增日志回归测试，确认敏感凭据与原始家庭输入不进入渲染日志。
- 新增 `.dockerignore`，排除 `.env`、secrets、SQLite、虚拟环境与本地状态。
- 两个 Dockerfile 改为创建并使用非 root 用户；测试 Compose 使用不含生产 secrets 的开发配置。

## Docker / Compose 审查

`docker compose -f deploy/docker/docker-compose.test.yml config` 成功渲染，验证：

- Bridge 与 agent-runner 都定义了 localhost 绑定端口和 HTTP healthcheck。
- Bridge SQLite 使用 named volume；测试配置不加载生产 `env_file` 或 secrets。
- Dockerfiles 使用 `uv sync --frozen --no-dev`，并包含非 root `USER`。
- `.dockerignore` 阻止本地凭据、数据库与状态文件进入构建上下文。

动态验证已完成：两张镜像均使用 `uv sync --frozen` 成功构建；测试 Compose 的两个
容器均为 `healthy`，Bridge `/health`、`/ready`、`/metrics` 与 agent-runner `/health`
均返回成功。容器实际 UID 均为 `10001`（非 root）。Bridge 重启后 `/ready` 恢复为
200，持久化 SQLite 仍含 `0003_nullable_api_token` migration。测试结束后已清理
`wechat-phase10b` 命名空间的容器、网络与两个测试 named volumes。

## Secret 与日志证据

- `detect-secrets`：使用 27 个插件扫描项目源文件，排除 `.venv` 和工具缓存后为 **0 findings**。
- 高风险 key/私钥正则扫描：0 匹配。
- 受控日志样本中，`qa-auth-secret`、`qa-context-secret`、`qa-cookie-secret` 与原始家庭输入均未出现；输出只含 `[REDACTED]`。
- 静态日志调用扫描仅发现两处 `application_error` 日志，内容为 request_id 与错误码，不包含请求 payload。

## 依赖漏洞修复

首次 `pip-audit --strict` 发现 7 条漏洞：`cryptography 45.0.7` 6 条、`pytest 8.4.2`
1 条。已将约束升级为 `cryptography>=48,<49` 与 `pytest>=9.0.3,<10`，锁定到
`cryptography 48.0.1`、`pytest 9.1.1`。升级后重新运行完整格式、lint、mypy、59 项
pytest 与 `pip-audit --strict`，全部通过，审计结果为 **No known vulnerabilities found**。

## 剩余问题与结论

**满足进入端到端测试的自动化质量门禁条件。**

仍需遵守 Phase 10A 中既有的真实环境人工验收边界：不得在端到端测试中使用生产宝宝
记录、真实微信收件人或真实家庭 secrets；iLink 登录、真实 Baby Buddy schema 与 HA
实体配置仍须按 UAT 计划在隔离测试账号/child 上验证。
