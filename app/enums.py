"""Domain vocabularies shared by the database models, API schemas and triage rules."""

from enum import StrEnum


class EquipmentType(StrEnum):
    FURNACE = "furnace"
    BOILER = "boiler"
    HEAT_PUMP = "heat_pump"
    CENTRAL_AC = "central_ac"
    MINI_SPLIT = "mini_split"
    THERMOSTAT = "thermostat"
    DUCTWORK = "ductwork"
    OTHER = "other"
    UNKNOWN = "unknown"


class IssueCategory(StrEnum):
    GAS_SMELL = "gas_smell"
    CO_ALARM = "co_alarm"
    BURNING_SMELL = "burning_smell"
    NO_HEAT = "no_heat"
    NO_COOLING = "no_cooling"
    WATER_LEAK = "water_leak"
    STRANGE_NOISE = "strange_noise"
    THERMOSTAT_ISSUE = "thermostat_issue"
    MAINTENANCE = "maintenance"
    INSTALL_QUOTE = "install_quote"
    OTHER = "other"


class Urgency(StrEnum):
    EMERGENCY = "emergency"  # safety risk or exposure risk: same-day / immediate
    URGENT = "urgent"  # system down, no immediate danger: next available slot
    ROUTINE = "routine"  # maintenance, quotes, minor issues: normal booking


class JobStatus(StrEnum):
    NEW = "new"
    SCHEDULED = "scheduled"
    DISPATCHED = "dispatched"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


# Allowed status moves. Anything not listed here is rejected by the service layer.
JOB_TRANSITIONS: dict[JobStatus, set[JobStatus]] = {
    JobStatus.NEW: {JobStatus.SCHEDULED, JobStatus.DISPATCHED, JobStatus.CANCELLED},
    JobStatus.SCHEDULED: {JobStatus.DISPATCHED, JobStatus.CANCELLED},
    JobStatus.DISPATCHED: {JobStatus.COMPLETED, JobStatus.CANCELLED},
    JobStatus.COMPLETED: set(),
    JobStatus.CANCELLED: set(),
}
