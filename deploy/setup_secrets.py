"""One-time secret setup for Lede. Values are generated or read from the
environment and are never printed.

1. Generates ADMIN_TOKEN, EVENTS_KEY, POSTGRES_PASSWORD and ADMIN_PASSWORD
   (kept in deploy/.secrets.env, gitignored, so re-runs reuse them).
2. Stores them, plus GEMINI_API_KEY (and GROQ_API_KEY if set), as SecureString
   parameters under /lede/ in SSM Parameter Store; the host reads them at deploy.
3. Sets EVENTS_KEY, ADMIN_TOKEN and ADMIN_PASSWORD as production environment
   variables of the linked Vercel project in web/.

    python deploy/setup_secrets.py            (from the repository root)
"""
from __future__ import annotations

import os
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / "deploy" / ".secrets.env"
REGION = "us-east-1"


def load() -> dict[str, str]:
    vals: dict[str, str] = {}
    if STORE.exists():
        for line in STORE.read_text(encoding="utf-8").splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                vals[k] = v
    return vals


def main() -> None:
    gemini = os.environ.get("GEMINI_API_KEY", "")
    if not gemini:
        sys.exit("GEMINI_API_KEY is not set in this shell.")
    vals = load()
    vals.setdefault("ADMIN_TOKEN", secrets.token_urlsafe(32))
    vals.setdefault("EVENTS_KEY", secrets.token_urlsafe(32))
    vals.setdefault("POSTGRES_PASSWORD", secrets.token_hex(20))
    vals.setdefault("ADMIN_PASSWORD", "lede-" + secrets.token_urlsafe(9))
    STORE.write_text("".join(f"{k}={v}\n" for k, v in vals.items()), encoding="utf-8")

    ssm = {k: vals[k] for k in ("ADMIN_TOKEN", "EVENTS_KEY", "POSTGRES_PASSWORD")} | {"GEMINI_API_KEY": gemini}
    if os.environ.get("GROQ_API_KEY"):
        ssm["GROQ_API_KEY"] = os.environ["GROQ_API_KEY"]
    aws = shutil.which("aws") or "aws"
    for name, value in ssm.items():
        subprocess.run([aws, "ssm", "put-parameter", "--region", REGION, "--name", f"/lede/{name}",
                        "--type", "SecureString", "--overwrite", "--value", value],
                       check=True, stdout=subprocess.DEVNULL, env={**os.environ, "MSYS_NO_PATHCONV": "1"})
        print(f"SSM   /lede/{name}  stored")

    vercel = shutil.which("vercel") or shutil.which("vercel.cmd") or "vercel"
    for name in ("EVENTS_KEY", "ADMIN_TOKEN", "ADMIN_PASSWORD"):
        subprocess.run([vercel, "env", "rm", name, "production", "--yes"], cwd=ROOT / "web",
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, shell=os.name == "nt")
        subprocess.run([vercel, "env", "add", name, "production"], cwd=ROOT / "web", input=vals[name].encode(),
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, shell=os.name == "nt")
        print(f"Vercel {name}  set (production)")
    print("\nDone. The admin password is in deploy/.secrets.env (ADMIN_PASSWORD).")


if __name__ == "__main__":
    main()
