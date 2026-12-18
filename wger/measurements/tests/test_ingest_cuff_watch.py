# This file is part of wger Workout Manager.
#
# wger Workout Manager is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.

# Standard Library
from decimal import Decimal

# Django
from django.contrib.auth.models import User
from django.urls import reverse

# Third Party
from rest_framework import status
from rest_framework.authtoken.models import Token

# wger
from wger.core.tests.base_testcase import WgerTestCase
from wger.measurements.models import (
    Category,
    Measurement,
)
from wger.measurements.models.category import MetricType


class CuffWatchIngestTestCase(WgerTestCase):
    """
    Ingest of cuff blood pressure and watch heart rate / HRV keys
    """

    def setUp(self):
        super().setUp()
        self.user = User.objects.get(username='test')
        self.token, _ = Token.objects.get_or_create(user=self.user)
        self.url = reverse('measurement-ingest')

    def post(self, device_id, metrics, source='ble'):
        payload = {
            'device_id': device_id,
            'source': source,
            'recorded_at': '2026-12-16T12:00:00Z',
            'metrics': metrics,
        }
        return self.client.post(
            self.url,
            payload,
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Token {self.token.key}',
        )

    def row(self, response, key):
        return next(entry for entry in response.json() if entry['key'] == key)

    def test_blood_pressure_uses_group_and_component_categories(self):
        response = self.post(
            'ad-cuff',
            [
                {'key': 'blood_pressure_systolic', 'value': 122, 'unit': 'mmHg'},
                {'key': 'blood_pressure_diastolic', 'value': 78, 'unit': 'mmHg'},
                {'key': 'pulse_rate', 'value': 64, 'unit': 'bpm'},
            ],
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        group = Category.objects.get(user=self.user, metric_type=MetricType.BLOOD_PRESSURE)
        self.assertEqual((group.name, group.unit), ('Blood pressure', 'mmHg'))
        children = Category.objects.filter(parent=group).order_by('order')
        self.assertEqual(
            [(c.name, c.metric_type, c.unit) for c in children],
            [
                ('Systolic', MetricType.BLOOD_PRESSURE_SYSTOLIC, 'mmHg'),
                ('Diastolic', MetricType.BLOOD_PRESSURE_DIASTOLIC, 'mmHg'),
            ],
        )
        systolic = Measurement.objects.get(
            pk=self.row(response, 'blood_pressure_systolic')['measurement_id']
        )
        diastolic = Measurement.objects.get(
            pk=self.row(response, 'blood_pressure_diastolic')['measurement_id']
        )
        self.assertEqual(systolic.category.metric_type, MetricType.BLOOD_PRESSURE_SYSTOLIC)
        self.assertEqual(systolic.category.parent_id, group.id)
        self.assertEqual(systolic.value, Decimal('122.00'))
        self.assertEqual(diastolic.category.metric_type, MetricType.BLOOD_PRESSURE_DIASTOLIC)
        pulse = Measurement.objects.get(pk=self.row(response, 'pulse_rate')['measurement_id'])
        self.assertEqual(pulse.category.metric_type, MetricType.HEART_RATE)
        self.assertEqual((pulse.category.name, pulse.category.unit), ('Heart rate', 'bpm'))

    def test_watch_heart_rate_and_hrv_are_stored_in_their_categories(self):
        response = self.post(
            'galaxy-watch',
            [
                {'key': 'heart_rate', 'value': 71, 'unit': 'bpm'},
                {'key': 'hrv', 'value': 42.5, 'unit': 'ms'},
            ],
            source='sensor_sdk',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(self.row(response, 'heart_rate')['status'], 'created')
        self.assertEqual(self.row(response, 'hrv')['status'], 'created')
        heart_rate = Measurement.objects.get(pk=self.row(response, 'heart_rate')['measurement_id'])
        hrv = Measurement.objects.get(pk=self.row(response, 'hrv')['measurement_id'])
        self.assertEqual(
            (heart_rate.category.metric_type, heart_rate.category.name, heart_rate.category.unit),
            (MetricType.HEART_RATE, 'Heart rate', 'bpm'),
        )
        self.assertEqual(
            (hrv.category.metric_type, hrv.category.name, hrv.category.unit),
            ('hrv', 'HRV', 'ms'),
        )
        self.assertEqual(hrv.value, Decimal('42.50'))

    def test_out_of_range_hrv_is_skipped(self):
        response = self.post(
            'galaxy-watch',
            [{'key': 'hrv', 'value': 900, 'unit': 'ms'}],
            source='sensor_sdk',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(self.row(response, 'hrv')['status'], 'skipped')
        self.assertFalse(
            Measurement.objects.filter(
                category__user=self.user, category__metric_type=MetricType.HRV
            ).exists()
        )
        self.assertFalse(
            Category.objects.filter(user=self.user, metric_type=MetricType.HRV).exists()
        )
