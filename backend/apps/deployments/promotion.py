"""Promotion: put the exact version tested on one environment (staging) live on another (production).

A promotion is an ordinary deployment of the target environment pinned to the source's live commit: the target keeps
its own server, domain, variables, database and backups. Only the code moves. The pipeline does the rest exactly as
for any update: backup before touching anything, build, tests, release, health check, rollback on failure, and the
project's pending reference data after the health check. Usage data never moves between environments."""

from apps.projects.models import Environment
from config.exceptions import OrbitError

from .models import Deployment


def _filled_keys(env):
    return {v.key for v in env.variables.all() if (v.value or "").strip()}


def sources_for(target):
    """The project's other environments that have a version online."""
    return [
        e for e in Environment.objects.filter(project_id=target.project_id).exclude(pk=target.pk)
        .select_related("current_deployment").order_by("created_at")
        if e.current_deployment and e.current_deployment.status == Deployment.Status.SUCCEEDED and e.current_deployment.commit_sha
    ]


def compare_url(repo_url, base, head):
    repo = repo_url.strip()
    if repo.startswith("git@github.com:"):
        repo = "https://github.com/" + repo.removeprefix("git@github.com:")
    if not repo.startswith("https://github.com/") or not base or not head:
        return ""
    return f"{repo.removesuffix('.git').rstrip('/')}/compare/{base}...{head}"


def plan(target, source):
    """What promoting `source` onto `target` would do, and what to look at first."""
    from apps.projects.serializers import deployment_summary as summary
    from apps.refdata.services import pending_release

    if source.project_id != target.project_id or source.pk == target.pk:
        raise OrbitError("Choose another environment of the same project.", code="invalid")
    version = source.current_deployment
    if not version or version.status != Deployment.Status.SUCCEEDED or not version.commit_sha:
        raise OrbitError(f"{source.name} has no version online to promote.", code="nothing_live")
    live = target.current_deployment
    missing = sorted(_filled_keys(source) - _filled_keys(target))
    reference = pending_release(target)
    warnings = []
    if missing:
        warnings.append({
            "code": "missing_variables",
            "title": f"{len(missing)} variable{'s' if len(missing) > 1 else ''} set on {source.name} but missing on {target.name}",
            "detail": "The new version may need them: add them to " + target.name + " (Variables tab) before promoting: " + ", ".join(missing),
        })
    if (version.branch or source.branch) != target.branch:
        warnings.append({
            "code": "other_branch",
            "title": f"This commit comes from {version.branch or source.branch}, {target.name} follows {target.branch}",
            "detail": f"Merge it into {target.branch}, or the next push to {target.branch} will replace it on {target.name}."
            if target.ci_mode == Environment.CIMode.ORBIT else f"Merge it into {target.branch} so the next deployment keeps it.",
        })
    if not target.server_id:
        warnings.append({"code": "no_server", "title": f"{target.name} has no server", "detail": "Choose one in its Settings tab."})
    if target.status in (Environment.Status.DEPLOYING, Environment.Status.WAITING):
        warnings.append({"code": "busy", "title": f"{target.name} is already deploying", "detail": "The promotion will wait its turn."})
    return {
        "source": {"id": source.pk, "name": source.name, "kind": source.kind, "branch": source.branch, "domain": source.domain},
        "target": {"id": target.pk, "name": target.name, "kind": target.kind, "branch": target.branch, "domain": target.domain},
        "version": summary(version) | {"branch": version.branch, "commit_author": version.commit_author},
        "live": summary(live),
        "same_version": bool(live and live.commit_sha == version.commit_sha),
        "compare_url": compare_url(target.project.repo_url, live.commit_sha if live else "", version.commit_sha),
        "backup_first": target.pre_deploy_backup,
        "rollback_on_failure": target.rollback_on_failure,
        "tests": bool(target.test_command.strip()),
        "reference": {"version": reference.version, "rows": reference.rows} if reference else None,
        "missing_variables": missing,
        "warnings": warnings,
    }
