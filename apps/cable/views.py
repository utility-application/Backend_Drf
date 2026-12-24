from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts.pin import pin_denied
from apps.transactions.models import Transaction
from apps.transactions.serializers import TransactionSerializer
from apps.transactions.services import IdempotencyConflict

from .models import CablePlan
from .providers import UNAVAILABLE, VALID, get_provider
from .serializers import CablePurchaseSerializer, CardSerializer, PlanSerializer
from .services import CardNotVerified, PlanUnavailable, PriceChanged, buy_cable


class PlanListView(generics.ListAPIView):
    serializer_class = PlanSerializer
    pagination_class = None  

    def get_queryset(self):
        plans = CablePlan.objects.filter(is_active=True)
        provider = self.request.query_params.get("provider")
        if provider:
            plans = plans.filter(provider=provider.lower())
        return plans


class VerifyCardView(APIView):
    
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "verify"

    def post(self, request):
        serializer = CardSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        check = get_provider().verify(data["provider"], data["smartcard_number"])
        if check.status == UNAVAILABLE:
            return Response(
                {"detail": check.message}, status=status.HTTP_503_SERVICE_UNAVAILABLE
            )
        if check.status != VALID:
            return Response({"detail": check.message}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            {
                "provider": data["provider"],
                "smartcard_number": data["smartcard_number"],
                "customer_name": check.customer_name,
                "current_plan": check.current_plan,
                "due_date": check.due_date,
                "renewal_amount": check.renewal_amount,
            }
        )


class CablePurchaseView(APIView):
    def post(self, request):
        key = request.headers.get("Idempotency-Key", "").strip()
        if not key or len(key) > 100:
            return Response(
                {"detail": "An Idempotency-Key header (max 100 characters) is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = CablePurchaseSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        denied = pin_denied(request)
        if denied:
            return denied
        data = serializer.validated_data

        try:
            txn = buy_cable(
                user=request.user,
                provider=data["provider"],
                smartcard_number=data["smartcard_number"],
                action=data["action"],
                plan_id=data.get("plan_id", ""),
                expected_amount=data["expected_amount"],
                idempotency_key=key,
            )
        except CardNotVerified as exc:
            code = (
                status.HTTP_503_SERVICE_UNAVAILABLE
                if exc.status == UNAVAILABLE
                else status.HTTP_400_BAD_REQUEST
            )
            return Response({"detail": str(exc)}, status=code)
        except PlanUnavailable as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_404_NOT_FOUND)
        except PriceChanged as exc:
            return Response(
                {
                    "detail": "The price has changed.",
                    "code": "price_changed",
                    "amount": exc.amount,
                },
                status=status.HTTP_409_CONFLICT,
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