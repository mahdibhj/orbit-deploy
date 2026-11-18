"""The shell Orbit runs on servers, in one place so it can be read and audited.

The bootstrap is idempotent: it is the cloud-init user data of a new cloud machine, and the same script run over SSH
on a server you bring yourself. It installs Docker + Compose, a firewall (22/80/443), fail2ban, automatic security
updates, bounded Docker logs, a swap file on small machines, and turns off SSH passwords."""

import shlex

from django.conf import settings

BOOTSTRAP = r"""#!/bin/bash
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
echo "==> Orbit bootstrap starting"
mkdir -p /var/lib/orbit {root} /var/backups/orbit

# Cloud images that log in as a default user (AWS: ubuntu) also let Orbit in as root, with the same key.
for u in ubuntu admin ec2-user; do
  if [ -f /home/$u/.ssh/authorized_keys ]; then mkdir -p /root/.ssh && cp /home/$u/.ssh/authorized_keys /root/.ssh/authorized_keys && chmod 600 /root/.ssh/authorized_keys; fi
done
{authorize}

if [ ! -f /swapfile ] && [ "$(awk '/MemTotal/ {{print $2}}' /proc/meminfo)" -lt 4000000 ]; then
  echo "==> Adding a 2 GB swap file (small machine: a cold Next.js build needs it)"
  fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile >/dev/null && swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

echo "==> Installing base packages"
apt-get update -y -qq
apt-get install -y -qq ca-certificates curl git ufw fail2ban unattended-upgrades jq gzip >/dev/null

if ! command -v docker >/dev/null 2>&1; then
  echo "==> Installing Docker Engine + Compose"
  curl -fsSL https://get.docker.com | sh >/dev/null
fi
mkdir -p /etc/docker
cat > /etc/docker/daemon.json <<'JSON'
{{"log-driver": "json-file", "log-opts": {{"max-size": "10m", "max-file": "5"}}, "live-restore": true}}
JSON
systemctl enable docker >/dev/null 2>&1 || true
systemctl restart docker

echo "==> Firewall: SSH, HTTP and HTTPS only"
ufw default deny incoming >/dev/null
ufw default allow outgoing >/dev/null
ufw allow 22/tcp >/dev/null
ufw allow 80/tcp >/dev/null
ufw allow 443/tcp >/dev/null
ufw --force enable >/dev/null

echo "==> SSH: keys only"
sed -i -E 's/^#?PasswordAuthentication .*/PasswordAuthentication no/' /etc/ssh/sshd_config
sed -i -E 's/^#?PermitRootLogin .*/PermitRootLogin prohibit-password/' /etc/ssh/sshd_config
systemctl reload ssh 2>/dev/null || systemctl reload sshd 2>/dev/null || true
systemctl enable --now fail2ban >/dev/null 2>&1 || true

touch /var/lib/orbit/ready
echo "==> Orbit bootstrap done: $(docker --version)"
"""


def bootstrap_script(public_key: str = "") -> str:
    authorize = ""
    if public_key:
        quoted = shlex.quote(public_key.strip())
        authorize = (
            "mkdir -p /root/.ssh && touch /root/.ssh/authorized_keys && chmod 600 /root/.ssh/authorized_keys\n"
            f"grep -qF {quoted} /root/.ssh/authorized_keys || echo {quoted} >> /root/.ssh/authorized_keys"
        )
    return BOOTSTRAP.format(root=settings.ORBIT_SERVER_ROOT, authorize=authorize)


FACTS = "echo \"OS $(. /etc/os-release && echo $PRETTY_NAME)\"; echo \"DOCKER $(docker --version 2>/dev/null | sed -E 's/Docker version ([^,]+).*/\\1/')\"; test -f /var/lib/orbit/ready && echo READY || echo NOTREADY"

METRICS = (
    "s1=$(head -1 /proc/stat); sleep 1; s2=$(head -1 /proc/stat); echo \"CPU1 $s1\"; echo \"CPU2 $s2\"; "
    "echo \"LOAD $(cut -d' ' -f1 /proc/loadavg)\"; "
    "awk '/MemTotal/ {t=$2} /MemAvailable/ {a=$2} END {print \"MEM\", t*1024, (t-a)*1024}' /proc/meminfo; "
    "df -B1 / | awk 'NR==2 {print \"DISK\", $2, $3}'; "
    "docker stats --no-stream --format 'STAT {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}\t{{.MemPerc}}' 2>/dev/null || true; "
    "docker ps -a --format 'PS {{.Names}}\t{{.Label \"com.docker.compose.project\"}}\t{{.Label \"com.docker.compose.service\"}}\t{{.State}}\t{{.Status}}\t{{.Image}}' 2>/dev/null || true"
)


def _cpu_percent(first: str, second: str) -> float:
    a = [int(x) for x in first.split()[1:]]
    b = [int(x) for x in second.split()[1:]]
    idle_a, idle_b = a[3] + (a[4] if len(a) > 4 else 0), b[3] + (b[4] if len(b) > 4 else 0)
    total = sum(b) - sum(a)
    return round(100 * (1 - (idle_b - idle_a) / total), 1) if total > 0 else 0.0


def parse_metrics(output: str) -> dict:
    data = {"cpu_percent": 0.0, "load1": 0.0, "memory_total": 0, "memory_used": 0, "disk_total": 0, "disk_used": 0}
    cpu1 = cpu2 = None
    stats, containers = {}, []
    for line in output.splitlines():
        tag, _, rest = line.partition(" ")
        if tag == "CPU1":
            cpu1 = rest
        elif tag == "CPU2":
            cpu2 = rest
        elif tag == "LOAD":
            data["load1"] = float(rest or 0)
        elif tag == "MEM":
            total, used = rest.split()
            data["memory_total"], data["memory_used"] = int(float(total)), int(float(used))
        elif tag == "DISK":
            total, used = rest.split()
            data["disk_total"], data["disk_used"] = int(total), int(used)
        elif tag == "STAT":
            parts = rest.split("\t")
            if len(parts) >= 4:
                stats[parts[0]] = {"cpu": _pct(parts[1]), "mem_usage": parts[2], "mem": _pct(parts[3])}
        elif tag == "PS":
            parts = rest.split("\t")
            if len(parts) >= 6:
                name, project, service, state, status, image = parts[:6]
                containers.append({"name": name, "project": project, "service": service, "state": state, "status": status, "image": image})
    if cpu1 and cpu2:
        data["cpu_percent"] = _cpu_percent(cpu1, cpu2)
    for c in containers:
        c.update(stats.get(c["name"], {"cpu": 0.0, "mem": 0.0, "mem_usage": ""}))
    data["memory_percent"] = round(100 * data["memory_used"] / data["memory_total"], 1) if data["memory_total"] else 0.0
    data["disk_percent"] = round(100 * data["disk_used"] / data["disk_total"], 1) if data["disk_total"] else 0.0
    data["containers"] = containers
    return data


def _pct(value: str) -> float:
    try:
        return float(value.strip().rstrip("%") or 0)
    except ValueError:
        return 0.0


def firewall_script(rules: list[dict]) -> str:
    """Rebuilds the ufw rule set from Orbit's list. Existing SSH sessions survive the reset (connection tracking)."""
    lines = ["ufw --force reset >/dev/null", "ufw default deny incoming >/dev/null", "ufw default allow outgoing >/dev/null"]
    for rule in rules:
        port = str(rule["port"]).replace("-", ":")
        proto = rule.get("protocol", "tcp")
        source = rule.get("source", "any")
        if source in ("any", "", "0.0.0.0/0"):
            lines.append(f"ufw allow {shlex.quote(port)}/{proto} >/dev/null")
        else:
            lines.append(f"ufw allow from {shlex.quote(source)} to any port {shlex.quote(port)} proto {proto} >/dev/null")
    lines += ["ufw --force enable >/dev/null", "ufw status numbered"]
    return "\n".join(lines)
