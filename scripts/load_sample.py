"""Load the sample CSV through the running API (admin login needed).
Usage: python scripts/load_sample.py [http://localhost:8000]
Credentials come from LOAD_USER / LOAD_PASSWORD, or you are asked for them (typing is hidden)."""
import getpass, os, sys, httpx
base = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
user = os.getenv("LOAD_USER") or input("Admin username: ")
pw = os.getenv("LOAD_PASSWORD") or getpass.getpass("Admin password: ")
with httpx.Client(base_url=base, timeout=90) as c:
    c.post("/auth/login", json={"username": user, "password": pw}).raise_for_status()
    with open("data/village_water_assets_sample.csv", "rb") as f:
        r = c.post("/ingest/csv", files={"file": ("sample.csv", f, "text/csv")})
    r.raise_for_status()
    print(r.json())
