from fastapi import APIRouter, Depends
from ..auth import get_current_user
from ..database import analytics

router = APIRouter()

@router.get("/analytics/{user_id}")
def get_analytics(user_id: str, user=Depends(get_current_user)):
    del user_id
    return analytics(user["id"])

@router.get("/analytics")
@router.get("/analytics/me")
def get_my_analytics(user=Depends(get_current_user)):
    return analytics(user["id"])
