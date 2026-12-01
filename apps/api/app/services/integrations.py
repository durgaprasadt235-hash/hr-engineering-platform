import hashlib, hmac, os

ADAPTER_NAMES = ["workday", "internal_hr_app", "identity", "itsm", "payroll", "enterprise_db", "notifications"]
SYNC_SYSTEMS = ["identity", "itsm", "payroll", "enterprise_db", "internal_hr_app"]


class SimulatedAdapter:
    mode = "SIMULATED"

    def __init__(self, name):
        self.name = name

    def deliver(self, payload):
        return {"ok": True, "mode": "SIMULATED", "adapter": self.name}


ADAPTERS = {k: SimulatedAdapter(k) for k in ADAPTER_NAMES}


def _secret():
    return os.getenv("WEBHOOK_SECRET", "change-me").encode()


def verify_signature(body: bytes, sig: str):
    expected = hmac.new(_secret(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, sig or "")


def sign(body: bytes):
    return hmac.new(_secret(), body, hashlib.sha256).hexdigest()
