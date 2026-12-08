from __future__ import annotations

from typing import Any, Literal

import httpx

from muse.domains.common import ConflictDomainError, ValidationDomainError, new_id, utc_now_iso
from muse.infrastructure.db.repositories import AuditRepository, SettingsRepository
from muse.infrastructure.db.sqlite_conn import SqliteDatabase
from muse.infrastructure.secrets.secret_store import SecretStoreService
from muse.logging_utils import GLOBAL_REDACTOR

NotificationChannelType = Literal["webhook", "telegram"]
ALLOWED_NOTIFICATION_EVENTS: tuple[str, ...] = (
    "script_review_ready",
    "final_review_ready",
    "publish_completed",
    "publish_unknown_alert",
    "job_failed",
)

DEFAULT_NOTIFICATION_CONFIG: dict[str, Any] = {
    "enabled": False,
    "channel_type": "webhook",
    "telegram_chat_id": "",
    "events": list(ALLOWED_NOTIFICATION_EVENTS),
}


class NotificationService:
    """Implements SPEC_13 (OP-01): Non-blocking Webhook & Telegram Bot alerts with write-only secret redaction."""

    def __init__(
        self,
        *,
        db: SqliteDatabase,
        settings_repo: SettingsRepository,
        secret_store: SecretStoreService,
        audit_repo: AuditRepository,
        timeout_seconds: float = 5.0,
        http_transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.db = db
        self.settings_repo = settings_repo
        self.secret_store = secret_store
        self.audit_repo = audit_repo
        self.timeout_seconds = timeout_seconds
        self.http_transport = http_transport

    def get_settings_public(self) -> dict[str, Any]:
        raw, _ = self.settings_repo.get_setting("notification_config")
        cfg = {**DEFAULT_NOTIFICATION_CONFIG, **(raw or {})}
        st = self.secret_store.get_status("notify")
        return {
            "enabled": bool(cfg["enabled"]),
            "channel_type": cfg["channel_type"],
            "telegram_chat_id": str(cfg.get("telegram_chat_id") or ""),
            "events": list(cfg.get("events") or []),
            "secret_configured": st.configured,
            "secret_source": st.source,
            "secret_writable": st.writable,
        }

    def update_settings(
        self,
        *,
        enabled: bool,
        channel_type: NotificationChannelType,
        telegram_chat_id: str = "",
        events: list[str] | None = None,
        actor_id: str = "local_operator",
        correlation_id: str = "system",
    ) -> dict[str, Any]:
        clean_events = [e for e in (events if events is not None else list(ALLOWED_NOTIFICATION_EVENTS)) if e in ALLOWED_NOTIFICATION_EVENTS]
        if channel_type == "telegram" and enabled and not telegram_chat_id.strip():
            raise ValidationDomainError(
                "missing_telegram_chat_id",
                "telegram_chat_id is required when enabling Telegram Bot notifications.",
            )
        new_cfg = {
            "enabled": bool(enabled),
            "channel_type": channel_type,
            "telegram_chat_id": telegram_chat_id.strip()[:120],
            "events": clean_events,
        }
        self.settings_repo.upsert_setting(
            key="notification_config",
            value=new_cfg,
            expected_version=None,
            actor_id=actor_id,
            correlation_id=correlation_id,
            audit_action="notification_settings_updated",
        )
        return self.get_settings_public()

    def send_test_notification(self) -> dict[str, Any]:
        cfg = self.get_settings_public()
        if not cfg["secret_configured"]:
            raise ConflictDomainError(
                "notification_secret_missing",
                "Configure the 'notify' secret (Webhook URL or Telegram Bot Token) before sending a test alert.",
            )
        return self._deliver_sync(
            channel_type=cfg["channel_type"],
            telegram_chat_id=cfg["telegram_chat_id"],
            event_kind="test_ping",
            entity_id="operations",
            summary="[Muse AI] Kiểm tra kết nối cảnh báo vận hành thành công.",
        )

    def notify_milestone_safe(
        self,
        *,
        event_kind: str,
        entity_id: str,
        summary: str,
    ) -> None:
        """Called by WorkerEngine; NEVER raises exceptions so background jobs cannot fail on webhook errors (AC-S13-02)."""
        try:
            cfg = self.get_settings_public()
            if not cfg["enabled"] or not cfg["secret_configured"]:
                return
            if event_kind not in cfg["events"]:
                return
            self._deliver_sync(
                channel_type=cfg["channel_type"],
                telegram_chat_id=cfg["telegram_chat_id"],
                event_kind=event_kind,
                entity_id=entity_id,
                summary=summary,
            )
        except Exception:
            # Strict non-blocking guarantee for WorkerEngine
            return

    def list_deliveries(self, *, limit: int = 30) -> list[dict[str, Any]]:
        with self.db.read_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM notification_deliveries ORDER BY created_at DESC LIMIT ?",
                (max(1, min(limit, 100)),),
            ).fetchall()
            return [
                {
                    "id": r["id"],
                    "event_kind": r["event_kind"],
                    "channel_type": r["channel_type"],
                    "status": r["status"],
                    "entity_id": r["entity_id"],
                    "summary": r["summary"],
                    "error_message": r["error_message"],
                    "created_at": r["created_at"],
                }
                for r in rows
            ]

    def _deliver_sync(
        self,
        *,
        channel_type: NotificationChannelType,
        telegram_chat_id: str,
        event_kind: str,
        entity_id: str,
        summary: str,
    ) -> dict[str, Any]:
        secret_val = self.secret_store.get_secret("notify") or ""
        GLOBAL_REDACTOR.register(secret_val)

        delivery_id = new_id("ntf")
        now = utc_now_iso()
        status = "sent"
        err_msg: str | None = None

        try:
            with httpx.Client(timeout=self.timeout_seconds, transport=self.http_transport) as client:
                if channel_type == "telegram":
                    url = f"https://api.telegram.org/bot{secret_val}/sendMessage"
                    resp = client.post(
                        url,
                        json={
                            "chat_id": telegram_chat_id,
                            "text": f"{summary}\n(event={event_kind}, ref={entity_id})",
                        },
                    )
                else:
                    if not secret_val.startswith(("http://", "https://")):
                        raise ValueError("Webhook secret must be an http(s) URL.")
                    resp = client.post(
                        secret_val,
                        json={
                            "event": event_kind,
                            "entity_id": entity_id,
                            "summary": summary,
                            "timestamp": now,
                        },
                    )
                if resp.status_code >= 400:
                    status = "failed"
                    err_msg = f"Remote endpoint returned HTTP {resp.status_code}"
        except Exception as exc:
            status = "failed"
            err_msg = GLOBAL_REDACTOR.scrub_text(f"{type(exc).__name__}: {exc}")[:240]

        with self.db.write_tx() as conn:
            conn.execute(
                """
                INSERT INTO notification_deliveries
                    (id, event_kind, channel_type, status, entity_id, summary, error_message, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (delivery_id, event_kind, channel_type, status, entity_id, summary[:300], err_msg, now),
            )

        return {
            "id": delivery_id,
            "event_kind": event_kind,
            "channel_type": channel_type,
            "status": status,
            "entity_id": entity_id,
            "summary": summary[:300],
            "error_message": err_msg,
            "created_at": now,
        }
