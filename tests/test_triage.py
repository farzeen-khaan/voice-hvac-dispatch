import pytest

from app.enums import IssueCategory as I
from app.enums import Urgency as U
from app.triage import triage


@pytest.mark.parametrize("issue", [I.GAS_SMELL, I.CO_ALARM, I.BURNING_SMELL])
def test_hazards_are_always_emergencies_with_safety_script(issue):
    result = triage(issue)
    assert result.urgency is U.EMERGENCY
    assert result.safety_instructions


@pytest.mark.parametrize("issue", [I.NO_HEAT, I.NO_COOLING])
def test_system_down_is_urgent(issue):
    result = triage(issue, indoor_temp_f=68)
    assert result.urgency is U.URGENT
    assert result.safety_instructions is None


@pytest.mark.parametrize("issue", [I.NO_HEAT, I.NO_COOLING])
def test_system_down_with_vulnerable_occupants_is_emergency(issue):
    assert triage(issue, vulnerable_occupants=True).urgency is U.EMERGENCY


@pytest.mark.parametrize(
    ("temp", "expected"),
    [(54, U.EMERGENCY), (55, U.EMERGENCY), (56, U.URGENT), (84, U.URGENT), (85, U.EMERGENCY)],
)
def test_temperature_thresholds(temp, expected):
    assert triage(I.NO_HEAT, indoor_temp_f=temp).urgency is expected


def test_extreme_temperature_escalates_any_category():
    # A caller may describe the problem as "a weird noise" while the house is at 50F.
    result = triage(I.STRANGE_NOISE, indoor_temp_f=50)
    assert result.urgency is U.EMERGENCY
    assert any("cold risk" in r for r in result.reasons)


def test_water_leak_is_urgent():
    assert triage(I.WATER_LEAK).urgency is U.URGENT


@pytest.mark.parametrize("issue", [I.MAINTENANCE, I.INSTALL_QUOTE, I.THERMOSTAT_ISSUE, I.OTHER])
def test_non_risk_issues_are_routine(issue):
    result = triage(issue)
    assert result.urgency is U.ROUTINE
    assert result.reasons == ["no safety or comfort risk reported"]


def test_vulnerable_flag_alone_does_not_escalate_routine_work():
    assert triage(I.MAINTENANCE, vulnerable_occupants=True).urgency is U.ROUTINE


def test_highest_rule_wins_and_all_reasons_are_kept():
    result = triage(I.NO_HEAT, indoor_temp_f=48, vulnerable_occupants=True)
    assert result.urgency is U.EMERGENCY
    assert len(result.reasons) == 3
