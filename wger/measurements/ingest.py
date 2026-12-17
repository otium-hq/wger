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
import datetime
import uuid
from typing import Final

# Django
from django.contrib.auth.models import User

# wger
from wger.measurements.api.serializers import validate_json_object
from wger.measurements.limits import (
    EXTRA_DATA_MAX_BYTES,
    limits_for,
)
from wger.measurements.models import (
    Category,
    Measurement,
)
from wger.measurements.models.category import MetricType
from wger.measurements.models.measurement import MeasurementSource


EXTERNAL_ID_NAMESPACE: Final = uuid.UUID('6f1c9b7a-2f4e-5d3a-9c8b-1e7d4a2b6c90')
KNOWN_DEVICES: Final[frozenset[str]] = frozenset(
    {'renpho-nova', 'renpho-scale', 'ad-cuff', 'galaxy-watch'}
)
IMPEDANCE_KEY: Final = 'impedance'
DERIVED_KEYS: Final = frozenset({'bmi'})
SEGMENTS: Final = ('trunk', 'arm_left', 'arm_right', 'leg_left', 'leg_right')
FREQUENCIES: Final = ('20khz', '100khz')
IMPEDANCE_CONTEXTS: Final[frozenset[str]] = frozenset(
    f'{segment}_{frequency}' for segment in SEGMENTS for frequency in FREQUENCIES
)

KEY_TYPES: Final[dict[str, str]] = {
    'body_weight': MetricType.BODY_WEIGHT,
    'body_fat_percent': MetricType.BODY_FAT,
    'skeletal_muscle_percent': MetricType.SKELETAL_MUSCLE,
    'visceral_fat': MetricType.VISCERAL_FAT,
}
KEY_UNITS: Final[dict[str, frozenset[str]]] = {
    'body_weight': frozenset({'kg'}),
    'body_fat_percent': frozenset({'%'}),
    'skeletal_muscle_percent': frozenset({'%'}),
    'visceral_fat': frozenset({'level'}),
    'bmi': frozenset({'kg/m^2'}),
    IMPEDANCE_KEY: frozenset({'ohm'}),
}
CATEGORY_DEFAULTS: Final[dict[str, tuple[str, str]]] = {
    MetricType.BODY_FAT: ('Body fat', '%'),
    MetricType.SKELETAL_MUSCLE: ('Skeletal muscle', '%'),
    MetricType.VISCERAL_FAT: ('Visceral fat', 'level'),
}


def _result(
    metric: dict, status: str, measurement_id: uuid.UUID | None, reason: str | None = None
) -> dict:
    row = {
        'key': metric['key'],
        'context': metric.get('context', ''),
        'status': status,
        'measurement_id': str(measurement_id) if measurement_id else None,
    }
    if reason is not None:
        row['reason'] = reason
    return row


def _category_for(user: User, metric_type: str) -> Category:
    if metric_type == MetricType.BODY_WEIGHT:
        return Category.get_or_create_body_weight(user, unit=user.userprofile.weight_unit)
    name, unit = CATEGORY_DEFAULTS[metric_type]
    category, _ = Category.objects.get_or_create(
        id=Category.deterministic_id(user.pk, metric_type),
        defaults={'user': user, 'metric_type': metric_type, 'name': name, 'unit': unit},
    )
    return category


def _external_id(device_id: str, recorded_at: datetime.datetime, key: str, context: str):
    stamp = recorded_at.astimezone(datetime.timezone.utc).isoformat()
    return uuid.uuid5(EXTERNAL_ID_NAMESPACE, f'{device_id}:{stamp}:{key}:{context}')


def _extra_data(metric: dict, envelope: dict, impedances: dict | None = None) -> dict:
    extra = {
        'unit': metric['unit'],
        'source': envelope['source'],
        'device_id': envelope['device_id'],
    }
    if metric.get('context'):
        extra['context'] = metric['context']
    if metric.get('confidence') is not None:
        extra['confidence'] = metric['confidence']
    if impedances:
        extra['impedances'] = impedances
    validate_json_object(extra, 'extra_data', EXTRA_DATA_MAX_BYTES)
    return extra


def _save(
    category: Category, device_id: str, recorded_at: datetime.datetime, metric: dict, extra: dict
) -> tuple[str, Measurement, dict | None]:
    external_id = _external_id(device_id, recorded_at, metric['key'], metric.get('context', ''))
    measurement = Measurement.objects.filter(
        category=category, source=MeasurementSource.DEVICE, external_id=external_id
    ).first()
    if measurement is None:
        measurement = Measurement.objects.create(
            category=category,
            source=MeasurementSource.DEVICE,
            external_id=external_id,
            date=recorded_at,
            value=metric['value'],
            extra_data=extra,
        )
        return 'created', measurement, None

    old_extra = measurement.extra_data
    if (
        measurement.date == recorded_at
        and measurement.value == metric['value']
        and old_extra == extra
    ):
        return 'unchanged', measurement, old_extra
    measurement.date = recorded_at
    measurement.value = metric['value']
    measurement.extra_data = extra
    measurement.save(update_fields=['date', 'value', 'extra_data'])
    return 'updated', measurement, old_extra


def ingest_measurements(user: User, envelope: dict) -> list[dict]:
    """
    Stores one reading envelope for `user`, one result per metric row.

    Envelope shape errors raise ValidationError and roll back the batch. A
    value outside its metric limits is skipped and reported, the rest of the
    reading is still stored.
    """
    metrics = envelope['metrics']
    results: list[dict | None] = [None] * len(metrics)
    impedance_rows = [i for i, metric in enumerate(metrics) if metric['key'] == IMPEDANCE_KEY]
    impedances = {metrics[i]['context']: float(metrics[i]['value']) for i in impedance_rows}
    weight_id: uuid.UUID | None = None
    weight_status: str | None = None
    weight_old_extra: dict = {}
    weight_skipped = False

    for index, metric in enumerate(metrics):
        key = metric['key']
        if key in DERIVED_KEYS:
            results[index] = _result(metric, 'derived', None)
            continue
        if key == IMPEDANCE_KEY:
            continue

        metric_type = KEY_TYPES[key]
        limits = limits_for(metric_type, metric['unit'])
        if not limits.min <= metric['value'] <= limits.max:
            reason = f'Value must be between {limits.min} and {limits.max}'
            results[index] = _result(metric, 'skipped', None, reason)
            if key == 'body_weight':
                weight_skipped = True
            continue

        category = _category_for(user, metric_type)
        extra = _extra_data(metric, envelope, impedances if key == 'body_weight' else None)
        status, entry, old_extra = _save(
            category, envelope['device_id'], envelope['recorded_at'], metric, extra
        )
        results[index] = _result(metric, status, entry.id)
        if key == 'body_weight' and weight_id is None:
            weight_id = entry.id
            weight_status = status
            weight_old_extra = old_extra or {}

    if impedance_rows:
        if weight_id is None:
            reason = (
                'The body_weight reading was skipped'
                if weight_skipped
                else 'A body_weight reading is required to store impedances'
            )
            for index in impedance_rows:
                results[index] = _result(metrics[index], 'skipped', None, reason)
        else:
            old_impedances = weight_old_extra.get('impedances') or {}
            for index in impedance_rows:
                context = metrics[index]['context']
                if weight_status == 'created' or context not in old_impedances:
                    row_status = 'created'
                elif old_impedances[context] != impedances[context]:
                    row_status = 'updated'
                else:
                    row_status = 'unchanged'
                results[index] = _result(metrics[index], row_status, weight_id)

    return [row for row in results if row is not None]
