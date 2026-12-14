"""Build a compact Excel workbook for the named workforce allocation."""
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

NAVY = "153348"
PALE = "EDF6F5"
WHITE = "FFFFFF"


def _format_sheet(sheet, widths):
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    sheet.sheet_view.showGridLines = False
    for cell in sheet[1]:
        cell.fill = PatternFill("solid", fgColor=NAVY)
        cell.font = Font(name="Aptos", size=10, bold=True, color=WHITE)
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    sheet.row_dimensions[1].height = 32
    for row_index, row in enumerate(sheet.iter_rows(min_row=2), start=2):
        for cell in row:
            cell.font = Font(name="Aptos", size=10, color=NAVY)
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            if row_index % 2 == 0:
                cell.fill = PatternFill("solid", fgColor=PALE)
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width


def render_workforce_workbook(report):
    inputs = report["input"]
    order = inputs["order"]
    prediction = report["prediction"]
    plan = prediction["production_plan"]
    recommended = plan["recommended"]
    projection = recommended["projection"]
    workforce = report["workforce"]
    stream = BytesIO()
    workbook = Workbook()

    summary = workbook.active
    summary.title = "Plan Summary"
    summary.append(["Production Plan and Workforce Summary", ""])
    summary.append(["Order reference", inputs["order_reference"]])
    summary.append(["Production start date", inputs["production_start_date"]])
    summary.append(["Handover date", report["production_handover_date"]])
    summary.append(["Style", order["style"]])
    summary.append(["Order quantity (pieces)", order["order_quantity"]])
    summary.append(["Handover days", order["handover_days"]])
    summary.append(["Stage 1 result", report["stage_one"]["status"].title()])
    summary.append(["On-time likelihood (%)", prediction["n1_analysis"].get("percent")])
    summary.append(["Expected completion (days)", recommended["estimated_days"]])
    for shift in recommended["shift_summary"]:
        summary.append([f"Lines to run in {shift['shift']}", shift["line_count"]])
    summary.append(["Worker assignments per day", recommended["required_operators"]])
    summary.append(["Daily production target (pieces)", plan["daily_target"]])
    summary.append(["Expected output by handover (pieces)", projection["expected_pieces_by_handover"]])
    summary.append(["Expected shortfall at handover (pieces)", projection["expected_shortfall_by_handover"]])
    summary.append(["Employees in allocation", workforce["unique_employees"]])
    summary.append(["Worker assignments needed", workforce["required_slots"]])
    summary.append(["Worker assignments covered", workforce["filled_slots"]])
    summary.append(["Worker assignments still open", workforce["missing_slots"]])
    summary.append(["Jumper substitutions", workforce["jumper_substitutions"]])
    allocation_status = (
        "Cancelled; reservations released" if report.get("cancelled_at") else
        "Saved and reserved" if report.get("onboarded") else
        "Saved assessment; not reserved" if report.get("saved_at") else
        "Preview only; not reserved"
    )
    summary.append(["Allocation status", allocation_status])
    summary["A1"].font = Font(name="Aptos Display", size=15, bold=True, color=WHITE)
    summary["A1"].fill = PatternFill("solid", fgColor=NAVY)
    summary["B1"].fill = PatternFill("solid", fgColor=NAVY)
    summary.row_dimensions[1].height = 30
    summary.column_dimensions["A"].width = 38
    summary.column_dimensions["B"].width = 38
    for row in summary.iter_rows(min_row=2):
        row[0].font = Font(name="Aptos", size=10, bold=True, color=NAVY)
        row[1].font = Font(name="Aptos", size=10, color=NAVY)
        row[0].fill = PatternFill("solid", fgColor=PALE)
    summary.sheet_view.showGridLines = False

    allocations = workbook.create_sheet("Employee Allocation")
    allocations.append([
        "Production date", "Shift", "Line", "Shift target (pcs)", "Expected output (pcs)",
        "Employee", "Employee grade", "Required grade", "Match type", "Previous shift",
        "Rest hours", "Allocation notes",
    ])
    for shift in workforce["shift_plans"]:
        for employee in shift["assignments"]:
            allocations.append([
                shift["date"], shift["shift"], employee["line"], shift["target_pieces"],
                shift["expected_pieces"], employee["full_name"], employee["employee_grade"],
                employee["required_grade"],
                "Exact grade" if employee["match"] == "exact_grade" else "Jumper substitution",
                employee.get("previous_shift") or "No recorded shift", employee.get("rest_hours"),
                employee.get("explanation", ""),
            ])
    _format_sheet(allocations, [15, 13, 9, 19, 22, 27, 17, 17, 22, 20, 13, 54])

    gaps = workbook.create_sheet("Unfilled Slots")
    gaps.append([
        "Production date", "Shift", "Grade", "Required", "Filled", "Missing", "Common constraints", "Notes",
    ])
    for shift in workforce["shift_plans"]:
        for gap in shift["exceptions"]:
            constraints = ", ".join(
                label.replace("_", " ") for label, count in gap.get("excluded_candidates", {}).items() if count
            )
            gaps.append([
                shift["date"], shift["shift"], gap["grade"], gap["required"], gap["filled"],
                gap["missing"], constraints or "No eligible grade match", gap.get("explanation", ""),
            ])
    _format_sheet(gaps, [15, 13, 13, 12, 12, 12, 35, 54])

    workbook.save(stream)
    return stream.getvalue()
