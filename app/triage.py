"""Deterministic urgency triage for HVAC service requests.

The voice agent collects facts (what's wrong, indoor temperature, who is in the home).
This module, not the LLM, decides how urgent the job is. Same inputs always give the
same urgency, every decision comes with human-readable reasons, and the rules can be
unit-tested without a phone call.
"""

from dataclasses import dataclass, field

from app.enums import IssueCategory, Urgency

# Indoor temperatures at which a dead system becomes an exposure risk, not an inconvenience.
COLD_EXPOSURE_F = 55
HEAT_EXPOSURE_F = 85

_RANK = {Urgency.ROUTINE: 0, Urgency.URGENT: 1, Urgency.EMERGENCY: 2}

SAFETY_INSTRUCTIONS: dict[IssueCategory, str] = {
    IssueCategory.GAS_SMELL: (
        "Leave the home now with everyone in it. Do not flip light switches, use the "
        "thermostat or start a car in an attached garage. Once outside, call your gas "
        "company's emergency line or 911."
    ),
    IssueCategory.CO_ALARM: (
        "Get everyone, including pets, outside into fresh air now and leave the door open. "
        "Call 911 if anyone has a headache, dizziness, nausea or confusion. Do not go back "
        "inside until the fire department or a technician says it is safe."
    ),
    IssueCategory.BURNING_SMELL: (
        "Turn the system off at the thermostat and switch off its breaker. If you see "
        "smoke or flames, leave the home and call 911."
    ),
}

_ALWAYS_EMERGENCY = set(SAFETY_INSTRUCTIONS)


@dataclass(frozen=True)
class TriageResult:
    urgency: Urgency
    reasons: list[str] = field(default_factory=list)
    safety_instructions: str | None = None


def triage(
    issue: IssueCategory,
    indoor_temp_f: int | None = None,
    vulnerable_occupants: bool = False,
) -> TriageResult:
    """Return the urgency for a service request and the reasons behind it.

    The highest urgency triggered by any rule wins.
    """
    urgency = Urgency.ROUTINE
    reasons: list[str] = []

    def raise_to(level: Urgency, reason: str) -> None:
        nonlocal urgency
        reasons.append(reason)
        if _RANK[level] > _RANK[urgency]:
            urgency = level

    if issue in _ALWAYS_EMERGENCY:
        raise_to(Urgency.EMERGENCY, f"{issue.value} is a safety hazard")

    if issue in (IssueCategory.NO_HEAT, IssueCategory.NO_COOLING):
        raise_to(Urgency.URGENT, f"system down ({issue.value})")
        if vulnerable_occupants:
            raise_to(Urgency.EMERGENCY, "vulnerable occupants with no heating or cooling")

    if issue is IssueCategory.WATER_LEAK:
        raise_to(Urgency.URGENT, "active water leak can cause property damage")

    # Exposure risk applies whatever the caller called the problem.
    if indoor_temp_f is not None:
        if indoor_temp_f <= COLD_EXPOSURE_F:
            raise_to(Urgency.EMERGENCY, f"indoor temperature {indoor_temp_f}F is a cold risk")
        elif indoor_temp_f >= HEAT_EXPOSURE_F:
            raise_to(Urgency.EMERGENCY, f"indoor temperature {indoor_temp_f}F is a heat risk")

    if not reasons:
        reasons.append("no safety or comfort risk reported")

    return TriageResult(urgency, reasons, SAFETY_INSTRUCTIONS.get(issue))
