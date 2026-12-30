"""Business settings for the demo company. Point the agent at a different company by
editing this file; no other code needs to change.

Northwind Heating & Air is fictional. The ZIP codes are real Austin, TX codes so a
demo caller can give a real address.
"""

from zoneinfo import ZoneInfo

COMPANY_NAME = "Northwind Heating & Air"
TIMEZONE = ZoneInfo("America/Chicago")

# fmt: off
SERVICE_ZIPS = frozenset((
    "78701 78702 78703 78704 78705 78712 78717 78719 78721 78722 78723 78724 78725 "
    "78726 78727 78728 78729 78730 78731 78732 78733 78734 78735 78736 78737 78738 "
    "78739 78741 78742 78744 78745 78746 78747 78748 78749 78750 78751 78752 78753 "
    "78754 78756 78757 78758 78759"
).split())
# fmt: on

TECHNICIANS = 3  # jobs per arrival window
WINDOW_HOURS = 2
WINDOW_STARTS = (8, 10, 12, 14, 16)  # 8-10am ... 4-6pm, local time
WORKDAYS = frozenset({0, 1, 2, 3, 4, 5})  # Monday=0 ... Saturday=5; closed Sunday

URGENT_HORIZON_DAYS = 1  # urgent: the next working day with open windows, and one more
ROUTINE_HORIZON_DAYS = 14  # routine: tomorrow up to 14 days out
