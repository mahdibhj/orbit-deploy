import hashlib
import json

import httpx
from django.test import SimpleTestCase, override_settings

from .drivers import ProviderError, Region, get_driver
from .views import in_markets

CREDS = {"endpoint": "ovh-ca", "application_key": "ak", "application_secret": "as", "consumer_key": "ck", "project_id": "p1"}


class FakeOVH:
    """Just enough of the OVH API to run the driver, checking every signature like OVH does."""

    def __init__(self):
        self.calls = []
        self.instance = {"id": "i-1", "status": "BUILD", "region": "GRA11", "flavorId": "f-b3-8", "ipAddresses": []}

    def __call__(self, request: httpx.Request):
        path = request.url.path.removeprefix("/1.0")
        body = request.content.decode()
        self.calls.append((request.method, path, body))
        if path == "/auth/time":
            return httpx.Response(200, text="1700000000")
        if not path.startswith("/order/"):
            raw = "+".join(["as", "ck", request.method, str(request.url), body, request.headers["X-Ovh-Timestamp"]])
            if request.headers.get("X-Ovh-Signature") != "$1$" + hashlib.sha1(raw.encode()).hexdigest():
                return httpx.Response(400, json={"message": "Invalid signature"})
        flavors = [
            {"id": "f-d2-2", "name": "d2-2", "region": "GRA11", "vcpus": 1, "ram": 2, "disk": 25, "osType": "linux", "available": True, "planCodes": {"hourly": "d2-2.consumption"}},
            {"id": "f-b3-8", "name": "b3-8", "region": "GRA11", "vcpus": 2, "ram": 8, "disk": 50, "osType": "linux", "available": True, "planCodes": {"hourly": "b3-8.consumption"}},
            {"id": "f-b3-16", "name": "b3-16", "region": "GRA11", "vcpus": 4, "ram": 16, "disk": 100, "osType": "linux", "available": True, "planCodes": {"hourly": "b3-16.consumption"}},
            {"id": "f-win", "name": "win-b3-8", "region": "GRA11", "vcpus": 2, "ram": 8, "disk": 50, "osType": "windows", "available": True},
            {"id": "f-gpu", "name": "t2-45", "region": "GRA11", "vcpus": 15, "ram": 45, "disk": 400, "osType": "linux", "available": True},
        ]
        routes = {
            ("GET", "/cloud/project/p1"): {"description": "My project", "status": "ok"},
            ("GET", "/cloud/project/p1/region"): ["GRA11", "BHS", "BHS5", "DE1"],
            ("GET", "/cloud/project/p1/flavor"): flavors,
            ("GET", "/cloud/project/p1/image"): [{"id": "img-22", "name": "Ubuntu 22.04"}, {"id": "img-24", "name": "Ubuntu 24.04"}],
            ("GET", "/cloud/project/p1/sshkey"): [],
            ("POST", "/cloud/project/p1/sshkey"): {"id": "key-1"},
            ("POST", "/cloud/project/p1/instance"): self.instance,
            ("GET", "/order/catalog/public/cloud"): {"addons": [
                {"planCode": "d2-2.consumption", "pricings": [{"price": 1000000, "intervalUnit": "hour"}]},
                {"planCode": "b3-8.consumption", "pricings": [{"price": 6000000, "intervalUnit": "hour"}]},
                {"planCode": "b3-16.consumption", "pricings": [{"price": 12000000, "intervalUnit": "hour"}]},
            ]},
        }
        if request.method == "GET" and path.startswith("/cloud/project/p1/region/"):
            code = path.rsplit("/", 1)[1]
            # "BHS" is a parent region with storage only; BHS5 runs instances.
            services = [{"name": "storage", "status": "UP"}] + ([] if code == "BHS" else [{"name": "instance", "status": "UP"}])
            return httpx.Response(200, json={"name": code, "status": "UP", "services": services})
        if (request.method, path) == ("GET", "/cloud/project/p1/instance/i-1"):
            return httpx.Response(200, json=self.instance)
        if (request.method, path) == ("POST", "/cloud/project/p1/instance/i-1/resize"):
            self.instance.update(flavorId=json.loads(body)["flavorId"], status="ACTIVE")
            return httpx.Response(200, json=self.instance)
        if (request.method, path) in routes:
            return httpx.Response(200, json=routes[(request.method, path)])
        return httpx.Response(404, json={"message": f"no route {path}"})


class OVHDriverTests(SimpleTestCase):
    def driver(self, fake):
        d = get_driver("ovh", CREDS)
        d.client = httpx.Client(transport=httpx.MockTransport(fake))
        return d

    def test_missing_keys_are_explained(self):
        with self.assertRaises(ProviderError):
            get_driver("ovh", {"application_key": "ak"})

    def test_full_lifecycle_with_signed_calls(self):
        fake = FakeOVH()
        d = self.driver(fake)
        self.assertEqual(d.verify(), "My project")
        regions = d.regions()
        self.assertEqual(regions[0].id, "BHS5")  # Canada first
        self.assertNotIn("BHS", [r.id for r in regions])  # no instances there
        self.assertEqual(regions[0].city, "Beauharnois, Quebec")

        sizes = d.sizes("GRA11")
        self.assertEqual([s.id for s in sizes], ["d2-2", "b3-8", "b3-16"])  # no Windows, no GPU
        self.assertAlmostEqual(sizes[1].price_monthly, 0.06 * 730, places=2)
        self.assertEqual(sizes[1].memory_gb, 8.0)
        self.assertEqual({s.tier for s in sizes}, {"starter", "recommended", "performance"})

        key = d.ensure_ssh_key("orbit", "ssh-ed25519 AAAA orbit@x")
        self.assertEqual(key, "key-1")
        state = d.create_machine(name="web-1", region="GRA11", size="b3-8", ssh_key_id=key, user_data="#cloud-config")
        self.assertEqual(state.status, "provisioning")
        created = json.loads(next(b for m, p, b in fake.calls if m == "POST" and p.endswith("/instance")))
        self.assertEqual(created["flavorId"], "f-b3-8")
        self.assertEqual(created["imageId"], "img-24")
        self.assertFalse(created["monthlyBilling"])

        fake.instance.update(status="ACTIVE", ipAddresses=[{"ip": "51.1.2.3", "type": "public", "version": 4}, {"ip": "10.0.0.2", "type": "private", "version": 4}])
        state = d.get_machine("i-1")
        self.assertEqual((state.status, state.ipv4), ("running", "51.1.2.3"))

        d.resize_machine("i-1", "b3-16", {"region": "GRA11"})
        self.assertEqual(fake.instance["flavorId"], "f-b3-16")

    def test_bad_keys_give_an_actionable_message(self):
        fake = FakeOVH()
        d = get_driver("ovh", {**CREDS, "application_secret": "wrong"})
        d.client = httpx.Client(transport=httpx.MockTransport(fake))
        with self.assertRaisesRegex(ProviderError, "refused these keys"):
            d.verify()


class MarketTests(SimpleTestCase):
    REGIONS = [Region("fsn1", "Falkenstein", country="DE"), Region("ash", "Ashburn", country="US"), Region("tor1", "Toronto", country="CA")]

    @override_settings(ORBIT_MARKETS=[])
    def test_every_region_by_default(self):
        self.assertEqual([r.id for r in in_markets(self.REGIONS)], ["fsn1", "ash", "tor1"])

    @override_settings(ORBIT_MARKETS=["CA", "US"])
    def test_markets_filter_and_order_the_regions(self):
        self.assertEqual([r.id for r in in_markets(self.REGIONS)], ["tor1", "ash"])

    @override_settings(ORBIT_MARKETS=["CA", "US"])
    def test_never_empty(self):
        regions = [Region("fsn1", "Falkenstein", country="DE")]
        self.assertEqual(in_markets(regions), regions)
