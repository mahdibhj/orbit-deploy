"""Carrying reference data: object storage on one side, the environment's server on the other.

Storage layout (in the project's storage target):

    <prefix>/reference/<project>/blobs/<sha256>             file contents, written once, never rewritten
    <prefix>/reference/<project>/manifests/<version>.json   one per release

The authoring machine never holds storage keys: Orbit hands it presigned PUT URLs for the blobs the storage lacks.
A server gets the storage keys for the duration of one copy, in a root-only file (the backups' `_with_aws_env`).
"""

from __future__ import annotations

import json
import shlex

from django.utils import timezone

from apps.audit.journal import record
from apps.backups.models import StorageTarget
from apps.backups.services import AWS_CLI_IMAGE, _with_aws_env, s3_client
from apps.projects.templates import get as get_template
from apps.realtime.broadcast import broadcast
from apps.servers.executor import CommandError, connect
from config.exceptions import OrbitError

from .models import EnvironmentReference, ReferenceConfig, ReferenceRelease, ReferenceSync

SERVER_ROOT = "/var/lib/orbit/reference"
RESULT_PREFIX = "REFERENCE_RESULT "
SCHEMA_EXIT = 3
PRESIGN_SECONDS = 12 * 3600


# --- configuration ------------------------------------------------------------------------------------------------------

def spec(project) -> dict | None:
    """What the project's template says about reference data: the service and command that import a bundle."""
    return get_template(project.template).get("reference_data")


def config_for(project) -> ReferenceConfig:
    config, created = ReferenceConfig.objects.get_or_create(project=project)
    if created or not config.token_hash:
        config.rotate_token()
        config.save()
    return config


def env_state(env) -> EnvironmentReference:
    state, _ = EnvironmentReference.objects.get_or_create(environment=env)
    return state


def storage_for(project) -> StorageTarget:
    config = config_for(project)
    target = config.storage or StorageTarget.objects.order_by("pk").first()
    if target is None:
        raise OrbitError("Reference data needs object storage: add one in Infrastructure > Storage (the backups' one is fine).", code="no_storage")
    return target


def project_for_token(token):
    import hashlib
    import hmac

    digest = hashlib.sha256((token or "").encode()).hexdigest()
    config = ReferenceConfig.objects.select_related("project").filter(token_hash=digest).first()
    if config is None or not hmac.compare_digest(config.token_hash, digest):
        return None
    return config.project


def _base(target, project) -> str:
    base = target.prefix.strip("/")
    return f"{base}/reference/{project.slug}" if base else f"reference/{project.slug}"


def blob_key(target, project, sha) -> str:
    return f"{_base(target, project)}/blobs/{sha}"


def manifest_key(target, project, version) -> str:
    return f"{_base(target, project)}/manifests/{version}.json"


def _valid_sha(sha) -> bool:
    return isinstance(sha, str) and len(sha) == 64 and all(c in "0123456789abcdef" for c in sha)


def _valid_version(version) -> bool:
    return isinstance(version, str) and 4 <= len(version) <= 32 and version.isalnum()


# --- the push (authoring machine -> storage) -----------------------------------------------------------------------------

def stored_blobs(target, project) -> set[str]:
    client = s3_client(target)
    prefix = f"{_base(target, project)}/blobs/"
    found = set()
    for page in client.get_paginator("list_objects_v2").paginate(Bucket=target.bucket, Prefix=prefix):
        found.update(o["Key"].rsplit("/", 1)[-1] for o in page.get("Contents", []))
    return found


def presign_put(target, key) -> str:
    return s3_client(target).generate_presigned_url("put_object", Params={"Bucket": target.bucket, "Key": key}, ExpiresIn=PRESIGN_SECONDS)


def prepare_upload(project, shas, version=None) -> dict:
    """Presigned PUT URLs for the blobs the storage does not have yet (and for the manifest of `version`)."""
    shas = [s for s in dict.fromkeys(shas) if _valid_sha(s)]
    target = storage_for(project)
    have = stored_blobs(target, project) if shas else set()
    upload = {sha: presign_put(target, blob_key(target, project, sha)) for sha in shas if sha not in have}
    out = {"upload": upload, "already_stored": len(shas) - len(upload)}
    if version:
        if not _valid_version(version):
            raise OrbitError("Bad version.", code="invalid")
        out["manifest_upload"] = presign_put(target, manifest_key(target, project, version))
    return out


def read_manifest(target, key) -> dict:
    body = s3_client(target).get_object(Bucket=target.bucket, Key=key)["Body"].read()
    return json.loads(body)


def publish(project, version, *, note="", source="") -> tuple[ReferenceRelease, list[ReferenceSync]]:
    """Records a release once its manifest and every blob it names are in storage, then applies it where `auto` is on."""
    if not _valid_version(version):
        raise OrbitError("Bad version.", code="invalid")
    target = storage_for(project)
    key = manifest_key(target, project, version)
    try:
        manifest = read_manifest(target, key)
    except Exception as exc:  # noqa: BLE001 - whatever the storage says, the manifest is not there
        raise OrbitError(f"The manifest of {version} is not in storage yet: upload it first ({exc}).", code="missing_manifest") from exc
    if manifest.get("version") != version:
        raise OrbitError("The manifest in storage is not this version.", code="invalid")
    files = manifest.get("files") or {}
    have = stored_blobs(target, project)
    missing = sorted({f["sha256"] for f in files.values()} - have)
    if missing:
        raise OrbitError(f"{len(missing)} file(s) of this release are not in storage yet (e.g. {missing[0][:12]}…): push again.", code="missing_blobs")

    release, created = ReferenceRelease.objects.get_or_create(project=project, version=version, defaults={
        "manifest_key": key,
        "rows": sum(len(m.get("rows", [])) for m in manifest.get("models", [])),
        "files": len(files),
        "size_bytes": sum(int(f.get("size", 0)) for f in files.values()),
        "note": note[:300],
        "source": source[:120],
    })
    if created:
        record("reference.published", f"Reference data {version} of {project.name} published ({release.rows} rows, {release.files} files)",
               target=release, project_id=project.id, level="success", link=f"/projects/{project.id}?tab=reference")
    syncs = []
    if spec(project):
        for env in project.environments.select_related("server").filter(server__isnull=False):
            state = env_state(env)
            if state.auto and state.applied_id != release.pk and env.current_deployment_id:
                syncs.append(start_sync(env, release, trigger=ReferenceSync.Trigger.PUSH))
    return release, syncs


# --- the sync (storage -> server -> application) ------------------------------------------------------------------------

def latest_release(project):
    return ReferenceRelease.objects.filter(project=project).order_by("-created_at", "-pk").first()


def pending_release(env):
    """The release a deployment of `env` should apply, or None."""
    if not spec(env.project):
        return None
    state = env_state(env)
    release = latest_release(env.project)
    if release is None or not state.auto or state.applied_id == release.pk:
        return None
    return release


def start_sync(env, release, *, trigger, actor=None) -> ReferenceSync:
    from .tasks import run_sync

    if not spec(env.project):
        raise OrbitError("This project's template does not define how to import reference data.", code="unsupported")
    sync = ReferenceSync.objects.create(environment=env, release=release, trigger=trigger,
                                        created_by=actor if getattr(actor, "is_authenticated", False) else None)
    from django.db import transaction

    transaction.on_commit(lambda: run_sync.delay(sync.pk))
    return sync


def server_dir(env) -> str:
    return f"{SERVER_ROOT}/{env.project.slug}-{env.slug}"


def import_command(env, directory) -> str:
    """The application's own import, in a one-off container of its service, with the bundle mounted read-only.
    `traefik.enable=false`: the one-off container carries the service's labels, and the proxy must not send it visitors."""
    s = spec(env.project)
    return (
        f"cd {shlex.quote(env.path)} && {env.compose_command()} run --rm --no-deps -T --label traefik.enable=false "
        f"-v {shlex.quote(directory)}:/reference:ro {shlex.quote(s['service'])} {s['command']}"
    )


def parse_result(output: str) -> dict:
    for line in reversed(output.splitlines()):
        if line.startswith(RESULT_PREFIX):
            try:
                return json.loads(line[len(RESULT_PREFIX):])
            except ValueError:
                return {}
    return {}


def apply(sync: ReferenceSync, ssh, log) -> None:
    """Downloads what the server lacks, then runs the application's import. Raises CommandError / OrbitError."""
    env, release = sync.environment, sync.release
    target = storage_for(env.project)
    directory = server_dir(env)
    endpoint = f" --endpoint-url {shlex.quote(target.endpoint_url)}" if target.endpoint_url else ""
    remote = f"s3://{target.bucket}/{_base(target, env.project)}"
    log(f"Reference data {release.version}: {release.rows} rows, {release.files} files ({human(release.size_bytes)})")
    ssh.run(f"mkdir -p {directory}/blobs && chmod 755 {SERVER_ROOT} {directory} {directory}/blobs", sim=[])
    log("Downloading the files this server does not have yet")
    _with_aws_env(ssh, target, lambda env_file: [
        ssh.run(
            f"docker run --rm --env-file {env_file} -v {directory}:/ref {AWS_CLI_IMAGE} s3 sync {remote}/blobs/ /ref/blobs/ --only-show-errors{endpoint}",
            on_line=log, timeout=4 * 3600, sim=[]),
        ssh.run(
            f"docker run --rm --env-file {env_file} -v {directory}:/ref {AWS_CLI_IMAGE} s3 cp s3://{target.bucket}/{release.manifest_key} /ref/manifest.json --only-show-errors{endpoint}",
            on_line=log, timeout=600, sim=[]),
    ])
    ssh.run(f"chmod -R a+rX {directory}", sim=[])
    log("Importing (matched by natural key; the families' data is never read nor touched)")
    simulated = [f"Bundle {release.version}", f"Imported {release.version}: +{release.rows} created, ~0 updated, =0 unchanged",
                 RESULT_PREFIX + json.dumps({"version": release.version, "created": release.rows, "updated": 0, "unchanged": 0,
                                             "files_written": release.files, "files_kept": 0})]
    try:
        result = ssh.run(import_command(env, directory), on_line=log, timeout=4 * 3600, sim=simulated)
    except CommandError as exc:
        sync.result = parse_result(exc.output or "")
        if exc.exit_code == SCHEMA_EXIT:
            raise SchemaBehind(sync.result.get("detail") or "The environment's database is older than this release.") from exc
        raise
    sync.result = parse_result(result.output)


class SchemaBehind(Exception):
    pass


def run_sync(sync: ReferenceSync, ssh=None, on_line=None) -> ReferenceSync:
    """Runs one sync (from the task, or from a deployment's `reference` step with its open SSH connection)."""
    lines = []

    def log(line, level="out"):
        lines.append(f"[{timezone.now():%H:%M:%S}] {line}")
        if on_line:
            on_line(line)
        broadcast(f"refsync_{sync.pk}", {"type": "line", "text": line})

    env = sync.environment
    ReferenceSync.objects.filter(pk=sync.pk).update(status=ReferenceSync.Status.RUNNING, started_at=timezone.now())
    try:
        if ssh is not None:
            apply(sync, ssh, log)
        else:
            with connect(env.server) as own:
                apply(sync, own, log)
    except SchemaBehind as exc:
        sync.status, sync.error = ReferenceSync.Status.WAITING, str(exc)[:2000]
        log(f"{exc} It will be applied by the next deployment of {env}.")
    except (CommandError, OrbitError) as exc:
        sync.status, sync.error = ReferenceSync.Status.FAILED, str(getattr(exc, "detail", None) or exc)[:2000]
        log(f"Failed: {sync.error}")
    else:
        sync.status = ReferenceSync.Status.SUCCEEDED
        state = env_state(env)
        state.applied, state.applied_at = sync.release, timezone.now()
        state.save(update_fields=["applied", "applied_at"])
        r = sync.result
        log(f"Done: +{r.get('created', 0)} created, ~{r.get('updated', 0)} updated, ={r.get('unchanged', 0)} unchanged; "
            f"{r.get('files_written', 0)} file(s) written.")
    sync.finished_at = timezone.now()
    sync.log = "\n".join(lines)[-100_000:]
    sync.save()
    broadcast(f"refsync_{sync.pk}", {"type": "status", "status": sync.status})

    link = f"/projects/{env.project_id}?env={env.id}&tab=reference"
    if sync.status == ReferenceSync.Status.SUCCEEDED:
        record("reference.applied", f"Reference data {sync.release.version} applied to {env}", target=sync, project_id=env.project_id, level="success", link=link)
    elif sync.status == ReferenceSync.Status.WAITING:
        record("reference.waiting", f"Reference data {sync.release.version} waits for the next deployment of {env}", target=sync, project_id=env.project_id, level="warning", link=link)
    else:
        record("reference.failed", f"Reference data {sync.release.version} could not be applied to {env}: {sync.error[:150]}", target=sync, project_id=env.project_id, level="error", link=link)
    return sync


def human(n: int) -> str:
    from apps.backups.services import human_size

    return human_size(n)
