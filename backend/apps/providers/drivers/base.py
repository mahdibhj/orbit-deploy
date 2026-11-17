"""The contract every cloud driver fulfils. Orbit only ever needs a handful of things from a cloud: where it can put a
machine, what sizes exist and what they cost, create/inspect/resize/reboot/delete one machine, and register a public
SSH key. Everything after the machine is up (Docker, firewall, deployments) goes over SSH and is provider-agnostic."""

from dataclasses import asdict, dataclass, field


class ProviderError(Exception):
    """A message meant for a human: what went wrong at the provider, and what to do about it."""


@dataclass
class Region:
    id: str
    name: str
    city: str = ""
    country: str = ""

    def as_dict(self):
        return asdict(self)


@dataclass
class Size:
    id: str
    name: str
    vcpus: int
    memory_gb: float
    disk_gb: int
    price_monthly: float
    price_hourly: float = 0.0
    arch: str = "x86"
    regions: list[str] | None = None  # None: every region
    note: str = ""
    tier: str = ""  # "starter" | "recommended" | "performance": a beginner picks by tier, not by SKU

    def as_dict(self):
        return asdict(self)


@dataclass
class MachineState:
    id: str
    status: str  # "provisioning" | "running" | "off" | "unknown"
    ipv4: str = ""
    ipv6: str = ""
    meta: dict = field(default_factory=dict)


class Driver:
    kind = ""
    simulated = False

    def __init__(self, credentials: dict):
        self.credentials = credentials or {}

    def verify(self) -> str:
        """Returns a label for the account the credentials belong to; raises ProviderError if they do not work."""
        raise NotImplementedError

    def regions(self) -> list[Region]:
        raise NotImplementedError

    def sizes(self, region: str | None = None) -> list[Size]:
        raise NotImplementedError

    def ensure_ssh_key(self, name: str, public_key: str, region: str | None = None) -> str:
        raise NotImplementedError

    def create_machine(self, *, name, region, size, ssh_key_id, user_data, public_key="") -> MachineState:
        raise NotImplementedError

    def get_machine(self, machine_id: str, meta: dict | None = None) -> MachineState:
        raise NotImplementedError

    def resize_machine(self, machine_id: str, size: str, meta: dict | None = None, on_step=None) -> None:
        raise NotImplementedError

    def reboot_machine(self, machine_id: str, meta: dict | None = None) -> None:
        raise NotImplementedError

    def delete_machine(self, machine_id: str, meta: dict | None = None) -> None:
        raise NotImplementedError


def tier_sizes(sizes: list[Size]) -> list[Size]:
    """Marks three sizes a beginner can choose between without reading a spec sheet: the cheapest that runs a
    Django + Next + Postgres stack (2 GB), a comfortable one (4 GB) and a roomy one (8 GB)."""
    x86 = sorted((s for s in sizes if s.arch == "x86"), key=lambda s: s.price_monthly)
    for target, tier in ((2, "starter"), (4, "recommended"), (8, "performance")):
        candidates = [s for s in x86 if s.memory_gb >= target and not s.tier]
        if candidates:
            candidates[0].tier = tier
    return sizes
