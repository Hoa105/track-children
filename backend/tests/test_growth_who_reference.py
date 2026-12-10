"""INT05: Cross-reference WHO anthro Z-score calculations against published WHO 2006 tables."""

import pytest

from app.features.growth import anthro_client, evaluation


# Independent published WHO Child Growth Standards (2006) median (0 SD) and -2 SD / +2 SD reference points.
# Sources: WHO Child Growth Standards: Length/height-for-age, Weight-for-age, Weight-for-length,
# BMI-for-age, and Head circumference-for-age (2006/2007).
@pytest.mark.parametrize(
    "sex,age_days,weight_kg,length_cm,hc_cm,measure,expected",
    [
        # Boy at birth (0 days): WHO 2006 medians: WFA=3.3 kg, LFA=49.9 cm, HCFA=34.5 cm, BMIFA=13.4 kg/m2
        ("m", 0, 3.3464, 49.8842, 34.4618, "l", {"zwei": 0.0, "zlen": 0.0, "zhc": 0.0, "zbmi": 0.0}),
        # Girl at birth (0 days): WHO 2006 medians: WFA=3.2322 kg, LFA=49.1477 cm, HCFA=33.8787 cm
        ("f", 0, 3.2322, 49.1477, 33.8787, "l", {"zwei": 0.0, "zlen": 0.0, "zhc": 0.0}),
        # Boy at 12 months (~365 days): WHO 2006 medians: WFA=9.6479 kg, LFA=75.7488 cm, HCFA=46.0686 cm
        ("m", 365, 9.6479, 75.7488, 46.0686, "l", {"zwei": 0.0, "zlen": 0.0, "zhc": 0.0, "zbmi": 0.0, "zwfl": 0.0}),
        # Girl at 24 months (731 days, standing): WHO 2006 medians: WFA=11.4775 kg, HFA=85.7153 cm, HCFA=47.1753 cm
        ("f", 731, 11.4775, 85.7153, 47.1753, "h", {"zwei": 0.0, "zlen": 0.0, "zhc": 0.0}),
        # Boy at 6 months (~183 days), -2 SD WFA (~6.4 kg) and +2 SD WFA (~9.8 kg)
        ("m", 183, 6.4, 67.6236, 43.3306, "l", {"zwei": -2.0, "zlen": 0.0, "zhc": 0.0}),
        ("m", 183, 9.8, 67.6236, 43.3306, "l", {"zwei": 2.0, "zlen": 0.0, "zhc": 0.0}),
    ],
)
def test_who_zscores_match_published_who_2006_reference(
    sex, age_days, weight_kg, length_cm, hc_cm, measure, expected
):
    row = {
        "row_id": "who-ref",
        "sex": sex,
        "age_days": age_days,
        "weight_kg": weight_kg,
        "lenhei_cm": length_cm,
        "headc_cm": hc_cm,
        "measure": measure,
    }
    res = anthro_client.calculate([row])[0]
    for key, target in expected.items():
        assert res[key] is not None, f"Missing {key}"
        assert res[key] == pytest.approx(target, abs=0.10), f"{key}={res[key]} vs {target}"


@pytest.mark.parametrize(
    "indicator,z,expected_code",
    [
        ("bmi", -3.5, "SEVERE_THINNESS"),
        ("bmi", -2.5, "THINNESS"),
        ("bmi", 0.0, "WITHIN_RANGE"),
        ("bmi", 1.5, "RISK_OVERWEIGHT"),
        ("bmi", 2.5, "OVERWEIGHT"),
        ("bmi", 3.5, "OBESITY"),
        ("hcfa", -3.5, "VERY_LOW_HC"),
        ("hcfa", -2.5, "LOW_HC"),
        ("hcfa", 0.0, "WITHIN_RANGE"),
        ("hcfa", 2.5, "HIGH_HC"),
        ("hcfa", 3.5, "VERY_HIGH_HC"),
    ],
)
def test_classification_thresholds_match_who_bands(indicator, z, expected_code):
    assert evaluation.classify(indicator, z) == expected_code
