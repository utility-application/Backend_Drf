from rest_framework import generics, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .gateways import get_gateway
from .models import FundingRequest
from .serializers import FundingRequestSerializer, InitiateFundingSerializer
from .services import confirm_funding
from .gateways.base import GatewayError


class InitiateFundingView(APIView):
    def post(self, request):
        serializer = InitiateFundingSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        gateway = get_gateway()
        funding = FundingRequest.objects.create(
            user=request.user,
            wallet=request.user.wallet,
            amount=serializer.validated_data["amount"],
            provider=gateway.name,
        )
        try:
            funding.checkout_url = gateway.create_checkout(funding)
        except GatewayError as exc:
            funding.status = FundingRequest.Status.FAILED
            funding.status_message = str(exc)[:255]
            funding.save(update_fields=["status", "status_message", "updated_at"])
            return Response(
                {"detail": "We couldn't start the payment. Please try again."},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        funding.save(update_fields=["checkout_url", "updated_at"])

        return Response(
            FundingRequestSerializer(funding).data, status=status.HTTP_201_CREATED
        )


class FundingListView(generics.ListAPIView):
    serializer_class = FundingRequestSerializer

    def get_queryset(self):
        return FundingRequest.objects.filter(user=self.request.user)


class FundingDetailView(generics.RetrieveAPIView):
    serializer_class = FundingRequestSerializer

    def get_queryset(self):
        return FundingRequest.objects.filter(user=self.request.user)


class WebhookView(APIView):

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = []

    def post(self, request):
        gateway = get_gateway()
        body = request.body

        if not gateway.is_valid_webhook(request.headers, body):
            return Response(
                {"detail": "Invalid signature."}, status=status.HTTP_401_UNAUTHORIZED
            )

        try:
            event = gateway.parse_webhook(body)
        except (ValueError, KeyError, TypeError):
            return Response(
                {"detail": "Malformed payload."}, status=status.HTTP_400_BAD_REQUEST
            )

        try:
            funding = confirm_funding(
                reference=event.reference,
                status=event.status,
                amount=event.amount,
                provider_reference=event.provider_reference,
            )
        except FundingRequest.DoesNotExist:
            return Response({"status": "ignored"})

        return Response({"reference": funding.id, "status": funding.status})