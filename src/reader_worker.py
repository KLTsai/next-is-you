"""The reader Worker's entry (ADR 0008): the clinic schedule read, in its own Worker.

It serves no route. The main Worker reaches `ClinicScheduleReader` only through
its `SCHEDULE_READER` Durable Object binding, so every request here is a 404.

Staging's reader also has a cron, which starts one read of the copy source's
page (#365); without that binding the cron does nothing.
"""

from next_is_you.schedule_copy_source import read_copy_once
from next_is_you.schedule_reader_worker import ClinicScheduleReader  # noqa: F401

try:
    from workers import Response, WorkerEntrypoint
except ModuleNotFoundError as error:
    if error.name != "js":
        raise
else:

    class Default(WorkerEntrypoint):
        async def fetch(self, request):
            return Response("Not found", status=404)

        async def scheduled(self, controller, env, ctx):
            await read_copy_once(self.env)
