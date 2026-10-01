from fastapi import APIRouter, Depends, HTTPException
from ..auth import get_current_user
from ..schemas import CorrectionRequest, CorrectionResponse, ErrorItem
from ..database import get_conn, get_user_settings, save_correction
from ..services.ai_corrector import correct_text, get_engine_status
from ..services.custom_dictionary import apply_custom_corrections

router = APIRouter()

def known_mistakes(user_id):
    with get_conn() as conn:
        rows = conn.execute('''
            SELECT original, corrected, COUNT(*) count
            FROM corrections WHERE user_id=?
            GROUP BY original, corrected ORDER BY count DESC LIMIT 20
        ''', (user_id,)).fetchall()
    return [dict(r) for r in rows]

@router.get("/health")
def health():
    return {"status": "ok", "engine": get_engine_status()}

@router.post("/correct", response_model=CorrectionResponse)
async def correct(req: CorrectionRequest, user=Depends(get_current_user)):
    try:
        settings = get_user_settings(user["id"])
        if not settings["corrections_enabled"]:
            raise HTTPException(status_code=403, detail="Corrections are disabled in your settings.")
        custom_rules = []
        with get_conn() as conn:
            custom_rules = [
                dict(row) for row in conn.execute(
                    "SELECT original, corrected FROM custom_corrections WHERE user_id=?",
                    (user["id"],),
                ).fetchall()
            ]
        analysis_text, source_positions, matched_rules = apply_custom_corrections(req.text, custom_rules)
        known = known_mistakes(user["id"]) if settings["save_history"] else []
        result = await correct_text(analysis_text, req.mode, req.language,
                                     known, req.use_local_model)
        regular_errors = []
        for error in result.errors:
            if error.start is None or error.end is None or error.end <= error.start:
                regular_errors.append(error)
                continue
            if error.start < 0 or error.end > len(source_positions):
                continue
            if any(
                error.start < rule["transformed_end"] and error.end > rule["transformed_start"]
                for rule in matched_rules
            ):
                continue
            start = source_positions[error.start]
            end = source_positions[error.end - 1] + 1
            error.start = start
            error.end = end
            error.original = req.text[start:end]
            regular_errors.append(error)

        custom_errors = [
            ErrorItem(
                original=rule["original"],
                corrected=rule["corrected"],
                confidence=1.0,
                reason="Your saved personal correction.",
                category="spelling",
                start=rule["start"],
                end=rule["end"],
            )
            for rule in matched_rules
        ]
        result.original = req.text
        result.errors = custom_errors + regular_errors
        result.total_errors = len(result.errors)
        if settings["save_history"]:
            for e in result.errors:
                save_correction(user["id"], e.original, e.corrected,
                                e.category, e.confidence)
        return result
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail="The correction service could not process this text.") from exc
