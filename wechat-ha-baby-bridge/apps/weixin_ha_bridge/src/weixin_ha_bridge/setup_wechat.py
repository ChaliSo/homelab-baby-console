"""Operator-only iLink QR setup.

Run inside the Bridge container after its first start/migration.  The command
prints the QR image URL to the operator's terminal, waits for a deliberate
phone confirmation, then writes only encrypted credentials to the data volume.
"""

import argparse
import asyncio
from datetime import UTC, datetime
from pathlib import Path

import qrcode
from sqlalchemy import select

from weixin_ha_bridge.adapters.database import AuditEventRow, WeChatUserRow, make_session_factory
from weixin_ha_bridge.adapters.wechat_ilink import (
    EncryptedIlinkStateStore,
    IlinkCredentials,
    IlinkProtocolError,
    IlinkQrLogin,
)
from weixin_ha_bridge.config import Settings


async def connect(timeout_seconds: int) -> IlinkCredentials:
    settings = Settings()
    if settings.weixin_state_key is None:
        raise IlinkProtocolError("BRIDGE_WEIXIN_STATE_KEY is required for QR setup")
    store = EncryptedIlinkStateStore(
        Path(settings.weixin_state_path), settings.weixin_state_key.get_secret_value()
    )
    login = IlinkQrLogin(settings.weixin_base_url, settings.request_timeout_seconds)
    try:
        session = await login.start()
        print("请用微信扫描下面的二维码，并在手机上确认授权：", flush=True)
        code = qrcode.QRCode(border=1)
        code.add_data(session.qrcode_url)
        code.make(fit=True)
        code.print_ascii(invert=True)
        print("二维码图片备用链接：", flush=True)
        print(session.qrcode_url, flush=True)
        deadline = asyncio.get_running_loop().time() + timeout_seconds
        while asyncio.get_running_loop().time() < deadline:
            status, credentials, _ = await login.status(session)
            if credentials is not None:
                state = store.load()
                state.credentials = credentials
                store.save(state)
                factory = make_session_factory(settings.database_url)
                with factory.begin() as db:
                    user = db.scalar(
                        select(WeChatUserRow).where(
                            WeChatUserRow.wechat_id == credentials.scanned_user_id
                        )
                    )
                    if user is None:
                        db.add(
                            WeChatUserRow(
                                wechat_id=credentials.scanned_user_id,
                                role="admin",
                                api_token_hash=None,
                                is_allowed=True,
                            )
                        )
                    else:
                        user.is_allowed = True
                        user.role = "admin"
                    db.add(
                        AuditEventRow(
                            request_id="ilink-qr-setup",
                            actor_id=credentials.scanned_user_id,
                            action="ilink_qr_login",
                            details={"source": "local_operator"},
                            created_at=datetime.now(UTC),
                        )
                    )
                return credentials
            if status in {"expired", "verify_code_blocked"}:
                raise IlinkProtocolError(f"iLink QR login ended with status: {status}")
            await asyncio.sleep(1)
    finally:
        await login.aclose()
    raise IlinkProtocolError("iLink QR setup timed out")


def main() -> int:
    parser = argparse.ArgumentParser(description="Connect Bridge to WeChat iLink by QR code")
    parser.add_argument("--timeout-seconds", type=int, default=300)
    args = parser.parse_args()
    if args.timeout_seconds < 30 or args.timeout_seconds > 600:
        parser.error("--timeout-seconds must be between 30 and 600")
    try:
        credentials = asyncio.run(connect(args.timeout_seconds))
    except IlinkProtocolError as exc:
        print(f"iLink setup failed: {exc}")
        return 1
    print(f"iLink connected. Bot account: {credentials.account_id}")
    print("The scanning account is now an admin. Restart Bridge, then send: 绑定")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
