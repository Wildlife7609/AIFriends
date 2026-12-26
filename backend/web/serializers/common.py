"""Shared DRF serializer helpers and custom fields used across all domain contracts."""
from rest_framework import serializers


def parse_input(serializer_cls, data) -> dict:
    """Validate incoming request data and return `validated_data`, or raise DRF ValidationError."""
    serializer = serializer_cls(data=data)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


class OptionalBooleanField(serializers.BooleanField):
    """
    BooleanField safe for partial updates over multipart/form-data.

    DRF's default BooleanField treats missing keys in Django QueryDicts as `False`
    (HTML checkbox semantics), which would silently overwrite omitted fields on update.
    """

    def get_value(self, dictionary):
        return dictionary.get(self.field_name, serializers.empty)


class OptionalNonBlankCharField(serializers.CharField):
    """
    CharField for partial updates over multipart/form-data: omitted keys are skipped,
    while explicitly sent empty strings still trigger `blank` validation instead of
    being silently dropped by DRF's HTML-input handling.
    """

    def get_value(self, dictionary):
        return dictionary.get(self.field_name, serializers.empty)


class OptionalChoiceField(serializers.ChoiceField):
    """
    ChoiceField safe for partial updates over multipart/form-data: omitted keys are
    skipped, while explicitly sent empty strings still fail `invalid_choice` validation.
    """

    def get_value(self, dictionary):
        return dictionary.get(self.field_name, serializers.empty)


class ForgivingOffsetField(serializers.Field):
    """Pagination offset/cursor query param: coerces invalid or negative values to 0."""

    def to_internal_value(self, data):
        try:
            return max(0, int(data))
        except (ValueError, TypeError):
            return 0

    def to_representation(self, value):
        return value
