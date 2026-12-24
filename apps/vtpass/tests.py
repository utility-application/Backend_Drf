from unittest import mock

from django.test import TestCase, override_settings

from apps.cable import providers as cable
from apps.common.testing import make_user
from apps.electricity import providers as electricity
from apps.transactions.models import Transaction
from apps.transactions.services import OK, REJECTED, UNKNOWN

CALL = "apps.vtpass.client.call"

DELIVERED = {
    "code": "000",
    "response_description": "TRANSACTION SUCCESSFUL",
    "content": {"transactions": {"status": "delivered", "transactionId": "vt-1"}},
}


def make_txn(user, type, recipient, amount, metadata):
    return Transaction.objects.create(
        user=user,
        wallet=user.wallet,
        type=type,
        amount=amount,
        idempotency_key=f"k-{type}-{recipient}",
        recipient=recipient,
        metadata=metadata,
    )


class ProviderChoiceTests(TestCase):
    @override_settings(BILLS_PROVIDER="vtpass")
    def test_vtpass_selected(self):
        self.assertIsInstance(electricity.get_provider(), electricity.VTpassElectricityProvider)
        self.assertIsInstance(cable.get_provider(), cable.VTpassCableProvider)

    @override_settings(BILLS_PROVIDER="mock")
    def test_mock_selected(self):
        self.assertIsInstance(electricity.get_provider(), electricity.MockElectricityProvider)
        self.assertIsInstance(cable.get_provider(), cable.MockCableProvider)


@override_settings(VTPASS_FALLBACK_PHONE="08011111111")
class ElectricityTests(TestCase):
    def setUp(self):
        self.provider = electricity.VTpassElectricityProvider()
        self.user = make_user()

    def txn(self, meter_type="prepaid"):
        return make_txn(
            self.user,
            Transaction.Type.ELECTRICITY,
            "1111111111111",
            500_000,
            {"disco": "ikeja", "meter_type": meter_type},
        )

    @mock.patch(CALL)
    def test_verify_valid_meter(self, call):
        call.return_value = {
            "code": "000",
            "content": {"Customer_Name": " ADA OBI ", "Address": "1 Allen Ave"},
        }
        result = self.provider.verify("ikeja", "1111111111111", "prepaid")

        self.assertEqual(result.status, electricity.VALID)
        self.assertEqual(result.customer_name, "ADA OBI")
        self.assertEqual(result.address, "1 Allen Ave")
        self.assertEqual(
            call.call_args.args[2],
            {"serviceID": "ikeja-electric", "billersCode": "1111111111111", "type": "prepaid"},
        )

    @mock.patch(CALL)
    def test_verify_wrong_meter(self, call):
        call.return_value = {"code": "000", "content": {"error": "Invalid meter number"}}
        result = self.provider.verify("ikeja", "123", "prepaid")

        self.assertEqual(result.status, electricity.INVALID)
        self.assertEqual(result.message, "Invalid meter number")

    @mock.patch(CALL, return_value=None)
    def test_verify_when_vtpass_is_down(self, call):
        result = self.provider.verify("eko", "123", "postpaid")
        self.assertEqual(result.status, electricity.UNAVAILABLE)

    @mock.patch(CALL)
    def test_prepaid_purchase_keeps_token(self, call):
        call.return_value = {**DELIVERED, "purchased_code": "Token : 1234-5678-9012"}
        txn = self.txn()
        result = self.provider.purchase(txn)

        self.assertEqual(result.status, OK)
        self.assertEqual(result.extra, {"token": "1234-5678-9012"})
        payload = call.call_args.args[2]
        self.assertEqual(payload["serviceID"], "ikeja-electric")
        self.assertEqual(payload["variation_code"], "prepaid")
        self.assertEqual(payload["amount"], 5_000)
        self.assertEqual(payload["phone"], "08011111111")
        txn.refresh_from_db()
        self.assertEqual(payload["request_id"], txn.metadata["vtpass_request_id"])

    @mock.patch(CALL)
    def test_users_own_phone_is_preferred(self, call):
        self.user.phone_number = "08033334444"
        self.user.save()
        call.return_value = DELIVERED
        self.provider.purchase(self.txn())
        self.assertEqual(call.call_args.args[2]["phone"], "08033334444")

    @mock.patch(CALL)
    def test_failed_purchase_has_no_token(self, call):
        call.return_value = {
            "code": "016",
            "response_description": "TRANSACTION FAILED",
            "purchased_code": "Token : 0000",
        }
        result = self.provider.purchase(self.txn())

        self.assertEqual(result.status, REJECTED)
        self.assertEqual(result.extra, {})

    @mock.patch(CALL, return_value=None)
    def test_timeout_is_unknown(self, call):
        self.assertEqual(self.provider.purchase(self.txn()).status, UNKNOWN)


@override_settings(VTPASS_FALLBACK_PHONE="08011111111")
class CableTests(TestCase):
    def setUp(self):
        self.provider = cable.VTpassCableProvider()
        self.user = make_user()

    @mock.patch(CALL)
    def test_verify_reads_renewal_in_kobo(self, call):
        call.return_value = {
            "code": "000",
            "content": {
                "Customer_Name": "TEST CUSTOMER",
                "Current_Bouquet": "DStv Padi N2,950",
                "Due_Date": "2026-12-28",
                "Renewal_Amount": "2950.50",
            },
        }
        result = self.provider.verify("dstv", "1212121212")

        self.assertEqual(result.status, cable.VALID)
        self.assertEqual(result.renewal_amount, 295_050)
        self.assertEqual(result.current_plan, "DStv Padi N2,950")
        self.assertEqual(call.call_args.args[2], {"serviceID": "dstv", "billersCode": "1212121212"})

    @mock.patch(CALL)
    def test_verify_wrong_card(self, call):
        call.return_value = {"code": "000", "content": {"error": "Invalid Smartcard"}}
        self.assertEqual(self.provider.verify("gotv", "1").status, cable.INVALID)

    @mock.patch(CALL)
    def test_bad_renewal_amount_is_zero(self, call):
        call.return_value = {
            "code": "000",
            "content": {"Customer_Name": "X", "Renewal_Amount": "n/a"},
        }
        self.assertEqual(self.provider.verify("dstv", "1").renewal_amount, 0)

    @mock.patch(CALL, return_value=DELIVERED)
    def test_renewal_payload(self, call):
        txn = make_txn(
            self.user,
            Transaction.Type.CABLE,
            "1212121212",
            295_000,
            {"cable_provider": "dstv", "action": "renew"},
        )
        self.assertEqual(self.provider.purchase(txn).status, OK)

        payload = call.call_args.args[2]
        self.assertEqual(payload["subscription_type"], "renew")
        self.assertEqual(payload["amount"], 2_950)
        self.assertNotIn("variation_code", payload)

    @mock.patch(CALL, return_value=DELIVERED)
    def test_change_bouquet_payload(self, call):
        txn = make_txn(
            self.user,
            Transaction.Type.CABLE,
            "1212121212",
            600_000,
            {"cable_provider": "dstv", "action": "change", "provider_code": "dstv-confam"},
        )
        self.provider.purchase(txn)

        payload = call.call_args.args[2]
        self.assertEqual(payload["subscription_type"], "change")
        self.assertEqual(payload["variation_code"], "dstv-confam")
        self.assertEqual(payload["quantity"], 1)
