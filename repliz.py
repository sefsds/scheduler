from __future__ import annotations

from datetime import datetime

import requests

from helpers import get_basic_auth, get_response_items, normalize_account, require_value, Account


class ReplizClient:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        repliz_cfg = cfg["repliz"]
        self.base_url = require_value("repliz.baseUrl/base_url", repliz_cfg.get("baseUrl") or repliz_cfg.get("base_url")).rstrip("/")
        self.auth = get_basic_auth(cfg)
        self.session = requests.Session()
        self.session.headers.update(
            {
                "Authorization": f"Basic {self.auth}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            }
        )

    def test_connection(self) -> tuple[bool, str]:
        try:
            resp = self.session.get(f"{self.base_url}/public/account?page=1&limit=1", timeout=30)
            resp.raise_for_status()
            return True, "Connected"
        except Exception as exc:  # noqa: BLE001
            return False, str(exc)

    def get_accounts(self) -> list[Account]:
        urls = [
            f"{self.base_url}/public/account?page=1&limit=100",
            f"{self.base_url}/public/account?limit=100&page=1",
            f"{self.base_url}/public/account?page=1",
            f"{self.base_url}/public/account",
        ]
        accounts: list[Account] = []
        seen: set[str] = set()
        for url in urls:
            try:
                resp = self.session.get(url, timeout=60)
                resp.raise_for_status()
                items = get_response_items(resp.json())
                for item in items:
                    normalized = normalize_account(item)
                    if normalized and normalized.id not in seen:
                        seen.add(normalized.id)
                        accounts.append(normalized)
                if accounts:
                    break
            except Exception:
                continue
        if not accounts:
            raise RuntimeError("Tidak ada akun Repliz ditemukan.")
        return accounts

    def create_schedule(self, *, account_id: str, title: str, description: str, video_url: str, schedule_at: datetime) -> dict:
        payload = {
            "title": title,
            "description": description,
            "type": "video",
            "medias": [{"type": "video", "url": video_url}],
            "scheduleAt": schedule_at.astimezone().isoformat(),
            "accountId": account_id,
        }
        resp = self.session.post(f"{self.base_url}/public/schedule", json=payload, timeout=60)
        if not resp.ok:
            detail = resp.text.strip()
            raise RuntimeError(f"HTTP {resp.status_code} | Response: {detail}" if detail else f"HTTP {resp.status_code}")
        return resp.json() if resp.content else {"ok": True}
