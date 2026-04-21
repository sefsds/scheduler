from __future__ import annotations

from pathlib import Path
from urllib.parse import urljoin

import boto3
import requests
from botocore.config import Config

from helpers import cache_key, guess_content_type, invoke_with_retry, load_upload_cache, require_value, save_upload_cache


class StorageClient:
    def __init__(self, cfg: dict, project_root: Path):
        self.cfg = cfg
        self.project_root = project_root
        storage_cfg = cfg["idCloudHost"]
        self.endpoint = require_value("idCloudHost.endpoint", storage_cfg.get("endpoint"))
        self.access_key = require_value("idCloudHost.accessKey", storage_cfg.get("accessKey"))
        self.secret_key = require_value("idCloudHost.secretKey", storage_cfg.get("secretKey"))
        self.bucket = require_value("idCloudHost.bucket", storage_cfg.get("bucket"))
        self.public_base_url = require_value("idCloudHost.publicBaseUrl", storage_cfg.get("publicBaseUrl"))
        self.client = boto3.client(
            "s3",
            endpoint_url=self.endpoint,
            aws_access_key_id=self.access_key,
            aws_secret_access_key=self.secret_key,
            config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
        )

    def test_connection(self) -> tuple[bool, str]:
        try:
            self.client.list_objects_v2(Bucket=self.bucket, MaxKeys=1)
            return True, "Connected (list allowed)"
        except Exception as exc:  # noqa: BLE001
            msg = str(exc)
            if any(token in msg for token in ["AccessDenied", "Forbidden", "403"]):
                return True, "Connected (upload-only / list denied)"
            return False, msg

    def public_url(self, object_key: str) -> str:
        base = self.public_base_url.rstrip("/") + "/"
        return urljoin(base, f"{self.bucket}/{object_key}")

    def is_public(self, url: str, timeout: int = 20) -> bool:
        try:
            resp = requests.head(url, timeout=timeout, allow_redirects=True)
            return 200 <= resp.status_code < 400
        except Exception:  # noqa: BLE001
            return False

    def upload_file(self, file_path: Path, object_key: str) -> str:
        content_type = guess_content_type(file_path)
        extra_args = {"ACL": "public-read", "ContentType": content_type}
        self.client.upload_file(str(file_path), self.bucket, object_key, ExtraArgs=extra_args)
        url = self.public_url(object_key)
        ok, _, _, err = invoke_with_retry(lambda: self._assert_public(url), max_attempts=5, delay_seconds=2, action_label="Verifikasi public URL")
        if not ok:
            raise RuntimeError(err or f"Upload sukses, tapi URL publik belum bisa diakses: {url}")
        return url

    def _assert_public(self, url: str) -> bool:
        if not self.is_public(url):
            raise RuntimeError(f"URL publik belum aktif: {url}")
        return True

    def get_or_upload_video_url(self, file_path: Path, object_key: str, *, force_reupload: bool = False) -> tuple[str, bool]:
        upload_cache = load_upload_cache(self.project_root)
        key = cache_key(file_path, object_key)
        if not force_reupload:
            cached_url = upload_cache.get(key)
            if cached_url and self.is_public(cached_url):
                print("Cache ditemukan. Skip upload ke storage, pakai URL lama.")
                return cached_url, True
        url = self.upload_file(file_path, object_key)
        upload_cache[key] = url
        save_upload_cache(self.project_root, upload_cache)
        print("Cache upload disimpan.")
        return url, False
