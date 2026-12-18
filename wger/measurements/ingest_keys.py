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
import uuid
from typing import Final

# wger
from wger.measurements.models.category import MetricType


EXTERNAL_ID_NAMESPACE: Final = uuid.UUID('6f1c9b7a-2f4e-5d3a-9c8b-1e7d4a2b6c90')
KNOWN_DEVICES: Final[frozenset[str]] = frozenset({'renpho-scale', 'ad-cuff', 'galaxy-watch'})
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
    'blood_pressure_systolic': MetricType.BLOOD_PRESSURE_SYSTOLIC,
    'blood_pressure_diastolic': MetricType.BLOOD_PRESSURE_DIASTOLIC,
    'pulse_rate': MetricType.HEART_RATE,
    'heart_rate': MetricType.HEART_RATE,
    'hrv': MetricType.HRV,
}
KEY_UNITS: Final[dict[str, frozenset[str]]] = {
    'body_weight': frozenset({'kg'}),
    'body_fat_percent': frozenset({'%'}),
    'skeletal_muscle_percent': frozenset({'%'}),
    'visceral_fat': frozenset({'level'}),
    'blood_pressure_systolic': frozenset({'mmHg'}),
    'blood_pressure_diastolic': frozenset({'mmHg'}),
    'pulse_rate': frozenset({'bpm'}),
    'heart_rate': frozenset({'bpm'}),
    'hrv': frozenset({'ms'}),
    'bmi': frozenset({'kg/m^2'}),
    IMPEDANCE_KEY: frozenset({'ohm'}),
}
CATEGORY_DEFAULTS: Final[dict[str, tuple[str, str]]] = {
    MetricType.BLOOD_PRESSURE: ('Blood pressure', 'mmHg'),
    MetricType.HEART_RATE: ('Heart rate', 'bpm'),
    MetricType.HRV: ('HRV', 'ms'),
    MetricType.BODY_FAT: ('Body fat', '%'),
    MetricType.SKELETAL_MUSCLE: ('Skeletal muscle', '%'),
    MetricType.VISCERAL_FAT: ('Visceral fat', 'level'),
}
