"""How Orbit runs a command on a server.

`SSHExecutor` is the real thing (paramiko, the installation key, the server's pinned host key). `SimulatedExecutor` is
what a demo server answers with: the caller passes the lines a real run would print (`sim=`), so every pipeline reads
the same whichever executor it gets, and the demo streams believable output without any machine behind it."""

import io
import shlex
import socket
import time
from dataclasses import dataclass

import paramiko
from django.conf import settings


class CommandError(Exception):
    def __init__(self, message, exit_code=None, output=""):
        super().__init__(message)
        self.exit_code = exit_code
        self.output = output


class ConnectionFailed(CommandError):
    pass


@dataclass
class Result:
    exit_code: int
    output: str

    @property
    def ok(self):
        return self.exit_code == 0


class Executor:
    def run(self, command, *, on_line=None, check=True, timeout=None, sim=None) -> Result:
        raise NotImplementedError

    def write_file(self, path, content, mode=0o600, sim_ok=True):
        raise NotImplementedError

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class _PinnedHostKey(paramiko.MissingHostKeyPolicy):
    """First connection: remember the key. Later: the key must be the same one, or the connection is refused."""

    def __init__(self, server):
        self.server = server

    def missing_host_key(self, client, hostname, key):
        seen = f"{key.get_name()} {key.get_base64()}"
        if not self.server.host_key:
            type(self.server).objects.filter(pk=self.server.pk).update(host_key=seen)
            self.server.host_key = seen
            return
        if self.server.host_key != seen:
            raise ConnectionFailed(
                "The server's SSH host key changed since Orbit first connected. If you rebuilt the machine, clear the "
                "pinned key on the server page; otherwise someone may be intercepting the connection."
            )


class SSHExecutor(Executor):
    def __init__(self, server):
        from .keys import installation_key

        self.server = server
        self.client = paramiko.SSHClient()
        self.client.set_missing_host_key_policy(_PinnedHostKey(server))
        key = paramiko.Ed25519Key.from_private_key(io.StringIO(installation_key().private_key))
        try:
            self.client.connect(
                hostname=server.ipv4 or server.ipv6,
                port=server.ssh_port,
                username=server.ssh_user,
                pkey=key,
                timeout=settings.ORBIT_SSH_CONNECT_TIMEOUT,
                banner_timeout=settings.ORBIT_SSH_CONNECT_TIMEOUT,
                auth_timeout=settings.ORBIT_SSH_CONNECT_TIMEOUT,
                allow_agent=False,
                look_for_keys=False,
            )
        except ConnectionFailed:
            raise
        except paramiko.AuthenticationException as exc:
            raise ConnectionFailed(
                f"The server refused Orbit's SSH key for {server.ssh_user}@{server.ipv4}. Add Orbit's public key to "
                "~/.ssh/authorized_keys on the server (Infrastructure > SSH key)."
            ) from exc
        except (OSError, socket.timeout, paramiko.SSHException) as exc:
            raise ConnectionFailed(f"Could not connect to {server.ipv4}:{server.ssh_port} over SSH ({exc}).") from exc

    def run(self, command, *, on_line=None, check=True, timeout=None, sim=None):
        timeout = timeout or settings.ORBIT_COMMAND_TIMEOUT
        transport = self.client.get_transport()
        channel = transport.open_session()
        channel.set_combine_stderr(True)
        channel.settimeout(5)
        # Non-interactive, fail fast, and a pipeline fails if any part of it does (pg_dump | gzip must not hide an error).
        channel.exec_command(f"bash -c {shlex.quote('set -eo pipefail; ' + command)}")
        deadline = time.monotonic() + timeout
        output, pending = [], ""
        while True:
            if time.monotonic() > deadline:
                channel.close()
                raise CommandError(f"The command did not finish within {timeout} seconds.", output="\n".join(output))
            try:
                chunk = channel.recv(32768)
            except socket.timeout:
                if channel.exit_status_ready():
                    break
                continue
            if not chunk:
                break
            pending += chunk.decode("utf-8", errors="replace")
            *lines, pending = pending.replace("\r\n", "\n").replace("\r", "\n").split("\n")
            for line in lines:
                output.append(line)
                if on_line:
                    on_line(line)
        if pending:
            output.append(pending)
            if on_line:
                on_line(pending)
        code = channel.recv_exit_status()
        text = "\n".join(output)
        if check and code != 0:
            tail = "\n".join(output[-5:])
            raise CommandError(f"The command exited with code {code}.\n{tail}".strip(), exit_code=code, output=text)
        return Result(code, text)

    def write_file(self, path, content, mode=0o600, sim_ok=True):
        sftp = self.client.open_sftp()
        try:
            directory = path.rsplit("/", 1)[0]
            self.run(f"mkdir -p {shlex.quote(directory)}")
            # Created with the final mode before any byte is written: a secret file is never briefly world-readable.
            with sftp.open(path, "w") as handle:
                handle.chmod(mode)
                handle.write(content)
        finally:
            sftp.close()

    def close(self):
        self.client.close()


class SimulatedExecutor(Executor):
    def __init__(self, server, fail_on=None):
        self.server = server
        self.fail_on = fail_on  # tests: a substring of a command that should fail

    def run(self, command, *, on_line=None, check=True, timeout=None, sim=None):
        lines = sim() if callable(sim) else list(sim or [])
        delay = getattr(settings, "ORBIT_SIMULATION_DELAY", 0)
        for line in lines:
            if delay:
                time.sleep(delay)
            if on_line:
                on_line(line)
        if self.fail_on and self.fail_on in command:
            if check:
                raise CommandError("The command exited with code 1.", exit_code=1, output="\n".join(lines))
            return Result(1, "\n".join(lines))
        return Result(0, "\n".join(lines))

    def write_file(self, path, content, mode=0o600, sim_ok=True):
        return None


def connect(server) -> Executor:
    if server.simulated:
        return SimulatedExecutor(server)
    if not (server.ipv4 or server.ipv6):
        raise ConnectionFailed("This server has no IP address yet.")
    return SSHExecutor(server)
