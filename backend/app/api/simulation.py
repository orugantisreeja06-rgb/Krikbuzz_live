"""Admin-only control for the always-running demo simulator."""

from fastapi import APIRouter, HTTPException, Request, status

from app.core.dependencies import CurrentAdmin, DbSession
from app.models.match import Match
from app.services.match_service import DEMO_MATCH_ID, ensure_demo_match

router = APIRouter(prefix="/api/matches", tags=["simulation"])


@router.post("/{match_id}/simulate")
async def start_simulation(
    match_id: str,
    request: Request,
    db: DbSession,
    _admin: CurrentAdmin,
) -> dict[str, str]:
    if match_id == DEMO_MATCH_ID:
        match = ensure_demo_match(db)
    else:
        match = db.get(Match, match_id)
    if match is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Match not found.",
        )
    if match_id != DEMO_MATCH_ID:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The demo simulator is unavailable.",
        )

    coordinator = getattr(request.app.state, "simulation_controller", None)
    if coordinator is not None:
        if not await coordinator.ensure_running():
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="The demo simulator is unavailable.",
            )
    else:
        simulator = request.app.state.demo_simulator
        if simulator is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="The demo simulator is unavailable.",
            )
        simulator.start()
    return {"match_id": match_id, "status": "running"}
