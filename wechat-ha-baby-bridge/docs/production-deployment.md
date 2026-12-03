# Phase 8 生产部署与降级

使用 `deploy/docker/docker-compose.yml` 在 Synology Container Manager 部署 Bridge。创建 `deploy/docker/secrets/bridge.env`（权限 600），仅放置真实配置；目录已以只读方式挂入 `/run/secrets`，不得提交。

## 健康与回滚

- `/health`：进程存活；`/ready`：本地依赖就绪；`/metrics`：Prometheus 文本指标。
- SQLite 备份：`sh deploy/docker/backup-sqlite.sh /volume1/.../bridge.db /volume1/.../backups`；建议由 Synology Task Scheduler 每日运行，并将备份放在受限本地卷。
- 回滚：停止 Compose、保留 data volume 与当前数据库、恢复最近 `.sqlite` 备份、部署上一已验证镜像标签、启动后检查 `/ready` 与日志。

## 故障降级

- Agent circuit breaker 连续 3 次失败后打开 60 秒；自动通知与确定性简单命令不经过 Agent，继续运行。复杂问答固定回复：`复杂问答服务暂不可用，请稍后重试。`
- iLink poller 使用指数退避；首次进入不健康状态时会向
  `BRIDGE_ADMIN_WECHAT_USER_ID` 尝试投递一次 `write_failed` 固定模板。若微信链路本身
  断开，该投递只能 best-effort，恢复后必须检查日志与 pending 通知状态。
- JSON 日志按日轮转、保留 14 天；Authorization、token、Cookie、context_token 等字段必须过滤。不要记录家庭对话、Agent context 或 Baby Buddy 数据。

## 验收清单

1. secrets 文件不在 Git、权限为 600，容器只读挂载。
2. Compose healthcheck 与 `/health`、`/ready` 均成功。
3. 执行一次 SQLite `.backup` 并在隔离副本中打开验证。
4. 断开 Agent Runner，确认简单路由仍可用且复杂问答返回固定降级文本。
5. 模拟 iLink 暂态错误，确认重连退避与 admin 告警。
6. 检查日志轮转文件，确认无 token、context_token 或家庭内容。
