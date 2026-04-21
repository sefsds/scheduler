from __future__ import annotations

from pathlib import Path

from helpers import get_output_root, load_config, print_accounts, prompt_choice, prompt_date, prompt_yes_no, section
from repliz import ReplizClient
from scheduler import run_mode2, run_mode3
from storage import StorageClient


def main() -> None:
    project_root = Path(__file__).resolve().parent
    config_path = project_root / "config.json"
    cfg = load_config(config_path)
    output_root = get_output_root(cfg, project_root)

    repliz = ReplizClient(cfg)
    storage = StorageClient(cfg, project_root)

    section("Repliz Video Scheduler")
    print(f"Project root : {project_root}")
    print(f"Output root  : {output_root}")

    repliz_ok, repliz_detail = repliz.test_connection()
    storage_ok, storage_detail = storage.test_connection()
    print(f"Repliz   : {'OK' if repliz_ok else 'FAIL'} - {repliz_detail}")
    print(f"Storage  : {'OK' if storage_ok else 'FAIL'} - {storage_detail}")
    if not repliz_ok or not storage_ok:
        raise SystemExit("Koneksi gagal. Periksa config lalu coba lagi.")

    accounts = repliz.get_accounts()
    print_accounts(accounts)

    while True:
        section("Menu Utama")
        print("(2) Mode 2 - 12 video / 4 akun / 3 per akun")
        print("(3) Mode 3 - 12 video / 1 akun / interval")
        print("(0) Exit")
        choice = prompt_choice("Pilih mode: ", ["0", "2", "3"])
        if choice == "0":
            print("Bye.")
            return

        force_reupload = prompt_yes_no("Paksa upload ulang semua video? (y/n, default n): ")
        schedule_date = prompt_date("Masukkan tanggal (dd/MM/yy): ")

        if choice == "2":
            run_mode2(
                cfg=cfg,
                project_root=project_root,
                storage=storage,
                repliz=repliz,
                accounts=accounts,
                schedule_date=schedule_date,
                force_reupload=force_reupload,
            )
        elif choice == "3":
            section("Pilih preset interval")
            print("(1) Mulai jam 08:00 -> 08:00 s.d. 19:00")
            print("(2) Mulai jam 09:00 -> 09:00 s.d. 20:00")
            preset = prompt_choice("Pilih preset: ", ["1", "2"])
            run_mode3(
                cfg=cfg,
                project_root=project_root,
                storage=storage,
                repliz=repliz,
                accounts=accounts,
                schedule_date=schedule_date,
                preset_key=preset,
                force_reupload=force_reupload,
            )

        again = prompt_yes_no("Jalankan lagi? (y/n, default n): ")
        if not again:
            print("Selesai.")
            return


if __name__ == "__main__":
    main()
