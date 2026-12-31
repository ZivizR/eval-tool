from pathlib import Path
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from app.database import SECRET_KEY, SessionLocal, engine
from app.models import Base
from app.migrations import upgrade_scoring_data
from app.routes import router
from app.seed import seed_if_empty

@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        upgrade_scoring_data(db)
        seed_if_empty(db)
    yield


app = FastAPI(title="EduGrade | Seminar Evaluation", lifespan=lifespan)
app.add_middleware(SessionMiddleware, secret_key=SECRET_KEY, same_site="lax")
app.mount(
    "/static",
    StaticFiles(directory=str(Path(__file__).resolve().parent / "static")),
    name="static",
)
app.include_router(router)
