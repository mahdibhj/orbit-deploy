"""Pushes this machine's reference data to Orbit, which applies it to every environment that has "automatic reference
data" on (Orbit > the project > Reference data). Copy this file into your application's repository.

    python push_reference.py                 # export from the local Docker stack, upload what changed, publish, wait
    python push_reference.py --dry-run       # export and count what would be uploaded, publish nothing
    python push_reference.py --no-export     # reuse the last export (volumes/reference)

Needs, in the project's `.env` (or the environment): ORBIT_URL (https://orbit.example.com) and ORBIT_REFERENCE_TOKEN
(Orbit > the project > Reference data). No storage key on this machine: Orbit hands out one presigned upload URL per
missing file.

Your application decides what reference data is. The export command writes a bundle:

    <bundle>/manifest.json   {"version": "...", "models": [{"rows": [...]}, ...], "files": {"<path>": {"sha256": "..."}}}
    <bundle>/blobs/<sha256>  the content of each file, named by its SHA-256

and on each server Orbit runs the template's import command (`python manage.py import_reference_data /reference` for
Django + Next.js) with the bundle mounted read-only at /reference. Files travel over HTTPS to the project's private
bucket; encrypt them again on import if your application stores them encrypted. Python 3.10+, standard library only.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import platform
import shlex
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

CHUNK = 1000
DEFAULT_EXPORT = "docker compose run --rm -T -v {bundle}:/reference backend python manage.py export_reference_data /reference"


def env_file(root: Path) -> dict[str, str]:
    values = {}
    path = root / ".env"
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, _, value = line.partition("=")
                values[key.strip()] = value.strip().strip("'\"")
    return values


def setting(root: Path, name: str) -> str:
    value = os.environ.get(name) or env_file(root).get(name, "")
    if not value:
        sys.exit(f"{name} is not set: add it to {root / '.env'} (Orbit > the project > Reference data shows both values).")
    return value


def call(method: str, url: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            return json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode(errors="replace")[:500]
        try:
            detail = json.loads(detail).get("detail", detail)
        except ValueError:
            pass
        sys.exit(f"Orbit refused ({exc.code}): {detail}")


def put(url: str, path: Path, attempts: int = 4) -> None:
    for attempt in range(1, attempts + 1):
        try:
            with path.open("rb") as fh:
                request = urllib.request.Request(url, data=fh, method="PUT", headers={"Content-Length": str(path.stat().st_size)})
                with urllib.request.urlopen(request, timeout=600):
                    return
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if attempt == attempts:
                raise
            time.sleep(2 ** attempt)


def export(root: Path, bundle: Path, command: str) -> None:
    bundle.mkdir(parents=True, exist_ok=True)
    print("Exporting the reference data…", flush=True)
    argv = shlex.split(command.format(bundle=bundle.as_posix()))
    result = subprocess.run(argv, cwd=root, env={**os.environ, "MSYS_NO_PATHCONV": "1"})
    if result.returncode != 0:
        sys.exit("The export failed (is the local stack running? `docker compose up -d`).")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="The application's repository (default: the current folder).")
    parser.add_argument("--bundle", type=Path, help="Where the export writes the bundle (default: <root>/volumes/reference).")
    parser.add_argument("--export-command", default=DEFAULT_EXPORT, help="Export command; {bundle} is replaced by the bundle folder.")
    parser.add_argument("--no-export", action="store_true", help="Reuse the last export.")
    parser.add_argument("--dry-run", action="store_true", help="Show what would be uploaded; publish nothing.")
    parser.add_argument("--upload-only", action="store_true", help="Upload the files and manifest, publish nothing (publish later: run again).")
    parser.add_argument("--no-wait", action="store_true", help="Do not wait for the environments to apply it.")
    parser.add_argument("--note", default="", help="A word about this release (shown in Orbit).")
    parser.add_argument("--workers", type=int, default=6, help="Parallel uploads.")
    args = parser.parse_args()

    root = args.root.resolve()
    bundle = (args.bundle or root / "volumes" / "reference").resolve()
    base = setting(root, "ORBIT_URL").rstrip("/")
    hook = f"{base}/api/v1/hooks/reference/{setting(root, 'ORBIT_REFERENCE_TOKEN')}"
    if not args.no_export:
        export(root, bundle, args.export_command)
    manifest_path = bundle / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    version = manifest["version"]
    shas = sorted({f["sha256"] for f in manifest.get("files", {}).values()})
    print(f"Release {version}: {sum(len(m.get('rows', [])) for m in manifest.get('models', []))} rows, {len(shas)} distinct files")

    uploads, manifest_url = {}, None
    for i in range(0, max(len(shas), 1), CHUNK):
        answer = call("POST", f"{hook}/blobs", {"blobs": shas[i:i + CHUNK], "version": version})
        uploads.update(answer["upload"])
        manifest_url = answer.get("manifest_upload") or manifest_url
    total = sum((bundle / "blobs" / sha).stat().st_size for sha in uploads)
    print(f"To upload: {len(uploads)} file(s), {total / 1e6:.1f} MB ({len(shas) - len(uploads)} already in storage)")
    if args.dry_run:
        return

    done, sent = 0, 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(put, url, bundle / "blobs" / sha): sha for sha, url in uploads.items()}
        for future in concurrent.futures.as_completed(futures):
            future.result()
            done += 1
            sent += (bundle / "blobs" / futures[future]).stat().st_size
            if done % 50 == 0 or done == len(uploads):
                print(f"  {done}/{len(uploads)} uploaded ({sent / 1e6:.0f} MB)", flush=True)
    put(manifest_url, manifest_path)
    if args.upload_only:
        print(f"Uploaded {version}; not published. Run again without --upload-only (nothing will be re-sent) to publish it.")
        return

    release = call("POST", f"{hook}/releases", {"version": version, "note": args.note, "source": platform.node()})
    print(f"Published {version} in Orbit.")
    if not release["syncs"]:
        print("No environment applies it right now (automatic off, or never deployed): its next deployment will.")
        return
    if args.no_wait:
        return
    print("Applying to: " + ", ".join(s["environment"] for s in release["syncs"]), flush=True)
    while True:
        time.sleep(10)
        status = call("GET", f"{hook}/releases/{release['id']}/")
        states = {s["environment"]: s for s in status["syncs"]}
        if all(s["status"] not in ("queued", "running") for s in states.values()):
            break
    failed = False
    for name, s in states.items():
        r = s.get("result") or {}
        if s["status"] == "succeeded":
            print(f"  {name}: done (+{r.get('created', 0)} created, ~{r.get('updated', 0)} updated, {r.get('files_written', 0)} file(s) written)")
        else:
            failed = failed or s["status"] == "failed"
            print(f"  {name}: {s['status']} — {s['error']}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
