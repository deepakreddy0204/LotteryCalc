"""FastAPI application entrypoint.

Run:  uvicorn main:app --reload --port 8000
Env:  DATABASE_URL=postgresql+psycopg2://user:pass@host:5432/lottery
      JWT_SECRET=<random-secret>
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .database import Base, engine
from .routers import auth, scans, shifts, ocr, reports

Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="Lottery Inventory & Sales Reconciliation API",
    description="Backend for the convenience-store lottery shift tracking app.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # lock down to your Expo origin(s) in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(scans.router)
app.include_router(shifts.router)
app.include_router(ocr.router)
app.include_router(reports.router)


@app.get("/health")
def health():
    return {"status": "ok"}
