from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response

from stage_one import evaluate_stage_one, roster_window
from workforce import factory_policy
from workforce_schemas import (
    EmployeeDetails, EmployeeEdit, OrderReference, StageOneAssessmentResponse,
    StageOneInput, StageOneReport, StageOneSave,
)
from workforce_store import StoreUnavailable

router = APIRouter(prefix="/api")
PageSize = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]


def create_report(request, assessment, revision=None):
    store = request.app.state.workforce
    snapshot = store.roster_snapshot(*roster_window(assessment), expected_revision=revision)
    prediction = request.app.state.predictor.predict(assessment.order)
    return evaluate_stage_one(assessment, prediction, snapshot)


def pdf_response(report):
    try:
        from stage_one_pdf import render_stage_one_pdf
    except ImportError as error:
        raise StoreUnavailable("Install the backend requirements to enable PDF reports.") from error
    reference = report["input"]["order_reference"]
    suffix = "" if report.get("saved_at") else "-dry-run"
    return Response(render_stage_one_pdf(report), media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="Stage-1-{reference}{suffix}.pdf"',
        "Cache-Control": "no-store",
    })


def workbook_response(report):
    try:
        from stage_one_workbook import render_workforce_workbook
    except ImportError as error:
        raise StoreUnavailable("Install the backend requirements to enable Excel workforce reports.") from error
    reference = report["input"]["order_reference"]
    suffix = "" if report.get("saved_at") else "-preview"
    return Response(render_workforce_workbook(report), media_type=(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    ), headers={
        "Content-Disposition": f'attachment; filename="Workforce-Allocation-{reference}{suffix}.xlsx"',
        "Cache-Control": "no-store",
    })


@router.get("/workforce/policy", tags=["Workforce"])
def policy():
    return factory_policy()


@router.get("/employees", tags=["Workforce"])
def employees(request: Request):
    return {"items": request.app.state.workforce.list_employees()}


@router.post("/employees", status_code=201, tags=["Workforce"])
def add_employee(details: EmployeeDetails, request: Request):
    return request.app.state.workforce.create_employee(details)


@router.put("/employees/{employee_id}", tags=["Workforce"])
def edit_employee(employee_id: UUID, details: EmployeeEdit, request: Request):
    return request.app.state.workforce.update_employee(str(employee_id), details)


@router.post("/stage-one/preview", tags=["Stage 1"],
             response_model=StageOneAssessmentResponse, response_model_exclude_unset=True)
def preview(assessment: StageOneInput, request: Request):
    return create_report(request, assessment)


@router.post("/stage-one/preview/report", tags=["Stage 1"])
def preview_report(payload: StageOneReport, request: Request):
    return pdf_response(create_report(request, payload.assessment, payload.roster_revision))


@router.post("/stage-one/preview/workforce.xlsx", tags=["Stage 1"])
def preview_workforce_workbook(payload: StageOneReport, request: Request):
    return workbook_response(create_report(request, payload.assessment, payload.roster_revision))


@router.post("/stage-one/assessments", tags=["Stage 1"],
             response_model=StageOneAssessmentResponse, response_model_exclude_unset=True)
def save(payload: StageOneSave, request: Request):
    store = request.app.state.workforce
    assessment_id = str(payload.request_id)
    inputs = payload.assessment.model_dump(mode="json")
    existing = store.find_submission(assessment_id, inputs, payload.roster_revision)
    if existing is not None:
        return existing
    report = create_report(request, payload.assessment, payload.roster_revision)
    return store.save_assessment(assessment_id, report)


@router.get("/stage-one/assessments", tags=["Stage 1"])
def assessments(request: Request, limit: PageSize = 25, offset: Offset = 0):
    return request.app.state.workforce.list_assessments(limit, offset)


@router.get("/stage-one/assessments/{assessment_id}", tags=["Stage 1"],
            response_model=StageOneAssessmentResponse, response_model_exclude_unset=True)
def saved(assessment_id: UUID, request: Request):
    return request.app.state.workforce.saved_assessment(str(assessment_id))


@router.get("/stage-one/assessments/{assessment_id}/report", tags=["Stage 1"])
def saved_report(assessment_id: UUID, request: Request):
    return pdf_response(request.app.state.workforce.saved_assessment(str(assessment_id)))


@router.get("/stage-one/assessments/{assessment_id}/workforce.xlsx", tags=["Stage 1"])
def saved_workforce_workbook(assessment_id: UUID, request: Request):
    return workbook_response(request.app.state.workforce.saved_assessment(str(assessment_id)))


@router.get("/orders", tags=["Onboarded orders"])
def orders(request: Request, limit: PageSize = 25, offset: Offset = 0):
    return request.app.state.workforce.list_orders(limit, offset)


@router.get("/orders/{order_reference}", tags=["Onboarded orders"])
def order(order_reference: OrderReference, request: Request):
    return request.app.state.workforce.get_order(order_reference)


@router.post("/orders/{order_reference}/cancel", tags=["Onboarded orders"])
def cancel_order(order_reference: OrderReference, request: Request):
    return request.app.state.workforce.cancel_order(order_reference)
