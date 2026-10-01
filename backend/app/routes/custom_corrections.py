from fastapi import APIRouter, Depends, HTTPException
from ..auth import get_current_user

from ..database import (
    delete_custom_correction,
    list_custom_corrections,
    save_custom_correction,
)
from ..schemas import CustomCorrection, CustomCorrectionCreate

router = APIRouter()


@router.get("/custom-corrections", response_model=list[CustomCorrection])
def get_custom_corrections(user=Depends(get_current_user)):
    return list_custom_corrections(user["id"])


@router.post("/custom-corrections", response_model=CustomCorrection)
def create_custom_correction(
    request: CustomCorrectionCreate,
    user=Depends(get_current_user),
):
    if request.original.casefold() == request.corrected.casefold():
        raise HTTPException(status_code=422, detail="The correction must be different from the original.")
    return save_custom_correction(user["id"], request.original, request.corrected)


@router.delete("/custom-corrections/{correction_id}")
def remove_custom_correction(
    correction_id: int,
    user=Depends(get_current_user),
):
    if not delete_custom_correction(user["id"], correction_id):
        raise HTTPException(status_code=404, detail="Custom correction not found.")
    return {"deleted": True}
