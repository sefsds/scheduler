from __future__ import annotations

from pathlib import Path

from helpers import (
    MODE2_TIMES,
    MODE3_PRESETS,
    PreparedItem,
    add_failed_record,
    combine_date_time,
    get_video_files,
    info,
    invoke_with_retry,
    load_failed_log,
    parse_metadata_from_root,
    preview_detected_videos,
    preview_mode2,
    preview_mode3,
    prompt_yes_no,
    print_summary,
    save_failed_log,
    section,
    select_single_account,
)
from repliz import ReplizClient
from storage import StorageClient


def build_mode2_items(root: Path, accounts: list, schedule_date, title: str, description: str) -> list[PreparedItem]:
    video_files = get_video_files(root, 12, "Mode 2")
    account_mapping = [accounts[2], accounts[3], accounts[4], accounts[5]]
    items: list[PreparedItem] = []
    for account_idx, account in enumerate(account_mapping):
        chunk = video_files[account_idx * 3 : (account_idx + 1) * 3]
        for i, video in enumerate(chunk):
            schedule_at = combine_date_time(schedule_date, MODE2_TIMES[i])
            items.append(
                PreparedItem(
                    index=len(items) + 1,
                    video_path=video,
                    object_key=__import__("helpers").build_storage_object_key(video.stem, video, schedule_at),
                    title=title,
                    description=description,
                    schedule_at=schedule_at,
                    accounts=[account],
                )
            )
    return items


def build_mode3_items(root: Path, account, schedule_date, title: str, description: str, preset_key: str) -> tuple[str, list[PreparedItem]]:
    video_files = get_video_files(root, 12, "Mode 3")
    time_values = MODE3_PRESETS[preset_key]
    items: list[PreparedItem] = []
    for idx, video in enumerate(video_files):
        schedule_at = combine_date_time(schedule_date, time_values[idx])
        items.append(
            PreparedItem(
                index=idx + 1,
                video_path=video,
                object_key=__import__("helpers").build_storage_object_key(video.stem, video, schedule_at),
                title=title,
                description=description,
                schedule_at=schedule_at,
                accounts=[account],
            )
        )
    preset_name = "Mulai jam 08:00" if preset_key == "1" else "Mulai jam 09:00"
    return preset_name, items


def execute_items(*, items: list[PreparedItem], storage: StorageClient, repliz: ReplizClient, project_root: Path, force_reupload: bool) -> None:
    failed_log = load_failed_log(project_root)
    results: list[dict[str, str]] = []
    for idx, item in enumerate(items, start=1):
        print(f"\n[{idx}/{len(items)}] Processing {item.video_path.name}")
        ok, upload_out, upload_attempts, upload_error = invoke_with_retry(
            lambda: storage.get_or_upload_video_url(item.video_path, item.object_key, force_reupload=force_reupload),
            max_attempts=3,
            delay_seconds=3,
            action_label="Upload ke storage",
        )
        if not ok:
            account = item.accounts[0] if item.accounts else None
            add_failed_record(failed_log, stage="upload", item=item, account=account, error_message=upload_error or "Upload gagal", attempt_count=upload_attempts)
            results.append({"status": "FAILED", "video": item.video_path.name, "account": account.name if account else "-", "detail": upload_error or "Upload gagal"})
            save_failed_log(project_root, failed_log)
            continue
        video_url, _used_cache = upload_out
        for account in item.accounts:
            ok, sched_resp, sched_attempts, sched_error = invoke_with_retry(
                lambda account=account: repliz.create_schedule(
                    account_id=account.id,
                    title=item.title,
                    description=item.description,
                    video_url=video_url,
                    schedule_at=item.schedule_at,
                ),
                max_attempts=3,
                delay_seconds=3,
                action_label=f"Create schedule ke {account.name}",
            )
            if ok:
                detail = str((sched_resp or {}).get("message") or (sched_resp or {}).get("id") or "Schedule berhasil dibuat")
                results.append({"status": "SUCCESS", "video": item.video_path.name, "account": account.name, "detail": detail})
            else:
                add_failed_record(failed_log, stage="schedule", item=item, account=account, error_message=sched_error or "Schedule gagal", attempt_count=sched_attempts, video_url=video_url)
                results.append({"status": "FAILED", "video": item.video_path.name, "account": account.name, "detail": sched_error or "Schedule gagal"})
                save_failed_log(project_root, failed_log)
    if failed_log.get("items"):
        save_failed_log(project_root, failed_log)
    print_summary(results)


def run_mode2(*, cfg: dict, project_root: Path, storage: StorageClient, repliz: ReplizClient, accounts: list, schedule_date, force_reupload: bool) -> None:
    root = __import__("helpers").get_output_root(cfg, project_root)
    video_files = get_video_files(root, 12, "Mode 2")
    preview_detected_videos(video_files)
    title, description, txt_path = parse_metadata_from_root(root)
    if len(accounts) < 6:
        raise RuntimeError("Mode 2 membutuhkan minimal 6 akun Repliz.")
    section("Metadata TXT")
    info("Title", title)
    info("TXT Source", txt_path)
    items = build_mode2_items(root, accounts, schedule_date, title, description)
    preview_mode2(items)
    if not prompt_yes_no("Lanjut upload dan schedule? (y/n): "):
        print("Proses dibatalkan user.")
        return
    execute_items(items=items, storage=storage, repliz=repliz, project_root=project_root, force_reupload=force_reupload)


def run_mode3(*, cfg: dict, project_root: Path, storage: StorageClient, repliz: ReplizClient, accounts: list, schedule_date, preset_key: str, force_reupload: bool) -> None:
    root = __import__("helpers").get_output_root(cfg, project_root)
    video_files = get_video_files(root, 12, "Mode 3")
    preview_detected_videos(video_files)
    title, description, txt_path = parse_metadata_from_root(root)
    section("Metadata TXT")
    info("Title", title)
    info("TXT Source", txt_path)
    account = select_single_account(accounts)
    preset_name, items = build_mode3_items(root, account, schedule_date, title, description, preset_key)
    preview_mode3(account, preset_name, items)
    if not prompt_yes_no("Lanjut upload dan schedule? (y/n): "):
        print("Proses dibatalkan user.")
        return
    execute_items(items=items, storage=storage, repliz=repliz, project_root=project_root, force_reupload=force_reupload)
