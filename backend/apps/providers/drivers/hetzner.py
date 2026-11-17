"""Hetzner Cloud (https://docs.hetzner.cloud). The token belongs to one Hetzner project: Console > project > Security >
API tokens > Generate (Read & Write)."""

from .base import Driver, MachineState, ProviderError, Region, Size, tier_sizes
from .http import RestClient, wait_until

STATUS = {"running": "running", "initializing": "provisioning", "starting": "provisioning", "off": "off", "stopping": "off"}


class HetznerDriver(Driver):
    kind = "hetzner"

    def __init__(self, credentials):
        super().__init__(credentials)
        self.api = RestClient("https://api.hetzner.cloud/v1", self.credentials.get("token", ""), "Hetzner")

    def verify(self):
        self.api.get("/servers", params={"per_page": 1})
        return "Hetzner Cloud project"

    def regions(self):
        data = self.api.get("/locations")
        return [Region(id=loc["name"], name=loc["description"], city=loc.get("city", ""), country=loc.get("country", "")) for loc in data["locations"]]

    def sizes(self, region=None):
        data = self.api.get("/server_types", params={"per_page": 50})
        sizes = []
        for t in data["server_types"]:
            if t.get("deprecated") or t.get("deprecation"):
                continue
            prices = t.get("prices", [])
            available = [p["location"] for p in prices]
            if region and region not in available:
                continue
            price = next((p for p in prices if p["location"] == region), prices[0] if prices else None)
            if price is None:
                continue
            sizes.append(
                Size(
                    id=t["name"],
                    name=t["name"].upper(),
                    vcpus=t["cores"],
                    memory_gb=float(t["memory"]),
                    disk_gb=int(t["disk"]),
                    price_monthly=round(float(price["price_monthly"]["gross"]), 2),
                    price_hourly=round(float(price["price_hourly"]["gross"]), 4),
                    arch="arm" if t.get("architecture") == "arm" else "x86",
                    regions=available,
                    note="dedicated vCPU" if t.get("cpu_type") == "dedicated" else "shared vCPU",
                )
            )
        return tier_sizes(sorted(sizes, key=lambda s: s.price_monthly))

    def ensure_ssh_key(self, name, public_key, region=None):
        wanted = " ".join(public_key.split()[:2])
        for key in self.api.get("/ssh_keys", params={"per_page": 50})["ssh_keys"]:
            if " ".join(key["public_key"].split()[:2]) == wanted:
                return str(key["id"])
        return str(self.api.post("/ssh_keys", {"name": name, "public_key": public_key})["ssh_key"]["id"])

    def create_machine(self, *, name, region, size, ssh_key_id, user_data, public_key=""):
        body = {
            "name": name,
            "server_type": size,
            "image": "ubuntu-24.04",
            "location": region,
            "ssh_keys": [int(ssh_key_id)],
            "user_data": user_data,
            "labels": {"managed-by": "orbit"},
            "public_net": {"enable_ipv4": True, "enable_ipv6": True},
        }
        server = self.api.post("/servers", body)["server"]
        return self._state(server)

    def get_machine(self, machine_id, meta=None):
        return self._state(self.api.get(f"/servers/{machine_id}")["server"])

    def _state(self, server):
        net = server.get("public_net") or {}
        ipv6 = ((net.get("ipv6") or {}).get("ip") or "").replace("/64", "1") if net.get("ipv6") else ""
        return MachineState(
            id=str(server["id"]),
            status=STATUS.get(server.get("status"), "unknown"),
            ipv4=(net.get("ipv4") or {}).get("ip", ""),
            ipv6=ipv6,
        )

    def _action(self, machine_id, action, body=None):
        result = self.api.post(f"/servers/{machine_id}/actions/{action}", body or {})
        action_id = result["action"]["id"]

        def done():
            status = self.api.get(f"/actions/{action_id}")["action"]["status"]
            if status == "error":
                raise ProviderError(f"Hetzner could not {action.replace('_', ' ')} the server.")
            return status == "success"

        wait_until(done, timeout=900, what=f"Hetzner to {action.replace('_', ' ')}")

    def resize_machine(self, machine_id, size, meta=None, on_step=None):
        step = on_step or (lambda _m: None)
        step("Powering the server off")
        self._action(machine_id, "poweroff")
        step(f"Changing the server type to {size}")
        # upgrade_disk=False keeps the disk size, so the server can be resized back down later.
        self._action(machine_id, "change_type", {"server_type": size, "upgrade_disk": False})
        step("Powering the server on")
        self._action(machine_id, "poweron")

    def reboot_machine(self, machine_id, meta=None):
        self._action(machine_id, "reboot")

    def delete_machine(self, machine_id, meta=None):
        self.api.delete(f"/servers/{machine_id}")
