from fastapi import APIRouter

from app import __version__
from app.routers.deps import RepoDep
from app.schemas.series import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health")
def health(repo: RepoDep) -> HealthResponse:
    metrics = repo.list_metrics()
    n_points = sum(len(repo.get_series(m, None, None)) for m in metrics)
    return HealthResponse(
        status="ok",
        data_loaded=bool(metrics),
        metrics=metrics,
        n_points=n_points,
        version=__version__,
    )
