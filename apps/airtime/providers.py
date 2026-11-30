from apps.transactions.services import OK, REJECTED, UNKNOWN, ProviderResult


class MockAirtimeProvider:
    

    name = "mock"

    def purchase(self, txn):
        phone = txn.recipient
        if phone.endswith("0000"):
            return ProviderResult(REJECTED, message="Provider rejected the request.")
        if phone.endswith(("9999", "8888")):
            return ProviderResult(UNKNOWN, message="Provider timed out.")
        return ProviderResult(OK, reference=f"mock_{txn.id}")

    def query(self, txn):
        phone = txn.recipient
        if phone.endswith("9999"):
            return ProviderResult(OK, reference=f"mock_{txn.id}")
        if phone.endswith("8888"):
            return ProviderResult(
                REJECTED, message="Provider confirms the order was never delivered."
            )
        return ProviderResult(UNKNOWN, message="Provider has no final status yet.")


def get_provider():
    return MockAirtimeProvider()