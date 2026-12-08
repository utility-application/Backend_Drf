import re

from django.conf import settings
from rest_framework import serializers

# VTpass sandbox simulation numbers. Only accepted while DEBUG is on.
SANDBOX_TEST_NUMBERS = {"201000000000", "300000000000", "400000000000", "500000000000"}


def normalize_phone(value):
    """Accept +234..., 234... or 0... and always return 0XXXXXXXXXX."""
    digits = re.sub(r"[\s-]", "", value)
    if settings.DEBUG and digits in SANDBOX_TEST_NUMBERS:
        return digits
    if digits.startswith("+234"):
        digits = "0" + digits[4:]
    elif digits.startswith("234") and len(digits) == 13:
        digits = "0" + digits[3:]
    if not re.fullmatch(r"0[789][01]\d{8}", digits):
        raise serializers.ValidationError("Enter a valid Nigerian phone number.")
    return digits