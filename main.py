import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from schemas import AssessmentResponse, Order, WhatIfRequest
from service import PredictionService
from workforce_routes import router as workforce_router
from workforce_store import PyMongoError, StoreConflict, StoreNotFound, StoreUnavailable, WorkforceStore

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None
if load_dotenv is not None:
    load_dotenv(Path(__file__).with_name(".env"))


@asynccontextmanager
async def lifespan(app):
    app.state.predictor = PredictionService()
    app.state.workforce = WorkforceStore()
    try:
        yield
    finally:
        app.state.workforce.close()


app = FastAPI(title="Smart Apparel order planning", version="1.0.0", lifespan=lifespan)
origins = os.getenv(
    "CORS_ORIGINS",
    ",".join(
        [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "https://revisit-confused-splotchy.ngrok-free.dev",
            "http://revisit-confused-splotchy.ngrok-free.dev",
        ]
    ),
)
app.add_middleware(CORSMiddleware, allow_origins=[v.strip() for v in origins.split(",") if v.strip()],
                   allow_methods=["GET", "POST", "PUT", "OPTIONS"], allow_headers=["Content-Type", "Accept"],
                   expose_headers=["Content-Disposition"])
app.include_router(workforce_router)


@app.exception_handler(StoreUnavailable)
async def unavailable(request: Request, exc: StoreUnavailable):
    return JSONResponse(status_code=503, content={"detail": str(exc)})


@app.exception_handler(StoreConflict)
async def conflict(request: Request, exc: StoreConflict):
    return JSONResponse(status_code=409, content={"detail": str(exc)})


@app.exception_handler(StoreNotFound)
async def not_found(request: Request, exc: StoreNotFound):
    return JSONResponse(status_code=404, content={"detail": str(exc)})


async def mongo_unavailable(request: Request, exc: Exception):
    return JSONResponse(status_code=503, content={
        "detail": "MongoDB could not complete the request. Check Atlas access, the connection URI and database privileges."
    })


if PyMongoError is not None:
    app.add_exception_handler(PyMongoError, mongo_unavailable)


@app.exception_handler(RequestValidationError)
async def invalid_order(request: Request, exc: RequestValidationError):
    details = [{"field": ".".join(map(str, item["loc"])), "message": item["msg"]}
               for item in exc.errors()]
    message = " ".join(f"{item['field']}: {item['message']}." for item in details)
    return JSONResponse(status_code=422, content={"error": message, "detail": details})


@app.get("/")
@app.get("/health")
def health():
    return {"status": "ok", "service": "Smart Apparel order planning", "prediction_endpoint": "/api/predict"}


@app.post("/api/predict", response_model=AssessmentResponse, response_model_exclude_unset=True)
@app.post("/predict", include_in_schema=False,
          response_model=AssessmentResponse, response_model_exclude_unset=True)
def predict(order: Order, request: Request):
    return request.app.state.predictor.predict(order)


@app.post("/api/what-if")
def what_if(scenario: WhatIfRequest, request: Request):
    return request.app.state.predictor.what_if(scenario.order, scenario.constraints)
