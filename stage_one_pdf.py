"""Print-ready Stage 1 assessments and sign-off sheets."""
import os
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import KeepTogether, LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle

NAVY = colors.HexColor("#153348")
TEAL = colors.HexColor("#126D69")
PALE = colors.HexColor("#EDF6F5")
INK = colors.HexColor("#233743")
MUTED = colors.HexColor("#526673")
RED = colors.HexColor("#9C242A")
RED_PALE = colors.HexColor("#FFF0EF")
EXCLUSION_LABELS = {
    "required_skill": "legacy skill mismatch",
    "preferred_shift": "shift preference",
    "minimum_rest": "insufficient rest",
    "booking_overlap": "existing booking",
    "assigned_to_other_slots": "assigned elsewhere",
}


@lru_cache(maxsize=1)
def report_font():
    configured = os.getenv("SMART_APPAREL_PDF_FONT")
    native = Path(os.getenv("WINDIR", "C:/Windows")) / "Fonts" / "Nirmala.ttc"
    font_path = Path(configured) if configured else native
    if font_path.is_file():
        pdfmetrics.registerFont(TTFont("FactoryNames", str(font_path)))
        return "FactoryNames"
    return "Helvetica"


def render_stage_one_pdf(report):
    stream = BytesIO()
    document = SimpleDocTemplate(stream, pagesize=A4, rightMargin=36, leftMargin=36, topMargin=48, bottomMargin=44,
                                 title=f"Stage 1 order assessment {report['input']['order_reference']}")
    base = ParagraphStyle("body", fontName=report_font(), fontSize=9, leading=13, textColor=INK, spaceAfter=6,
                          shaping=True)
    title = ParagraphStyle("title", parent=base, fontName="Helvetica-Bold", fontSize=23, leading=28,
                           spaceAfter=9, textColor=NAVY)
    section = ParagraphStyle("section", parent=base, fontName="Helvetica-Bold", fontSize=13, leading=17,
                             spaceBefore=13, spaceAfter=7, textColor=TEAL, keepWithNext=True)
    tiny = ParagraphStyle("tiny", parent=base, fontSize=7.5, leading=10, spaceAfter=0)
    header = ParagraphStyle("header", parent=tiny, fontName="Helvetica-Bold", textColor=colors.white)
    danger = ParagraphStyle("exception", parent=tiny, textColor=RED)
    muted = ParagraphStyle("muted", parent=base, textColor=MUTED)
    content = []

    def para(text, style=base):
        return Paragraph(escape(str(text)).replace("\n", "<br/>"), style)

    def heading(text):
        content.append(para(text, section))

    def table(labels, rows, widths, *, exceptions=False):
        cells = [[para(value, header) for value in labels]]
        cells.extend([para(value, danger if exceptions else tiny) for value in row] for row in rows)
        chart = LongTable(cells, colWidths=widths, repeatRows=1, hAlign="LEFT")
        chart.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), NAVY),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [RED_PALE, colors.white] if exceptions else [PALE, colors.white]),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ]))
        content.append(chart)

    inputs = report["input"]
    order = inputs["order"]
    prediction = report["prediction"]
    capacity = prediction["production_plan"]
    preferred = capacity["recommended"]
    acceptance = prediction["n1_analysis"]
    workforce = report["workforce"]
    projection = preferred["projection"]
    policy = workforce["policy"]
    status = report["stage_one"]["status"].upper()
    disposition = ("Order cancelled. Employee reservations released." if report.get("cancelled_at")
                   else "Order onboarded. Stage 2 is ready." if report.get("onboarded")
                   else "Saved assessment. Order not onboarded." if report.get("saved_at")
                   else "Dry run. Allocations have not been reserved.")
    content.extend([
        para("Stage 1 order assessment", title),
        para(f"{inputs['order_reference']}  |  {status}  |  {disposition}", muted),
        para(f"{order['style']}  |  {order['order_quantity']:,} pieces  |  "
             f"SMV {order['required_smv_total']:g} minutes  |  Priority {order['priority']}"),
        para(f"Production window {inputs['production_start_date']} to {report['production_handover_date']}  |  "
             f"Order value LKR {order['order_value']:,.2f}"),
    ])

    heading("Stage 1 checks")
    table(["Check", "Result", "Evidence"],
          [(item["label"], "Pass" if item["passed"] else "Fail", item["evidence"])
           for item in report["stage_one"]["checks"]], [148, 48, 326])

    heading("Predictions and production capacity")
    table(["Measure", "Estimate"], [
        ("Acceptance score", f"{acceptance['percent']:.2f}% ({acceptance['model_name']})"),
        ("Capacity status", prediction["decision"]),
        ("Recommended allocation", f"{preferred['lines']} lines, {preferred['shifts']} shifts, "
                                   f"{preferred['line_shifts']} staffed line-shifts per day"),
        ("Daily target / median output", f"{capacity['daily_target']:,} / {preferred['daily_output']:,.0f} pieces"),
        ("By handover", f"{projection['expected_pieces_by_handover']:,} forecast pieces, "
                        f"{projection['expected_shortfall_by_handover']:,} expected shortfall, "
                        f"{projection['lower_shortfall_by_handover']:,} lower-estimate shortfall"),
        ("Estimated completion", f"{projection['expected_completion_days']} days expected, "
                                 f"{projection['lower_completion_days']} days at the lower estimate"),
        ("Capacity source", capacity["capacity_source"]),
    ], [173, 349])
    content.append(Spacer(1, 6))
    content.append(para(prediction["data_provenance"], muted))
    if acceptance.get("extrapolation_note"):
        content.append(para(acceptance["extrapolation_note"], muted))
    if capacity["outside_capacity_range"]:
        content.append(para(capacity["capacity_input_note"], muted))

    failed_checks = [item for item in report["stage_one"]["checks"] if not item["passed"]]
    if failed_checks:
        heading("Why this order did not pass")
        if any(item["id"] == "staffing" for item in failed_checks):
            content.append(para(
                f"The plan needs {preferred['required_operators']:,} grade slots each day; "
                f"{workforce['missing_slots']:,} slots are unfilled across the schedule. "
                "Add employees in the required grades and shifts, or revise the production plan.", muted,
            ))
        for item in failed_checks:
            if item["id"] != "staffing":
                content.append(para(f"{item['label']}: {item['evidence']}", muted))

    heading("Workforce summary and exceptions")
    content.append(para(
        f"{workforce['filled_slots']:,} of {workforce['required_slots']:,} staffing slots filled  |  "
        f"{workforce['unique_employees']:,} people  |  {workforce['jumper_substitutions']:,} Jumper substitutions  |  "
        f"Minimum rest {policy['minimum_rest_hours']} hours ({policy['time_zone']})"
    ))
    if workforce["missing_slots"]:
        gaps = {}
        for shift in workforce["shift_plans"]:
            for gap in shift["exceptions"]:
                key = (shift["shift"], gap["grade"])
                summary = gaps.setdefault(key, {
                    "dates": set(), "required": 0, "filled": 0, "missing": 0, "reasons": set(),
                })
                summary["dates"].add(shift["date"])
                summary["required"] += gap["required"]
                summary["filled"] += gap["filled"]
                summary["missing"] += gap["missing"]
                summary["reasons"].update(gap["excluded_candidates"])
        rows = []
        reason_order = ("preferred_shift", "minimum_rest", "booking_overlap", "assigned_to_other_slots", "required_skill")
        for (shift_name, grade), summary in gaps.items():
            constraints = ", ".join(
                EXCLUSION_LABELS[reason] for reason in reason_order if reason in summary["reasons"]
            ) or "No eligible grade matches"
            rows.append((shift_name, grade, len(summary["dates"]), summary["required"],
                         summary["filled"], summary["missing"], constraints))
        table(["Shift", "Grade", "Days", "Need", "Filled", "Missing", "Common constraints"],
              rows, [56, 58, 36, 46, 46, 48, 229], exceptions=True)
    else:
        content.append(para("All planned staffing slots are filled."))

    heading("Shift production and staffing plan")
    table(["Date / shift", "Lines", "Target pieces", "Forecast pieces", "Staffed slots", "Missing slots"], [
        (f"{shift['date']} / {shift['shift']}", ", ".join(map(str, shift["lines"])),
         f"{shift['target_pieces']:,}", f"{shift['expected_pieces']:,}", len(shift["assignments"]),
         sum(gap["missing"] for gap in shift["exceptions"]))
        for shift in workforce["shift_plans"]
    ], [99, 115, 81, 81, 73, 73])

    if report.get("onboarded"):
        heading("Named shift allocations")
        rows = []
        for shift in workforce["shift_plans"]:
            for employee in shift["assignments"]:
                prior = (f"{employee['previous_shift']}\n{employee['rest_hours']:g}h rest"
                         if employee["rest_hours"] is not None else "No recorded shift")
                rows.append((
                    f"{shift['date']}\n{shift['shift']}", employee["line"], employee["full_name"],
                    employee["employee_grade"] if employee["match"] == "exact_grade"
                    else f"Jumper to {employee['required_grade']}", prior, employee["explanation"],
                ))
        if rows:
            table(["Date / shift", "Line", "Employee", "Grade", "Prior / rest", "Allocation evidence"],
                  rows, [68, 38, 120, 72, 82, 142])
    else:
        heading("Named workforce preview")
        content.append(para(
            f"{workforce['unique_employees']:,} employees are proposed for the predicted grade slots. "
            "The full per-shift assignment list is available on the Stage 1 screen. "
            "Dry-run assignments are not reserved until a passing plan is confirmed and saved.", muted,
        ))

    interventions = prediction["n2_analysis"]
    if interventions["available"]:
        heading("Historical intervention estimates")
        table(["Intervention", "Estimated cost", "Historical selection score"], [
            (option["label"], f"LKR {option['estimated_cost']:,.2f}", f"{option['selection_score']:.1%}")
            for option in interventions["options"]
        ], [235, 138, 149])
        content.append(para(interventions["scope_note"], muted))

    heading("Why the model made these estimates")
    explanation_sections = (
        ("Acceptance", "predicted_probability", (0, 1)),
        ("Lines", "recommended_lines", (0, 1, 2)),
        ("Shifts", "shift_plan", (0, 1, 2)),
        ("Grade staffing", "grade_combination", (0, 2)),
    )
    for label, key, selected_sentences in explanation_sections:
        sentences = prediction["xai"].get(key, {}).get("sentences", [])
        summary = " ".join(sentences[index] for index in selected_sentences if index < len(sentences))
        if summary:
            content.append(para(f"{label}. {summary}"))
    content.append(para(workforce["method"], muted))
    content.append(KeepTogether([
        para("Physical approval", section),
        para("Supervisor name  ____________________________________________"),
        Spacer(1, 13),
        para("Signature  __________________________________     Date  __________________"),
        Spacer(1, 10),
        para("Decision / comments  _______________________________________________________"),
        Spacer(1, 13),
    ]))

    def decorate(canvas, doc):
        page_width, page_height = A4
        canvas.setStrokeColor(colors.HexColor("#C9DFDC"))
        canvas.line(36, page_height - 35, page_width - 36, page_height - 35)
        canvas.setFont("Helvetica-Bold", 8)
        canvas.setFillColor(TEAL)
        canvas.drawString(36, page_height - 27, "SMART APPAREL  /  ORDER ONBOARDING")
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(MUTED)
        canvas.drawString(36, 26, "Stage 1  |  " + inputs["order_reference"])
        canvas.drawRightString(page_width - 36, 26, str(doc.page))

    document.build(content, onFirstPage=decorate, onLaterPages=decorate)
    return stream.getvalue()
