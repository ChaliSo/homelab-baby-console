# Home Assistant Phase 3 设置

## 鉴权与边界

HA 通过 `X-Bridge-Webhook-Token` 调用 `POST /api/ha/events`。此密钥独立于 Bridge API Bearer token，并应只保存为 HA `secrets.yaml` 项。Bridge 对 HA 的唯一出站能力是 allowlist 内的 `GET /api/states/<entity_id>`；代码中没有 HA service-call API。

需要手动配置：

- `bridge_url`：Synology 上 Bridge 的 HTTPS URL。
- `bridge_ha_webhook_token`：随机高熵 webhook secret。
- `bridge_api_token`：用于 `/api/notify` 的 Bridge Bearer token。
- `baby_button_entity_id`：替换为实际 Aqara/米家按钮 entity_id。
- Bridge `.env` 的 `BRIDGE_HA_ALLOWED_ENTITY_IDS`：JSON 数组，例如 `["sensor.placeholder"]`。
- Bridge `.env` 的 `BRIDGE_ALLOWED_WECHAT_USER_ROLES`：JSON 角色映射，例如
  `{"admin@im.wechat":"admin","nanny@im.wechat":"caregiver"}`；每个 key 还必须在 allowlist 中。

## `secrets.yaml`

```yaml
bridge_url: "https://bridge.example.invalid"
bridge_ha_webhook_token: "REPLACE_WITH_RANDOM_SECRET"
bridge_api_token: "REPLACE_WITH_BRIDGE_API_TOKEN"
baby_button_entity_id: "event.REPLACE_WITH_REAL_BUTTON"
```

## `configuration.yaml` rest_command

```yaml
rest_command:
  bridge_ha_event:
    url: "{{ secrets.bridge_url }}/api/ha/events"
    method: POST
    headers:
      Content-Type: application/json
      X-Bridge-Webhook-Token: "{{ secrets.bridge_ha_webhook_token }}"
    payload: '{"event":"{{ event }}","request_id":"{{ request_id }}","data":{{ data | tojson }}}'
  bridge_notify:
    url: "{{ secrets.bridge_url }}/api/notify"
    method: POST
    headers:
      Content-Type: application/json
      Authorization: "Bearer {{ secrets.bridge_api_token }}"
    payload: '{"recipient":"{{ recipient }}","template":"{{ template }}","data":{{ data | tojson }},"request_id":"{{ request_id }}"}'
```

## 自动化示例

以下使用 `baby_button_entity_id` 占位符。按钮事件的实际触发器字段随集成而异，部署时应在 HA 开发者工具中替换为实测事件。

```yaml
automation:
  - alias: "育儿嫂按钮：单击开始睡眠"
    trigger: [{platform: state, entity_id: !secret baby_button_entity_id}]
    condition: "{{ trigger.to_state.attributes.event_type == 'single' }}"
    action:
      - service: rest_command.bridge_ha_event
        data: {event: sleep_started, request_id: "{{ context.id }}", data: {}}

  - alias: "育儿嫂按钮：双击记录湿尿片"
    trigger: [{platform: state, entity_id: !secret baby_button_entity_id}]
    condition: "{{ trigger.to_state.attributes.event_type == 'double' }}"
    action:
      - service: rest_command.bridge_ha_event
        data: {event: diaper_logged, request_id: "{{ context.id }}", data: {wet: "true", solid: "false"}}

  - alias: "喂奶结束后录入奶量"
    trigger: [{platform: event, event_type: baby_feeding_completed}]
    action:
      - service: rest_command.bridge_ha_event
        data: {event: feeding_completed, request_id: "{{ context.id }}", data: {amount_ml: "{{ trigger.event.data.amount_ml }}"}}

  - alias: "Baby Buddy 写入成功后通知"
    trigger: [{platform: event, event_type: bridge_babybuddy_write_succeeded}]
    action:
      - service: rest_command.bridge_notify
        data: {recipient: "REPLACE_WITH_RECIPIENT", template: "feeding_completed", request_id: "{{ context.id }}", data: {}}

  - alias: "Baby Buddy 写入失败后通知"
    trigger: [{platform: event, event_type: bridge_babybuddy_write_failed}]
    action:
      - service: rest_command.bridge_notify
        data: {recipient: "REPLACE_WITH_RECIPIENT", template: "write_failed", request_id: "{{ context.id }}", data: {}}
```

Bridge 现在会将上述固定事件映射为受控 Baby Buddy 写入；只有写入成功后，才会向
`BRIDGE_ADMIN_WECHAT_USER_ID` 发送对应的固定模板通知。HA 不应再自行调用
`bridge_notify` 来声明“已记录”，否则会绕开“写入成功后才通知”的安全顺序。

`diaper_logged` 必须包含字符串字段 `wet` 与 `solid`（`"true"` 或 `"false"`）；
`feeding_completed` 必须包含数值字符串 `amount_ml`。缺失或无效字段将收到 422，且不会写入。
