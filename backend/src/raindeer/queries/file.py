"""GET /v1/file: what the case file believes, fact by fact, with provenance.

Only open facts: proposed (offered for confirm, correct or dismiss, also when the inbox card was
dismissed) and confirmed. Superseded and dismissed facts are history; the provenance endpoint
(task 1.10) walks it.
"""

from raindeer.queries._items import FactItem, fact_item, open_facts
from raindeer.queries._view import ViewContext, ViewModel


class FileView(ViewModel):
    facts: list[FactItem]


async def load_file(ctx: ViewContext) -> FileView:
    return FileView(facts=[fact_item(fact) for fact in await open_facts(ctx)])
