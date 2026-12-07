"""Development signing without a Mac: the certificate, the device registration and the provisioning profile.

macless makes one development certificate (an RSA key made here + Apple's signature over the App Store Connect
API) and keeps it in ~/.macless/cert as a .p12. Each game gets its own development profile for its bundle ID,
made on first install and remade whenever it is about to expire or a new iPhone shows up.
"""

from __future__ import annotations

import base64
import datetime as dt
import plistlib
from dataclasses import dataclass
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID

from macless import config
from macless.appstore import AppStoreConnect
from macless.console import MaclessError, ok, step


@dataclass
class Identity:
    p12: Path
    password: str
    certificate: x509.Certificate

    @property
    def serial(self) -> str:
        return format(self.certificate.serial_number, "X")

    @property
    def der(self) -> bytes:
        return self.certificate.public_bytes(serialization.Encoding.DER)

    @property
    def team_id(self) -> str:
        ou = self.certificate.subject.get_attributes_for_oid(NameOID.ORGANIZATIONAL_UNIT_NAME)
        return str(ou[0].value) if ou else ""

    @property
    def common_name(self) -> str:
        cn = self.certificate.subject.get_attributes_for_oid(NameOID.COMMON_NAME)
        return str(cn[0].value) if cn else ""

    @property
    def expires(self) -> dt.datetime:
        return self.certificate.not_valid_after_utc


def _p12_bytes(key, cert: x509.Certificate, password: str) -> bytes:
    """A .p12 in the old SHA1/3DES format: go-ios (and most signing tools) read that one reliably."""
    enc = (serialization.PrivateFormat.PKCS12.encryption_builder()
           .kdf_rounds(50000)
           .key_cert_algorithm(pkcs12.PBES.PBESv1SHA1And3KeyTripleDESCBC)
           .hmac_hash(hashes.SHA1())
           .build(password.encode()))
    return pkcs12.serialize_key_and_certificates(b"macless development", key, cert, None, enc)


def load_identity() -> Identity | None:
    p12, pw_file = config.p12_path(), config.p12_password_path()
    if not p12.is_file() or not pw_file.is_file():
        return None
    password = pw_file.read_text(encoding="utf-8").strip()
    _, cert, _ = pkcs12.load_key_and_certificates(p12.read_bytes(), password.encode())
    if cert is None:
        raise MaclessError(f"{p12} holds no certificate", hint="Run `macless setup --new-cert`.")
    return Identity(p12, password, cert)


def import_p12(path: Path, password: str) -> Identity:
    """Use a development certificate you already have (exported from Keychain, or made by another tool)."""
    try:
        key, cert, _ = pkcs12.load_key_and_certificates(path.read_bytes(), password.encode())
    except (ValueError, TypeError) as e:
        raise MaclessError(f"Couldn't open {path}: {e}", hint="Check the .p12 password.") from None
    if key is None or cert is None:
        raise MaclessError(f"{path} must hold both the certificate and its private key")
    return _store(key, cert)


def _store(key, cert: x509.Certificate) -> Identity:
    password = config.new_password()
    config.write_secret(config.p12_path(), _p12_bytes(key, cert, password))
    config.write_secret(config.p12_password_path(), password.encode())
    return Identity(config.p12_path(), password, cert)


def create_certificate(asc: AppStoreConnect) -> Identity:
    step("Making a development certificate (once; reused for all your games)")
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    csr = (x509.CertificateSigningRequestBuilder()
           .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "macless"),
                                    x509.NameAttribute(NameOID.COUNTRY_NAME, "US")]))
           .sign(key, hashes.SHA256()))
    pem = csr.public_bytes(serialization.Encoding.PEM).decode()
    made = asc.create_certificate(pem)
    cert = x509.load_der_x509_certificate(base64.b64decode(made["attributes"]["certificateContent"]))
    identity = _store(key, cert)
    ok(f"Certificate {identity.common_name} (expires {identity.expires:%Y-%m-%d})")
    return identity


def certificate_on_account(asc: AppStoreConnect, identity: Identity) -> dict | None:
    serial = identity.serial.lstrip("0")
    for c in asc.certificates():
        if c["attributes"].get("serialNumber", "").upper().lstrip("0") == serial:
            return c
    return None


def ensure_identity(asc: AppStoreConnect) -> tuple[Identity, dict]:
    identity = load_identity()
    if identity is None:
        identity = create_certificate(asc)
    if identity.expires < dt.datetime.now(dt.UTC) + dt.timedelta(days=1):
        raise MaclessError(f"The development certificate expired on {identity.expires:%Y-%m-%d}.",
                           hint="Run `macless setup --new-cert`.")
    cert = certificate_on_account(asc, identity)
    if cert is None:
        raise MaclessError("The development certificate in ~/.macless is no longer on your Apple account "
                           "(revoked?).", hint="Run `macless setup --new-cert`.")
    return identity, cert


# --- devices ------------------------------------------------------------------------------------------------------


def ensure_device(asc: AppStoreConnect, udid: str, name: str) -> dict:
    for d in asc.devices():
        if d["attributes"].get("udid", "").lower() == udid.lower():
            if d["attributes"].get("status") == "DISABLED":
                raise MaclessError(f"Your iPhone ({udid}) is disabled on the Apple account.",
                                   hint="Enable it at developer.apple.com → Devices.")
            return d
    step(f"Registering this iPhone with your Apple account ({name})")
    d = asc.register_device(udid, name)
    ok("iPhone registered")
    return d


# --- provisioning profiles ------------------------------------------------------------------------------------------


def read_profile(path: Path) -> dict:
    """The plist inside a .mobileprovision (a CMS envelope around an XML plist)."""
    data = path.read_bytes()
    start, end = data.find(b"<?xml"), data.find(b"</plist>")
    if start < 0 or end < 0:
        raise MaclessError(f"{path} is not a provisioning profile")
    return plistlib.loads(data[start:end + len(b"</plist>")])


def profile_problem(path: Path, identity: Identity, udid: str) -> str | None:
    """Why a saved profile can't be used (None: it can)."""
    if not path.is_file():
        return "none yet"
    try:
        p = read_profile(path)
    except (MaclessError, ValueError):
        return "unreadable"
    expires = p.get("ExpirationDate")
    if isinstance(expires, dt.datetime):
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=dt.UTC)
        if expires < dt.datetime.now(dt.UTC) + dt.timedelta(days=2):
            return "expiring"
    if udid.lower() not in [u.lower() for u in p.get("ProvisionedDevices", [])]:
        return "this iPhone isn't in it"
    if identity.der not in p.get("DeveloperCertificates", []):
        return "made for another certificate"
    return None


def profile_name(bundle_id: str) -> str:
    return f"macless {bundle_id}"


def ensure_profile(asc: AppStoreConnect, identity: Identity, cert: dict, bundle_id: str, app_name: str,
                   udid: str, device_name: str) -> Path:
    path = config.profiles_dir() / f"{bundle_id}.mobileprovision"
    problem = profile_problem(path, identity, udid)
    if problem is None:
        return path
    step(f"Making a development profile for {bundle_id} ({problem})")
    ensure_device(asc, udid, device_name)
    bundle = asc.bundle_id(bundle_id)
    if bundle is None:
        bundle = asc.register_bundle_id(bundle_id, app_name)
        ok(f"Registered the bundle ID {bundle_id}")
    devices = [d["id"] for d in asc.devices() if d["attributes"].get("status") != "DISABLED"]
    name = profile_name(bundle_id)
    for old in asc.profiles_named(name):
        asc.delete_profile(old["id"])
    made = asc.create_profile(name, bundle, cert["id"], devices)
    config.profiles_dir().mkdir(parents=True, exist_ok=True)
    path.write_bytes(base64.b64decode(made["attributes"]["profileContent"]))
    expires = str(made["attributes"].get("expirationDate", ""))[:10]
    ok(f"Profile ready ({len(devices)} device{'s' if len(devices) != 1 else ''}, expires {expires})")
    return path
