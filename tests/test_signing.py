import datetime as dt
import plistlib

from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import BestAvailableEncryption, pkcs12
from cryptography.x509.oid import NameOID

from macless import config, signing


def _cert(team="TEAM123456"):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Apple Development: Test (X)"),
                      x509.NameAttribute(NameOID.ORGANIZATIONAL_UNIT_NAME, team)])
    now = dt.datetime.now(dt.UTC)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(0x1A2B3C).not_valid_before(now).not_valid_after(now + dt.timedelta(days=365))
            .sign(key, hashes.SHA256()))
    return key, cert


def test_import_p12_round_trip(tmp_path):
    key, cert = _cert()
    src = tmp_path / "mine.p12"
    src.write_bytes(pkcs12.serialize_key_and_certificates(b"x", key, cert, None, BestAvailableEncryption(b"pw")))
    ident = signing.import_p12(src, "pw")
    assert ident.team_id == "TEAM123456"
    assert ident.serial == "1A2B3C"
    loaded = signing.load_identity()
    assert loaded is not None and loaded.der == ident.der
    assert config.p12_path().is_file() and loaded.password != "pw"  # re-wrapped with its own password


def _profile(tmp_path, cert_der, devices, days=100):
    body = plistlib.dumps({"ExpirationDate": dt.datetime.now(dt.UTC).replace(tzinfo=None) + dt.timedelta(days=days),
                           "ProvisionedDevices": devices, "DeveloperCertificates": [cert_der]})
    path = tmp_path / "p.mobileprovision"
    path.write_bytes(b"\x30\x80CMS-envelope" + body + b"\x00signature")
    return path


def test_profile_checks(tmp_path):
    key, cert = _cert()
    ident = signing.Identity(tmp_path / "x.p12", "pw", cert)
    udid = "00008030-000A1B2C3D4E5F60"
    assert signing.profile_problem(tmp_path / "none", ident, udid) == "none yet"
    assert signing.profile_problem(_profile(tmp_path, ident.der, [udid]), ident, udid.lower()) is None
    assert signing.profile_problem(_profile(tmp_path, ident.der, ["other"]), ident, udid) == "this iPhone isn't in it"
    assert signing.profile_problem(_profile(tmp_path, b"other", [udid]), ident, udid) == "made for another certificate"
    assert signing.profile_problem(_profile(tmp_path, ident.der, [udid], days=1), ident, udid) == "expiring"


def test_read_profile_extracts_plist(tmp_path):
    p = signing.read_profile(_profile(tmp_path, b"c", ["u"]))
    assert p["ProvisionedDevices"] == ["u"]
