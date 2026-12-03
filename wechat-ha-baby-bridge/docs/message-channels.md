# 消息渠道选择与绑定

Bridge 的领域路由与渠道无关。`BRIDGE_MESSAGE_CHANNEL` 同一时刻只能选择
`ilink`、`telegram` 或 `feishu`；`fake` 仅用于本地测试。三个 adapter 都只把
私聊文本规范化后交给同一个 `InboundMessageService`，因此“今天奶量”“奶150”
等规则不会因渠道改变，也不会经过 Agent。

## 选择建议

| 渠道 | 入站方式 | 首次凭据 | NAS 暴露公网入口 | 当前实现边界 |
|---|---|---|---|---|
| iLink | 长轮询 | 微信扫码后加密保存 | 不需要 | 仅私聊文本；已有账号绑定可能需要先在原机器人侧解绑 |
| Telegram | 官方 Bot API `getUpdates` 长轮询 | BotFather bot token | 不需要 | 仅 private text；群聊、媒体和 webhook 被忽略 |
| 飞书 | v2 HTTPS 事件回调 | App ID、App Secret、Verification Token | 需要 HTTPS 回调 | 仅 `im.message.receive_v1` 的 p2p text；加密事件暂不支持 |

家庭 NAS 优先验证 Telegram，部署最简单且不需要反向代理。若家庭成员都在同一飞书
租户并愿意配置公网 HTTPS 回调，可再比较飞书。选择渠道前不要同时填写多套凭据。

## Telegram

1. 人工在 Telegram 的 BotFather 创建 bot 并取得 token。Bridge 不代替用户登录或创建 bot。
2. 私密 secrets 文件中设置：

   ```dotenv
   BRIDGE_MESSAGE_CHANNEL=telegram
   BRIDGE_TELEGRAM_BOT_TOKEN=<只放在NAS secrets文件>
   BRIDGE_TELEGRAM_STATE_PATH=/var/lib/weixin-ha-bridge/telegram-state.json
   ```

3. 启动后让候选用户向 bot 发一条消息，从受控调试流程取得其数字 user ID。将该 ID
   同时加入 `BRIDGE_ALLOWED_MESSAGE_USER_IDS` 和
   `BRIDGE_ALLOWED_MESSAGE_USER_ROLES`，然后重启 Bridge。
4. 用户主动发送“绑定”。未知 ID 只收到统一的未授权回复。

Telegram token 会出现在 Bot API 请求 URL 中，因此 transport 异常只映射为固定错误；
日志过滤器还会清洗 `api.telegram.org/bot...`。offset 文件不含 token，权限为 `0600`。

## 飞书

1. 在飞书开放平台人工创建企业自建应用并开启机器人能力。
2. 仅申请私聊收发所需权限，订阅 v2 `im.message.receive_v1`。
3. 将事件回调设为：

   ```text
   https://<受控域名>/api/channels/feishu/events
   ```

4. 私密 secrets 文件中设置：

   ```dotenv
   BRIDGE_MESSAGE_CHANNEL=feishu
   BRIDGE_FEISHU_APP_ID=<app-id>
   BRIDGE_FEISHU_APP_SECRET=<只放在NAS secrets文件>
   BRIDGE_FEISHU_VERIFICATION_TOKEN=<只放在NAS secrets文件>
   ```

5. 事件中的发送者 `open_id`（`ou_...`）是
   `BRIDGE_ALLOWED_MESSAGE_USER_IDS` 与角色映射使用的 ID。用户仍须主动发送“绑定”。

当前 adapter 明确拒绝带 `encrypt` 的事件。Verification Token 明文校验是供渠道比较的
最小接口，不应在公网直接作为最终生产配置；若最终选择飞书，进入正式绑定前必须二选一：
实现 Encrypt Key 解密与签名校验，或改用飞书官方长连接 SDK，并补充真实租户验收。

## 切换规则

- 只切换 `BRIDGE_MESSAGE_CHANNEL` 不会迁移用户身份。不同平台 ID 格式不同，必须重新建立
  allowlist、角色映射并由用户重新发送“绑定”。
- 切换前停止旧渠道容器，避免两个实例同时消费或回复。
- Baby Buddy、HA、Agent 与确定性路由配置不随渠道改变。
- 不要把 token、App Secret、Verification Token 或原始消息写进 Compose、Git 或日志。
