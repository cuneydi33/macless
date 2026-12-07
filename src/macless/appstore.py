"""A small App Store Connect API client: the calls that make development signing work without Xcode.

Docs: https://developer.apple.com/documentation/appstoreconnectapi
The key is an App Store Connect API key (Users and Access → Integrations → App Store Connect API), role Admin or
Developer. Its .p8 file is a secret; the key ID and issuer ID are not.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from macless.config import AppStoreKey
from macless.console import MaclessError, debug

API = "https://api.appstoreconnect.apple.com"


class AppStoreConnect:
    def __init__(self, key: AppStoreKey):
        if not key.complete:
            raise MaclessError("No App Store Connect API key set up yet.", hint="Run `macless setup` once.")
        path = Path(key.key_file).expanduser()
        if not path.is_file():
            raise MaclessError(f"The App Store Connect key file is missing: {path}",
                               hint="Run `macless setup --key-file PATH` with your AuthKey_XXXX.p8.")
        self.key = key
        self._private = path.read_text(encoding="utf-8")
        self._token = ""
        self._token_expires = 0.0

    def _jwt(self) -> str:
        if time.time() < self._token_expires - 60:
            return self._token
        import jwt  # PyJWT

        now = int(time.time())
        self._token = jwt.encode({"iss": self.key.issuer_id, "iat": now, "exp": now + 900,
                                  "aud": "appstoreconnect-v1"}, self._private, algorithm="ES256",
                                 headers={"kid": self.key.key_id, "typ": "JWT"})
        self._token_expires = now + 900
        return self._token

    def request(self, method: str, path: str, body: dict | None = None) -> dict:
        debug(f"App Store Connect {method} {path}")
        req = urllib.request.Request(API + path, method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Authorization": f"Bearer {self._jwt()}",
                                              "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                raw = r.read()
            return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            raise _api_error(method, path, e.code, e.read().decode("utf-8", "replace")) from None
        except urllib.error.URLError as e:
            raise MaclessError(f"Couldn't reach App Store Connect: {e.reason}") from None

    def get_all(self, path: str) -> list[dict]:
        out: list[dict] = []
        url: str | None = path
        while url:
            page = self.request("GET", url)
            out += page.get("data", [])
            nxt = page.get("links", {}).get("next")
            url = nxt[len(API):] if nxt and nxt.startswith(API) else None
        return out

    # --- the resources macless uses ---------------------------------------------------------------------------

    def certificates(self) -> list[dict]:
        return self.get_all("/v1/certificates?limit=200")

    def create_certificate(self, csr_pem: str) -> dict:
        body = {"data": {"type": "certificates",
                         "attributes": {"certificateType": "DEVELOPMENT", "csrContent": csr_pem}}}
        return self.request("POST", "/v1/certificates", body)["data"]

    def devices(self) -> list[dict]:
        return self.get_all("/v1/devices?limit=200&filter[platform]=IOS")

    def register_device(self, udid: str, name: str) -> dict:
        body = {"data": {"type": "devices", "attributes": {"name": name[:50], "udid": udid, "platform": "IOS"}}}
        return self.request("POST", "/v1/devices", body)["data"]

    def bundle_id(self, identifier: str) -> dict | None:
        q = urllib.parse.quote(identifier)
        found = self.get_all(f"/v1/bundleIds?limit=200&filter[identifier]={q}")
        return next((b for b in found if b["attributes"]["identifier"] == identifier), None)

    def register_bundle_id(self, identifier: str, name: str) -> dict:
        body = {"data": {"type": "bundleIds",
                         "attributes": {"identifier": identifier, "name": name[:50] or identifier, "platform": "IOS"}}}
        return self.request("POST", "/v1/bundleIds", body)["data"]

    def profiles_named(self, name: str) -> list[dict]:
        return self.get_all(f"/v1/profiles?limit=200&filter[name]={urllib.parse.quote(name)}")

    def delete_profile(self, profile_id: str) -> None:
        self.request("DELETE", f"/v1/profiles/{profile_id}")

    def create_profile(self, name: str, bundle: dict, cert_id: str, device_ids: list[str]) -> dict:
        body = {"data": {"type": "profiles",
                         "attributes": {"name": name, "profileType": "IOS_APP_DEVELOPMENT"},
                         "relationships": {
                             "bundleId": {"data": {"type": "bundleIds", "id": bundle["id"]}},
                             "certificates": {"data": [{"type": "certificates", "id": cert_id}]},
                             "devices": {"data": [{"type": "devices", "id": d} for d in device_ids]}}}}
        return self.request("POST", "/v1/profiles", body)["data"]


def _api_error(method: str, path: str, code: int, body: str) -> MaclessError:
    detail = body[:400]
    try:
        errs = json.loads(body).get("errors", [])
        detail = "; ".join(f"{e.get('title', '')}: {e.get('detail', '')}".strip(": ") for e in errs) or detail
    except ValueError:
        pass
    hint = None
    if code == 401:
        hint = "The key ID, issuer ID or .p8 file is wrong, or the key was revoked. Run `macless setup` again."
    elif code == 403:
        hint = ("The API key's role can't do this. Give it the Admin or Developer role, and make sure the Apple "
                "Developer Program membership is active (the $99/year one).")
    elif code == 409 and "certificate" in path:
        hint = ("Apple limits development certificates. Revoke an unused one at developer.apple.com → Certificates, "
                "or reuse one you have: `macless setup --p12 FILE --p12-password PASS`.")
    return MaclessError(f"App Store Connect said no ({code}) to {method} {path.split('?')[0]}: {detail}", hint=hint)
