"""CLI scenario parsing regressions."""

import math

import pytest

from ai_tax_prep.cli.report import _parse_scenario_value


@pytest.mark.parametrize("raw", ["false", "no", "n"])
def test_false_scenario_values_are_real_booleans(raw):
    assert _parse_scenario_value(raw) is False


def test_currency_scenario_value_is_numeric():
    assert _parse_scenario_value("$1,234.50") == 1234.5


@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf])
def test_nonfinite_scenario_values_are_rejected(value):
    with pytest.raises(ValueError):
        _parse_scenario_value(str(value))
