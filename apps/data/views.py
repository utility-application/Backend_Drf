from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.pin import pin_denied
from apps.transactions.models import Transaction
from apps.transactions.serializers import TransactionSerializer
from apps.transactions.services import IdempotencyConflict

from .models import DataPlan
from .serializers import DataPlanSerializer, DataPurchaseSerializer
from .services import buy_data


class PlanListView(generics.ListAPIView):
    serializer_class = DataPlanSerializer
    pagination_class = None  

    def get_queryset(self):
        plans = DataPlan.objects.filter(is_active=True)
        network = self.request.query_params.get("network")
        if network:
            plans = plans.filter(network=network.lower())
        return plans


class DataPurchaseView(APIView):
    def post(self, request):
        key = request.headers.get("Idempotency-Key", "").strip()
        if not key or len(key) > 100:
            return Response(
                {"detail": "An Idempotency-Key header (max 100 characters) is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = DataPurchaseSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        denied = pin_denied(request)
        if denied:
            return denied

        plan = DataPlan.objects.filter(
            id=serializer.validated_data["plan_id"], is_active=True
        ).first()
        if plan is None:
            return Response(
                {"detail": "Plan not found."}, status=status.HTTP_404_NOT_FOUND
            )

        try:
            txn = buy_data(
                user=request.user,
                plan=plan,
                phone_number=serializer.validated_data["phone_number"],
                idempotency_key=key,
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