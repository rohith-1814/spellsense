from fastapi import APIRouter, Depends, status

from ..auth import get_current_user
from ..database import record_correction_feedback
from ..schemas import CorrectionFeedbackCreate

router = APIRouter(prefix="/feedback")


@router.post("/incorrect-suggestion", status_code=status.HTTP_201_CREATED)
def report_incorrect_suggestion(
    request: CorrectionFeedbackCreate,
    user=Depends(get_current_user),
):
    record_correction_feedback(
        user["id"], request.original, request.suggested, request.category
    )
    return {"recorded": True}
