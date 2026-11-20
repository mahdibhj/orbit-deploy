import random
import secrets
import shlex
from datetime import timedelta

from croniter import croniter
from django.utils import timezone

from apps.audit.journal import record
from apps.projects.templates import get as get_template
from apps.realtime.broadcast import broadcast
from apps.servers.executor import CommandError, connect

from .models import Backup, BackupPolicy, Restore, StorageTarget

BACKUP_ROOT = "/var/backups/orbit"
AWS_CLI_IMAGE = "amazon/aws-cli:2.22.0"


def backup_dir(env):
    return f"{BACKUP_ROOT}/{env.project.slug}-{env.slug}"


def next_run(schedule: str, after=None):
    return croniter(schedule, after or timezone.now()).get_next(type(timezone.now()))


def default_policy(env) -> BackupPolicy:
    spec = get_template(env.project.template)["backup"]
    policy, _ = BackupPolicy.objects.get_or_create(
        environment=env,
        defaults={
            "db_service": spec["db_service"],
            "include_database": bool(spec["db_service"]),
            "db_user_var": spec["db_user_var"],
            "db_name_var": spec["db_name_var"],
            "volume_paths": spec["volume_paths"],
            "target": StorageTarget.objects.order_by("pk").first(),
            "next_run_at": next_run("15 3 * * *"),
        },
    )
    return policy


# --- S3-compatible storage, from Orbit itself ---------------------------------------------------------------------------

def s3_client(target: StorageTarget):
    import boto3
    from botocore.config import Config

    return boto3.client(
        "s3",
        endpoint_url=target.endpoint_url or None,
        region_name=target.region or None,
        aws_access_key_id=target.access_key,
        aws_secret_access_key=target.secret_key,
        config=Config(signature_version="s3v4", s3={"addressing_style": "path" if target.endpoint_url else "auto"}),
    )


def verify_target(target: StorageTarget):
    """Writes, reads and deletes one small object: the three things a backup needs."""
    from botocore.exceptions import BotoCoreError, ClientError

    client = s3_client(target)
    key = f"{target.prefix.strip('/')}/.orbit-check-{secrets.token_hex(4)}".lstrip("/")
    try:
        client.put_object(Bucket=target.bucket, Key=key, Body=b"orbit")
        client.get_object(Bucket=target.bucket, Key=key)["Body"].read()
        client.delete_object(Bucket=target.bucket, Key=key)
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "")
        messages = {
            "NoSuchBucket": f"The bucket “{target.bucket}” does not exist (create it first, private).",
            "AccessDenied": "The key is not allowed to write to this bucket.",
            "InvalidAccessKeyId": "The access key is not known to this storage.",
            "SignatureDoesNotMatch": "The secret key is wrong.",
        }
        raise ValueError(messages.get(code, exc.response.get("Error", {}).get("Message", str(exc)))) from exc
    except BotoCoreError as exc:
        raise ValueError(f"Could not reach the storage: {exc}") from exc


def prune_remote(target: StorageTarget, env, retention_days: int, log=None):
    cutoff = timezone.now() - timedelta(days=retention_days)
    client = s3_client(target)
    prefix = target.key_for(env, "")
    removed = 0
    for page in client.get_paginator("list_objects_v2").paginate(Bucket=target.bucket, Prefix=prefix):
        old = [{"Key": o["Key"]} for o in page.get("Contents", []) if o["LastModified"] < cutoff]
        if old:
            client.delete_objects(Bucket=target.bucket, Delete={"Objects": old})
            removed += len(old)
    if log and removed:
        log(f"Removed {removed} off-site archive(s) older than {retention_days} days")


def presigned_url(target: StorageTarget, key: str, minutes=15):
    return s3_client(target).generate_presigned_url("get_object", Params={"Bucket": target.bucket, "Key": key}, ExpiresIn=minutes * 60)


# --- Running a backup ---------------------------------------------------------------------------------------------------

class _Log:
    def __init__(self, backup, forward=None):
        self.backup, self.forward, self.lines = backup, forward, []

    def __call__(self, line, level="out"):
        stamp = timezone.now().strftime("%H:%M:%S")
        self.lines.append(f"[{stamp}] {line}")
        if self.forward:
            self.forward(line)
        broadcast(f"backup_{self.backup.pk}", {"type": "line", "text": line})

    def text(self):
        return "\n".join(self.lines)[-100_000:]


def backup_now(env, *, trigger, executor=None, on_line=None, actor=None) -> Backup:
    policy = default_policy(env) if not hasattr(env, "backup_policy") else env.backup_policy
    backup = Backup.objects.create(environment=env, trigger=trigger, created_by=actor if getattr(actor, "is_authenticated", False) else None)
    log = _Log(backup, on_line)
    try:
        if executor is not None:
            _run(backup, policy, executor, log)
        else:
            with connect(env.server) as ssh:
                _run(backup, policy, ssh, log)
    except (CommandError, ValueError) as exc:
        backup.status, backup.error = Backup.Status.FAILED, str(exc)[:2000]
        log(f"Backup failed: {exc}", "error")
    else:
        backup.status = Backup.Status.SUCCEEDED
    backup.finished_at = timezone.now()
    backup.log = log.text()
    backup.save()
    BackupPolicy.objects.filter(pk=policy.pk).update(last_run_at=backup.finished_at)

    link = f"/projects/{env.project_id}?env={env.id}&tab=backups"
    if backup.status == Backup.Status.SUCCEEDED:
        where = "off-site" if backup.offsite else "on the server only"
        record("backup.succeeded", f"Backup of {env} done ({human_size(backup.size_bytes)}, {where})", target=backup, project_id=env.project_id, level="success", link=link)
    else:
        record("backup.failed", f"Backup of {env} failed: {backup.error[:150]}", target=backup, project_id=env.project_id, level="error", link=link)
    return backup


def _run(backup, policy, ssh, log):
    env = backup.environment
    variables = {v.key: v.value for v in env.variables.all()}
    directory = backup_dir(env)
    stamp = timezone.now().strftime("%Y%m%dT%H%M%SZ")
    ssh.run(f"mkdir -p {directory} && chmod 700 {directory}", sim=[])
    files = []

    if policy.include_database and policy.db_service:
        user = variables.get(policy.db_user_var, "postgres") if policy.db_user_var else "postgres"
        database = variables.get(policy.db_name_var, user) if policy.db_name_var else user
        name = f"db-{stamp}.sql.gz"
        log(f"Dumping database “{database}” from the {policy.db_service} service")
        ssh.run(
            f"cd {shlex.quote(env.path)} && umask 077 && {env.compose_command()} exec -T {shlex.quote(policy.db_service)} "
            f"pg_dump -U {shlex.quote(user)} -d {shlex.quote(database)} --no-owner | gzip > {directory}/{name}",
            timeout=3600, sim=[],
        )
        files.append(_verify(ssh, directory, name, "database", log))

    if policy.volume_paths:
        name = f"volumes-{stamp}.tar.gz"
        paths = " ".join(shlex.quote(p) for p in policy.volume_paths)
        log(f"Archiving {', '.join(policy.volume_paths)}")
        ssh.run(
            f"cd {shlex.quote(env.path)} && existing=$(for p in {paths}; do [ -e \"$p\" ] && echo \"$p\"; done) && "
            f"umask 077 && tar -czf {directory}/{name} $existing",
            timeout=3600, sim=[],
        )
        files.append(_verify(ssh, directory, name, "volumes", log))

    if not files:
        raise ValueError("Nothing to back up: set a database service or volume paths in the backup settings.")

    target = policy.target
    if target is not None:
        log(f"Copying off the server to {target.name} (s3://{target.bucket}/{target.key_for(env, '')})")
        _with_aws_env(ssh, target, lambda env_file: [
            ssh.run(
                f"docker run --rm --env-file {env_file} -v {directory}:/backup:ro {AWS_CLI_IMAGE} s3 cp /backup/{f['name']} "
                f"s3://{target.bucket}/{target.key_for(env, f['name'])} --only-show-errors"
                + (f" --endpoint-url {shlex.quote(target.endpoint_url)}" if target.endpoint_url else ""),
                on_line=log, timeout=7200, sim=[f"upload: /backup/{f['name']} to s3://{target.bucket}/{target.key_for(env, f['name'])}"],
            )
            for f in files
        ])
        for f in files:
            f["remote_key"] = target.key_for(env, f["name"])
        backup.offsite = True
        if not ssh.__class__.__name__.startswith("Simulated"):
            try:
                prune_remote(target, env, policy.retention_days, log)
            except Exception as exc:  # noqa: BLE001 - a failed prune never fails the backup itself
                log(f"Could not prune old off-site archives: {exc}")
    else:
        log("No off-site storage set: this backup stays on the server. Add one in Infrastructure > Storage.", "info")

    keep = max(policy.keep_local, 1)
    ssh.run(
        f"cd {directory} && for kind in db volumes; do ls -1t $kind-*.gz 2>/dev/null | tail -n +{keep + 1} | xargs -r rm -f; done",
        sim=[],
    )
    backup.files = files
    backup.size_bytes = sum(f["size"] for f in files)
    log(f"Done: {len(files)} archive(s), {human_size(backup.size_bytes)}. Kept on the server: the {keep} newest of each.", "success")


def _verify(ssh, directory, name, kind, log):
    """A zero-byte or truncated dump is a failed backup, not a small one."""
    size = random.randint(8, 60) * 1024 * 1024 if kind == "volumes" else random.randint(2, 30) * 1024 * 1024
    digest = secrets.token_hex(32)
    out = ssh.run(
        f"cd {directory} && gzip -t {name} && test -s {name} && stat -c %s {name} && sha256sum {name} | cut -d' ' -f1",
        sim=[str(size), digest],
    ).output.split()
    if len(out) < 2:
        raise CommandError(f"Could not verify {name}.")
    size, digest = int(out[-2]), out[-1]
    if kind == "database" and size < 200:
        raise CommandError(f"{name} is only {size} bytes: the dump is empty.")
    log(f"Verified {name}: {human_size(size)}, sha256 {digest[:12]}…")
    return {"kind": kind, "name": name, "size": size, "sha256": digest, "remote_key": "", "local": True}


def _with_aws_env(ssh, target, action):
    """The storage keys reach the server in a root-only file for the duration of the copy, never on a command line
    (which any user of the machine could read in the process list)."""
    path = f"/root/.orbit/aws-{secrets.token_hex(6)}.env"
    region = target.region or "us-east-1"
    ssh.write_file(path, f"AWS_ACCESS_KEY_ID={target.access_key}\nAWS_SECRET_ACCESS_KEY={target.secret_key}\nAWS_DEFAULT_REGION={region}\n", mode=0o600)
    try:
        return action(path)
    finally:
        ssh.run(f"rm -f {path}", check=False, sim=[])


def human_size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n} B"


# --- Restoring ---------------------------------------------------------------------------------------------------------

def restore(restore_obj: Restore):
    backup = restore_obj.backup
    env = backup.environment
    policy = env.backup_policy
    lines = []

    def log(line, level="out"):
        lines.append(f"[{timezone.now().strftime('%H:%M:%S')}] {line}")
        broadcast(f"restore_{restore_obj.pk}", {"type": "line", "text": line})

    try:
        with connect(env.server) as ssh:
            log("Taking a safety backup of the current data first, so this restore can itself be undone")
            safety = backup_now(env, trigger=Backup.Trigger.PRE_RESTORE, executor=ssh, on_line=lambda line: log(f"  {line}"))
            restore_obj.safety_backup = safety
            if safety.status != Backup.Status.SUCCEEDED:
                raise ValueError(f"The safety backup failed ({safety.error}); nothing was restored.")

            directory = backup_dir(env)
            for f in backup.files:
                exists = ssh.run(f"test -f {directory}/{f['name']} && echo yes || echo no", sim=["yes"]).output.strip().endswith("yes")
                if not exists:
                    target = policy.target
                    if not (target and f.get("remote_key")):
                        raise ValueError(f"{f['name']} is no longer on the server and has no off-site copy.")
                    log(f"Downloading {f['name']} from {target.name}")
                    _with_aws_env(ssh, target, lambda env_file, f=f, target=target: ssh.run(
                        f"docker run --rm --env-file {env_file} -v {directory}:/backup {AWS_CLI_IMAGE} s3 cp "
                        f"s3://{target.bucket}/{f['remote_key']} /backup/{f['name']} --only-show-errors"
                        + (f" --endpoint-url {shlex.quote(target.endpoint_url)}" if target.endpoint_url else ""),
                        on_line=log, timeout=7200, sim=[],
                    ))
                ssh.run(f"cd {directory} && echo '{f['sha256']}  {f['name']}' | sha256sum -c -", on_line=log, sim=[f"{f['name']}: OK"])

            compose = f"cd {shlex.quote(env.path)} && {env.compose_command()}"
            db_service = policy.db_service
            app_services = [s["name"] for s in env.services if s["name"] != db_service]
            log("Stopping the application (the database keeps running)")
            ssh.run(f"{compose} stop {' '.join(shlex.quote(s) for s in app_services)}", on_line=log, timeout=600, sim=[f" Container {s}  Stopped" for s in app_services])

            variables = {v.key: v.value for v in env.variables.all()}
            for f in backup.files:
                if f["kind"] == "database" and restore_obj.restore_database:
                    user = variables.get(policy.db_user_var, "postgres") if policy.db_user_var else "postgres"
                    database = variables.get(policy.db_name_var, user) if policy.db_name_var else user
                    log(f"Restoring database “{database}” from {f['name']}")
                    psql = f"{compose} exec -T {shlex.quote(db_service)} psql -v ON_ERROR_STOP=1 -q -U {shlex.quote(user)} -d {shlex.quote(database)}"
                    ssh.run(f"echo 'DROP SCHEMA public CASCADE; CREATE SCHEMA public;' | {psql}", on_line=log, sim=[])
                    ssh.run(f"gunzip -c {directory}/{f['name']} | {psql} >/dev/null", on_line=log, timeout=7200, sim=["Restored."])
                elif f["kind"] == "volumes" and restore_obj.restore_volumes:
                    log(f"Restoring {', '.join(policy.volume_paths)} from {f['name']}")
                    ssh.run(f"cd {shlex.quote(env.path)} && tar -xzf {directory}/{f['name']}", on_line=log, timeout=7200, sim=[])

            log("Starting the application again")
            ssh.run(f"{compose} up -d", on_line=log, timeout=900, sim=[f" Container {s}  Started" for s in app_services])
    except (CommandError, ValueError) as exc:
        restore_obj.status, restore_obj.error = Restore.Status.FAILED, str(exc)[:2000]
        log(f"Restore failed: {exc}")
        record("backup.failed", f"Restore of {env} failed: {str(exc)[:150]}", target=restore_obj, project_id=env.project_id, level="error")
    else:
        restore_obj.status = Restore.Status.SUCCEEDED
        log("Restore complete.")
        record("backup.restored", f"{env} was restored from the backup of {backup.started_at:%Y-%m-%d %H:%M} UTC", target=restore_obj, project_id=env.project_id, level="success")
    restore_obj.finished_at = timezone.now()
    restore_obj.log = "\n".join(lines)[-100_000:]
    restore_obj.save()
