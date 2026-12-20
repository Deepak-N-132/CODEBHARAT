"""HTTP forwarder protecting the original seed application's marketing endpoint."""

import json
import os
import urllib.error
import urllib.request
from urllib.parse import quote

try:
    import httpx
except ImportError:  # pragma: no cover - stdlib fallback when httpx is not installed
    httpx = None  # type: ignore[assignment]


class SeedAppUnavailableError(Exception):
    """Raised when the original seed application cannot be reached."""


class SeedMarketingForwarder:
    """
    Forwards an approved marketing operation to the original seed app.

    The caller must check marketing_sms consent before calling send().
    """

    def __init__(
        self,
        base_url: str | None = None,
        timeout: float = 5.0,
    ):
        self.base_url = (
            base_url
            or os.getenv(
                "SEED_APP_BASE_URL",
                "http://127.0.0.1:8001",
            )
        ).rstrip("/")

        self.timeout = timeout

    def send(self, user_id: str) -> tuple[int, dict]:
        """Forward the marketing request to the seed application."""
        encoded_user_id = quote(user_id, safe="")
        url = f"{self.base_url}/api/marketing/send/{encoded_user_id}"

        if httpx is not None:
            try:
                with httpx.Client(timeout=self.timeout) as client:
                    response = client.post(url)
            except httpx.RequestError as exc:
                raise SeedAppUnavailableError(
                    "The seed application is unavailable."
                ) from exc

            if response.status_code == 200:
                try:
                    body = response.json()
                except ValueError:
                    body = {}
                return 200, {
                    "status": "forwarded",
                    "message": "Marketing action completed successfully.",
                    "seed_response": body,
                }
            if response.status_code == 404:
                return 404, {
                    "detail": "User not found in seed application.",
                    "code": "USER_NOT_FOUND",
                }
            return 502, {
                "detail": "The seed marketing operation failed.",
                "code": "SEED_MARKETING_FAILED",
            }

        # Standard library fallback when httpx is not installed.
        req = urllib.request.Request(url, data=b"", method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                try:
                    body = json.loads(raw) if raw else {}
                except json.JSONDecodeError:
                    body = {}
                if resp.status == 200:
                    return 200, {
                        "status": "forwarded",
                        "message": "Marketing action completed successfully.",
                        "seed_response": body,
                    }
                return 502, {
                    "detail": "The seed marketing operation failed.",
                    "code": "SEED_MARKETING_FAILED",
                }
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return 404, {
                    "detail": "User not found in seed application.",
                    "code": "USER_NOT_FOUND",
                }
            return 502, {
                "detail": "The seed marketing operation failed.",
                "code": "SEED_MARKETING_FAILED",
            }
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise SeedAppUnavailableError(
                "The seed application is unavailable."
            ) from exc
