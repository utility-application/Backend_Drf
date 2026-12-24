import secrets
from dataclasses import dataclass

from django.conf import settings

from apps.transactions.services import OK, REJECTED, UNKNOWN, ProviderResult
from apps.vtpass import client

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


DISCO_SERVICE_IDS = {
    "ikeja": "ikeja-electric",
    "eko": "eko-electric",
    "abuja": "abuja-electric",
    "ibadan": "ibadan-electric",
    "kano": "kano-electric",
    "portharcourt": "portharcourt-electric",
    "jos": "jos-electric",
    "kaduna": "kaduna-electric",
    "enugu": "enugu-electric",
    "benin": "benin-electric",
    "aba": "aba-electric",
    "yola": "yola-electric",
}


def _token_from(data):
    if not data:
        return ""
    token = data.get("token") or data.get("mainToken") or data.get("purchased_code") or ""
    return str(token).replace("Token :", "").replace("Token:", "").strip()


class VTpassElectricityProvider:
    name = "vtpass"

    def verify(self, disco, meter_number, meter_type):
        data = client.call(
            "POST",
            "merchant-verify",
            {
                "serviceID": DISCO_SERVICE_IDS[disco],
                "billersCode": meter_number,
                "type": meter_type,
            },
        )
        if data is None:
            return VerifyResult(UNAVAILABLE, message="Verification is unavailable right now.")

        content = data.get("content") or {}
        if content.get("error") or content.get("WrongBillersCode") or not content.get("Customer_Name"):
            return VerifyResult(INVALID, message=str(content.get("error") or "Meter number not found."))

        return VerifyResult(
            VALID,
            customer_name=str(content.get("Customer_Name", "")).strip(),
            address=str(content.get("Address", "")).strip(),
        )

    def purchase(self, txn):
        request_id = client.attach_request_id(txn)
        data = client.call(
            "POST",
            "pay",
            {
                "request_id": request_id,
                "serviceID": DISCO_SERVICE_IDS[txn.metadata["disco"]],
                "billersCode": txn.recipient,
                "variation_code": txn.metadata["meter_type"],
                "amount": txn.amount // 100,
                "phone": client.customer_phone(txn),
            },
        )
        result = client.to_result(data)
        token = _token_from(data)
        if token and result.status == OK:
            result.extra = {"token": token}
        return result

    def query(self, txn):
        return client.requery(txn)


def get_provider():
    if settings.BILLS_PROVIDER == "vtpass":
        return VTpassElectricityProvider()
    return MockElectricityProvider()
