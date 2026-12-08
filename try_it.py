"""Walk-through test for the Gbam backend. Run it while the server is running."""
import hashlib
import hmac
import json
import urllib.error
import urllib.request
import uuid
from pathlib import Path
import subprocess
import sys
import environ

BASE = "http://127.0.0.1:8000"
EMAIL = "tester@gbam.com"
PASSWORD = "Str0ng-Pass-2026"

env = environ.Env()
environ.Env.read_env(Path(__file__).resolve().parent / ".env")
SECRET = env("PAYMENT_WEBHOOK_SECRET")

RUN = uuid.uuid4().hex[:8]  # makes idempotency keys unique on every run
results = []


def call(method, path, body=None, token=None, headers=None, raw=None):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    for key, value in (headers or {}).items():
        req.add_header(key, value)
    try:
        with urllib.request.urlopen(req) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as error:
        text = error.read()
        try:
            return error.code, json.loads(text)
        except ValueError:
            return error.code, {"raw": text[:200].decode(errors="replace")}


def confirm(payload, forge=False):
    """Pretend to be the payment provider: send a signed webhook."""
    body = json.dumps(payload).encode()
    signature = "forged" if forge else hmac.new(
        SECRET.encode(), body, hashlib.sha512
    ).hexdigest()
    return call(
        "POST",
        "/api/v1/funding/webhook/",
        raw=body,
        headers={"X-Gateway-Signature": signature},
    )


def check(name, ok, detail=""):
    results.append(ok)
    line = ("  PASS  " if ok else "  FAIL  ") + name
    if not ok and detail != "":
        line += f"   -> {detail}"
    print(line)


def balance(token):
    return call("GET", "/api/v1/wallet/", token=token)[1]["balance"]


def buy(token, key, phone, amount):
    return call(
        "POST",
        "/api/v1/airtime/purchase/",
        {"network": "mtn", "phone_number": phone, "amount": amount},
        token=token,
        headers={"Idempotency-Key": f"{RUN}-{key}"},
    )


# ---------------------------------------------------------------- 1. account
print("\n1. ACCOUNT")
code, data = call("POST", "/api/v1/auth/register/", {
    "email": EMAIL, "first_name": "Test", "last_name": "User", "password": PASSWORD,
})
print(f"  register returned {code} (201 = new account, 400 = already exists; both fine)")
code, data = call("POST", "/api/v1/auth/login/", {"email": EMAIL, "password": PASSWORD})
check("login works", code == 200, data)
if code != 200:
    raise SystemExit("Cannot continue without a login. Fix the error above first.")
token = data["access"]
code, data = call("GET", "/api/v1/auth/me/", token=token)
check("/me/ returns the user with a usr_ id", code == 200 and data["id"].startswith("usr_"), data)
code, data = call("GET", "/api/v1/auth/me/")
check("/me/ without a token is refused (401)", code == 401, code)
code, data = call("GET", "/api/v1/wallet/", token=token)
check("wallet exists with a wal_ id", code == 200 and data["id"].startswith("wal_"), data)

# --------------------------------------------------------------- 2. funding
print("\n2. FUNDING")
start = balance(token)
code, f1 = call("POST", "/api/v1/funding/initiate/", {"amount": 500000}, token=token)
check("funding request created (fnd_ id)", code == 201 and f1["id"].startswith("fnd_"), f1)
if code != 201:
    raise SystemExit("Cannot continue without a funding request. Fix the error above first.")

payload = {
    "reference": f1["id"], "status": "success",
    "amount": 500000, "provider_reference": f"mock-{RUN}",
}
code, data = confirm(payload, forge=True)
check("forged signature is rejected (401)", code == 401, (code, data))
check("balance unchanged after the forged request", balance(token) == start)

code, data = confirm(payload)
check("real webhook accepted", code == 200 and data.get("status") == "success", (code, data))
check("wallet credited exactly N5,000", balance(token) == start + 500000)

confirm(payload)  # the provider sends the same notification again
check("repeated webhook does NOT credit twice", balance(token) == start + 500000)

before = balance(token)
code, f2 = call("POST", "/api/v1/funding/initiate/", {"amount": 500000}, token=token)
code, data = confirm({"reference": f2["id"], "status": "success", "amount": 100})
check("wrong amount goes to review", data.get("status") == "review", data)
check("wrong amount credits nothing", balance(token) == before)

before = balance(token)
code, f3 = call("POST", "/api/v1/funding/initiate/", {"amount": 500000}, token=token)
code, data = confirm({"reference": f3["id"], "status": "pending", "amount": 500000})
check("a 'pending' webhook credits nothing", balance(token) == before, data)

# --------------------------------------------------------------- 3. airtime
print("\n3. AIRTIME")
a = balance(token)

code, t1 = buy(token, "ok", "08012345678", 10000)
check("purchase succeeds (201, success)", code == 201 and t1.get("status") == "success", (code, t1))
check("N100 taken from the wallet", balance(token) == a - 10000)

code, t1b = buy(token, "ok", "08012345678", 10000)  # same key again
check("same key returns the SAME transaction", t1b.get("id") == t1.get("id"), t1b)
check("same key does NOT charge twice", balance(token) == a - 10000)

code, t2 = buy(token, "rej", "08012340000", 10000)
check("provider rejection -> 400, failed", code == 400 and t2.get("status") == "failed", (code, t2))
check("rejected purchase was refunded", balance(token) == a - 10000)

code, t3 = buy(token, "unk", "08012349999", 10000)
check("provider timeout -> 202, processing", code == 202 and t3.get("status") == "processing", (code, t3))
check("timeout keeps the money held (not refunded)", balance(token) == a - 20000)

code, t4 = buy(token, "big", "08012345678", 5000000)
check(
    "too-big purchase is refused for insufficient balance",
    code == 400 and "Insufficient" in t4.get("status_message", ""),
    (code, t4),
)
check("refused purchase takes no money", balance(token) == a - 20000)

# ---------------------------------------------------------------- 4. history
print("\n4. LEDGER (newest first)")
code, data = call("GET", "/api/v1/wallet/ledger/", token=token)
for entry in data["results"][:8]:
    print(f"  {entry['direction']:6} {entry['amount']:>8}  after={entry['balance_after']:>8}  {entry['reference']}")

passed = sum(results)
print(f"\nRESULT: {passed} of {len(results)} checks passed")

# ------------------------------------------------------- 5. reconciliation
print("\n5. RECONCILIATION")


def reconcile():
    done = subprocess.run(
        [sys.executable, "manage.py", "reconcile_transactions", "--min-age", "0"],
        cwd=Path(__file__).resolve().parent,
        capture_output=True,
        text=True,
    )
    return done.returncode, done.stdout + done.stderr


code, t5 = buy(token, "lost", "08012348888", 10000)
check(
    "timeout (later found undelivered) -> processing",
    code == 202 and t5.get("status") == "processing",
    (code, t5),
)
held = balance(token)

rc, out = reconcile()
check("reconcile command runs", rc == 0, out)

code, data = call("GET", f"/api/v1/transactions/{t3['id']}/", token=token)
check("delivered-but-unconfirmed purchase becomes success", data.get("status") == "success", data)

code, data = call("GET", f"/api/v1/transactions/{t5['id']}/", token=token)
check("undelivered purchase becomes failed", data.get("status") == "failed", data)
check("undelivered purchase was refunded", balance(token) == held + 10000)

after = balance(token)
reconcile()
check("running reconcile again changes nothing", balance(token) == after)
# ------------------------------------------------------- 6. data bundles
print("\n6. DATA BUNDLES")


def buy_data(key, phone, plan_id, extra=None):
    body = {"plan_id": plan_id, "phone_number": phone}
    body.update(extra or {})
    return call(
        "POST",
        "/api/v1/data/purchase/",
        body,
        token=token,
        headers={"Idempotency-Key": f"{RUN}-{key}"},
    )


code, plans = call("GET", "/api/v1/data/plans/?network=mtn", token=token)
if code != 200 or not plans:
    raise SystemExit("No data plans found. Run: python manage.py seed_data_plans")
check("MTN plan list is returned", True)
plan = plans[0]
d0 = balance(token)

# The client also sends amount=1. It must be ignored.
code, d1 = buy_data("d-ok", "08012345678", plan["id"], {"amount": 1})
check("data purchase succeeds (201, success)", code == 201 and d1.get("status") == "success", (code, d1))
check(
    "price comes from the server, not the client",
    d1.get("amount") == plan["price"] and balance(token) == d0 - plan["price"],
    d1,
)

code, d1b = buy_data("d-ok", "08012345678", plan["id"])
check("same key returns the SAME transaction", d1b.get("id") == d1.get("id"), d1b)
check("same key does NOT charge twice", balance(token) == d0 - plan["price"])

code, d2 = buy_data("d-rej", "08012340000", plan["id"])
check("provider rejection -> 400, failed", code == 400 and d2.get("status") == "failed", (code, d2))
check("rejected data purchase was refunded", balance(token) == d0 - plan["price"])

code, d3 = buy_data("d-lost", "08012348888", plan["id"])
check("data timeout -> 202, processing", code == 202 and d3.get("status") == "processing", (code, d3))
reconcile()
code, data = call("GET", f"/api/v1/transactions/{d3['id']}/", token=token)
check("undelivered data purchase becomes failed", data.get("status") == "failed", data)
check("undelivered data purchase was refunded", balance(token) == d0 - plan["price"])

code, data = buy_data("d-bad", "08012345678", "pln_doesnotexist")
check("unknown plan is refused (404)", code == 404, (code, data))

code, data = buy_data("d-phone", "12345", plan["id"])
check("invalid phone number is refused (400)", code == 400, (code, data))