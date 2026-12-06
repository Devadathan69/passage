#!/usr/bin/env python3
"""Stream a local folder to PASSAGE and queue its autonomous dataset import."""

import argparse
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from uuid import uuid4


def request(api, route, *, payload=None, file=None):
    headers = {"Accept": "application/json"}
    if token := os.getenv("PASSAGE_ACCESS_TOKEN"):
        headers["Authorization"] = "Bearer " + token
    data = None
    if file is not None:
        data = file
        headers["Content-Type"] = "application/octet-stream"
        headers["Content-Length"] = str(os.fstat(file.fileno()).st_size)
    elif payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    try:
        with urlopen(Request(api + route, data=data, headers=headers), timeout=600) as response:
            return json.load(response)
    except HTTPError as error:
        info = json.loads(error.read())
        raise RuntimeError(f"HTTP {error.code}: {info.get('message', error.reason)}") from None


def save_receipt(path, receipt):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(receipt, ensure_ascii=False), encoding="utf-8")
    temporary.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    parser.add_argument("--project", help="Existing project ID. Otherwise a project is created.")
    parser.add_argument("--name", help="Dataset name. Defaults to the folder name.")
    parser.add_argument("--timezone", default="Asia/Kolkata")
    parser.add_argument("--receipt", type=Path, required=True, help="Local receipt for safely resuming the transfer.")
    args = parser.parse_args()
    folder = args.folder.resolve(strict=True)
    if not folder.is_dir():
        parser.error("Select a directory.")
    receipt_path = args.receipt.resolve()
    if receipt_path.is_relative_to(folder):
        parser.error("Save the receipt outside the dataset folder.")
    api = args.api.rstrip("/")
    paths = []
    for directory, _, names in os.walk(folder, followlinks=False):
        for name in names:
            path = Path(directory) / name
            if not path.is_symlink() and path.is_file():
                paths.append(path)
    paths.sort()
    if not paths:
        parser.error("The directory contains no regular files.")
    name = args.name or folder.name
    if receipt_path.exists():
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        if (receipt["api"], receipt["folder"], receipt["name"]) != (api, str(folder), name) or (
            args.project and args.project != receipt["project"]
        ):
            parser.error("The receipt belongs to another import.")
    else:
        project = args.project or request(api, "/api/v1/projects", payload={
            "name": name, "timezone": args.timezone, "synthetic": False,
        })["project_id"]
        receipt = {"api": api, "folder": str(folder), "name": name, "project": project, "key": str(uuid4()), "files": {}}
        save_receipt(receipt_path, receipt)
    project = receipt["project"]
    endpoint = f"/api/v1/projects/{project}"

    entries = {}
    for path in paths:
        relative = path.relative_to(folder).as_posix()
        stat = path.stat()
        entries[relative] = [stat.st_size, stat.st_mtime_ns]
    if receipt.get("job") and entries != {key: value["stat"] for key, value in receipt["files"].items()}:
        parser.error("This receipt has a completed registration. Use a new receipt for a changed folder.")

    def transfer(path):
        relative = path.relative_to(folder).as_posix()
        stat = entries[relative]
        existing = receipt["files"].get(relative)
        if existing and existing["stat"] == stat:
            return relative, existing
        query = urlencode({"filename": path.name, "kind": "SOURCE"})
        with path.open("rb") as stream:
            artifact = request(api, f"{endpoint}/artifacts?{query}", file=stream)
        final = path.stat()
        if stat != [final.st_size, final.st_mtime_ns] or artifact["size_bytes"] != stat[0]:
            raise RuntimeError(f"Source changed during upload: {relative}")
        return relative, {"artifact_id": artifact["artifact_id"], "stat": stat}

    with ThreadPoolExecutor(max_workers=3) as pool:
        for index, (relative, item) in enumerate(pool.map(transfer, paths), 1):
            receipt["files"][relative] = item
            save_receipt(receipt_path, receipt)
            if index == len(paths) or index % 50 == 0:
                print(f"Registered {index}/{len(paths)} sources", file=sys.stderr, flush=True)
    receipt["files"] = {path: receipt["files"][path] for path in entries}
    job = request(api, f"{endpoint}/datasets", payload={
        "name": name, "idempotency_key": receipt["key"],
        "sources": [{"path": key, "artifact_id": item["artifact_id"]} for key, item in receipt["files"].items()],
    })
    receipt["job"] = job["job_id"]
    save_receipt(receipt_path, receipt)
    print(json.dumps({"project_id": project, "dataset_id": job["job_id"], "status": job["status"], "sources": len(paths)}))


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError) as error:
        sys.exit(str(error))
