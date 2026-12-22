"""Portable Google Drive folder uploader for VM & local runs.

Supports two zero-vendor-lock backends automatically:
  1. ``rclone`` (recommended on headless Linux/Windows VMs: ``rclone config`` once -> remote ``gdrive:``)
  2. ``google-api-python-client`` (OAuth ``credentials.json`` / ``token.json`` or ``GOOGLE_APPLICATION_CREDENTIALS``)

Usage:
  python scripts/upload_gdrive.py --source "<bundle_dir>" --drive-folder "<Target Drive Folder>" [--dry-run]
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys


def _collect_files(source_dir: Path) -> list[Path]:
    return sorted(p for p in source_dir.rglob("*") if p.is_file())


def _upload_via_rclone(source_dir: Path, drive_folder: str, remote: str, dry_run: bool) -> dict:
    rclone = shutil.which("rclone")
    if not rclone:
        raise FileNotFoundError("rclone not found on PATH")
    clean_folder = drive_folder.strip().strip("/")
    dest = f"{remote.rstrip(':')}:{clean_folder}/{source_dir.name}"
    cmd = [rclone, "copy", str(source_dir), dest, "--create-empty-src-dirs", "--progress"]
    if dry_run:
        cmd.append("--dry-run")
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"rclone upload failed (exit {res.returncode}): {res.stderr[-1200:]}")
    return {
        "backend": "rclone",
        "dry_run": dry_run,
        "source": str(source_dir),
        "destination": dest,
        "file_count": len(_collect_files(source_dir)),
    }


def _upload_via_google_api(source_dir: Path, drive_folder: str, dry_run: bool) -> dict:
    try:
        from googleapiclient.discovery import build
        from googleapiclient.http import MediaFileUpload
    except ImportError as exc:
        raise RuntimeError(
            "Neither `rclone` nor `google-api-python-client` is installed. "
            "Install rclone (`rclone config` with remote `gdrive`) OR `pip install google-api-python-client google-auth-oauthlib`, "
            "or use the Antigravity Google Drive plugin."
        ) from exc

    creds = None
    sa_path = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
    if sa_path and Path(sa_path).is_file():
        from google.oauth2 import service_account

        creds = service_account.Credentials.from_service_account_file(
            sa_path, scopes=["https://www.googleapis.com/auth/drive.file"]
        )
    else:
        token_path = Path(os.environ.get("GDRIVE_TOKEN_PATH", Path.home() / ".config" / "studio_v3" / "gdrive_token.json"))
        if token_path.is_file():
            from google.oauth2.credentials import Credentials

            creds = Credentials.from_authorized_user_file(
                str(token_path), scopes=["https://www.googleapis.com/auth/drive.file"]
            )
    if creds is None:
        raise RuntimeError(
            "Google Drive credentials not found. Set GOOGLE_APPLICATION_CREDENTIALS or GDRIVE_TOKEN_PATH, "
            "or install & configure `rclone` (remote `gdrive`)."
        )

    files = _collect_files(source_dir)
    if dry_run:
        return {
            "backend": "google-api-python-client",
            "dry_run": True,
            "source": str(source_dir),
            "destination": f"Google Drive/{drive_folder.strip('/')}/{source_dir.name}",
            "file_count": len(files),
        }

    service = build("drive", "v3", credentials=creds)

    def ensure_folder(name: str, parent_id: str | None = None) -> str:
        safe_name = name.replace("'", "\\'")
        q = f"mimeType='application/vnd.google-apps.folder' and name='{safe_name}' and trashed=false"
        if parent_id:
            q += f" and '{parent_id}' in parents"
        found = service.files().list(q=q, spaces="drive", fields="files(id, name)", pageSize=5).execute().get("files", [])
        if found:
            return str(found[0]["id"])
        meta: dict = {"name": name, "mimeType": "application/vnd.google-apps.folder"}
        if parent_id:
            meta["parents"] = [parent_id]
        created = service.files().create(body=meta, fields="id").execute()
        return str(created["id"])

    parent = None
    for part in [p for p in drive_folder.strip().split("/") if p.strip()]:
        parent = ensure_folder(part.strip(), parent)
    bundle_folder_id = ensure_folder(source_dir.name, parent)

    folder_cache: dict[Path, str] = {source_dir: bundle_folder_id}
    uploaded: list[str] = []
    for fpath in files:
        rel_parent = fpath.parent
        chain: list[Path] = []
        cur = rel_parent
        while cur not in folder_cache and cur != source_dir:
            chain.append(cur)
            cur = cur.parent
        for sub in reversed(chain):
            folder_cache[sub] = ensure_folder(sub.name, folder_cache[sub.parent])
        media = MediaFileUpload(str(fpath), resumable=True)
        service.files().create(
            body={"name": fpath.name, "parents": [folder_cache[rel_parent]]},
            media_body=media,
            fields="id",
        ).execute()
        uploaded.append(str(fpath.relative_to(source_dir)))

    return {
        "backend": "google-api-python-client",
        "dry_run": False,
        "source": str(source_dir),
        "destination": f"Google Drive/{drive_folder.strip('/')}/{source_dir.name}",
        "bundle_folder_id": bundle_folder_id,
        "file_count": len(uploaded),
        "files": uploaded,
    }


def upload_bundle_to_gdrive(
    source_dir: Path,
    drive_folder: str,
    *,
    remote: str = "gdrive",
    dry_run: bool = False,
) -> dict:
    src = Path(source_dir).resolve()
    if not src.is_dir():
        raise FileNotFoundError(f"Bundle directory not found: {src}")
    if not drive_folder or not drive_folder.strip():
        raise ValueError("drive_folder must be non-empty")
    if shutil.which("rclone"):
        return _upload_via_rclone(src, drive_folder, remote=remote, dry_run=dry_run)
    return _upload_via_google_api(src, drive_folder, dry_run=dry_run)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True, help="Approved local bundle folder to upload")
    parser.add_argument("--drive-folder", required=True, help="Target Google Drive folder name/path")
    parser.add_argument("--remote", default=os.environ.get("GDRIVE_RCLONE_REMOTE", "gdrive"), help="rclone remote name (default: gdrive)")
    parser.add_argument("--dry-run", action="store_true", help="Validate files and destination without uploading")
    args = parser.parse_args()
    result = upload_bundle_to_gdrive(args.source, args.drive_folder, remote=args.remote, dry_run=args.dry_run)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
