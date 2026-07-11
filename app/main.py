# app/main.py
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.config import settings
from app.routers import auth as auth_router
from app.routers import billing as billing_router
from app.routers import client as client_router
from app.routers import company as company_router
from app.routers import compliance as compliance_router
from app.routers import dispatch as dispatch_router
from app.routers import document as document_router
from app.routers import driver as driver_router
from app.routers import driver_app as driver_app_router
from app.routers import duty as duty_router
from app.routers import expense as expense_router
from app.routers import file as file_router
from app.routers import incident as incident_router
from app.routers import inspection as inspection_router
from app.routers import invoice as invoice_router
from app.routers import maintenance as maintenance_router
from app.routers import notification as notification_router
from app.routers import pdf as pdf_router
from app.routers import portal as portal_router
from app.routers import report as report_router
from app.routers import settlement as settlement_router
from app.routers import tracking as tracking_router
from app.routers import trip as trip_router
from app.routers import truck as truck_router
from app.routers import user as user_router
from app.services.jobs import start_scheduler

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("truck_crm")


@asynccontextmanager
async def lifespan(app: FastAPI):
    scheduler = start_scheduler()
    yield
    if scheduler is not None:
        scheduler.shutdown(wait=False)


app = FastAPI(title="Truck CRM API", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

API_V1 = "/api/v1"

app.include_router(auth_router.router, prefix=API_V1)
app.include_router(user_router.router, prefix=API_V1)
app.include_router(company_router.router, prefix=API_V1)
app.include_router(truck_router.router, prefix=API_V1)
app.include_router(driver_router.router, prefix=API_V1)
app.include_router(client_router.router, prefix=API_V1)
app.include_router(trip_router.router, prefix=API_V1)
app.include_router(dispatch_router.router, prefix=API_V1)
app.include_router(maintenance_router.router, prefix=API_V1)
app.include_router(compliance_router.router, prefix=API_V1)
app.include_router(inspection_router.router, prefix=API_V1)
app.include_router(duty_router.router, prefix=API_V1)
app.include_router(incident_router.router, prefix=API_V1)
app.include_router(billing_router.router, prefix=API_V1)
app.include_router(invoice_router.router, prefix=API_V1)
app.include_router(expense_router.router, prefix=API_V1)
app.include_router(settlement_router.router, prefix=API_V1)
app.include_router(report_router.router, prefix=API_V1)
app.include_router(file_router.router, prefix=API_V1)
app.include_router(document_router.router, prefix=API_V1)
app.include_router(notification_router.router, prefix=API_V1)
app.include_router(pdf_router.router, prefix=API_V1)
app.include_router(tracking_router.router, prefix=API_V1)
app.include_router(portal_router.router, prefix=API_V1)
app.include_router(portal_router.public_router, prefix=API_V1)
app.include_router(portal_router.quotes_router, prefix=API_V1)
app.include_router(driver_app_router.router, prefix=API_V1)


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail, "code": exc.status_code},
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    # ctx may hold the raw ValueError from a model_validator; make it serializable
    errors = jsonable_encoder(exc.errors(), custom_encoder={ValueError: str})
    return JSONResponse(
        status_code=422,
        content={"detail": errors, "code": 422},
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error", "code": 500},
    )


@app.get("/health")
def health_check():
    return {"status": "ok"}
