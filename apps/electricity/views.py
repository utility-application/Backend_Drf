from rest_framework import status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.transactions.models import Transaction
from apps.transactions.serializers import TransactionSerializer
from apps.transactions.services import IdempotencyConflict

from .discos import DISCOS
from .providers import UNAVAILABLE, VALID, get_provider
from .serializers import ElectricityPurchaseSerializer, MeterSerializer
from .services import MeterNotVerified, buy_electricity


class DiscoListView(APIView):
    def get(self, request):
        return Response([{"id": key, "name": name} for key, name in DISCOS.items()])


class VerifyMeterView(APIView):
    # Verification reveals a customer's name and address, so it is rate-limited
    # tightly. Otherwise someone could try thousands of meter numbers.
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "verify"

    def post(self, request):
        serializer = MeterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        check = get_provider().verify(
            data["disco"], data["meter_number"], data["meter_type"]
        )
        if check.status == UNAVAILABLE:
            return Response(
                {"detail": check.message}, status=status.HTTP_503_SERVICE_UNAVAILABLE
            )
        if check.status != VALID:
            return Response({"detail": check.message}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            {
                "disco": data["disco"],
                "meter_number": data["meter_number"],
                "meter_type": data["meter_type"],
                "customer_name": check.customer_name,
                "address": check.address,
            }
        )


class ElectricityPurchaseView(APIView):
    def post(self, request):
        key = request.headers.get("Idempotency-Key", "").strip()
        if not key or len(key) > 100:
            return Response(
                {"detail": "An Idempotency-Key header (max 100 characters) is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = ElectricityPurchaseSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            txn = buy_electricity(
                user=request.user,
                idempotency_key=key,
                **serializer.validated_data,
            )
        except MeterNotVerified as exc:
            code = (
                status.HTTP_503_SERVICE_UNAVAILABLE
                if exc.status == UNAVAILABLE
                else status.HTTP_400_BAD_REQUEST
            )
            return Response({"detail": str(exc)}, status=code)
        except IdempotencyConflict as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)

        if txn.status == Transaction.Status.SUCCESS:
            code = status.HTTP_201_CREATED
        elif txn.status == Transaction.Status.FAILED:
            code = status.HTTP_400_BAD_REQUEST
        else:
            code = status.HTTP_202_ACCEPTED  # still processing

        return Response(TransactionSerializer(txn).data, status=code)