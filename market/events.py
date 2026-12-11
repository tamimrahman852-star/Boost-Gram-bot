import json
from typing import Optional

from market.models import MkEvent


async def log_event(session, kind: str, actor: Optional[int], entity: str, entity_id: str, data: Optional[dict] = None) -> None:
    """Add an event row to the current transaction (committed together with the change it describes)."""
    session.add(MkEvent(kind=kind, actor_id=actor, entity=entity, entity_id=str(entity_id)[:36], data=json.dumps(data or {}, default=str)[:4000]))
