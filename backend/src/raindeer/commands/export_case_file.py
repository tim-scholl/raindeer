"""export_case_file: the user downloads their whole case file (user only, ADR-0008).

The command only records that an export happened; it changes no object. The bundle is built
after it by `queries.export` and returned in the HTTP response, never stored in the event. A
replay writes no new event and returns a bundle of the case file as it is then.
"""

from collections.abc import Sequence

from raindeer.commands._case import lock_case_file
from raindeer.commands._framework import CommandContext, CommandInput, command
from raindeer.domain.actors import ActorKind
from raindeer.domain.refs import ResultRef


class ExportCaseFile(CommandInput):
    pass


@command("export_case_file", input=ExportCaseFile, actors={ActorKind.USER})
async def export_case_file(ctx: CommandContext, input: ExportCaseFile) -> Sequence[ResultRef]:
    # Ordered with the user's other commands; refused once the user is deleted.
    await lock_case_file(ctx)
    return []
