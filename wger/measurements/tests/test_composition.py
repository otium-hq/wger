# This file is part of wger Workout Manager.
#
# wger Workout Manager is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.

# Standard Library
import datetime
from decimal import Decimal

# Django
from django.contrib.auth.models import User
from django.utils import timezone

# wger
from wger.core.tests.base_testcase import WgerTestCase
from wger.measurements.dynamic.engine import reconcile
from wger.measurements.models import (
    Category,
    Measurement,
)
from wger.measurements.models.category import MetricType
from wger.measurements.models.measurement import MeasurementSource


BODY_WEIGHT_CATEGORY = 'cccccccc-cccc-cccc-cccc-0000000000b0'


class CompositionDerivedTestCase(WgerTestCase):
    """
    Water, bone mass and protein derive from body weight and body fat
    """

    def setUp(self):
        super().setUp()
        self.user = User.objects.get(username='test')
        self.weight_category = Category.objects.get(pk=BODY_WEIGHT_CATEGORY)
        Measurement.objects.filter(category=self.weight_category).delete()
        self.fat_category = Category.objects.create(
            user=self.user,
            name='Body fat',
            unit='%',
            metric_type=MetricType.BODY_FAT,
        )

    def create_reading(self, weight, fat, date=None):
        date = date or timezone.now()
        Measurement.objects.create(
            category=self.weight_category,
            date=date,
            value=Decimal(weight),
        )
        Measurement.objects.create(
            category=self.fat_category,
            date=date,
            value=Decimal(fat),
        )
        return date

    def calculated_rows(self, category):
        return Measurement.objects.filter(
            category=category,
            source=MeasurementSource.CALCULATED,
        )

    def enable(self, dynamic_type, unit):
        category = Category.objects.create(
            user=self.user,
            name=dynamic_type,
            unit=unit,
            dynamic_type=dynamic_type,
        )
        reconcile(category)
        return category

    def test_derived_composition_from_reading(self):
        self.create_reading('80.00', '25.00')

        water = self.enable(Category.DynamicType.BODY_WATER, '%')
        bone = self.enable(Category.DynamicType.BONE_MASS, 'kg')
        protein = self.enable(Category.DynamicType.PROTEIN, '%')

        # LBM = 80 * (1 - 0.25) = 60 kg
        self.assertEqual(self.calculated_rows(water).get().value, Decimal('54.75'))
        self.assertEqual(self.calculated_rows(bone).get().value, Decimal('2.52'))
        self.assertEqual(self.calculated_rows(protein).get().value, Decimal('14.55'))

    def test_body_fat_without_same_time_weight_is_skipped(self):
        self.create_reading('80.00', '25.00')
        Measurement.objects.create(
            category=self.fat_category,
            date=timezone.now() - datetime.timedelta(days=1),
            value=Decimal('26.00'),
        )

        water = self.enable(Category.DynamicType.BODY_WATER, '%')

        self.assertEqual(self.calculated_rows(water).count(), 1)
