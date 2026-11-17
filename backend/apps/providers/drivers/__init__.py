from .base import Driver, MachineState, ProviderError, Region, Size  # noqa: F401


def get_driver(kind: str, credentials: dict) -> Driver:
    if kind == "hetzner":
        from .hetzner import HetznerDriver

        return HetznerDriver(credentials)
    if kind == "digitalocean":
        from .digitalocean import DigitalOceanDriver

        return DigitalOceanDriver(credentials)
    if kind == "aws":
        from .aws import AWSDriver

        return AWSDriver(credentials)
    if kind == "ovh":
        from .ovh import OVHDriver

        return OVHDriver(credentials)
    if kind == "demo":
        from .demo import DemoDriver

        return DemoDriver(credentials)
    raise ProviderError(f"Unknown provider: {kind}")
