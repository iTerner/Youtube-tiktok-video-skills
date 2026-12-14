# Deliver the approved batch to Google Drive

1. Confirm all current revisions and their publishing copy have explicit approval. Confirm the requested Drive destination. Approval of one video does not approve the rest of the batch.
2. Prefer the connected Google Drive tools if they support uploading from the local workspace and verifying the uploaded files. Resolve an exact folder name or link. If multiple folders match, request the full path or link. If the named folder is missing, clarify whether to create it and where. Use one batch subfolder inside the destination, unless the user specifies direct placement.
3. Stage exactly the approved MP4, source TOML, preflight JSON, solver JSON, caption TXT and publishing JSON for each clip, plus the batch manifest. Exclude draft renders, old revisions, cache, temporary WAVs, credentials, and local-only debugging files. Upload no content to TikTok or YouTube as part of this workflow.
4. Verify destination membership, count and sizes or checksums. On retry, compare already uploaded files and upload only missing items. A name collision with different bytes needs a separate revision name or a decision from the user. Avoid overwriting, deleting or changing permissions.

For paired batches run `python scripts/batch.py /path/to/batch --pairs 3 --stage /path/to/new-approved-folder` from the skill folder with the actual pair count. Use a new staging directory. On failure, fix the issue and repeat any affected review before upload. Upload only the successfully staged folder. Expect 12 files per pair plus one manifest for the batch.

## Portable upload using rclone

If there is no suitable connector, use an already configured Google Drive remote on the current machine. Run `rclone listremotes` to see configured remote names. Resolve the destination by a confirmed full remote path. If the user supplies only a folder name, use `rclone lsjson <remote>: --dirs-only --recursive` to look for an exact, unique match within the configured Drive root, or use a dedicated remote already scoped to the supplied folder. Ask for the full path or Drive link if the name is ambiguous. Do not inspect or share unrelated data in the response.

The host needs rclone and an authorized connection to the user's Drive. For a headless VM use the official [rclone Google Drive setup](https://rclone.org/drive/) and its remote authorization flow. Keep credentials and OAuth tokens on the host. Do not bundle them with the skill or put them into a manifest.

With every file in a dedicated approved staging folder and the destination confirmed, use:

```text
rclone copy "/path/to/approved" "drive:Confirmed/Folder/BatchName" --immutable --checksum
rclone check "/path/to/approved" "drive:Confirmed/Folder/BatchName" --one-way
```

Use the same confirmed destination on retries. Report upload success only after the check succeeds, and provide the verified link or exact path. If upload is blocked, give the user local links and state which permission, account connection, or destination detail is missing.
