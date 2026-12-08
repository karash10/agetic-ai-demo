from fastapi import FastAPI

from app.observability.setup import init_observability

_obs = init_observability()

from app.observability.logging import log  # noqa: E402
from app.observability.otel import instrument_app  # noqa: E402
from app.routers import audit as audit_router  # noqa: E402
from app.routers import auth as auth_router  # noqa: E402
from app.routers import documents as documents_router  # noqa: E402
from app.routers import connectors as connectors_router  # noqa: E402
from app.routers import insights as insights_router  # noqa: E402
from app.routers import reviews as reviews_router  # noqa: E402

from fastapi.middleware.cors import CORSMiddleware  # noqa: E402

from app.config import settings  # noqa: E402

app = FastAPI(title="AI Governance API")
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
                   allow_methods=["*"], allow_headers=["*"])
app.include_router(auth_router.router)
app.include_router(audit_router.router)
app.include_router(documents_router.router)
app.include_router(reviews_router.router)
app.include_router(connectors_router.router)
app.include_router(insights_router.router)
instrument_app(app)


@app.get("/health")
def health():
    log.info("health_check", observability=_obs)
    return {"status": "ok", "observability": _obs}
