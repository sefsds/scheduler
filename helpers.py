from __future__ import annotations

import base64
import hashlib
import json
import mimetypes
import os
import re
import sys
import time
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable, Iterable


VIDEO_EXTENSIONS = {".mp4", ".mov"}
PREFERRED_TXT_NAMES = ["post.txt", "caption.txt", "metadata.txt", "judul.txt"]
MODE2_TIMES = ["08:00", "11:00", "16:00"]
MODE3_PRESETS = {
    "1": [f"{hour:02d}:00" for hour in range(8, 20)],
    "2": [f"{hour:02d}:00" for hour in range(9, 21)],
}


@dataclass
class Account:
    id: str
    name: str
    platform: str
    raw: dict[str, Any] | None = None


@dataclass
class PreparedItem:
    index: int
    video_path: Path
    object_key: str
    title: str
    description: str
    schedule_at: datetime
    accounts: list[Account]


class ConfigError(Exception):
    pass


class UserAbort(Exception):
    pass


def section(title: str) -> None:
    print("\n" + "=" * 48)
    print(title.upper())
    print("=" * 48)


def info(label: str, value: Any) -> None:
    print(f"{label:<14}: {value}")


def require_value(name: str, value: Any) -> str:
    if value is None:
        raise ConfigError(f"{name} kosong")
    text = str(value).strip()
    if not text:
        raise ConfigError(f"{name} kosong")
    return text


def load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def save_json_atomic(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def load_config(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise ConfigError(f"config.json tidak ditemukan: {path}")
    try:
        cfg = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ConfigError(f"config.json tidak valid: {exc}") from exc

    _ = require_value("paths.outputRoot", cfg.get("paths", {}).get("outputRoot"))
    _ = require_value("repliz.baseUrl", cfg.get("repliz", {}).get("baseUrl") or cfg.get("repliz", {}).get("base_url"))
    _ = require_value("repliz.accessKey", cfg.get("repliz", {}).get("accessKey") or cfg.get("repliz", {}).get("access_key"))
    _ = require_value("repliz.secretKey", cfg.get("repliz", {}).get("secretKey") or cfg.get("repliz", {}).get("secret_key"))
    _ = require_value("idCloudHost.endpoint", cfg.get("idCloudHost", {}).get("endpoint"))
    _ = require_value("idCloudHost.accessKey", cfg.get("idCloudHost", {}).get("accessKey"))
    _ = require_value("idCloudHost.secretKey", cfg.get("idCloudHost", {}).get("secretKey"))
    _ = require_value("idCloudHost.bucket", cfg.get("idCloudHost", {}).get("bucket"))
    _ = require_value("idCloudHost.publicBaseUrl", cfg.get("idCloudHost", {}).get("publicBaseUrl"))
    return cfg


def get_output_root(cfg: dict[str, Any], project_root: Path) -> Path:
    raw = cfg["paths"]["outputRoot"]
    path = Path(os.path.expanduser(raw))
    if not path.is_absolute():
        path = (project_root / path).resolve()
    return path


def get_basic_auth(cfg: dict[str, Any]) -> str:
    access_key = require_value(
        "repliz.accessKey/access_key",
        cfg["repliz"].get("accessKey") or cfg["repliz"].get("access_key"),
    )
    secret_key = require_value(
        "repliz.secretKey/secret_key",
        cfg["repliz"].get("secretKey") or cfg["repliz"].get("secret_key"),
    )
    pair = f"{access_key}:{secret_key}".encode("utf-8")
    return base64.b64encode(pair).decode("ascii")


def normalize_account(account: dict[str, Any]) -> Account | None:
    account_id = next(
        (str(v).strip() for k in ["_id", "id", "accountId", "account_id", "uuid", "generatedId"] if (v := account.get(k))),
        None,
    )
    if not account_id:
        return None
    name = next(
        (str(v).strip() for k in ["name", "username", "accountName", "channelName", "title"] if (v := account.get(k))),
        "NoName",
    )
    platform = next(
        (str(v).strip() for k in ["platform", "socialType", "type", "provider"] if (v := account.get(k))),
        "-",
    )
    return Account(id=account_id, name=name or "NoName", platform=platform or "-", raw=account)


def get_response_items(resp: Any) -> list[dict[str, Any]]:
    if resp is None:
        return []
    if isinstance(resp, list):
        return [it for it in resp if isinstance(it, dict)]
    if not isinstance(resp, dict):
        return []
    candidates = [
        resp.get("docs"),
        resp.get("data"),
        resp.get("items"),
        resp.get("accounts"),
        resp.get("results"),
        (resp.get("data") or {}).get("docs") if isinstance(resp.get("data"), dict) else None,
        (resp.get("data") or {}).get("items") if isinstance(resp.get("data"), dict) else None,
        (resp.get("data") or {}).get("accounts") if isinstance(resp.get("data"), dict) else None,
    ]
    for candidate in candidates:
        if isinstance(candidate, list):
            return [it for it in candidate if isinstance(it, dict)]
    return []


def read_text_file_utf8_aware(path: Path) -> str:
    data = path.read_bytes()
    if not data:
        return ""
    for encoding in ["utf-8-sig", "utf-16", "utf-16-be", "utf-8", "cp1252"]:
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def parse_metadata_from_root(root: Path) -> tuple[str, str, Path]:
    txt_files = sorted([p for p in root.iterdir() if p.is_file() and p.suffix.lower() == ".txt"], key=lambda p: p.name.lower())
    if not txt_files:
        raise ValueError("Tidak ada file TXT di root output. Sediakan 1 file TXT untuk title dan description.")

    selected: Path | None = txt_files[0] if len(txt_files) == 1 else None
    if selected is None:
        for preferred in PREFERRED_TXT_NAMES:
            found = next((p for p in txt_files if p.name.lower() == preferred), None)
            if found is not None:
                selected = found
                break
    if selected is None:
        names = ", ".join(p.name for p in txt_files)
        raise ValueError(
            "Ditemukan lebih dari 1 file TXT di root output: "
            f"{names}. Sisakan satu file, atau gunakan nama prioritas: post.txt/caption.txt/metadata.txt/judul.txt"
        )

    raw = read_text_file_utf8_aware(selected).replace("\r\n", "\n")
    lines = raw.split("\n")
    title = ""
    description_lines: list[str] = []
    reading_description = False
    for line in lines:
        clean = line.rstrip()
        stripped = clean.strip()
        if not stripped and not reading_description:
            continue
        title_match = re.match(r"^(?i:title)\s*:\s*(.+)$", stripped)
        if title_match:
            title = title_match.group(1).strip()
            reading_description = False
            continue
        desc_match = re.match(r"^(?i:description|descript|desc)\s*:\s*(.*)$", stripped)
        if desc_match:
            description_lines = [desc_match.group(1).rstrip()] if desc_match.group(1).strip() else []
            reading_description = True
            continue
        if reading_description:
            description_lines.append(clean)

    description = "\n".join(line.rstrip() for line in description_lines).strip()
    if not title or not description:
        raise ValueError("Format TXT tidak valid. Gunakan format: Title : ... dan Description : ...")
    return title, description, selected


def naturalish_sort_key(path: Path) -> tuple[str, str]:
    return (path.name.lower(), path.name)


def get_video_files(root: Path, expected_count: int, mode_label: str) -> list[Path]:
    if not root.exists():
        raise FileNotFoundError(f"Folder output tidak ditemukan: {root}")
    if not root.is_dir():
        raise NotADirectoryError(f"Output root bukan folder: {root}")
    files = sorted(
        [p for p in root.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXTENSIONS],
        key=naturalish_sort_key,
    )
    if len(files) != expected_count:
        raise ValueError(f"{mode_label} membutuhkan tepat {expected_count} file video (.mp4/.mov) di root output, tetapi ditemukan {len(files)}.")
    return files


def convert_to_safe_storage_name(name: str) -> str:
    value = (name or "").strip()
    if not value:
        return "file"
    value = re.sub(r'[\\/:*?"<>|]', '-', value)
    value = re.sub(r"\s+", "-", value)
    value = re.sub(r"-+", "-", value)
    value = value.strip("-.")
    return value or "file"


def build_storage_object_key(folder_name: str, video_path: Path, schedule_at: datetime) -> str:
    month_folder = schedule_at.strftime("%m-%Y")
    safe_folder = convert_to_safe_storage_name(folder_name)
    safe_filename = convert_to_safe_storage_name(video_path.name)
    return f"{month_folder}/{safe_folder}-{safe_filename}"


def guess_content_type(path: Path) -> str:
    guessed, _ = mimetypes.guess_type(path.name)
    return guessed or "video/mp4"


def parse_schedule_date(text: str) -> date:
    try:
        return datetime.strptime(text.strip(), "%d/%m/%y").date()
    except ValueError as exc:
        raise ValueError("Format tanggal harus dd/MM/yy, contoh 24/04/26") from exc


def combine_date_time(day: date, hhmm: str) -> datetime:
    return datetime.strptime(f"{day.strftime('%d/%m/%y')} {hhmm}", "%d/%m/%y %H:%M")


def prompt_choice(prompt: str, allowed: Iterable[str]) -> str:
    allowed_set = {str(x) for x in allowed}
    while True:
        value = input(prompt).strip()
        if value in allowed_set:
            return value
        print(f"Pilihan tidak valid. Gunakan salah satu: {', '.join(sorted(allowed_set))}")


def prompt_yes_no(prompt: str, default_no: bool = True) -> bool:
    raw = input(prompt).strip().lower()
    if not raw:
        return False if default_no else True
    return raw in {"y", "yes"}


def prompt_date(prompt: str) -> date:
    while True:
        value = input(prompt).strip()
        try:
            return parse_schedule_date(value)
        except ValueError as exc:
            print(exc)


def invoke_with_retry(func: Callable[[], Any], *, max_attempts: int = 3, delay_seconds: int = 3, action_label: str = "Operation") -> tuple[bool, Any, int, str | None]:
    last_error: str | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            return True, func(), attempt, None
        except Exception as exc:  # noqa: BLE001
            last_error = str(exc)
            print(f"{action_label} gagal (attempt {attempt}/{max_attempts}): {last_error}")
            if attempt < max_attempts:
                time.sleep(delay_seconds)
    return False, None, max_attempts, last_error


def cache_key(file_path: Path, object_key: str) -> str:
    hasher = hashlib.sha256()
    with file_path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            hasher.update(chunk)
    return f"{object_key.lower()}|{hasher.hexdigest().upper()}"


def load_upload_cache(project_root: Path) -> dict[str, str]:
    data = load_json(project_root / "upload_cache.json", {})
    return data if isinstance(data, dict) else {}


def save_upload_cache(project_root: Path, cache: dict[str, str]) -> None:
    save_json_atomic(project_root / "upload_cache.json", cache)


def load_failed_log(project_root: Path) -> dict[str, Any]:
    default = {"version": 1, "updatedAt": None, "items": []}
    data = load_json(project_root / "failed.json", default)
    if not isinstance(data, dict):
        return default
    if not isinstance(data.get("items"), list):
        data["items"] = []
    return data


def add_failed_record(
    failed_log: dict[str, Any],
    *,
    stage: str,
    item: PreparedItem,
    account: Account | None,
    error_message: str,
    attempt_count: int = 1,
    video_url: str = "",
) -> None:
    failed_log.setdefault("items", []).append(
        {
            "id": str(uuid.uuid4()),
            "createdAt": datetime.now().astimezone().isoformat(),
            "updatedAt": datetime.now().astimezone().isoformat(),
            "status": "OPEN",
            "stage": stage,
            "retryable": True,
            "attemptCount": attempt_count,
            "folderName": item.video_path.stem,
            "folderPath": str(item.video_path.parent),
            "videoPath": str(item.video_path),
            "objectKey": item.object_key,
            "title": item.title,
            "description": item.description,
            "scheduleAt": item.schedule_at.astimezone().isoformat(),
            "accountId": account.id if account else "",
            "accountName": account.name if account else "",
            "platform": account.platform if account else "",
            "videoUrl": video_url,
            "selectedAccounts": [{"id": a.id, "name": a.name, "platform": a.platform} for a in item.accounts],
            "lastError": error_message,
            "lastErrorAt": datetime.now().astimezone().isoformat(),
            "resolvedAt": None,
            "resolvedNote": None,
        }
    )
    failed_log["updatedAt"] = datetime.now().astimezone().isoformat()


def save_failed_log(project_root: Path, failed_log: dict[str, Any]) -> None:
    failed_log["updatedAt"] = datetime.now().astimezone().isoformat()
    save_json_atomic(project_root / "failed.json", failed_log)


def print_accounts(accounts: list[Account]) -> None:
    section("Daftar akun Repliz")
    for index, account in enumerate(accounts, start=1):
        print(f"{index}. {account.name} ({account.platform.upper()})")


def select_single_account(accounts: list[Account]) -> Account:
    print_accounts(accounts)
    while True:
        raw = input("Pilih akun: ").strip()
        try:
            idx = int(raw)
            if 1 <= idx <= len(accounts):
                return accounts[idx - 1]
        except ValueError:
            pass
        print("Pilihan akun tidak valid.")




def preview_detected_videos(files: list[Path]) -> None:
    section("Video ditemukan")
    for idx, path in enumerate(files, start=1):
        print(f"{idx}. {path.name}")

def preview_mode2(items: list[PreparedItem]) -> None:
    section("Preview Mode 2")
    print(f"Tanggal : {items[0].schedule_at.strftime('%d/%m/%y')}" if items else "Tanggal : -")
    print()
    grouped: dict[str, list[PreparedItem]] = {}
    for item in items:
        account = item.accounts[0]
        key = f"{account.name} ({account.platform.upper()})"
        grouped.setdefault(key, []).append(item)
    for key, group in grouped.items():
        print(f"[{key}]")
        for item in group:
            print(f"{item.schedule_at.strftime('%H:%M')} -> {item.video_path.name}")
        print()


def preview_mode3(account: Account, preset_name: str, items: list[PreparedItem]) -> None:
    section("Preview Mode 3")
    print(f"Akun   : {account.name} ({account.platform.upper()})")
    print(f"Tanggal: {items[0].schedule_at.strftime('%d/%m/%y')}" if items else "Tanggal: -")
    print(f"Preset : {preset_name}")
    for item in items:
        print(f"{item.schedule_at.strftime('%H:%M')} -> {item.video_path.name}")


def print_summary(results: list[dict[str, str]]) -> None:
    section("Final Summary")
    success = [r for r in results if r["status"] == "SUCCESS"]
    failed = [r for r in results if r["status"] == "FAILED"]
    print(f"Success : {len(success)}")
    print(f"Failed  : {len(failed)}")
    if failed:
        print("\nFailed items:")
        for row in failed:
            print(f"- {row['video']} -> {row['account']} -> {row['detail']}")
