"""The local rehearsal's entry: the main Worker plus the reader object in one process (#418).

A deployed environment runs the clinic schedule reader in its own Worker (ADR
0008). `wrangler dev` for the rehearsal starts one Worker, so this entry exports
the same `ClinicScheduleReader` class beside the main Worker's own, and the
rehearsal config binds it as `SCHEDULE_READER`. The picker and Start then read
the schedule in the same steps as a deployed environment. Deployed configs
never name this file.
"""

from next_is_you.schedule_reader_worker import ClinicScheduleReader  # noqa: F401
from worker import *  # noqa: F403
from worker import Default, SystemSendGate  # noqa: F401
