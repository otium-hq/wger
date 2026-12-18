# This file is part of wger Workout Manager.
#
# wger Workout Manager is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# wger Workout Manager is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with wger Workout Manager.  If not, see <http://www.gnu.org/licenses/>.

# Standard Library
from decimal import Decimal

# Django
from django.utils.dateparse import parse_datetime

# Third Party
from rest_framework import serializers

# wger
from wger.measurements.ingest_keys import (
    DERIVED_KEYS,
    IMPEDANCE_CONTEXTS,
    IMPEDANCE_KEY,
    KEY_UNITS,
    KNOWN_DEVICES,
)
from wger.measurements.limits import (
    VALUE_DECIMAL_PLACES,
    VALUE_MAX_DIGITS,
)


class IngestMetricSerializer(serializers.Serializer):
    """One key/value/unit row of a reading envelope"""

    key = serializers.CharField(max_length=40)
    value = serializers.DecimalField(
        max_digits=VALUE_MAX_DIGITS,
        decimal_places=VALUE_DECIMAL_PLACES,
        min_value=Decimal(0),
        coerce_to_string=False,
    )
    unit = serializers.CharField(max_length=20)
    context = serializers.CharField(max_length=40, required=False, allow_blank=True, default='')
    confidence = serializers.FloatField(required=False, allow_null=True)

    def validate(self, data):
        """
        Key, unit and impedance context have to agree with the mapped scale
        """
        key = data['key']
        unit = data['unit']
        context = data.get('context', '')
        if key not in KEY_UNITS and key not in DERIVED_KEYS:
            raise serializers.ValidationError({'key': f'Unknown metric key {key}'})
        if unit not in KEY_UNITS[key]:
            raise serializers.ValidationError({'unit': f'Unknown unit {unit} for {key}'})
        if key == IMPEDANCE_KEY:
            if context not in IMPEDANCE_CONTEXTS:
                raise serializers.ValidationError(
                    {'context': f'Unknown impedance context {context}'}
                )
        return data


class IngestEnvelopeSerializer(serializers.Serializer):
    """A reading envelope as emitted by a device or its pass-through"""

    device_id = serializers.CharField(max_length=64)
    source = serializers.CharField(max_length=32)
    recorded_at = serializers.DateTimeField()
    metrics = IngestMetricSerializer(many=True, allow_empty=False)

    def validate_device_id(self, device_id):
        if device_id not in KNOWN_DEVICES:
            raise serializers.ValidationError(f'Unknown device {device_id}')
        return device_id

    def validate(self, data):
        raw_recorded_at = (self.initial_data or {}).get('recorded_at')
        if isinstance(raw_recorded_at, str):
            parsed = parse_datetime(raw_recorded_at)
            if parsed is not None and parsed.tzinfo is None:
                raise serializers.ValidationError(
                    {'recorded_at': 'recorded_at must include a timezone'}
                )
        seen = set()
        for metric in data['metrics']:
            identity = (metric['key'], metric.get('context', ''))
            if identity in seen:
                raise serializers.ValidationError(
                    {'metrics': f'Duplicate metric {identity[0]} {identity[1]}'.strip()}
                )
            seen.add(identity)
        return data


class IngestResultSerializer(serializers.Serializer):
    """Per-metric outcome of an ingest, in envelope order"""

    key = serializers.CharField()
    context = serializers.CharField()
    status = serializers.ChoiceField(
        choices=('created', 'updated', 'unchanged', 'derived', 'skipped')
    )
    measurement_id = serializers.CharField(allow_null=True)
    reason = serializers.CharField(required=False)
