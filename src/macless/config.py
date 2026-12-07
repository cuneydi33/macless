"""Where macless keeps things on this computer (~/.macless) and the small user config file.

    ~/.macless/config.json                  App Store Connect key ids, Godot path
    ~/.macless/cert/development.p12         the development certificate + private key (one for all your games)
    ~/.macless/cert/development.pass        its random password
    ~/.macless/profiles/<bundle>.mobileprovision
    ~/.macless/shells/<tag>/                prebuilt Godot iOS app shells, one per Godot version
    ~/.macless/build/<bundle>/              the assembled app and the exported pack

Set MACLESS_HOME to keep it somewhere else.
"""

from __future__ import annotations

import json
import os
import secrets
from dataclasses import asdict, dataclass, field
from pathlib import Path


def home() -> Path:
    return Path(os.environ.get("MACLESS_HOME") or Path.home() / ".macless")


def cert_dir() -> Path:
    return home() / "cert"


def p12_path() -> Path:
    return cert_dir() / "development.p12"


def p12_password_path() -> Path:
    return cert_dir() / "development.pass"


def profiles_dir() -> Path:
    return home() / "profiles"


def shells_dir() -> Path:
    return home() / "shells"


def build_dir(bundle_id: str) -> Path:
    return home() / "build" / bundle_id


def write_secret(path: Path, data: bytes) -> None:
    """Write a file only this user can read (no-op permissions on Windows, where the profile folder is private)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)


def new_password() -> str:
    return secrets.token_urlsafe(24)


@dataclass
class AppStoreKey:
    key_id: str = ""
    issuer_id: str = ""
    key_file: str = ""

    @property
    def complete(self) -> bool:
        return bool(self.key_id and self.issuer_id and self.key_file)


@dataclass
class Config:
    appstore: AppStoreKey = field(default_factory=AppStoreKey)
    godot: str = ""
    team_id: str = ""

    @staticmethod
    def path() -> Path:
        return home() / "config.json"

    @classmethod
    def load(cls) -> Config:
        p = cls.path()
        if not p.is_file():
            return cls()
        raw = json.loads(p.read_text(encoding="utf-8"))
        return cls(appstore=AppStoreKey(**raw.get("appstore", {})), godot=raw.get("godot", ""),
                   team_id=raw.get("team_id", ""))

    def save(self) -> None:
        p = self.path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(asdict(self), indent=2) + "\n", encoding="utf-8")
