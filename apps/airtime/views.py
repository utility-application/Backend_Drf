from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.pin import pin_denied
from apps.transactions.models import Transaction
from apps.transactions.serializers import TransactionSerializer
from apps.transactions.services import IdempotencyConflict

from .serializers import AirtimePurchaseSerializer
from .services import buy_airtime


class AirtimePurchaseView(APIView):
    def post(self, request):
        key = request.headers.get("Idempotency-Key", "").strip()
        if not key or len(key) > 100:
            return Response(
                {"detail": "An Idempotency-Key header (max 100 characters) is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = AirtimePurchaseSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        denied = pin_denied(request)
        if denied:
            return denied

        try:
            txn = buy_airtime(
                user=request.user,
                idempotency_key=key,
                **serializer.validated_data,
            )
        except IdempotencyConflict as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)

        if txn.status == Transaction.Status.SUCCESS:
            code = status.HTTP_201_CREATED
        elif txn.status == Transaction.Status.FAILED:
            code = status.HTTP_400_BAD_REQUEST
        else:
            code = status.HTTP_202_ACCEPTED

        return Response(TransactionSerializer(txn).data, status=code)