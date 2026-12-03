# iLink 扫码连接

Bridge 不要求操作者手工填写 iLink token、bot ID 或微信用户 ID。首次部署先启动容器，让 Alembic 建立 SQLite 数据库；此时 `/ready` 为 `503` 是正常的，因为尚未连接微信。

在 NAS 上生成并仅保存一个状态加密密钥：

```sh
python3 -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'
```

将结果写入私密的 `deploy/docker/secrets/bridge.env`，并设置
`BRIDGE_MESSAGE_CHANNEL=ilink` 与 `BRIDGE_WEIXIN_STATE_KEY`。该文件必须为 `0600`，
并且 `BRIDGE_WEIXIN_STATE_PATH` 必须为
`/var/lib/weixin-ha-bridge/weixin-state.enc`，以便 Docker 卷跨重启保存加密状态。

启动后，在 NAS 的受控终端执行：

```sh
cd deploy/docker
docker compose exec weixin-ha-bridge \
  uv run --no-sync python -m weixin_ha_bridge.setup_wechat
```

命令会在 SSH 终端直接绘制可扫描二维码，并打印二维码图片 URL 作为备用。只在操作者本地浏览器打开该 URL 并用微信扫描、确认；不要复制 URL、二维码值或终端输出到聊天、工单、日志。确认后命令会把 iLink 颁发的凭据加密保存，并将扫码用户作为初始 `admin` 写入本地数据库。然后重启 Bridge：

```sh
docker compose restart weixin-ha-bridge
```

首次私聊 bot 时，扫码用户仍须主动发送 `绑定`。未知用户保持拒绝。扫码创建的是 iLink bot 身份，通常仅可靠支持私聊文本；不要将它视为可脚本化的普通个人微信号或群聊机器人。

如需撤销，先在 iLink/微信侧撤销会话，再停止 Bridge；不要在仍有效的会话中删除状态文件。轮换 `BRIDGE_WEIXIN_STATE_KEY` 前必须同时撤销并重新扫码登录。
