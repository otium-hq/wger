# This file is part of wger Workout Manager.
#
# wger Workout Manager is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.

# Standard Library
from decimal import Decimal
from typing import Final

# wger
from wger.measurements.dynamic.base import (
    Dependency,
    DesiredRow,
    DynamicMeasurementType,
    register,
)
from wger.measurements.models import (
    Category,
    Measurement,
)
from wger.measurements.models.category import MetricType
from wger.measurements.models.measurement import MeasurementSource


WATER_PER_LBM: Final = Decimal('0.73')
BONE_PER_LBM: Final = Decimal('0.042')
PROTEIN_PER_LBM: Final = Decimal('0.194')

# Triggers: a new body fat or body weight entry changes the pairs derived below
COMPOSITION_DEPENDENCY: Final = Dependency(
    Measurement,
    user_id=lambda entry: entry.category.user_id,
    when=lambda entry: entry.category.metric_type
    in (MetricType.BODY_WEIGHT, MetricType.BODY_FAT),
)


def _lean_mass_pairs(category: Category):
    """
    Yields (external_id, date, weight in kg, lean body mass in kg) for every
    body fat entry that has an official body weight entry at the same date.

    The scale sends weight and body fat from the same reading with one
    timestamp; an entry without its counterpart has no weight to derive from.
    """
    entries = (
        Measurement.objects.filter(
            category__user=category.user,
            category__metric_type__in=(MetricType.BODY_WEIGHT, MetricType.BODY_FAT),
        )
        .exclude(source=MeasurementSource.CALCULATED)
        .select_related('category')
    )
    weights = {}
    fats = []
    for entry in entries:
        if entry.category.metric_type == MetricType.BODY_WEIGHT:
            if entry.category.is_official:
                weights[entry.date] = entry
        else:
            fats.append(entry)

    for fat in fats:
        weight = weights.get(fat.date)
        if weight is None or not (0 < fat.value < 100):
            continue
        weight_kg = weight.value_in('kg')
        if weight_kg <= 0:
            continue
        lean_mass = weight_kg * (Decimal(1) - fat.value / Decimal(100))
        yield fat.pk, fat.date, weight_kg, lean_mass


@register
class BodyWater(DynamicMeasurementType):
    """
    One body water percentage entry per body fat entry, as a fraction of
    lean body mass
    """

    slug = Category.DynamicType.BODY_WATER
    label = 'Body water'
    params_schema = {'type': 'object', 'additionalProperties': False}
    depends_on = [COMPOSITION_DEPENDENCY]

    def compute(self, category: Category) -> list[DesiredRow]:
        return [
            DesiredRow(
                external_id=external_id,
                date=date,
                value=round(lean_mass * WATER_PER_LBM / weight_kg * 100, 2),
            )
            for external_id, date, weight_kg, lean_mass in _lean_mass_pairs(category)
        ]


@register
class BoneMass(DynamicMeasurementType):
    """
    One bone mass entry in kilograms per body fat entry, as a fraction of
    lean body mass
    """

    slug = Category.DynamicType.BONE_MASS
    label = 'Bone mass'
    params_schema = {'type': 'object', 'additionalProperties': False}
    depends_on = [COMPOSITION_DEPENDENCY]

    def compute(self, category: Category) -> list[DesiredRow]:
        return [
            DesiredRow(
                external_id=external_id,
                date=date,
                value=round(lean_mass * BONE_PER_LBM, 2),
            )
            for external_id, date, weight_kg, lean_mass in _lean_mass_pairs(category)
        ]


@register
class Protein(DynamicMeasurementType):
    """
    One protein percentage entry per body fat entry, as a fraction of lean
    body mass
    """

    slug = Category.DynamicType.PROTEIN
    label = 'Protein'
    params_schema = {'type': 'object', 'additionalProperties': False}
    depends_on = [COMPOSITION_DEPENDENCY]

    def compute(self, category: Category) -> list[DesiredRow]:
        return [
            DesiredRow(
                external_id=external_id,
                date=date,
                value=round(lean_mass * PROTEIN_PER_LBM / weight_kg * 100, 2),
            )
            for external_id, date, weight_kg, lean_mass in _lean_mass_pairs(category)
        ]

