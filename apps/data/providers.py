from django.conf import settings

from apps.transactions.services import OK, REJECTED, UNKNOWN, ProviderResult
from apps.vtpass import client


DATA_SERVICE_IDS = {
    "mtn": "mtn-data",
    "airtel": "airtel-data",
    "glo": "glo-data",
    "9mobile": "etisalat-data",
}


class MockDataProvider:
    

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


class VTpassDataProvider:
    name = "vtpass"

    def purchase(self, txn):
        
        request_id = client.attach_request_id(txn)
        data = client.call(
            "POST",
            "pay",
            {
                "request_id": request_id,
                "serviceID": DATA_SERVICE_IDS[txn.metadata["network"]],
                "billersCode": txn.recipient,
                "variation_code": txn.metadata["provider_code"],
                "phone": txn.recipient,
                
            },
        )
        return client.to_result(data)

    def query(self, txn):
        return client.requery(txn)


def get_provider():
    if settings.BILLS_PROVIDER == "vtpass":
        return VTpassDataProvider()
    return MockDataProvider()