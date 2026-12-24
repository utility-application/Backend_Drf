from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from django.conf import settings

from apps.transactions.services import OK, REJECTED, UNKNOWN, ProviderResult
from apps.vtpass import client

VALID = "valid"
INVALID = "invalid"
UNAVAILABLE = "unavailable"  


@dataclass
class CardCheck:
    status: str
    customer_name: str = ""
    current_plan: str = ""
    due_date: str = ""
    renewal_amount: int = 0  
    message: str = ""



MOCK_CURRENT = {
    "dstv": ("Padi", 295000),
    "gotv": ("Jolli", 395000),
    "startimes": ("Nova", 190000),
}


class MockCableProvider:
   

    name = "mock"

    def verify(self, provider, smartcard):
        if smartcard.endswith("0000"):
            return CardCheck(INVALID, message="Smartcard number not found.")
        if smartcard.endswith("7777"):
            return CardCheck(UNAVAILABLE, message="Verification is unavailable right now.")
        plan, amount = MOCK_CURRENT[provider]
        return CardCheck(
            VALID,
            customer_name=f"Test Subscriber {smartcard[-4:]}",
            current_plan=plan,
            due_date="2026-12-28",
            renewal_amount=amount,
        )

    def purchase(self, txn):
        card = txn.recipient
        if card.endswith("1111"):
            return ProviderResult(REJECTED, message="Provider rejected the request.")
        if card.endswith(("9999", "8888")):
            return ProviderResult(UNKNOWN, message="Provider timed out.")
        return ProviderResult(OK, reference=f"mock_{txn.id}")

    def query(self, txn):
        card = txn.recipient
        if card.endswith("9999"):
            return ProviderResult(OK, reference=f"mock_{txn.id}")
        if card.endswith("8888"):
            return ProviderResult(
                REJECTED, message="Provider confirms the order was never delivered."
            )
        return ProviderResult(UNKNOWN, message="Provider has no final status yet.")


def _kobo(value):
    try:
        return int(Decimal(str(value)) * 100)
    except (InvalidOperation, TypeError, ValueError):
        return 0


class VTpassCableProvider:
    name = "vtpass"

    def verify(self, provider, smartcard):
        data = client.call(
            "POST", "merchant-verify", {"serviceID": provider, "billersCode": smartcard}
        )
        if data is None:
            return CardCheck(UNAVAILABLE, message="Verification is unavailable right now.")

        content = data.get("content") or {}
        if content.get("error") or not content.get("Customer_Name"):
            return CardCheck(
                INVALID, message=str(content.get("error") or "Smartcard number not found.")
            )

        return CardCheck(
            VALID,
            customer_name=str(content.get("Customer_Name", "")).strip(),
            current_plan=str(content.get("Current_Bouquet", "")).strip(),
            due_date=str(content.get("Due_Date", "")).strip(),
            renewal_amount=_kobo(content.get("Renewal_Amount")),
        )

    def purchase(self, txn):
        request_id = client.attach_request_id(txn)
        payload = {
            "request_id": request_id,
            "serviceID": txn.metadata["cable_provider"],
            "billersCode": txn.recipient,
            "amount": txn.amount // 100,
            "phone": client.customer_phone(txn),
        }
        if txn.metadata.get("action") == "renew":
            payload["subscription_type"] = "renew"
        else:
            payload["subscription_type"] = "change"
            payload["variation_code"] = txn.metadata["provider_code"]
            payload["quantity"] = 1
        return client.to_result(client.call("POST", "pay", payload))

    def query(self, txn):
        return client.requery(txn)


def get_provider():
    if settings.BILLS_PROVIDER == "vtpass":
        return VTpassCableProvider()
    return MockCableProvider()
