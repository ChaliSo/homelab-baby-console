# wechat-ha-baby-bridge

家庭 HomeLab 的受限消息桥接：Baby Buddy 是正式记录源，Home Assistant
负责自动化和实时状态；Agent 只处理复杂问答，绝不位于通知或记录主链路。

## 架构

```text
Aqara / 米家按钮 → Home Assistant ──固定 webhook──→ Bridge ──受控写入──→ Baby Buddy
                                                             │ 写入成功后
                                                             └──固定模板──→ 选定消息渠道

iLink / Telegram / 飞书私聊 → Bridge ─┬─绑定、固定查询、简单记录（不经过 Agent）
                                      └─复杂问题 → 最小化聚合上下文 → agent-runner
                                                   → 官方 Antigravity CLI
```

## 现有职责

- `apps/weixin_ha_bridge`：Synology 上的边界服务。生产配置完整时装配单一消息渠道
  （iLink、Telegram 或飞书）、Baby Buddy HTTP client、HA 固定 webhook、确定性路由、
  SQLite 幂等与通知投递状态。见 [消息渠道选择与绑定](docs/message-channels.md)。
- `apps/agent_runner`：Mac mini 上仅接受 Bridge 内部 bearer token 的受限问答服务。
  它没有 Baby Buddy、HA 或 NAS 访问凭据。
- `packages/common`：请求 ID 与统一错误响应。
- `deploy/docker`：Bridge 容器、持久化 SQLite、Alembic migration 和 healthcheck。

## 开发

需要 Python 3.12 与 [uv](https://docs.astral.sh/uv)。默认是开发模式，使用显式 Fake
外部适配器，不会联网、扫码、登录或发送真实微信消息。

```bash
cp .env.example .env
make install
make lint
make typecheck
make test
make run-bridge  # 先运行 Alembic migration
make run-agent
```

生产部署需要设置 `BRIDGE_RUNTIME_MODE=production` 和 `BRIDGE_MESSAGE_CHANNEL`，并通过
私有 secrets 文件提供所选消息渠道、Baby Buddy、HA webhook 与（如启用）agent-runner
的独立 token。容器启动先执行
`alembic upgrade head`；SQLite 路径必须保持为
`sqlite:////var/lib/weixin-ha-bridge/bridge.db`。

## 安全边界

- 渠道用户默认拒绝，必须在 allowlist 中且主动发送“绑定”才会成为可用 caregiver。
- iLink `context_token` 仅加密落盘，文件权限为 0600；日志不应包含 token、Cookie 或 Authorization。
- Baby Buddy 写入的 idempotency key 持久化在 SQLite；写入失败绝不回复“已记录”。
- 通知先保存 pending 投递状态，发送成功后才标记 `sent`；失败可用相同 request_id 重试。
- Bridge 只读 HA 白名单实体，第一版没有任何 HA service-call API。
- Baby Buddy 发布不可变路由 revision；Bridge 只读拉取并缓存 last-known-good，
  控制面没有 Shell 或 HA service-call 执行通道。
- Agent 只接收问题相关的最小聚合，不持有外部系统 token，也不保存完整家庭健康对话。
- Agent 故障或 circuit open 只影响复杂问答；HA → Baby Buddy → 微信，以及固定查询/记录均继续工作。

## 当前限制与下一步

- 所选消息渠道仍需人工创建/登录和真实账号验收；Bridge 不会自动扫码、创建 bot 或发送测试消息。
- Baby Buddy 的生产 endpoint/schema 必须在目标实例升级后重新运行契约测试。
- Agent 的 macOS 用户、launchd sandbox 和官方 CLI 登录仍须按
  [agent-runner setup](docs/agent-runner-setup.md) 手工完成。
- 进入真实家庭 UAT 前，按 [family UAT plan](docs/family-uat-plan.md) 执行并保存脱敏证据。
