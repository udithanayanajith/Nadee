from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from features import make_line_features


class DisplayExplanations(BaseModel):
    """Optional summaries backed by the evidence available for this assessment."""

    model_config = ConfigDict(extra="forbid")

    acceptance: str | None = None
    capacity: str | None = None
    shifts: str | None = None
    grade_mix: str | None = None
    schedule: str | None = None
    intervention_costs: str | None = None


class AssessmentResponse(BaseModel):
    """Document the new field while retaining every existing response field."""

    model_config = ConfigDict(extra="allow")

    display_explanations: DisplayExplanations | None = None


class Order(BaseModel):
    order_quantity: int = Field(gt=0, le=10**12)
    # Each response materializes the day-by-day schedules for three scenarios.
    handover_days: int = Field(ge=1, le=3660)
    required_smv_total: float = Field(ge=0.000001, le=10**6, allow_inf_nan=False)
    order_value: float = Field(gt=0, le=10**18, allow_inf_nan=False)
    available_lines: int = Field(ge=1, le=30)
    style: Literal["Polo", "T-Shirt", "Hoodie", "Legging", "Jacket"]
    # Keep the trained model's input and accept explicit priority from older clients.
    priority: Literal["Low", "Normal", "High"] = "Normal"

    def line_features(self, shifts, hours):
        return make_line_features(
            self.order_quantity, self.handover_days, self.required_smv_total,
            self.order_value, self.style, self.priority, self.available_lines, shifts, hours,
        )


class GradeSlots(BaseModel):
    model_config = ConfigDict(extra="forbid")

    jumper: int = Field(ge=0, le=10_000, alias="Jumper")
    a_plus: int = Field(ge=0, le=10_000, alias="A+")
    a: int = Field(ge=0, le=10_000, alias="A")
    b: int = Field(ge=0, le=10_000, alias="B")
    c: int = Field(ge=0, le=10_000, alias="C")


class WhatIfConstraints(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_lines: int = Field(ge=0, le=30)
    max_shifts: int = Field(ge=0, le=2)
    extra_handover_days: int = Field(default=0, ge=0, le=30)
    grade_slots: GradeSlots | None = None
    cost_per_extra_line_shift: float | None = Field(default=None, ge=0, le=10**12, allow_inf_nan=False)
    cost_per_extended_day: float | None = Field(default=None, ge=0, le=10**12, allow_inf_nan=False)
    measured_expected_rate: float | None = Field(default=None, ge=0.01, le=10**9, allow_inf_nan=False)
    measured_lower_rate: float | None = Field(default=None, ge=0.01, le=10**9, allow_inf_nan=False)

    @model_validator(mode="after")
    def check_measured_rates(self):
        expected, lower = self.measured_expected_rate, self.measured_lower_rate
        if (expected is None) != (lower is None):
            raise ValueError("Enter both measured output rates or leave both blank.")
        if expected is not None and lower > expected:
            raise ValueError("The measured lower rate cannot exceed the measured expected rate.")
        return self


class WhatIfRequest(BaseModel):
    order: Order
    constraints: WhatIfConstraints

    @model_validator(mode="after")
    def check_horizon(self):
        if self.order.handover_days + self.constraints.extra_handover_days > 3660:
            raise ValueError("The order and permitted extension must total at most 3660 handover days.")
        return self
