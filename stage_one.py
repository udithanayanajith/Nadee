"""Evaluate the Stage 1 business gate against model output and the actual roster."""
from datetime import timedelta

from workforce import allocate_workforce


def roster_window(assessment):
    start = assessment.production_start_date
    return (start - timedelta(days=1), start + timedelta(days=assessment.order.handover_days))


def evaluate_stage_one(assessment, prediction, snapshot):
    plan = prediction["production_plan"]
    recommended = plan["recommended"]
    workforce = allocate_workforce(
        assessment.production_start_date, recommended["daily_schedule"], snapshot["employees"],
        snapshot["reservations"],
    )
    projected = recommended["projection"]
    acceptance = prediction["n1_analysis"]
    schedule_days = len({item["date"] for item in workforce["shift_plans"]})
    day_label = "day" if schedule_days == 1 else "days"
    staffing_evidence = (
        f"{recommended['required_operators']:,} grade staffing slots are predicted per day across "
        f"{schedule_days} {day_label}. The active roster has "
        f"{workforce['active_roster']:,} employees; {workforce['filled_slots']:,} of "
        f"{workforce['required_slots']:,} schedule slots are filled, with {workforce['missing_slots']:,} unfilled."
    )
    checks = [
        {"id": "acceptance", "label": "Model acceptance threshold", "passed": acceptance["decision"] == "Accept",
         "evidence": f"{acceptance['percent']:.2f}% against the {acceptance['threshold']:.0%} acceptance threshold."},
        {"id": "capacity", "label": "Production capacity by handover",
         "passed": recommended["meets_target"] and projected["expected_shortfall_by_handover"] == 0,
         "evidence": f"{prediction['decision']}. Expected shortfall at handover: {projected['expected_shortfall_by_handover']:,} pieces."},
        {"id": "staffing", "label": "Grade-aligned and rested workforce", "passed": workforce["complete"],
         "evidence": staffing_evidence},
    ]
    passed = all(check["passed"] for check in checks)
    # Only the recommended schedule is needed by later stages. Keep the
    # alternative plans' metrics while avoiding repeated daily schedules.
    compact_plan = {**plan, "plans": [
        {key: value for key, value in alternative.items() if key != "daily_schedule"}
        for alternative in plan["plans"]
    ]}
    forecast = {key: value for key, value in prediction.items() if key != "workforce"}
    forecast["production_plan"] = compact_plan
    report = {
        "input": assessment.model_dump(mode="json"),
        "roster_revision": snapshot["revision"],
        "production_handover_date": (
            assessment.production_start_date + timedelta(days=assessment.order.handover_days - 1)
        ).isoformat(),
        "stage_one": {"status": "passed" if passed else "failed", "eligible_for_onboarding": passed, "checks": checks},
        "prediction": forecast,
        "workforce": workforce,
    }
    if prediction.get("display_explanations") is not None:
        report["display_explanations"] = prediction["display_explanations"]
    return report
