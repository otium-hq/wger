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
import json
from decimal import Decimal

# Django
from django.contrib.auth.models import User
from django.urls import reverse

# Third Party
from rest_framework import status
from rest_framework.authtoken.models import Token

# wger
from wger.core.tests.base_testcase import WgerTestCase
from wger.measurements.limits import EXTRA_DATA_MAX_BYTES
from wger.measurements.models import (
    Category,
    Measurement,
)
from wger.measurements.models.category import MetricType
from wger.measurements.models.measurement import MeasurementSource


SEGMENTS = ('trunk', 'arm_left', 'arm_right', 'leg_left', 'leg_right')
FREQUENCIES = ('20khz', '100khz')


class MeasurementIngestTestCase(WgerTestCase):
    """
    The device ingest endpoint: idempotent, per-metric skipped, atomic shapes
    """

    device_id = 'renpho-scale'
    recorded_at = '2026-12-16T12:00:00Z'

    def setUp(self):
        super().setUp()
        self.user = User.objects.get(username='test')
        self.token, _ = Token.objects.get_or_create(user=self.user)
        self.url = reverse('measurement-ingest')

    def metric_rows(self, *, fat=21.5, weight=81.4):
        rows = [
            {'key': 'body_weight', 'value': weight, 'unit': 'kg'},
            {'key': 'body_fat_percent', 'value': fat, 'unit': '%'},
            {'key': 'skeletal_muscle_percent', 'value': 40.2, 'unit': '%'},
            {'key': 'visceral_fat', 'value': 8, 'unit': 'level'},
            {'key': 'bmi', 'value': 25.1, 'unit': 'kg/m^2'},
        ]
        for i, segment in enumerate(SEGMENTS):
            for j, frequency in enumerate(FREQUENCIES):
                rows.append(
                    {
                        'key': 'impedance',
                        'value': 500 + 10 * i + j,
                        'unit': 'ohm',
                        'context': f'{segment}_{frequency}',
                    }
                )
        return rows

    def envelope(self, metrics=None, **overrides):
        payload = {
            'device_id': self.device_id,
            'source': 'ble',
            'recorded_at': self.recorded_at,
            'metrics': self.metric_rows() if metrics is None else metrics,
        }
        payload.update(overrides)
        return payload

    def post(self, payload, **headers):
        return self.client.post(
            self.url,
            payload,
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Token {self.token.key}',
            **headers,
        )

    def row(self, response, key, context=''):
        return next(
            entry
            for entry in response.json()
            if entry['key'] == key and entry.get('context', '') == context
        )

    def test_ingest_stores_metrics_impedances_and_derives_bmi(self):
        before = Measurement.objects.filter(category__user=self.user).count()

        response = self.post(self.envelope())

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        rows = response.json()
        self.assertEqual(len(rows), 15)
        for key in ('body_weight', 'body_fat_percent', 'skeletal_muscle_percent', 'visceral_fat'):
            self.assertEqual(self.row(response, key)['status'], 'created')
            self.assertIsNotNone(self.row(response, key)['measurement_id'])
        self.assertEqual(self.row(response, 'bmi')['status'], 'derived')
        self.assertIsNone(self.row(response, 'bmi')['measurement_id'])

        after = Measurement.objects.filter(category__user=self.user)
        self.assertEqual(after.count(), before + 4)
        weight = after.get(category__metric_type=MetricType.BODY_WEIGHT, source='device')
        self.assertEqual(weight.value, Decimal('81.40'))
        self.assertEqual(weight.extra_data['source'], 'ble')
        self.assertEqual(weight.extra_data['device_id'], self.device_id)
        self.assertEqual(weight.extra_data['unit'], 'kg')
        self.assertEqual(
            Category.objects.get(user=self.user, metric_type=MetricType.BODY_FAT).id,
            Category.deterministic_id(self.user.pk, MetricType.BODY_FAT),
        )

        impedances = weight.extra_data['impedances']
        self.assertEqual(len(impedances), 10)
        self.assertEqual(impedances['trunk_20khz'], 500.0)
        self.assertEqual(impedances['leg_right_100khz'], 541.0)
        for segment in SEGMENTS:
            for frequency in FREQUENCIES:
                result = self.row(response, 'impedance', f'{segment}_{frequency}')
                self.assertEqual(result['status'], 'created')
                self.assertEqual(result['measurement_id'], str(weight.id))
        size = len(
            json.dumps(weight.extra_data, separators=(',', ':'), ensure_ascii=False).encode()
        )
        self.assertLessEqual(size, EXTRA_DATA_MAX_BYTES)

    def test_replaying_the_same_envelope_is_unchanged(self):
        first = self.post(self.envelope())
        count = Measurement.objects.count()

        second = self.post(self.envelope())

        self.assertEqual(second.status_code, status.HTTP_200_OK)
        self.assertEqual(Measurement.objects.count(), count)
        for before, after in zip(first.json(), second.json()):
            if before['status'] == 'derived':
                self.assertEqual(after['status'], 'derived')
                continue
            self.assertEqual(after['status'], 'unchanged')
            self.assertEqual(after['measurement_id'], before['measurement_id'])

    def test_corrected_reading_updates_in_place(self):
        first = self.post(self.envelope())
        weight_id = self.row(first, 'body_weight')['measurement_id']
        count = Measurement.objects.count()

        second = self.post(self.envelope(metrics=self.metric_rows(weight=80.0)))

        self.assertEqual(second.status_code, status.HTTP_200_OK)
        self.assertEqual(Measurement.objects.count(), count)
        updated = self.row(second, 'body_weight')
        self.assertEqual(updated['status'], 'updated')
        self.assertEqual(updated['measurement_id'], weight_id)
        weight = Measurement.objects.get(pk=weight_id)
        self.assertEqual(weight.value, Decimal('80.00'))

    def test_out_of_range_metric_is_skipped_others_are_recorded(self):
        response = self.post(self.envelope(metrics=self.metric_rows(fat=75.0)))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        fat = self.row(response, 'body_fat_percent')
        self.assertEqual(fat['status'], 'skipped')
        self.assertIsNone(fat['measurement_id'])
        self.assertIn('2', fat['reason'])
        self.assertIn('60', fat['reason'])
        recorded = Measurement.objects.filter(
            category__user=self.user,
            source=MeasurementSource.DEVICE,
        )
        self.assertEqual(
            recorded.filter(category__metric_type=MetricType.BODY_WEIGHT).count(),
            1,
        )
        self.assertEqual(
            recorded.filter(category__metric_type=MetricType.BODY_FAT).count(),
            0,
        )
        self.assertEqual(
            recorded.filter(category__metric_type=MetricType.VISCERAL_FAT).count(),
            1,
        )
        self.assertEqual(self.row(response, 'visceral_fat')['status'], 'created')

    def test_envelope_shape_errors_write_nothing(self):
        before = Measurement.objects.filter(category__user=self.user).count()
        metrics = self.metric_rows()
        cases = {
            'unknown device': self.envelope(device_id='mystery-scale'),
            'unknown key': self.envelope(
                metrics=metrics + [{'key': 'mystery', 'value': 1, 'unit': 'kg'}]
            ),
            'unknown unit': self.envelope(
                metrics=metrics + [{'key': 'body_fat_percent', 'value': 21, 'unit': 'kg'}]
            ),
            'unknown context': self.envelope(
                metrics=metrics
                + [
                    {
                        'key': 'impedance',
                        'value': 500,
                        'unit': 'ohm',
                        'context': 'head_20khz',
                    }
                ]
            ),
            'missing device': self.envelope(device_id=''),
            'naive timestamp': self.envelope(recorded_at='2026-12-16T12:00:00'),
        }
        for name, payload in cases.items():
            with self.subTest(name=name):
                response = self.post(payload)
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertEqual(
                    Measurement.objects.filter(category__user=self.user).count(),
                    before,
                )

    def test_impedances_without_body_weight_are_skipped(self):
        payload = self.envelope(
            metrics=[
                {
                    'key': 'impedance',
                    'value': 500,
                    'unit': 'ohm',
                    'context': 'trunk_20khz',
                }
            ]
        )

        response = self.post(payload)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        row = self.row(response, 'impedance', 'trunk_20khz')
        self.assertEqual(row['status'], 'skipped')
        self.assertIn('body_weight', row['reason'])

    def test_authentication_is_required(self):
        response = self.client.post(
            self.url,
            self.envelope(),
            content_type='application/json',
        )

        self.assertIn(
            response.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN)
        )
