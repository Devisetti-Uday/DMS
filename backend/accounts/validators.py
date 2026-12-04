"""Shared input validators for DMS accounts."""

import re
from rest_framework import serializers


MOBILE_REGEX = re.compile(r"^[6-9]\d{9}$|^\+?\d{10,15}$")


def validate_mobile_number(value: str) -> str:
    cleaned = re.sub(r"[\s\-()]", "", (value or "").strip())
    if not MOBILE_REGEX.match(cleaned):
        raise serializers.ValidationError(
            "Enter a valid 10-digit mobile number (or international format with country code)."
        )
    return cleaned
