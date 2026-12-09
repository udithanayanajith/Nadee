from datetime import date, timedelta
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from schemas import AssessmentResponse, DisplayExplanations, Order

Grade = Literal["Jumper", "A+", "A", "B", "C"]
Shift = Literal["Day", "Night"]
OrderReference = Annotated[str, StringConstraints(
    strip_whitespace=True, to_upper=True, min_length=1, max_length=48, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$",
)]


class WorkedShift(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: date
    shift: Shift

    @field_validator("date")
    @classmethod
    def check_date(cls, value):
        if value <= date.min + timedelta(days=2) or value >= date.max - timedelta(days=2):
            raise ValueError("Enter a valid factory shift date.")
        return value


class EmployeeDetails(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    grade: Grade
    last_shift: WorkedShift | None = None
    preferred_shift: Literal["Either", "Day", "Night"] = "Either"
    active: bool = True


class EmployeeEdit(EmployeeDetails):
    revision: int = Field(ge=1)


class StageOneInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order_reference: OrderReference
    order: Order
    production_start_date: date

    @model_validator(mode="after")
    def check_schedule_dates(self):
        if (self.production_start_date <= date.min + timedelta(days=2)
                or self.production_start_date >= date.max - timedelta(days=self.order.handover_days + 2)):
            raise ValueError("Enter a production start date that fits the planning horizon.")
        return self


class StageOneSave(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assessment: StageOneInput
    roster_revision: int = Field(ge=0)
    request_id: UUID


class StageOneReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assessment: StageOneInput
    roster_revision: int = Field(ge=0)


class StageOneAssessmentResponse(BaseModel):
    """Keep saved and preview reports compatible with their existing fields."""

    model_config = ConfigDict(extra="allow")

    prediction: AssessmentResponse
    display_explanations: DisplayExplanations | None = None
