from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.database.session import get_db
from app.models.user import User
from app.schemas.copilot import CopilotMessageIn, CopilotResponse
from app.services.complaint_service import get_visible_complaint_or_404
from app.services.copilot_service import handle_copilot_message

router = APIRouter(prefix='/copilot', tags=['Copilot'])


@router.post('/message', response_model=CopilotResponse)
def handle_message(
    payload: CopilotMessageIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    complaint = get_visible_complaint_or_404(db, payload.complaint_id, current_user)
    result = handle_copilot_message(db, complaint, current_user, payload.message)
    return result
