"""Run locally on the owner's computer. Never send the key or passphrase to GitHub."""
import getpass
import os
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit, parse_qs
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

REPO = "thanhhaitk01/hdvia"
CERT = "HDVIA_REVIEW_CERT_PEM"
SECRET = "HDVIA_LEARNING_CANDIDATE_DATABASE_URL"


def create(folder, password):
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "HDVIA learning review")])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .serial_number(x509.random_serial_number()).public_key(key.public_key())
            .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(days=365))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.KeyUsage(False, False, True, False, False, False, False, None, None),
                           critical=True).sign(key, hashes.SHA256()))
    with os.fdopen(os.open(folder/"review.key", os.O_WRONLY|os.O_CREAT|os.O_EXCL, 0o600), "wb") as out:
        out.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                    serialization.BestAvailableEncryption(password)))
    (folder/"review.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))


def check_dsn(value):
    uri = urlsplit(value)
    if (uri.scheme not in ("postgres", "postgresql") or uri.username != "hdvia_learning_writer"
            or not uri.password or not (uri.hostname or "").endswith(".neon.tech")
            or uri.path != "/hdvia" or uri.fragment or uri.port not in (None, 5432)
            or parse_qs(uri.query, strict_parsing=True, keep_blank_values=True)
            not in ({"sslmode":["verify-full"]}, {"sslmode":["verify-full"],"channel_binding":["require"]})):
        raise ValueError("Expected hdvia_learning_writer on Neon hdvia with sslmode=verify-full")


def main():
    if not sys.stdin.isatty():
        sys.exit("Run in a private terminal on the owner's device.")
    if subprocess.check_output(["gh","api","user","--jq",".login"], text=True).strip() != "thanhhaitk01":
        sys.exit("Sign in to gh as the owner.")
    folder = Path.home()/".hdvia-review"
    password = getpass.getpass("Local key passphrase (16+ characters): ").encode()
    if not folder.exists():
        if len(password)<16 or password != getpass.getpass("Confirm: ").encode():
            sys.exit("Passphrase mismatch or too short.")
        create(folder, password)
    key = serialization.load_pem_private_key((folder/"review.key").read_bytes(),password)
    public = (folder/"review.pem").read_bytes()
    cert = x509.load_pem_x509_certificate(public)
    if (key.public_key().public_numbers()!=cert.public_key().public_numbers()
            or cert.not_valid_after_utc < datetime.now(timezone.utc)+timedelta(days=8)):
        sys.exit("Key mismatch or expiring certificate.")
    print("Keep the encrypted key and password separately. Directory:",folder)
    for kind, name in (("variable",CERT), ("secret",SECRET)):
        names = subprocess.check_output(["gh",kind,"list","--repo",REPO,"--json","name","--jq",".[].name"],text=True)
        if name in names.splitlines():
            if kind=="variable":
                current=subprocess.check_output(["gh","api",f"repos/{REPO}/actions/variables/{CERT}","--jq",".value"])
                if current.replace(b"\\r",b"").strip()==public.strip():
                    continue
            sys.exit("Existing setting left unchanged: "+name)
        if kind=="variable":
            subprocess.run(["gh",kind,"set",name,"--repo",REPO],input=public,check=True)
        else:
            value=getpass.getpass("Direct Neon writer URL for HDVIA-1.0-Clean-Singapore main (hidden): ").strip()
            try:
                check_dsn(value)
            except ValueError:
                sys.exit("Invalid writer URL. Check the role, database and sslmode.")
            subprocess.run(["gh",kind,"set",name,"--repo",REPO],input=value.encode(),check=True)
    print("GitHub configured. Learning schedule unchanged.")


if __name__=="__main__":
    main()
