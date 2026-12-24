from datetime import timedelta

from django.contrib.auth.hashers import check_password, make_password
from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from .models import User

MAX_ATTEMPTS = 5
LOCK_MINUTES = 15
WEAK_PINS = {"1234", "4321", "0123", "3210", "1122", "1212", "2580", "0852"}


class PinError(Exception):
    def __init__(self, code, message, attempts_left=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.attempts_left = attempts_left

    def as_response(self):
        body = {"detail": self.message, "code": self.code}
        if self.attempts_left is not None:
            body["attempts_left"] = self.attempts_left
        return Response(body, status=status.HTTP_403_FORBIDDEN)


def pin_format_error(pin):
    if len(pin) != 4 or not pin.isdigit():
        return "Your PIN must be exactly 4 digits."
    if len(set(pin)) == 1 or pin in WEAK_PINS:
        return "That PIN is too easy to guess. Choose another."
    return None


def set_pin(user, pin):
    user.transaction_pin = make_password(pin)
    user.pin_failed_attempts = 0
    user.pin_locked_until = None
    user.save(update_fields=["transaction_pin", "pin_failed_attempts", "pin_locked_until", "updated_at"])


def verify_pin(user, pin):
    error = None
    with transaction.atomic():
        account = User.objects.select_for_update().get(pk=user.pk)
        now = timezone.now()

        if not account.transaction_pin:
            error = PinError("pin_not_set", "Set a transaction PIN before you pay.")
        elif account.pin_locked_until and account.pin_locked_until > now:
            error = PinError("pin_locked", "Too many wrong PINs. Try again later or reset your PIN.")
        elif not pin:
            error = PinError("pin_invalid", "Enter your transaction PIN.")
        elif check_password(pin, account.transaction_pin):
            if account.pin_failed_attempts:
                account.pin_failed_attempts = 0
                account.save(update_fields=["pin_failed_attempts", "updated_at"])
        else:
            account.pin_failed_attempts += 1
            left = MAX_ATTEMPTS - account.pin_failed_attempts
            if left <= 0:
                account.pin_failed_attempts = 0
                account.pin_locked_until = now + timedelta(minutes=LOCK_MINUTES)
                error = PinError(
                    "pin_locked", f"Too many wrong PINs. Try again in {LOCK_MINUTES} minutes or reset your PIN."
                )
            else:
                error = PinError("pin_invalid", "Wrong PIN.", attempts_left=left)
            account.save(update_fields=["pin_failed_attempts", "pin_locked_until", "updated_at"])

    if error:
        raise error


def pin_denied(request):
    try:
        verify_pin(request.user, str(request.data.get("pin", "")))
    except PinError as exc:
        return exc.as_response()
    return None