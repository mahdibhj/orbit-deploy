"""One deployment, step by step, over one SSH connection.

    connect → source → config → backup → build → test → release → health → reference  (→ rollback)

Nothing that runs before `release` touches the live containers: a failed build or test leaves the site exactly as it
was. If `release` or `health` fails and a previous version exists, Orbit rolls back to it (same steps, previous
commit) and says so. Every line the server prints is streamed to the page and kept with the deployment."""

import secrets
import shlex
import time

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.audit.journal import record
from apps.projects.models import Environment
from apps.projects.templates import get as get_template
from apps.realtime.broadcast import broadcast
from apps.servers.executor import CommandError, connect

from . import compose, simulation
from .models import Deployment, LogLine, Step

STEPS = [
    ("connect", "Connect to the server"),
    ("source", "Fetch the code"),
    ("config", "Write the configuration"),
    ("backup", "Back up before the update"),
    ("build", "Build the images"),
    ("test", "Run the tests"),
    ("release", "Start the new version"),
    ("health", "Check that it answers"),
    ("reference", "Load the reference data"),
]
TOUCHES_LIVE = {"release", "health"}


class StepFailed(Exception):
    pass


class Cancelled(Exception):
    pass


class Run:
    def __init__(self, deployment: Deployment):
        self.d = deployment
        self.env: Environment = deployment.environment
        self.project = self.env.project
        self.server = self.env.server
        self.template = get_template(self.project.template)
        self.seq = (deployment.lines.order_by("-seq").values_list("seq", flat=True).first() or 0)
        self.buffer: list[LogLine] = []
        self.last_flush = time.monotonic()
        self.step_key = ""
        self.ssh = None
        self.sha = deployment.commit_sha

    # --- output --------------------------------------------------------------------------------------------------------

    def log(self, text, level="out"):
        self.seq += 1
        text = text[:4000]
        self.buffer.append(LogLine(deployment=self.d, seq=self.seq, step=self.step_key, text=text, level=level))
        broadcast(f"deployment_{self.d.pk}", {"type": "line", "seq": self.seq, "step": self.step_key, "text": text, "level": level})
        if len(self.buffer) >= 25 or time.monotonic() - self.last_flush > 1:
            self.flush()

    def flush(self):
        if self.buffer:
            LogLine.objects.bulk_create(self.buffer)
            self.buffer = []
        self.last_flush = time.monotonic()

    def set_step(self, key, status):
        now = timezone.now()
        fields = {"status": status}
        if status == Step.Status.RUNNING:
            fields["started_at"] = now
        elif status in (Step.Status.SUCCEEDED, Step.Status.FAILED, Step.Status.SKIPPED):
            fields["finished_at"] = now
        Step.objects.filter(deployment=self.d, key=key).update(**fields)
        broadcast(f"deployment_{self.d.pk}", {"type": "step", "key": key, "status": status})

    def sh(self, command, sim=None, check=True, timeout=None, quiet=False):
        """Runs in the environment's directory; each output line goes to the log."""
        full = f"cd {shlex.quote(self.env.path)} && {command}"
        return self.ssh.run(full, on_line=None if quiet else self.log, check=check, timeout=timeout, sim=sim)

    def compose(self, args, **kwargs):
        return self.sh(f"{self.env.compose_command()} {args}", **kwargs)

    def check_cancel(self):
        if Deployment.objects.filter(pk=self.d.pk, cancel_requested=True).exists():
            raise Cancelled()

    # --- the pipeline --------------------------------------------------------------------------------------------------

    def execute(self):
        Deployment.objects.filter(pk=self.d.pk).update(status=Deployment.Status.RUNNING, started_at=timezone.now())
        Environment.objects.filter(pk=self.env.pk).update(status=Environment.Status.DEPLOYING)
        broadcast(f"deployment_{self.d.pk}", {"type": "status", "status": Deployment.Status.RUNNING})
        broadcast("activity", {"type": "deployment", "id": self.d.pk, "status": Deployment.Status.RUNNING})
        failed_step = None
        error = ""
        try:
            for key, _name in STEPS:
                self.check_cancel()
                self.step_key = key
                handler = getattr(self, f"step_{key}")
                if key != "connect" and self.should_skip(key):
                    self.set_step(key, Step.Status.SKIPPED)
                    continue
                self.set_step(key, Step.Status.RUNNING)
                try:
                    outcome = handler()
                except (CommandError, StepFailed) as exc:
                    self.set_step(key, Step.Status.FAILED)
                    failed_step, error = key, str(exc)
                    self.log(str(exc), "error")
                    break
                # A step that returns False failed without failing the deployment (the new version is live and healthy).
                self.set_step(key, Step.Status.FAILED if outcome is False else Step.Status.SUCCEEDED)
        except Cancelled:
            self.log("Cancelled before the next step. The live version was not changed.", "info")
            self.finish(Deployment.Status.CANCELLED, "Cancelled.")
            return
        finally:
            self.flush()

        if failed_step is None:
            self.finish(Deployment.Status.SUCCEEDED)
            return
        for key, _ in STEPS[[k for k, _ in STEPS].index(failed_step) + 1:]:
            self.set_step(key, Step.Status.SKIPPED)
        if failed_step in TOUCHES_LIVE and self.env.rollback_on_failure and self.d.previous_sha and self.ssh is not None:
            if self.rollback():
                self.finish(Deployment.Status.ROLLED_BACK, error)
                return
        self.finish(Deployment.Status.FAILED, error, live_untouched=failed_step not in TOUCHES_LIVE)

    def should_skip(self, key):
        if key == "backup":
            from apps.backups.models import BackupPolicy

            policy = BackupPolicy.objects.filter(environment=self.env).first()
            has_data = self.env.deployments.filter(status=Deployment.Status.SUCCEEDED).exists()
            return not (self.env.pre_deploy_backup and policy and policy.has_anything() and has_data)
        if key == "test":
            return not self.env.test_command.strip()
        if key == "reference":
            from apps.refdata.services import pending_release

            self.reference_release = pending_release(self.env)
            return self.reference_release is None
        return False

    def step_connect(self):
        if self.server is None:
            raise StepFailed("This environment has no server.")
        self.log(f"Connecting to {self.server.name} ({self.server.ipv4})", "info")
        try:
            self.ssh = connect(self.server)
        except CommandError as exc:
            raise StepFailed(str(exc)) from exc
        self.ssh.run("docker info --format '{{.ServerVersion}}' >/dev/null", sim=[])
        self.log(f"Connected. Docker is running on {self.server.name}.", "success")

    def step_source(self):
        project, env = self.project, self.env
        path = shlex.quote(env.path)
        branch = shlex.quote(self.d.branch or env.branch)
        git = ""
        if project.uses_ssh_git and project.deploy_key_private:
            key_path = f"/root/.orbit/keys/{project.slug}"
            self.ssh.write_file(key_path, project.deploy_key_private + "\n", mode=0o600)
            git = f"GIT_SSH_COMMAND='ssh -i {key_path} -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new' "
        url = shlex.quote(project.repo_url)
        target = shlex.quote(self.d.commit_sha) if self.d.commit_sha else f"origin/{branch}"
        sim_sha = self.d.commit_sha or secrets.token_hex(20)
        script = (
            f"if [ -d {path}/.git ]; then cd {path} && git remote set-url origin {url} && {git}git fetch --prune --quiet origin {branch}; "
            f"else rm -rf {path}.clone && {git}git clone --progress --branch {branch} {url} {path}.clone && mkdir -p {path} && "
            f"cp -a {path}.clone/. {path}/ && rm -rf {path}.clone; fi && cd {path} && "
            + (f"(git cat-file -e {target}^{{commit}} 2>/dev/null || {git}git fetch --quiet origin {target}) && " if self.d.commit_sha else "")
            + f"git checkout --force --quiet {target} && git log -1 --format='COMMIT %H%x09%an%x09%s'"
        )
        try:
            result = self._clone(script, project, env, sim_sha)
        except (CommandError, StepFailed) as exc:
            text = str(exc)
            if "could not read Username" in text or "Authentication failed" in text or "terminal prompts disabled" in text:
                raise StepFailed(
                    "This repository is private and its URL starts with https://, so the server cannot log in to it. "
                    "Open the project → CI/CD → “Use a deploy key”, add the key to GitHub (Settings → Deploy keys, read-only), then deploy again."
                ) from exc
            if "Permission denied (publickey)" in text or "Could not read from remote" in text:
                raise StepFailed(
                    "The repository refused Orbit's deploy key. Add it on GitHub: repository → Settings → Deploy keys → Add deploy key "
                    "(the key is in the project → CI/CD), then deploy again."
                ) from exc
            raise
        for line in result.output.splitlines():
            if line.startswith("COMMIT "):
                sha, author, message = (line[7:].split("\t") + ["", ""])[:3]
                self.sha = sha
                Deployment.objects.filter(pk=self.d.pk).update(
                    commit_sha=sha, commit_author=self.d.commit_author or author[:120], commit_message=self.d.commit_message or message[:300]
                )
                self.log(f"At commit {sha[:7]}: {message}", "info")

    def _clone(self, script, project, env, sim_sha):
        return self.ssh.run(
            script,
            on_line=self.log,
            timeout=600,
            sim=simulation.clone(project.repo_url or "app", self.d.branch or env.branch, sim_sha) + [f"COMMIT {sim_sha}\tDemo Author\t{self.d.commit_message or 'Update'}"],
        )

    def step_config(self):
        env = self.env
        self.ssh.write_file(f"{env.path}/.env", env.as_env_file(), mode=0o600)
        self.log(f".env written ({env.variables.count()} variables, readable by root only)", "info")
        self.ssh.write_file(f"{env.path}/.orbit/docker-compose.orbit.yml", compose.overlay(env.services), mode=0o644)
        for command in self.template.get("prepare", []):
            self.sh(command, sim=[])
        missing = [f for f in self.project.compose_files if f]
        self.sh(" && ".join(f"test -f {shlex.quote(f)} || {{ echo 'Missing compose file: {f}'; exit 1; }}" for f in missing) or "true", sim=[])
        if not self.server.simulated:
            files = " ".join(shlex.quote(f) for f in self.project.compose_files if f)
            needed = self.sh(f"grep -ohE '\\$\\{{[A-Za-z0-9_]+:\\?' {files} | tr -d '${{:?' | sort -u", quiet=True, check=False).output.split()
            have = {v.key for v in env.variables.all() if (v.value or "").strip()}
            missing = [k for k in needed if k not in have]
            if missing:
                raise StepFailed(
                    f"Your compose files require {len(missing)} variable(s) that are missing or empty in Orbit: {', '.join(missing)}. "
                    "Add them in the project → Variables, then deploy again."
                )
        result = self.compose("config --format json", quiet=True, sim=None)
        if self.server.simulated:
            name, services = env.compose_project_name or env.project.slug.replace("-", "_"), env.services
        else:
            name, services = compose.parse_config(result.output, env.services)
        Environment.objects.filter(pk=env.pk).update(compose_project_name=name, services=services)
        env.compose_project_name, env.services = name, services
        # Rewritten with the discovered services (a scaled service that no longer exists drops out).
        self.ssh.write_file(f"{env.path}/.orbit/docker-compose.orbit.yml", compose.overlay(services), mode=0o644)
        self.log(f"Compose project “{name}”: {', '.join(s['name'] for s in services)}", "info")

    def step_backup(self):
        from apps.backups.services import backup_now

        self.log("Taking a backup before touching anything (the same one deploy.sh takes)", "info")
        backup = backup_now(self.env, trigger="pre-deploy", executor=self.ssh, on_line=self.log)
        if backup.status != "succeeded":
            raise StepFailed(f"The backup failed, so Orbit did not deploy: {backup.error}")

    def step_build(self):
        self.compose("build --pull", timeout=settings.ORBIT_COMMAND_TIMEOUT, sim=simulation.build(self.env.services))

    def step_test(self):
        self.log(f"$ {self.env.test_command}", "info")
        self.sh(self.env.test_command, timeout=settings.ORBIT_COMMAND_TIMEOUT, sim=simulation.tests())
        self.log("Tests passed.", "success")

    def step_release(self):
        project = self.env.compose_project_name or self.project.slug
        scaled = [s for s in self.env.services if s.get("scalable") and int(s.get("replicas", 1)) > 1]
        if scaled:
            # One copy first, so a start command that migrates the database runs once, then the other copies.
            ones = " ".join(f"--scale {shlex.quote(s['name'])}=1" for s in scaled)
            self.compose(f"up -d --remove-orphans {ones}", timeout=900, sim=simulation.release(self.env.services, project))
            self.compose("up -d --no-recreate", timeout=900, sim=[f" Container {project}-{s['name']}-{n}  Started" for s in scaled for n in range(2, int(s['replicas']) + 1)])
        else:
            self.compose("up -d --remove-orphans", timeout=900, sim=simulation.release(self.env.services, project))
        self.sh("docker image prune -f --filter 'until=168h' >/dev/null 2>&1 || true", sim=[], quiet=True)

    def step_health(self):
        env = self.env
        if self.server.simulated:
            for line in simulation.health(env.domain, env.health_path):
                self.ssh.run("true", on_line=self.log, sim=[line])
            return
        deadline = time.monotonic() + 180
        problem = ""
        while time.monotonic() < deadline:
            states = self.compose("ps -a --format '{{.Service}}\t{{.State}}\t{{.Health}}\t{{.ExitCode}}'", quiet=True, check=False).output
            problem = ""
            waiting = False
            for line in states.splitlines():
                parts = (line.split("\t") + ["", "", "", ""])[:4]
                service, state, health, code = parts
                if not service:
                    continue
                if state in ("exited", "dead") and code not in ("0", ""):
                    problem = f"{service} stopped (exit code {code}). Its last lines:"
                elif state == "restarting" or health == "unhealthy":
                    problem = f"{service} is {state if state == 'restarting' else 'unhealthy'}."
                elif health == "starting" or state == "created":
                    waiting = True
            if problem and "stopped" in problem:
                break
            if not problem and not waiting:
                break
            time.sleep(5)
        if problem:
            service = problem.split()[0]
            self.log(problem, "error")
            self.compose(f"logs --tail 30 --no-color {shlex.quote(service)}", check=False)
            raise StepFailed(problem.removesuffix(" Its last lines:"))
        self.log("All containers are running.", "success")

        path = env.health_path or "/"
        if path.startswith("http"):
            curl = f"curl -fsS -o /dev/null -w '%{{http_code}}' --max-time 10 {shlex.quote(path)}"
            shown = path
        elif env.domain:
            # Through the proxy, TLS included, without depending on DNS: --resolve sends the domain to this machine.
            curl = f"curl -sSk -o /dev/null -w '%{{http_code}}' --max-time 10 --resolve {env.domain}:443:127.0.0.1 https://{env.domain}{path}"
            shown = f"https://{env.domain}{path}"
        else:
            curl = f"curl -sS -o /dev/null -w '%{{http_code}}' --max-time 10 http://127.0.0.1{path}"
            shown = f"http://{self.server.ipv4}{path}"
        self.log(f"GET {shown}", "info")
        code = ""
        for _attempt in range(24):
            code = self.ssh.run(curl, check=False).output.strip()[-3:]
            if code.startswith(("2", "3")):
                self.log(f"Answered {code}.", "success")
                if env.domain and not path.startswith("http"):
                    self._check_certificate(env.domain)
                return
            time.sleep(5)
        raise StepFailed(f"{shown} did not answer with a success (last status: {code or 'no answer'}).")

    def step_reference(self):
        """The catalog and the other reference data, when a newer release than the one this environment has was pushed.
        After the health check: the new code (and its migrations) is live. A failure here does not undo a healthy release:
        the step is marked failed, the journal says so, and Project > Reference data applies it again in one click."""
        from apps.refdata.models import ReferenceSync
        from apps.refdata.services import run_sync

        release = self.reference_release
        sync = ReferenceSync.objects.create(environment=self.env, release=release, trigger=ReferenceSync.Trigger.DEPLOY,
                                            created_by=self.d.created_by)
        sync = run_sync(sync, ssh=self.ssh, on_line=self.log)
        if sync.status == ReferenceSync.Status.SUCCEEDED:
            self.log(f"Reference data {release.version} is in place.", "success")
            return True
        self.log(f"Reference data {release.version} was not applied: {sync.error}", "error")
        return False

    def _check_certificate(self, domain):
        """The answer above ignores the certificate (-k): visitors do not. A missing certificate does not fail the
        deployment (the app works, and Let's Encrypt can take a minute), but it is said loudly."""
        check = f"curl -sS -o /dev/null --max-time 10 --resolve {domain}:443:127.0.0.1 https://{domain}/ 2>&1 && echo CERT_OK"
        for _attempt in range(6):
            out = self.ssh.run(check, check=False, sim=["CERT_OK"]).output
            if "CERT_OK" in out:
                self.log(f"HTTPS certificate for {domain} is valid.", "success")
                return
            time.sleep(10)
        self.log(
            f"Browsers will refuse https://{domain}: the server shows no valid certificate for it ({out.strip().splitlines()[-1][:160] if out.strip() else 'no answer'}). "
            "Check that the proxy requests one for this domain (Traefik: a Host() rule or tls.domains on the router) and that ports 80/443 are reachable.",
            "error",
        )

    # --- rollback ------------------------------------------------------------------------------------------------------

    def rollback(self) -> bool:
        self.step_key = "rollback"
        Step.objects.create(deployment=self.d, key="rollback", name="Roll back to the previous version", position=len(STEPS))
        self.set_step("rollback", Step.Status.RUNNING)
        previous = self.d.previous_sha
        self.log(f"Rolling back to {previous[:7]}, the version that was live before.", "info")
        try:
            self.sh(f"git checkout --force --quiet {shlex.quote(previous)}", sim=[f"HEAD is now at {previous[:7]}"])
            self.compose("build", timeout=settings.ORBIT_COMMAND_TIMEOUT, sim=simulation.build(self.env.services)[-3:])
            self.compose("up -d --remove-orphans", timeout=900, sim=simulation.release(self.env.services, self.env.compose_project_name or self.project.slug))
        except CommandError as exc:
            self.log(f"The rollback failed too: {exc}", "error")
            self.set_step("rollback", Step.Status.FAILED)
            self.flush()
            return False
        self.log(f"Rolled back. {previous[:7]} is live again.", "success")
        self.set_step("rollback", Step.Status.SUCCEEDED)
        self.flush()
        return True

    # --- outcome -------------------------------------------------------------------------------------------------------

    def finish(self, status, error="", live_untouched=False):
        if self.ssh is not None:
            self.ssh.close()
        now = timezone.now()
        with transaction.atomic():
            Deployment.objects.filter(pk=self.d.pk).update(status=status, finished_at=now, error=error[:5000])
            env = Environment.objects.select_for_update().get(pk=self.env.pk)
            if status == Deployment.Status.SUCCEEDED:
                env.status = Environment.Status.LIVE
                env.current_deployment_id = self.d.pk
            elif status in (Deployment.Status.ROLLED_BACK, Deployment.Status.CANCELLED) or (live_untouched and env.current_deployment_id):
                env.status = Environment.Status.LIVE if env.current_deployment_id else Environment.Status.NEW
            else:
                env.status = Environment.Status.FAILED
            env.save(update_fields=["status", "current_deployment"])
        broadcast(f"deployment_{self.d.pk}", {"type": "status", "status": status, "error": error[:500]})
        broadcast("activity", {"type": "deployment", "id": self.d.pk, "status": status})

        label = f"{self.env} #{self.d.number}"
        link = f"/deployments/{self.d.pk}"
        if status == Deployment.Status.SUCCEEDED:
            took = int((now - (self.d.started_at or now)).total_seconds()) if self.d.started_at else None
            record("deployment.succeeded", f"{label} is live ({(self.sha or '')[:7]})", target=self.d, project_id=self.project.id, level="success", link=link, duration=took)
        elif status == Deployment.Status.ROLLED_BACK:
            record("deployment.rolled_back", f"{label} failed and was rolled back to {self.d.previous_sha[:7]}", target=self.d, project_id=self.project.id, level="warning", link=link)
        elif status == Deployment.Status.FAILED:
            suffix = " The live version was not changed." if live_untouched and self.env.current_deployment_id else ""
            record("deployment.failed", f"{label} failed: {error[:160]}{suffix}", target=self.d, project_id=self.project.id, level="error", link=link)
        else:
            record("deployment.cancelled", f"{label} was cancelled", target=self.d, project_id=self.project.id, level="warning", link=link)


def run(deployment_id):
    deployment = Deployment.objects.select_related("environment__project", "environment__server", "environment__current_deployment").get(pk=deployment_id)
    Run(deployment).execute()
