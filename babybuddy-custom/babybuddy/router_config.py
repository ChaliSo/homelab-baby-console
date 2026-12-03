import difflib
import hashlib
import json
from copy import deepcopy

from django.core.exceptions import ValidationError


SCHEMA_VERSION = 1
MATCH_TYPES = {"exact", "prefix", "contains"}
ROUTE_TARGETS = {
    "today_feedings",
    "latest_feeding",
    "latest_sleep",
    "next_feeding",
    "current_sleep",
    "today_sleep",
    "today_diapers",
    "today_status",
    "help",
    "record_feeding",
    "record_diaper",
    "start_sleep",
    "end_sleep",
    "record_temperature",
    "agent_question",
}
CHANNEL_KINDS = {"fake", "ilink", "telegram", "feishu"}
AGENT_PROVIDERS = {"disabled", "fake", "antigravity", "openclaw", "hermes"}


DEFAULT_ROUTER_PAYLOAD = {
    "schema_version": SCHEMA_VERSION,
    "routes": [
        {
            "name": "today-feedings",
            "match_type": "exact",
            "pattern": "今天奶量",
            "target": "today_feedings",
            "priority": 100,
            "enabled": True,
        },
        {
            "name": "today-feedings-short",
            "match_type": "exact",
            "pattern": "/奶量",
            "target": "today_feedings",
            "priority": 100,
            "enabled": True,
        },
        {
            "name": "today-feedings-english",
            "match_type": "exact",
            "pattern": "/milk",
            "target": "today_feedings",
            "priority": 100,
            "enabled": True,
        },
        {
            "name": "latest-feeding",
            "match_type": "exact",
            "pattern": "上次吃奶",
            "target": "latest_feeding",
            "priority": 100,
            "enabled": True,
        },
        {
            "name": "latest-feeding-short",
            "match_type": "exact",
            "pattern": "/上次",
            "target": "latest_feeding",
            "priority": 100,
            "enabled": True,
        },
        {
            "name": "latest-feeding-english",
            "match_type": "exact",
            "pattern": "/last",
            "target": "latest_feeding",
            "priority": 100,
            "enabled": True,
        },
        {
            "name": "latest-feeding-natural",
            "match_type": "prefix",
            "pattern": "上一次吃奶",
            "target": "latest_feeding",
            "priority": 100,
            "enabled": True,
        },
        {
            "name": "latest-sleep",
            "match_type": "exact",
            "pattern": "上次睡觉",
            "target": "latest_sleep",
            "priority": 100,
            "enabled": True,
        },
        {
            "name": "latest-sleep-natural",
            "match_type": "prefix",
            "pattern": "上一次睡觉",
            "target": "latest_sleep",
            "priority": 100,
            "enabled": True,
        },
        {
            "name": "latest-sleep-alt",
            "match_type": "prefix",
            "pattern": "上次睡眠",
            "target": "latest_sleep",
            "priority": 100,
            "enabled": True,
        },
        {
            "name": "next-feeding",
            "match_type": "prefix",
            "pattern": "还有多久吃奶",
            "target": "next_feeding",
            "priority": 100,
            "enabled": True,
        },
        {
            "name": "next-feeding-alt",
            "match_type": "prefix",
            "pattern": "还有多久喂奶",
            "target": "next_feeding",
            "priority": 100,
            "enabled": True,
        },
        {
            "name": "current-sleep",
            "match_type": "exact",
            "pattern": "宝宝睡了吗",
            "target": "current_sleep",
            "priority": 100,
            "enabled": True,
        },
        {
            "name": "today-sleep",
            "match_type": "exact",
            "pattern": "今天睡了多久",
            "target": "today_sleep",
            "priority": 100,
            "enabled": True,
        },
        {
            "name": "today-sleep-short",
            "match_type": "exact",
            "pattern": "/睡眠",
            "target": "today_sleep",
            "priority": 100,
            "enabled": True,
        },
        {
            "name": "today-sleep-english",
            "match_type": "exact",
            "pattern": "/sleep",
            "target": "today_sleep",
            "priority": 100,
            "enabled": True,
        },
        {
            "name": "today-diapers",
            "match_type": "exact",
            "pattern": "今天几次尿片",
            "target": "today_diapers",
            "priority": 100,
            "enabled": True,
        },
        {
            "name": "today-diapers-short",
            "match_type": "exact",
            "pattern": "/尿片",
            "target": "today_diapers",
            "priority": 100,
            "enabled": True,
        },
        {
            "name": "today-diapers-english",
            "match_type": "exact",
            "pattern": "/diapers",
            "target": "today_diapers",
            "priority": 100,
            "enabled": True,
        },
        {
            "name": "today-status",
            "match_type": "exact",
            "pattern": "/状态",
            "target": "today_status",
            "priority": 100,
            "enabled": True,
        },
        {
            "name": "today-status-english",
            "match_type": "exact",
            "pattern": "/status",
            "target": "today_status",
            "priority": 100,
            "enabled": True,
        },
        {
            "name": "help",
            "match_type": "exact",
            "pattern": "/帮助",
            "target": "help",
            "priority": 100,
            "enabled": True,
        },
        {
            "name": "help-english",
            "match_type": "exact",
            "pattern": "/help",
            "target": "help",
            "priority": 100,
            "enabled": True,
        },
        {
            "name": "record-feeding",
            "match_type": "prefix",
            "pattern": "奶",
            "target": "record_feeding",
            "priority": 90,
            "enabled": True,
        },
        {
            "name": "record-wet-diaper",
            "match_type": "exact",
            "pattern": "湿尿片",
            "target": "record_diaper",
            "priority": 90,
            "enabled": True,
        },
        {
            "name": "record-wet-diaper-short",
            "match_type": "exact",
            "pattern": "湿片",
            "target": "record_diaper",
            "priority": 90,
            "enabled": True,
        },
        {
            "name": "record-wet-diaper-natural",
            "match_type": "exact",
            "pattern": "尿湿了",
            "target": "record_diaper",
            "priority": 90,
            "enabled": True,
        },
        {
            "name": "record-solid-diaper",
            "match_type": "exact",
            "pattern": "便便",
            "target": "record_diaper",
            "priority": 90,
            "enabled": True,
        },
        {
            "name": "record-solid-diaper-natural",
            "match_type": "exact",
            "pattern": "便便了",
            "target": "record_diaper",
            "priority": 90,
            "enabled": True,
        },
        {
            "name": "record-mixed-diaper",
            "match_type": "exact",
            "pattern": "大小便",
            "target": "record_diaper",
            "priority": 90,
            "enabled": True,
        },
        {
            "name": "sleep-start",
            "match_type": "exact",
            "pattern": "睡了",
            "target": "start_sleep",
            "priority": 90,
            "enabled": True,
        },
        {
            "name": "sleep-end",
            "match_type": "exact",
            "pattern": "醒了",
            "target": "end_sleep",
            "priority": 90,
            "enabled": True,
        },
        {
            "name": "record-temperature",
            "match_type": "prefix",
            "pattern": "体温",
            "target": "record_temperature",
            "priority": 90,
            "enabled": True,
        },
        {
            "name": "agent-question",
            "match_type": "contains",
            "pattern": "为什么",
            "target": "agent_question",
            "priority": 10,
            "enabled": True,
        },
        {
            "name": "agent-question-help",
            "match_type": "contains",
            "pattern": "怎么办",
            "target": "agent_question",
            "priority": 10,
            "enabled": True,
        },
        {
            "name": "agent-question-why",
            "match_type": "contains",
            "pattern": "原因",
            "target": "agent_question",
            "priority": 10,
            "enabled": True,
        },
        {
            "name": "agent-question-suggestion",
            "match_type": "contains",
            "pattern": "建议",
            "target": "agent_question",
            "priority": 10,
            "enabled": True,
        },
        {
            "name": "agent-question-punctuation",
            "match_type": "contains",
            "pattern": "？",
            "target": "agent_question",
            "priority": 10,
            "enabled": True,
        },
        {
            "name": "agent-question-punctuation-english",
            "match_type": "contains",
            "pattern": "?",
            "target": "agent_question",
            "priority": 10,
            "enabled": True,
        },
    ],
    "channels": [{"name": "primary", "kind": "fake", "enabled": True}],
    "agents": [{"name": "default", "provider": "disabled", "enabled": False}],
}


def canonical_json(payload):
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def payload_checksum(payload):
    return hashlib.sha256(canonical_json(payload).encode()).hexdigest()


def _validate_keys(item, expected, label):
    unknown = set(item) - expected
    missing = expected - set(item)
    if unknown or missing:
        raise ValidationError(
            f"{label} fields do not match schema; missing={sorted(missing)}, unknown={sorted(unknown)}"
        )


def _validate_named_items(payload, key, expected):
    items = payload.get(key)
    if not isinstance(items, list):
        raise ValidationError(f"{key} must be a list")
    names = set()
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            raise ValidationError(f"{key}[{index}] must be an object")
        _validate_keys(item, expected, f"{key}[{index}]")
        name = item.get("name")
        if not isinstance(name, str) or not name.strip() or len(name) > 64:
            raise ValidationError(f"{key}[{index}].name must contain 1-64 characters")
        if name in names:
            raise ValidationError(f"duplicate {key} name: {name}")
        names.add(name)
        if type(item.get("enabled")) is not bool:
            raise ValidationError(f"{key}[{index}].enabled must be a boolean")
    return items


def validate_router_payload(payload):
    if not isinstance(payload, dict):
        raise ValidationError("router payload must be an object")
    _validate_keys(payload, {"schema_version", "routes", "channels", "agents"}, "payload")
    if payload["schema_version"] != SCHEMA_VERSION:
        raise ValidationError(f"schema_version must be {SCHEMA_VERSION}")

    routes = _validate_named_items(
        payload,
        "routes",
        {"name", "match_type", "pattern", "target", "priority", "enabled"},
    )
    conflicts = set()
    for index, route in enumerate(routes):
        match_type = route["match_type"]
        pattern = route["pattern"]
        target = route["target"]
        priority = route["priority"]
        if match_type not in MATCH_TYPES:
            raise ValidationError(f"routes[{index}].match_type is not supported")
        if not isinstance(pattern, str) or not pattern.strip() or len(pattern) > 128:
            raise ValidationError(f"routes[{index}].pattern must contain 1-128 characters")
        if target not in ROUTE_TARGETS:
            raise ValidationError(f"routes[{index}].target is not allowed")
        if type(priority) is not int or not 0 <= priority <= 1000:
            raise ValidationError(f"routes[{index}].priority must be an integer from 0 to 1000")
        if route["enabled"]:
            conflict_key = (match_type, pattern.strip().casefold(), priority)
            if conflict_key in conflicts:
                raise ValidationError(
                    f"conflicting enabled route: {match_type} {pattern!r} at priority {priority}"
                )
            conflicts.add(conflict_key)

    channels = _validate_named_items(
        payload, "channels", {"name", "kind", "enabled"}
    )
    for index, channel in enumerate(channels):
        if channel["kind"] not in CHANNEL_KINDS:
            raise ValidationError(f"channels[{index}].kind is not allowed")

    agents = _validate_named_items(
        payload, "agents", {"name", "provider", "enabled"}
    )
    for index, agent in enumerate(agents):
        if agent["provider"] not in AGENT_PROVIDERS:
            raise ValidationError(f"agents[{index}].provider is not allowed")
    return deepcopy(payload)


def simulate_router(payload, text):
    validate_router_payload(payload)
    compact = "".join(text.split()).casefold()
    candidates = sorted(
        (route for route in payload["routes"] if route["enabled"]),
        key=lambda route: (-route["priority"], route["name"]),
    )
    for route in candidates:
        pattern = "".join(route["pattern"].split()).casefold()
        matched = (
            compact == pattern
            if route["match_type"] == "exact"
            else compact.startswith(pattern)
            if route["match_type"] == "prefix"
            else pattern in compact
        )
        if matched:
            return {
                "matched": True,
                "route": route["name"],
                "target": route["target"],
                "priority": route["priority"],
            }
    return {"matched": False, "route": None, "target": None, "priority": None}


def payload_diff(old_payload, new_payload):
    old = json.dumps(old_payload or {}, ensure_ascii=False, sort_keys=True, indent=2).splitlines()
    new = json.dumps(new_payload or {}, ensure_ascii=False, sort_keys=True, indent=2).splitlines()
    return "\n".join(
        difflib.unified_diff(old, new, fromfile="published", tofile="draft", lineterm="")
    )
