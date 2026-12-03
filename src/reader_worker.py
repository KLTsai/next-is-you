"""The reader Worker's entry (ADR 0008): the clinic schedule read, in its own Worker.

It serves no route. The main Worker reaches `ClinicScheduleReader` only through
its `SCHEDULE_READER` Durable Object binding, so every request here is a 404.
"""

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
