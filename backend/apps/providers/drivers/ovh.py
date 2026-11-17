"""OVHcloud Public Cloud (https://ca.api.ovh.com/console/#/cloud). Instances live in a Public Cloud project.

Credentials are the OVH API trio (application key + application secret + consumer key) plus the project ID. Every call
is signed: `$1$` + SHA1(secret + consumer key + method + URL + body + timestamp), against OVH's clock (/auth/time).
The token page (createToken) generates the three keys at once with the right scope: GET/POST/PUT/DELETE on
/cloud/project/*.

Sizes are OVH flavors (b3-8, d2-4…). Their IDs differ per region, so Orbit stores the flavor *name* and resolves the ID
in the server's region when it creates or resizes. Ubuntu images log in as `ubuntu`; the bootstrap lets root in with
the same key, like on AWS. Prices come from OVH's public catalog (hourly billing, VAT excluded)."""

import hashlib
import json
import time

import httpx

from .base import Driver, MachineState, ProviderError, Region, Size, tier_sizes
from .http import wait_until

# OVHcloud Canada (ca.ovh.com, CAD), US (us.ovhcloud.com, USD) and Europe (ovh.com, EUR) are separate accounts.
ENDPOINTS = {
    "ovh-ca": ("https://ca.api.ovh.com/1.0", "CA"),
    "ovh-us": ("https://api.us.ovhcloud.com/1.0", "US"),
    "ovh-eu": ("https://eu.api.ovh.com/1.0", "FR"),
}

# OVH region codes start with a site code: BHS5, TOR1, US-EAST-VA-1, US-WEST-OR-1… Orbit lists only the regions of the
# countries in ORBIT_MARKETS when it is set (every region otherwise).
SITES = [
    ("BHS", "Beauharnois, Quebec", "CA"),
    ("TOR", "Toronto, Ontario", "CA"),
    ("CA-EAST-TOR", "Toronto, Ontario", "CA"),
    ("US-EAST-VA", "Vint Hill, Virginia", "US"),
    ("US-WEST-OR", "Hillsboro, Oregon", "US"),
    ("US-EAST-LZ", "US East (local zone)", "US"),
    ("US-WEST-LZ", "US West (local zone)", "US"),
    ("EU-WEST-PAR", "Paris (3 zones)", "FR"),
    ("EU-SOUTH-MIL", "Milan (3 zones)", "IT"),
    ("GRA", "Gravelines", "FR"),
    ("SBG", "Strasbourg", "FR"),
    ("RBX", "Roubaix", "FR"),
    ("DE", "Frankfurt", "DE"),
    ("UK", "London", "GB"),
    ("WAW", "Warsaw", "PL"),
    ("SGP", "Singapore", "SG"),
    ("SYD", "Sydney", "AU"),
    ("YNM", "Mumbai", "IN"),
]

# General purpose (b), discovery (d), CPU (c) and RAM (r) flavors. GPU, Windows, IOPS and metal flavors are left out:
# they cost a lot and the stack Orbit deploys does not need them.
FAMILIES = ("d2-", "b2-", "b3-", "c2-", "c3-", "r2-", "r3-")

STATUS = {
    "ACTIVE": "running",
    "BUILD": "provisioning",
    "BUILDING": "provisioning",
    "REBUILD": "provisioning",
    "RESIZE": "provisioning",
    "VERIFY_RESIZE": "provisioning",
    "REBOOT": "provisioning",
    "HARD_REBOOT": "provisioning",
    "SHUTOFF": "off",
    "STOPPED": "off",
    "SHELVED": "off",
    "SHELVED_OFFLOADED": "off",
}

HOURS_PER_MONTH = 730


class OVHDriver(Driver):
    kind = "ovh"

    def __init__(self, credentials):
        super().__init__(credentials)
        c = self.credentials
        endpoint = c.get("endpoint") or "ovh-ca"
        if endpoint not in ENDPOINTS:
            raise ProviderError("OVH account region must be ovh-ca (Canada), ovh-us (United States) or ovh-eu (Europe).")
        self.base_url, self.subsidiary = ENDPOINTS[endpoint]
        self.app_key = c.get("application_key", "")
        self.app_secret = c.get("application_secret", "")
        self.consumer_key = c.get("consumer_key", "")
        self.project = c.get("project_id", "")
        if not (self.app_key and self.app_secret and self.consumer_key and self.project):
            raise ProviderError("OVHcloud needs an application key, an application secret, a consumer key and the project ID.")
        self.client = httpx.Client(timeout=30)
        self._time_delta = None

    # --- signed HTTP ---------------------------------------------------------------------------------------------

    def _now(self):
        if self._time_delta is None:
            try:
                server = int(self.client.get(f"{self.base_url}/auth/time").text)
                self._time_delta = server - int(time.time())
            except (httpx.HTTPError, ValueError):
                self._time_delta = 0
        return int(time.time()) + self._time_delta

    def request(self, method, path, *, params=None, body=None, signed=True):
        url = f"{self.base_url}{path}"
        if params:
            url = str(httpx.URL(url, params=params))
        payload = json.dumps(body, separators=(",", ":")) if body is not None else ""
        headers = {"Content-Type": "application/json", "X-Ovh-Application": self.app_key}
        if signed:
            ts = str(self._now())
            raw = "+".join([self.app_secret, self.consumer_key, method, url, payload, ts])
            headers.update({
                "X-Ovh-Consumer": self.consumer_key,
                "X-Ovh-Timestamp": ts,
                "X-Ovh-Signature": "$1$" + hashlib.sha1(raw.encode()).hexdigest(),
            })
        try:
            response = self.client.request(method, url, headers=headers, content=payload or None)
        except httpx.HTTPError as exc:
            raise ProviderError(f"Could not reach OVHcloud: {exc}") from exc
        if response.status_code >= 400:
            try:
                message = response.json().get("message", "")
            except ValueError:
                message = response.text[:200]
            lowered = message.lower()
            if response.status_code == 401 or "signature" in lowered or "credential" in lowered or ("invalid" in lowered and "key" in lowered):
                raise ProviderError("OVHcloud refused these keys. Check the three keys, and that the consumer key was validated on the token page.")
            if response.status_code == 403:
                raise ProviderError(f"OVHcloud: this consumer key is not allowed to do that ({message}). Give it GET/POST/PUT/DELETE on /cloud/project/*.")
            if response.status_code == 404 and path == f"/cloud/project/{self.project}":
                raise ProviderError("OVHcloud does not know this project ID. Copy it from Public Cloud → your project (under its name).")
            if response.status_code == 429:
                raise ProviderError("OVHcloud is rate-limiting us. Wait a minute and try again.")
            raise ProviderError(f"OVHcloud: {message or response.status_code}")
        if not response.content:
            return {}
        return response.json()

    def _p(self, suffix=""):
        return f"/cloud/project/{self.project}{suffix}"

    # --- object storage (S3) -------------------------------------------------------------------------------------

    def create_s3_credentials(self, description="orbit-storage") -> dict:
        """A Public Cloud user with the object-storage operator role, and an S3 key pair for it. The secret is shown once
        by OVH: the caller stores it (Orbit: encrypted, in a StorageTarget)."""
        user = self.request("POST", self._p("/user"), body={"description": description[:250], "role": "objectstore_operator"})
        user_id = user["id"]
        wait_until(lambda: self.request("GET", self._p(f"/user/{user_id}")).get("status") == "ok", timeout=180, interval=4,
                   what="the OVHcloud storage user")
        keys = self.request("POST", self._p(f"/user/{user_id}/s3Credentials"))
        return {"user_id": user_id, "access_key": keys["access"], "secret_key": keys["secret"]}

    @staticmethod
    def s3_endpoint(region: str) -> tuple[str, str]:
        """(endpoint URL, S3 region) of OVHcloud Object Storage at a site: BHS5 -> https://s3.bhs.io.cloud.ovh.net, bhs."""
        site = next((code for code, _, _ in SITES if region.upper().startswith(code)), region.upper().rstrip("0123456789-"))
        s3_region = site.lower()
        return f"https://s3.{s3_region}.io.cloud.ovh.net", s3_region

    # --- contract ------------------------------------------------------------------------------------------------

    def verify(self):
        project = self.request("GET", self._p())
        if project.get("status") not in (None, "ok"):
            raise ProviderError(f"This OVHcloud project is {project.get('status')} (unpaid or suspended?).")
        return project.get("description") or f"OVHcloud project {self.project}"

    def regions(self):
        regions = []
        for code in self.request("GET", self._p("/region")):
            if not self._runs_instances(code):
                continue
            city, country = next(((c, cc) for prefix, c, cc in SITES if code.upper().startswith(prefix)), (code, ""))
            regions.append(Region(id=code, name=f"{city} ({code})", city=city, country=country))
        return sorted(regions, key=lambda r: ({"CA": 0, "US": 1}.get(r.country, 2), r.name))

    def _runs_instances(self, code):
        """The region list also holds storage-only and parent regions (BHS next to BHS5): keep the ones where an
        instance can actually be created."""
        try:
            detail = self.request("GET", self._p(f"/region/{code}"))
        except ProviderError:
            return True
        if (detail.get("status") or "UP").upper() != "UP":
            return False
        return any(s.get("name") == "instance" and (s.get("status") or "UP").upper() == "UP" for s in detail.get("services") or [])

    def _flavors(self, region):
        return [
            f for f in self.request("GET", self._p("/flavor"), params={"region": region} if region else None)
            if f.get("available", True) and f.get("osType") == "linux" and f.get("name", "").startswith(FAMILIES) and "flex" not in f.get("name", "")
        ]

    def _prices(self):
        """planCode -> monthly price. The public catalog needs no signature; prices are in 1e-8 of the currency."""
        try:
            catalog = self.request("GET", "/order/catalog/public/cloud", params={"ovhSubsidiary": self.subsidiary}, signed=False)
        except ProviderError:
            return {}
        prices = {}
        for addon in catalog.get("addons", []):
            pricing = (addon.get("pricings") or [{}])[0]
            amount = pricing.get("price", 0) / 1e8
            if not amount:
                continue
            # A ".consumption" plan is priced per hour (OVH Canada says intervalUnit "hour", OVH US says "none").
            if addon["planCode"].endswith(".consumption") or pricing.get("intervalUnit") == "hour":
                prices[addon["planCode"]] = amount * HOURS_PER_MONTH
            elif pricing.get("intervalUnit") == "month":
                prices[addon["planCode"]] = amount
        return prices

    def sizes(self, region=None):
        prices = self._prices()
        seen = {}
        for f in self._flavors(region):
            codes = f.get("planCodes") or {}
            # Orbit creates instances billed by the hour: that is the price that applies.
            hourly_monthly = prices.get(codes.get("hourly") or "", 0.0)
            monthly = hourly_monthly or prices.get(codes.get("monthly") or "", 0.0)
            size = Size(
                id=f["name"],
                name=f["name"].upper(),
                vcpus=int(f.get("vcpus", 0)),
                # OVH gives the RAM in GB (b3-8: 8); older flavors in MB.
                memory_gb=round(ram / 1024, 1) if (ram := f.get("ram", 0)) >= 256 else float(ram),
                disk_gb=int(f.get("disk", 0)),
                price_monthly=round(monthly, 2),
                price_hourly=round(hourly_monthly / HOURS_PER_MONTH, 4) if hourly_monthly else 0.0,
                regions=[f["region"]] if region else None,
                note="disk can grow, not shrink" if not f["name"].startswith("d2-") else "discovery (shared)",
            )
            seen.setdefault(size.id, size)
        return tier_sizes(sorted(seen.values(), key=lambda s: (s.price_monthly or 1e9, s.memory_gb)))

    def _flavor_id(self, name, region):
        for f in self.request("GET", self._p("/flavor"), params={"region": region}):
            if f.get("name") == name:
                return f["id"]
        raise ProviderError(f"OVHcloud has no {name} flavor in {region}.")

    def _ubuntu_image(self, region):
        images = self.request("GET", self._p("/image"), params={"osType": "linux", "region": region})
        ubuntu = [i for i in images if (i.get("name") or "").startswith("Ubuntu ")]
        for wanted in ("Ubuntu 24.04", "Ubuntu 22.04"):
            for image in ubuntu:
                if image["name"] == wanted:
                    return image["id"]
        if ubuntu:
            return sorted(ubuntu, key=lambda i: i["name"])[-1]["id"]
        raise ProviderError(f"No Ubuntu image in OVHcloud region {region}.")

    def ensure_ssh_key(self, name, public_key, region=None):
        wanted = " ".join(public_key.split()[:2])
        for key in self.request("GET", self._p("/sshkey")):
            if " ".join((key.get("publicKey") or "").split()[:2]) == wanted:
                return key["id"]
        return self.request("POST", self._p("/sshkey"), body={"name": name, "publicKey": public_key})["id"]

    def create_machine(self, *, name, region, size, ssh_key_id, user_data, public_key=""):
        body = {
            "name": name,
            "region": region,
            "flavorId": self._flavor_id(size, region),
            "imageId": self._ubuntu_image(region),
            "sshKeyId": ssh_key_id,
            "userData": user_data,
            "monthlyBilling": False,
        }
        return self._state(self.request("POST", self._p("/instance"), body=body))

    def get_machine(self, machine_id, meta=None):
        return self._state(self.request("GET", self._p(f"/instance/{machine_id}")))

    def _state(self, instance):
        status = (instance.get("status") or "").upper()
        if status == "ERROR":
            raise ProviderError("OVHcloud reports this instance in ERROR. Delete it and try another region or size.")
        ips = [a for a in instance.get("ipAddresses") or [] if a.get("type") == "public"]
        ipv4 = next((a["ip"] for a in ips if a.get("version") == 4), "")
        ipv6 = next((a["ip"] for a in ips if a.get("version") == 6), "")
        return MachineState(
            id=instance["id"],
            status=STATUS.get(status, "unknown"),
            ipv4=ipv4,
            ipv6=ipv6,
            meta={"region": instance.get("region", "")} if instance.get("region") else {},
        )

    def _wait_active(self, machine_id, what, flavor_id=None):
        def done():
            instance = self.request("GET", self._p(f"/instance/{machine_id}"))
            status = (instance.get("status") or "").upper()
            if status == "ERROR":
                raise ProviderError(f"OVHcloud could not {what}.")
            return status == "ACTIVE" and (flavor_id is None or instance.get("flavorId") == flavor_id)

        wait_until(done, timeout=1200, what=f"OVHcloud to {what}")

    def resize_machine(self, machine_id, size, meta=None, on_step=None):
        step = on_step or (lambda _m: None)
        region = (meta or {}).get("region") or self.request("GET", self._p(f"/instance/{machine_id}"))["region"]
        flavor_id = self._flavor_id(size, region)
        step(f"Changing the flavor to {size} (OVH restarts the instance; the disk can only grow)")
        self.request("POST", self._p(f"/instance/{machine_id}/resize"), body={"flavorId": flavor_id})
        step("Waiting for the instance to come back")
        self._wait_active(machine_id, f"resize to {size}", flavor_id)

    def reboot_machine(self, machine_id, meta=None):
        self.request("POST", self._p(f"/instance/{machine_id}/reboot"), body={"type": "soft"})

    def delete_machine(self, machine_id, meta=None):
        self.request("DELETE", self._p(f"/instance/{machine_id}"))
