import base64
import hashlib
import hmac
import os
import re
from getpass import getpass
from pathlib import Path

access_key = input("Enter IAM Access Key ID: ").strip()
secret_key = getpass("Enter IAM Secret Access Key (hidden): ").strip()

if not access_key or not secret_key:
    raise SystemExit("Credentials cannot be empty.")

def sign(key, message):
    return hmac.new(key, message.encode("utf-8"), hashlib.sha256).digest()

k_date = sign(("AWS4" + secret_key).encode("utf-8"), "11111111")
k_region = sign(k_date, "ap-southeast-2")
k_service = sign(k_region, "ses")
k_signing = sign(k_service, "aws4_request")

smtp_password = base64.b64encode(
    b"\x04" + sign(k_signing, "SendRawEmail")
).decode("utf-8")

path = Path(__file__).resolve().parent / ".env"
content = path.read_text()

for key, value in [
    ("SMTP_USERNAME", access_key),
    ("SMTP_PASSWORD", smtp_password)
]:
    pattern = rf"(?m)^{re.escape(key)}=.*$"
    if re.search(pattern, content):
        content = re.sub(pattern, lambda _: f"{key}={value}", content)
    else:
        content = content.rstrip() + f"\n{key}={value}\n"

path.write_text(content)
os.chmod(path, 0o600)

print("\nSES SMTP credentials generated and saved.")
print("SMTP username length:", len(access_key))
print("SMTP password length:", len(smtp_password))
