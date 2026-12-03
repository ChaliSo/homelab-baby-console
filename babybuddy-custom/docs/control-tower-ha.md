# Control Tower: NAS media and Home Assistant

The control tower stores `MemoryPhoto` records in the database and files under
`MEDIA_ROOT`. Files are never embedded in the database or image build.

For the test container, keep media on a separate NAS mount:

```text
/path/to/babybuddy-media:/data/media
```

Set these container variables outside Git:

```text
MEDIA_ROOT=/data/media
CONTROL_TOWER_API_TOKEN=<long-random-token>
CONTROL_TOWER_SLEEP_STALE_HOURS=16
CONTROL_TOWER_MEMORY_MAX_UPLOAD_BYTES=15728640
```

Home Assistant commands use the same service layer as the Dashboard. Store the
full Authorization value (`Bearer <token>`) under
`baby_buddy_control_tower_auth_header` in Home Assistant’s `secrets.yaml`.

```yaml
rest_command:
  baby_sleep_start:
    url: "http://babybuddy.example.test:8000/control-api/sleep/start/"
    method: POST
    headers:
      Authorization: !secret baby_buddy_control_tower_auth_header
      Content-Type: application/json
    payload: '{"baby_id": 1}'
  baby_sleep_stop:
    url: "http://babybuddy.example.test:8000/control-api/sleep/stop/"
    method: POST
    headers:
      Authorization: !secret baby_buddy_control_tower_auth_header
      Content-Type: application/json
    payload: '{"baby_id": 1}'
```

The Dashboard uses session-protected URLs and Django CSRF. The `/control-api/`
endpoints accept only a matching bearer token for HA. The private media fallback
route requires a logged-in Django user; a reverse proxy may replace it with an
equivalent authenticated LAN-only media rule later.
