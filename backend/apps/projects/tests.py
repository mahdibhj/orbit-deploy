from django.test import SimpleTestCase

from apps.accounts.models import Role, User
from apps.accounts.tests import signed_in_client
from apps.deployments.models import Deployment
from apps.providers.models import CloudAccount
from apps.servers.models import Server
from config.testing import OrbitTestCase as TestCase

from . import envfill
from .models import Environment, Variable, dotenv_value

PRODUCTION_EXAMPLE = """
# --- Domains
ALLOWED_HOSTS=www.example.com,backend
FRONTEND_URL=https://www.example.com
CONSOLE_DOMAIN=ops.example.com
ADMIN_ALLOWED_IPS=REPLACE_YOUR_OFFICE_OR_VPN_IP/32
ACME_EMAIL=REPLACE_you@example.com
DJANGO_SETTINGS_MODULE=config.settings.production
API_SECRET_KEY=REPLACE_generate
FERNET_KEY=REPLACE_generate
POSTGRES_USER=app
POSTGRES_PASSWORD=REPLACE_generate
POSTGRES_DB=app
DATABASE_URL=postgres://app:REPLACE_same_as_POSTGRES_PASSWORD@postgres:5432/app
REDIS_PASSWORD=REPLACE_generate
CELERY_BROKER_URL=redis://:REPLACE_same_as_REDIS_PASSWORD@redis:6379/0
# Clerk dashboard
CLERK_SECRET_KEY=REPLACE_sk_live_xxx
OPENAI_API_KEY=
"""


class EnvFillTests(TestCase):
    def test_fills_a_production_example_file(self):
        rows = {r["key"]: r for r in envfill.fill(PRODUCTION_EXAMPLE, domain="www.myapp.test", email="me@myapp.test", ip="198.51.100.7")}
        self.assertEqual(rows["ALLOWED_HOSTS"]["value"], "www.myapp.test,backend")
        self.assertEqual(rows["FRONTEND_URL"]["value"], "https://www.myapp.test")
        self.assertEqual(rows["CONSOLE_DOMAIN"]["value"], "ops.myapp.test")
        self.assertEqual(rows["ADMIN_ALLOWED_IPS"]["value"], "198.51.100.7/32")
        self.assertEqual(rows["ACME_EMAIL"]["value"], "me@myapp.test")
        self.assertEqual(rows["API_SECRET_KEY"]["status"], "generated")
        self.assertGreaterEqual(len(rows["API_SECRET_KEY"]["value"]), 50)
        self.assertNotIn("$", rows["API_SECRET_KEY"]["value"])
        password = rows["POSTGRES_PASSWORD"]["value"]
        self.assertEqual(rows["DATABASE_URL"]["value"], f"postgres://app:{password}@postgres:5432/app")
        self.assertTrue(rows["DATABASE_URL"]["is_secret"])
        self.assertIn(rows["REDIS_PASSWORD"]["value"], rows["CELERY_BROKER_URL"]["value"])
        self.assertEqual(rows["CLERK_SECRET_KEY"]["status"], "needs_input")
        self.assertIn("Clerk dashboard", rows["CLERK_SECRET_KEY"]["hint"])
        self.assertEqual(rows["OPENAI_API_KEY"]["status"], "kept")  # a third-party key is never invented
        self.assertEqual(rows["DJANGO_SETTINGS_MODULE"]["status"], "kept")

    def test_dotenv_quoting(self):
        self.assertEqual(dotenv_value("plain-value_123"), "plain-value_123")
        self.assertEqual(dotenv_value("has $dollar"), "'has $dollar'")
        self.assertEqual(dotenv_value("it's"), '"it\'s"')


class LaunchTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user("a@example.com", "a-long-password-1", role=Role.OWNER)
        self.client = signed_in_client(self.admin)
        self.account = CloudAccount.objects.create(name="Demo", kind="demo")

    def test_the_wizard_launch_creates_everything_and_goes_live(self):
        response = self.client.post(
            "/api/v1/launch/",
            {
                "account": self.account.id,
                "new_server": {"name": "web-1", "region": "par", "size": "demo-4"},
                "project": {"name": "My App", "repo_url": "https://github.com/acme/my-app", "template": "django-next"},
                "environment": {"name": "Production", "domain": "www.myapp.test"},
                "variables": [{"key": "POSTGRES_USER", "value": "app"}, {"key": "POSTGRES_PASSWORD", "value": "s3cret-pass", "is_secret": True}],
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.content)
        body = response.json()
        server = Server.objects.get(pk=body["server"])
        self.assertEqual(server.status, Server.Status.READY)
        self.assertEqual(server.ipv4.split(".")[:3], ["203", "0", "113"])
        env = Environment.objects.get(pk=body["environment"])
        self.assertEqual(env.status, Environment.Status.LIVE, Deployment.objects.get(pk=body["deployment"]).error)
        deployment = Deployment.objects.get(pk=body["deployment"])
        self.assertEqual(deployment.status, Deployment.Status.SUCCEEDED)
        self.assertEqual(len(deployment.commit_sha), 40)
        self.assertEqual(env.current_deployment_id, deployment.id)
        self.assertTrue(Variable.objects.get(environment=env, key="POSTGRES_PASSWORD").is_secret)
        self.assertTrue(hasattr(env, "backup_policy"))
        self.assertEqual(env.backup_policy.volume_paths, ["volumes/media", "volumes/private"])

        variables = self.client.get(f"/api/v1/environments/{env.id}/variables/").json()
        secret = next(v for v in variables if v["key"] == "POSTGRES_PASSWORD")
        self.assertIsNone(secret["value"])
        revealed = self.client.post(f"/api/v1/environments/{env.id}/variables/reveal/", {"key": "POSTGRES_PASSWORD"}, format="json").json()
        self.assertEqual(revealed["value"], "s3cret-pass")

        saved = self.client.put(f"/api/v1/environments/{env.id}/variables/", {"upsert": [{"key": "TURNSTILE_SECRET_KEY", "value": "0x4-secret", "is_secret": True}], "delete": ["POSTGRES_USER"]}, format="json")
        self.assertEqual(saved.status_code, 200, saved.content)
        self.assertEqual(Variable.objects.get(environment=env, key="TURNSTILE_SECRET_KEY").value, "0x4-secret")
        self.assertFalse(Variable.objects.filter(environment=env, key="POSTGRES_USER").exists())

        overview = self.client.get("/api/v1/overview/").json()
        self.assertEqual(overview["counts"]["live"], 1)
        self.assertTrue(overview["getting_started"]["deployed"])

    def test_ci_workflow_mentions_the_tests_and_the_hook(self):
        project = self.client.post("/api/v1/projects/", {"name": "App", "repo_url": "git@github.com:me/app.git", "template": "django-next"}, format="json").json()
        self.assertTrue(project["deploy_key_public"].startswith("ssh-ed25519 "))
        server = Server.objects.create(name="s", provider="demo", account=self.account, status="ready", ipv4="203.0.113.5")
        self.client.post("/api/v1/environments/", {"project": project["id"], "name": "Production", "server": server.id, "ci_mode": "external"}, format="json")
        ci = self.client.get(f"/api/v1/projects/{project['id']}/ci/").json()
        self.assertIn("python manage.py test", ci["workflow"])
        self.assertIn("deploy-production", ci["workflow"])
        self.assertIn("/api/v1/hooks/deploy/", ci["deploy_hook_url"])


class RepoUrlTests(SimpleTestCase):
    def test_https_to_ssh(self):
        from .git import to_ssh_url

        self.assertEqual(to_ssh_url("https://github.com/acme/my-app"), "git@github.com:acme/my-app.git")
        self.assertEqual(to_ssh_url("https://gitlab.com/a/b/c.git"), "git@gitlab.com:a/b/c.git")
        self.assertEqual(to_ssh_url("git@github.com:a/b.git"), "git@github.com:a/b.git")


class EnvParseTests(SimpleTestCase):
    def test_what_editors_and_copy_paste_add(self):
        text = '﻿FIRST=1\r\nexport SECOND = two\r\nINLINE=abc # a comment\r\nHASH=abc#def\r\nQUOTED="x y" # note\r\nPEM="-----BEGIN KEY-----\nAAA\n-----END KEY-----"\r\nDUP=old\r\nDUP=new\r\n'
        from .envfill import parse

        values = {e["key"]: e["value"] for e in parse(text)}
        self.assertEqual(values["FIRST"], "1")
        self.assertEqual(values["SECOND"], "two")
        self.assertEqual(values["INLINE"], "abc")
        self.assertEqual(values["HASH"], "abc#def")
        self.assertEqual(values["QUOTED"], "x y")
        self.assertIn("AAA", values["PEM"])
        self.assertEqual(values["DUP"], "new")

    def test_real_keys_in_the_file_replace_orbits_but_placeholders_never_erase(self):
        from . import envfill

        existing = {"CLERK_SECRET_KEY": "sk_test_replace-me", "STRIPE_SECRET_KEY": "sk_test_abc", "POSTGRES_PASSWORD": "kept-pw", "OPENAI_API_KEY": "sk-real"}
        text = "CLERK_SECRET_KEY=sk_test_realvalue123\nSTRIPE_SECRET_KEY=REPLACE_sk_live\nPOSTGRES_PASSWORD=REPLACE_generate\nDATABASE_URL=postgres://u:REPLACE_same_as_POSTGRES_PASSWORD@db/x\nOPENAI_API_KEY=\n"
        rows = {r["key"]: r for r in envfill.fill(text, existing=existing)}
        self.assertEqual((rows["CLERK_SECRET_KEY"]["status"], rows["CLERK_SECRET_KEY"]["value"]), ("updated", "sk_test_realvalue123"))
        self.assertEqual((rows["STRIPE_SECRET_KEY"]["status"], rows["STRIPE_SECRET_KEY"]["value"]), ("existing", "sk_test_abc"))
        self.assertEqual(rows["POSTGRES_PASSWORD"]["value"], "kept-pw")
        self.assertEqual(rows["DATABASE_URL"]["value"], "postgres://u:kept-pw@db/x")
        self.assertEqual(rows["OPENAI_API_KEY"]["value"], "sk-real")


class PreflightTests(TestCase):
    def setUp(self):
        from .models import Project

        server = Server.objects.create(name="web", provider="demo", status="ready", ipv4="203.0.113.9")
        project = Project.objects.create(name="App", slug="app", repo_url="https://github.com/acme/app", template="django-next")
        self.env = Environment.objects.create(project=project, name="Production", slug="production", server=server, domain="app.example.com")

    def failing(self, **variables):
        from .checks import preflight

        for key, value in variables.items():
            self.env.variables.create(key=key, value=value)
        return {c["title"] for c in preflight(self.env) if not c["ok"] and c["level"] == "error"}

    def test_a_generic_production_file_passes(self):
        failing = self.failing(ACME_EMAIL="me@example.com", POSTGRES_PASSWORD="x" * 32, ALLOWED_HOSTS="app.example.com",
                               DJANGO_SETTINGS_MODULE="mysite.settings.prod", DEBUG="False")
        self.assertEqual(failing, set())

    def test_development_settings_debug_and_test_keys_are_blocked(self):
        failing = self.failing(ACME_EMAIL="me@example.com", POSTGRES_PASSWORD="x" * 32, ALLOWED_HOSTS="app.example.com",
                               DJANGO_SETTINGS_MODULE="mysite.settings.local", DEBUG="True", STRIPE_SECRET_KEY="sk_test_123")
        self.assertTrue({"Django runs its production settings", "DEBUG is off", "STRIPE_SECRET_KEY is a live key"} <= failing)

    def test_only_the_stack_essentials_are_required(self):
        self.assertIn("Every required variable is set", self.failing())
        self.assertNotIn("Every required variable is set", self.failing(ACME_EMAIL="a@b.c", POSTGRES_PASSWORD="p", ALLOWED_HOSTS="h"))
