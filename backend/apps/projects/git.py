"""Talking to the repository from Orbit itself (not from a server): checking that the repository is readable and
listing branches, before anything is deployed. Uses the project's deploy key for SSH URLs."""

import os
import re
import subprocess
import tempfile

from apps.servers.keys import generate_keypair


class GitError(Exception):
    pass


def ensure_deploy_key(project):
    if not project.deploy_key_private:
        private, public, _ = generate_keypair(f"orbit-deploy-{project.slug}")
        project.deploy_key_private = private
        project.deploy_key_public = public
        project.save(update_fields=["deploy_key_private", "deploy_key_public"])


HTTPS_REPO = re.compile(r"^https://(?P<host>[\w.-]+)/(?P<path>[\w.-]+/[\w./-]+?)(\.git)?/?$")


def to_ssh_url(url: str) -> str:
    """https://github.com/owner/repo(.git) -> git@github.com:owner/repo.git. SSH URLs are returned as they are."""
    m = HTTPS_REPO.match(url.strip())
    return f"git@{m['host']}:{m['path']}.git" if m else url


def probe(url: str) -> str:
    """"public" | "private" for an HTTPS URL, before any project exists. Never uses credentials: a private repository
    answers like a missing one, so both read as "private" (the deploy key step then tells which it is)."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "true"}
    try:
        result = subprocess.run(["git", "ls-remote", "--heads", url], capture_output=True, text=True, timeout=20, env=env, check=False)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return "public"  # cannot tell: keep the URL as given, the deployment says more if it fails
    return "public" if result.returncode == 0 else "private"


def ls_remote(project) -> dict:
    """{"branches": {name: sha}, "default": name}. Raises GitError with a message a beginner can act on."""
    if not project.repo_url:
        raise GitError("No repository URL.")
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    key_path = None
    try:
        if project.uses_ssh_git:
            ensure_deploy_key(project)
            handle, key_path = tempfile.mkstemp(prefix="orbit-key-")
            with os.fdopen(handle, "w") as f:
                f.write(project.deploy_key_private)
            os.chmod(key_path, 0o600)
            env["GIT_SSH_COMMAND"] = f"ssh -i {key_path} -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=/dev/null"
        result = subprocess.run(
            ["git", "ls-remote", "--symref", project.repo_url],
            capture_output=True, text=True, timeout=30, env=env, check=False,
        )
    except FileNotFoundError as exc:
        raise GitError("git is not installed where Orbit runs.") from exc
    except subprocess.TimeoutExpired as exc:
        raise GitError("The repository did not answer within 30 seconds.") from exc
    finally:
        if key_path:
            os.unlink(key_path)

    if result.returncode != 0:
        err = result.stderr.strip()
        if "Permission denied" in err or "Could not read from remote" in err:
            raise GitError("The repository refused Orbit's deploy key. Add it to the repository (Settings > Deploy keys, read-only).")
        if "Authentication failed" in err or "could not read Username" in err or "terminal prompts disabled" in err:
            raise GitError("This repository is private. Use its SSH URL (git@github.com:owner/repo.git) and add Orbit's deploy key.")
        if "not found" in err.lower() or "does not exist" in err.lower():
            raise GitError("No repository at this URL (check the spelling, or it is private: use the SSH URL).")
        raise GitError(err.splitlines()[-1] if err else "git ls-remote failed.")

    branches, default = {}, None
    for line in result.stdout.splitlines():
        if line.startswith("ref: ") and line.endswith("\tHEAD"):
            default = line[5:].split("\t")[0].removeprefix("refs/heads/")
        parts = line.split("\t")
        if len(parts) == 2 and parts[1].startswith("refs/heads/"):
            branches[parts[1].removeprefix("refs/heads/")] = parts[0]
    return {"branches": branches, "default": default}
