import secrets
from dataclasses import dataclass

from apps.transactions.services import OK, REJECTED, UNKNOWN, ProviderResult

VALID = "valid"
INVALID = "invalid"
UNAVAILABLE = "unavailable" 


@dataclass
class VerifyResult:
    status: str
    customer_name: str = ""
    address: str = ""
    message: str = ""


def _mock_token():
    digits = "".join(secrets.choice("0123456789") for _ in range(20))
    return "-".join(digits[i : i + 4] for i in range(0, 20, 4))


def _extra(txn):
    # Only prepaid meters get a token.
    if txn.metadata.get("meter_type") == "prepaid":
        return {"token": _mock_token()}
    return {}


class MockElectricityProvider:
    name = "mock"

    def verify(self, disco, meter_number, meter_type):
        if meter_number.endswith("0000"):
            return VerifyResult(INVALID, message="Meter number not found.")
        if meter_number.endswith("7777"):
            return VerifyResult(UNAVAILABLE, message="Verification is unavailable right now.")
        return VerifyResult(
            VALID,
            customer_name=f"Test Customer {meter_number[-4:]}",
            address="1 Test Street, Lagos",
        )

    def purchase(self, txn):
        meter = txn.recipient
        if meter.endswith("1111"):
            return ProviderResult(REJECTED, message="Provider rejected the request.")
        if meter.endswith(("9999", "8888")):
            return ProviderResult(UNKNOWN, message="Provider timed out.")
        return ProviderResult(OK, reference=f"mock_{txn.id}", extra=_extra(txn))

    def query(self, txn):
        meter = txn.recipient
        if meter.endswith("9999"):
            return ProviderResult(OK, reference=f"mock_{txn.id}", extra=_extra(txn))
        if meter.endswith("8888"):
            return ProviderResult(
                REJECTED, message="Provider confirms the order was never delivered."
            )
        return ProviderResult(UNKNOWN, message="Provider has no final status yet.")


def get_provider():
    
    return MockElectricityProvider()