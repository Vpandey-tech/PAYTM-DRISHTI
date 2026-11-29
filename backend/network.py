"""Optional access from a phone on the same Wi-Fi or hotspot, over HTTPS with a pairing key."""
from __future__ import annotations

import datetime as dt
import ipaddress
import os
import secrets
import socket
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

PHONE_PORT = int(os.getenv("DRISHTI_PHONE_PORT", "8443"))


def lan_address() -> str:
    """The address a phone can reach. No data is sent; this only asks which network card would be used."""
    override = os.getenv("DRISHTI_LAN_IP", "").strip()
    if override:
        return override
    for target in ("8.8.8.8", "10.255.255.255", "192.168.255.255"):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            try:
                probe.connect((target, 1))
                address = probe.getsockname()[0]
            except OSError:
                continue
            if not address.startswith("127."):
                return address
    raise SystemExit("No network found. Connect the laptop to Wi-Fi or to the phone's hotspot, then retry.")


def certificate(folder: Path, address: str) -> tuple[Path, Path]:
    """A self-signed certificate for this address. Phones need HTTPS before they allow the microphone or camera."""
    folder.mkdir(parents=True, exist_ok=True)
    cert_file, key_file = folder / f"phone-{address}.crt", folder / f"phone-{address}.key"
    if cert_file.exists() and key_file.exists():
        return cert_file, key_file
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Paytm Drishti demo")])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(days=1))
            .not_valid_after(now + dt.timedelta(days=30))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address(address))]), False)
            .sign(key, hashes.SHA256()))
    key_file.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
    cert_file.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return cert_file, key_file


def pairing_key(folder: Path) -> str:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "pair.key"
    if not path.exists():
        path.write_text(secrets.token_urlsafe(18))
    return path.read_text().strip()
