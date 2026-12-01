from sqlalchemy.orm import Session

from ..models import ActivityLog


def log_activity(db: Session, user_id: int, action: str, entity_type: str, description: str) -> None:
    """Record a user-visible event. Caller is responsible for committing."""
    db.add(ActivityLog(user_id=user_id, action=action, entity_type=entity_type, description=description[:300]))
