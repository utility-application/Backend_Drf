from dataclasses import dataclass

from apps.transactions.services import OK, REJECTED, UNKNOWN, ProviderResult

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


def get_provider():
    
    return MockCableProvider()