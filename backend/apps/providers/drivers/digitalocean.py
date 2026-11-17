"""DigitalOcean (https://docs.digitalocean.com/reference/api/). Control panel > API > Generate New Token (read + write)."""

from .base import Driver, MachineState, ProviderError, Region, Size, tier_sizes
from .http import RestClient, wait_until

# Datacenter slug prefix -> country, so Orbit can list only the countries you sell in.
COUNTRIES = {"nyc": "US", "sfo": "US", "atl": "US", "tor": "CA", "ams": "NL", "lon": "GB", "fra": "DE", "sgp": "SG", "blr": "IN", "syd": "AU"}

STATUS = {"active": "running", "new": "provisioning", "off": "off", "archive": "off"}


class DigitalOceanDriver(Driver):
    kind = "digitalocean"

    def __init__(self, credentials):
        super().__init__(credentials)
        self.api = RestClient("https://api.digitalocean.com/v2", self.credentials.get("token", ""), "DigitalOcean")

    def verify(self):
        account = self.api.get("/account")["account"]
        if account.get("status") != "active":
            raise ProviderError("This DigitalOcean account is not active (billing or e-mail verification pending?).")
        return account.get("email", "DigitalOcean account")

    def regions(self):
        data = self.api.get("/regions", params={"per_page": 200})
        return [Region(id=r["slug"], name=r["name"], country=COUNTRIES.get(r["slug"][:3], "")) for r in data["regions"] if r.get("available")]

    def sizes(self, region=None):
        data = self.api.get("/sizes", params={"per_page": 200})
        sizes = []
        for s in data["sizes"]:
            if not s.get("available") or (region and region not in s.get("regions", [])):
                continue
            sizes.append(
                Size(
                    id=s["slug"],
                    name=s.get("description") or s["slug"],
                    vcpus=s["vcpus"],
                    memory_gb=round(s["memory"] / 1024, 1),
                    disk_gb=s["disk"],
                    price_monthly=float(s["price_monthly"]),
                    price_hourly=float(s["price_hourly"]),
                    regions=s.get("regions"),
                    note=s["slug"],
                )
            )
        return tier_sizes(sorted(sizes, key=lambda s: s.price_monthly))

    def ensure_ssh_key(self, name, public_key, region=None):
        wanted = " ".join(public_key.split()[:2])
        for key in self.api.get("/account/keys", params={"per_page": 200})["ssh_keys"]:
            if " ".join(key["public_key"].split()[:2]) == wanted:
                return str(key["id"])
        return str(self.api.post("/account/keys", {"name": name, "public_key": public_key})["ssh_key"]["id"])

    def create_machine(self, *, name, region, size, ssh_key_id, user_data, public_key=""):
        body = {
            "name": name,
            "region": region,
            "size": size,
            "image": "ubuntu-24-04-x64",
            "ssh_keys": [int(ssh_key_id)],
            "user_data": user_data,
            "ipv6": True,
            "monitoring": True,
            "tags": ["orbit"],
        }
        return self._state(self.api.post("/droplets", body)["droplet"])

    def get_machine(self, machine_id, meta=None):
        return self._state(self.api.get(f"/droplets/{machine_id}")["droplet"])

    def _state(self, droplet):
        networks = droplet.get("networks") or {}
        v4 = next((n["ip_address"] for n in networks.get("v4", []) if n.get("type") == "public"), "")
        v6 = next((n["ip_address"] for n in networks.get("v6", []) if n.get("type") == "public"), "")
        return MachineState(id=str(droplet["id"]), status=STATUS.get(droplet.get("status"), "unknown"), ipv4=v4, ipv6=v6)

    def _action(self, machine_id, body):
        action_id = self.api.post(f"/droplets/{machine_id}/actions", body)["action"]["id"]

        def done():
            status = self.api.get(f"/actions/{action_id}")["action"]["status"]
            if status == "errored":
                raise ProviderError(f"DigitalOcean could not {body['type'].replace('_', ' ')} the droplet.")
            return status == "completed"

        wait_until(done, timeout=900, what=f"DigitalOcean to {body['type'].replace('_', ' ')}")

    def resize_machine(self, machine_id, size, meta=None, on_step=None):
        step = on_step or (lambda _m: None)
        step("Powering the droplet off")
        self._action(machine_id, {"type": "power_off"})
        step(f"Resizing to {size} (CPU and RAM only, the disk stays, so you can size back down)")
        self._action(machine_id, {"type": "resize", "size": size, "disk": False})
        step("Powering the droplet on")
        self._action(machine_id, {"type": "power_on"})

    def reboot_machine(self, machine_id, meta=None):
        self._action(machine_id, {"type": "reboot"})

    def delete_machine(self, machine_id, meta=None):
        self.api.delete(f"/droplets/{machine_id}")
