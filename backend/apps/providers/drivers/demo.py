"""A cloud that only exists in Orbit's database. Servers from it are simulated end to end (provisioning, SSH, Docker,
deployments, metrics, backups), so a newcomer can walk the whole product before spending a cent. Addresses come from
TEST-NET-3 (203.0.113.0/24), which is reserved for documentation and never routed."""

import random
import secrets

from .base import Driver, MachineState, Region, Size, tier_sizes


class DemoDriver(Driver):
    kind = "demo"
    simulated = True

    def verify(self):
        return "Demo cloud (simulated, free)"

    def regions(self):
        return [
            Region("yul", "Montreal", "Montreal", "CA"),
            Region("yyz", "Toronto", "Toronto", "CA"),
            Region("iad", "Ashburn", "Virginia", "US"),
            Region("dfw", "Dallas", "Texas", "US"),
            Region("sjc", "San Jose", "California", "US"),
        ]

    def sizes(self, region=None):
        return tier_sizes(
            [
                Size("demo-1", "Nano", 1, 1, 25, 0.0, note="simulated"),
                Size("demo-2", "Small", 2, 2, 40, 0.0, note="simulated"),
                Size("demo-4", "Medium", 2, 4, 80, 0.0, note="simulated"),
                Size("demo-8", "Large", 4, 8, 160, 0.0, note="simulated"),
                Size("demo-16", "XL", 8, 16, 240, 0.0, note="simulated"),
            ]
        )

    def ensure_ssh_key(self, name, public_key, region=None):
        return "demo-key"

    def create_machine(self, *, name, region, size, ssh_key_id, user_data, public_key=""):
        return MachineState(id=f"demo-{secrets.token_hex(4)}", status="running", ipv4=f"203.0.113.{random.randint(10, 250)}")

    def get_machine(self, machine_id, meta=None):
        return MachineState(id=machine_id, status="running", ipv4=(meta or {}).get("ipv4", ""))

    def resize_machine(self, machine_id, size, meta=None, on_step=None):
        if on_step:
            on_step(f"Resizing the simulated server to {size}")

    def reboot_machine(self, machine_id, meta=None):
        return None

    def delete_machine(self, machine_id, meta=None):
        return None
