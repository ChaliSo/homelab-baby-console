from weixin_ha_bridge.domain.ports import WeChatAdapter


class FakeWeChatAdapter(WeChatAdapter):
    """Test-only in-memory delivery sink; it never contacts WeChat."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str]] = []

    async def send_text(self, recipient_id: str, text: str, *, request_id: str) -> None:
        self.sent.append((recipient_id, text, request_id))
