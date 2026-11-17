import time

import httpx

from .base import ProviderError


class RestClient:
    """A small JSON client with the error messages a beginner can act on."""

    def __init__(self, base_url: str, token: str, provider: str):
        if not token:
            raise ProviderError(f"No API token for {provider}.")
        self.provider = provider
        self.client = httpx.Client(
            base_url=base_url,
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            timeout=30,
        )

    def request(self, method, path, **kwargs):
        try:
            response = self.client.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise ProviderError(f"Could not reach {self.provider}: {exc}") from exc
        if response.status_code == 401:
            raise ProviderError(f"{self.provider} refused the API token. Check that it is complete and has read & write access.")
        if response.status_code == 403:
            raise ProviderError(f"{self.provider} says this token is not allowed to do that (read-only token?).")
        if response.status_code == 429:
            raise ProviderError(f"{self.provider} is rate-limiting us. Wait a minute and try again.")
        if response.status_code >= 400:
            try:
                body = response.json()
            except ValueError:
                body = {}
            message = (
                (body.get("error") or {}).get("message") if isinstance(body.get("error"), dict) else body.get("message")
            ) or response.text[:200]
            raise ProviderError(f"{self.provider}: {message}")
        if response.status_code == 204 or not response.content:
            return {}
        return response.json()

    def get(self, path, **kwargs):
        return self.request("GET", path, **kwargs)

    def post(self, path, json=None):
        return self.request("POST", path, json=json or {})

    def delete(self, path):
        return self.request("DELETE", path)


def wait_until(check, *, timeout=600, interval=5, what="the provider"):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if check():
            return
        time.sleep(interval)
    raise ProviderError(f"Timed out waiting for {what}.")
