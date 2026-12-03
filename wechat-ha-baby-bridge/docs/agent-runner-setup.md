# agent-runner（Mac mini）部署

## 隔离用户与权限

以管理员身份一次性执行：

```sh
sudo sysadminctl -addUser babyagent -password "USE_A_LONG_RANDOM_PASSWORD"
sudo mkdir -p /Users/babyagent/agent-sandbox /Users/babyagent/agent-home /Users/babyagent/bridge-state
sudo chown -R babyagent:staff /Users/babyagent/agent-sandbox /Users/babyagent/agent-home /Users/babyagent/bridge-state
sudo chmod 700 /Users/babyagent/agent-sandbox /Users/babyagent/agent-home /Users/babyagent/bridge-state
```

- 以 `babyagent` 运行服务；不要将其加入管理员组、Docker 组或 NAS 挂载权限组。
- runner 源码可由管理员拥有并设为只读；`.env` 为 `babyagent` 所有、`chmod 600`。
- `AGENT_ANTIGRAVITY_WORKSPACE` 与 `AGENT_AGENT_HOME` 均指向上述空的、权限为 `700` 的目录；不要使用家庭文件、仓库或 NAS 路径。运行时会强制将子进程 `HOME` 设为 `AGENT_AGENT_HOME`。

## 官方 CLI 登录与验收

1. 以 `babyagent` 登录 Mac 的本地会话。
2. 按 [官方安装文档](https://antigravity.google/docs/cli-install) 安装官方 CLI；本机验收命令为 `agy --version` 与 `agy --help`。
3. 按 CLI 的官方交互流程登录；不要从第三方工具复制 token，也不要把登录凭据写入 `.env`。
4. 在空工作目录手动运行一次已核验的受限非交互方式：`agy --print --sandbox --print-timeout 45s "仅回复：验收成功"`。
5. 配置随机 `AGENT_BRIDGE_INTERNAL_TOKEN`，并从 Bridge 私网调用 `/ask`。
6. 验证超时、配额错误、CLI 不可用分别返回明确错误码；不把 question/context 写入日志。

## launchd 示例

保存为 `/Library/LaunchDaemons/com.homelab.agent-runner.plist`，路径与用户组需按实际项目调整：

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.homelab.agent-runner</string>
  <key>UserName</key><string>babyagent</string>
  <key>WorkingDirectory</key><string>/opt/wechat-ha-baby-bridge</string>
  <key>ProgramArguments</key><array><string>/opt/wechat-ha-baby-bridge/.venv/bin/uvicorn</string><string>agent_runner.main:app</string><string>--app-dir</string><string>apps/agent_runner/src</string><string>--host</string><string>127.0.0.1</string><string>--port</string><string>8081</string></array>
  <key>EnvironmentVariables</key><dict><key>PATH</key><string>/usr/local/bin:/usr/bin:/bin</string><key>LANG</key><string>en_US.UTF-8</string></dict>
  <key>KeepAlive</key><true/><key>RunAtLoad</key><true/>
  <key>StandardOutPath</key><string>/Users/babyagent/bridge-state/agent-runner.out.log</string>
  <key>StandardErrorPath</key><string>/Users/babyagent/bridge-state/agent-runner.err.log</string>
</dict></plist>
```

Load only after review: `sudo launchctl bootstrap system /Library/LaunchDaemons/com.homelab.agent-runner.plist`.

## 已确认与待确认

本机已核验官方 `agy` 1.1.7 的 `--help`：`--print/-p`、`--sandbox` 与 `--print-timeout` 可用；实现仅使用这些已确认参数。[官方 Codelab](https://codelabs.developers.google.com/antigravity-cli-hands-on)

官方公开资料尚未确认一个可安全固定的联网开关，因此 `allow_web_search=true` 明确拒绝，直到用已安装版本的 `agy --help` 复核。
