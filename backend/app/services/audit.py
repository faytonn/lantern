import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.models import AuditLog


def record(
    session: Session,
    action: str,
    entity_type: str,
    entity_id: Any = None,
    user_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
    **meta: Any,
) -> None:
    session.add(
        AuditLog(
            user_id=user_id,
            project_id=project_id,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id) if entity_id is not None else None,
            meta={k: (str(v) if isinstance(v, uuid.UUID) else v) for k, v in meta.items()},
        )
    )
