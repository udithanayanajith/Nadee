import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, Mock, patch

from features import LINE_GRADE_MIX
from schemas import Order
from stage_one import evaluate_stage_one
from workforce import allocate_workforce, shift_window
from workforce_schemas import EmployeeDetails, StageOneInput
from workforce_store import StoreConflict, StoreUnavailable, WorkforceStore, mongo_settings


def employee(id_, grade, *, skill="Sewing", preference="Either", last_shift=None):
    details = EmployeeDetails(full_name=f"Employee {id_}", grade=grade, skills=[skill],
                              preferred_shift=preference, last_shift=last_shift)
    return {"id": id_, **details.model_dump(mode="json")}


def schedule(day=1, shift="Shift 1"):
    return {"day": day, "shift": shift, "lines": [1], "target_pieces": 220, "expected_pieces": 240}


def allocate(employees, *, rows=None, reservations=(), grade_skills=None):
    return allocate_workforce(
        date(2026, 12, 5), rows if rows is not None else [schedule()], employees,
        reservations, "Sewing", grade_skills or {},
    )


class WorkforceTests(unittest.TestCase):
    def test_night_employee_cannot_take_next_morning(self):
        worked_night = employee("former-night", "B", last_shift={"date": "2026-12-04", "shift": "Night"})
        result = allocate([worked_night], rows=[schedule(), schedule(shift="Shift 2"), schedule(day=2)])
        day, night, next_day = result["shift_plans"]
        self.assertFalse(day["assignments"])
        exception = next(gap for gap in day["exceptions"] if gap["grade"] == "B")
        self.assertEqual(exception["excluded_candidates"], {"minimum_rest": 1})
        self.assertEqual(night["assignments"][0]["rest_hours"], 16)
        self.assertFalse(next_day["assignments"])

    def test_existing_future_shift_protects_rest_before_it(self):
        morning = shift_window(date(2026, 12, 6), "Day")
        reservation = {
            "employee_ids": ["booked"], "shift": "Day",
            "starts_at": morning.starts.isoformat(), "ends_at": morning.ends.isoformat(),
        }
        result = allocate([employee("booked", "C")], rows=[schedule(shift="Shift 2")], reservations=[reservation])
        self.assertFalse(result["shift_plans"][0]["assignments"])
        self.assertEqual(result["shift_plans"][0]["exceptions"][-1]["excluded_candidates"], {"minimum_rest": 1})

    def test_day_and_night_use_different_people_with_shift_preferences(self):
        result = allocate(
            [employee("flexible", "C"), employee("day-only", "C", preference="Day")],
            rows=[schedule(), schedule(shift="Shift 2")],
        )
        self.assertEqual([row["assignments"][0]["employee_id"] for row in result["shift_plans"]],
                         ["day-only", "flexible"])

    def test_jumper_covers_missing_grade_after_protecting_native_slots(self):
        employees = [
            employee(f"{grade}-{index}", grade)
            for grade, count in LINE_GRADE_MIX.items()
            for index in range(count - (grade == "B"))
        ]
        employees.append(employee("extra-jumper", "Jumper"))
        result = allocate(employees)
        self.assertTrue(result["complete"])
        self.assertEqual(result["jumper_substitutions"], 1)
        substitution = next(row for row in result["shift_plans"][0]["assignments"] if row["match"] == "jumper_substitution")
        self.assertEqual(substitution["employee_grade"], "Jumper")
        self.assertEqual(substitution["required_grade"], "B")

    def test_jumper_shortage_and_grade_skill_override_show_evidence(self):
        result = allocate(
            [employee("unqualified-jumper", "Jumper"), employee("unqualified-a", "A")],
            grade_skills={"A": "Inspection", "Jumper": "Changeover"},
        )
        exceptions = {gap["grade"]: gap for gap in result["shift_plans"][0]["exceptions"]}
        self.assertEqual(exceptions["Jumper"]["code"], "JUMPER_SHORTAGE")
        self.assertEqual(exceptions["Jumper"]["missing"], 5)
        self.assertEqual(exceptions["A"]["excluded_candidates"]["required_skill"], 2)

    def test_stage_one_requires_acceptance_capacity_and_workforce(self):
        assessment = StageOneInput(
            order_reference="factory-001", production_start_date="2026-12-05", required_skill="Sewing",
            order=Order(order_quantity=220, handover_days=1, required_smv_total=12.5,
                        order_value=100_000, available_lines=1, style="Polo", priority="Normal"),
        )
        prediction = {
            "decision": "CAPACITY FIT",
            "n1_analysis": {"decision": "Accept", "percent": 92, "threshold": 0.7},
            "production_plan": {"plans": [], "recommended": {
                "daily_schedule": [schedule()], "meets_target": True,
                "projection": {"expected_shortfall_by_handover": 0},
            }},
        }
        employees = [
            employee(f"{grade}-{index}", grade)
            for grade, count in LINE_GRADE_MIX.items() for index in range(count)
        ]
        snapshot = {"revision": 0, "employees": employees, "reservations": []}
        passed = evaluate_stage_one(assessment, prediction, snapshot)
        self.assertEqual(passed["input"]["order_reference"], "FACTORY-001")
        self.assertTrue(passed["stage_one"]["eligible_for_onboarding"])
        no_staff = evaluate_stage_one(assessment, prediction, {**snapshot, "employees": []})
        self.assertFalse(no_staff["stage_one"]["eligible_for_onboarding"])
        rejected = {**prediction, "n1_analysis": {**prediction["n1_analysis"], "decision": "Reject"}}
        self.assertFalse(evaluate_stage_one(assessment, rejected, snapshot)["stage_one"]["eligible_for_onboarding"])
        shortage = prediction["production_plan"]["recommended"]
        shortage["projection"]["expected_shortfall_by_handover"] = 3
        self.assertFalse(evaluate_stage_one(assessment, prediction, snapshot)["stage_one"]["eligible_for_onboarding"])

    def test_backend_dotenv_settings_take_precedence_over_process_environment(self):
        file_uri = "mongodb+srv://user:p%40ss@db.example.invalid/"
        with TemporaryDirectory() as directory:
            dotenv = Path(directory) / ".env"
            dotenv.write_text(
                f'MONGODB_URI="{file_uri}"\nMONGODB_DATABASE=example_factory\n',
                encoding="utf-8-sig",
            )
            with (
                patch("workforce_store.MONGODB_ENV_FILE", dotenv),
                patch.dict("os.environ", {"MONGODB_URI": "mongodb+srv://<user>:<password>@example.invalid/",
                                          "MONGODB_DATABASE": "stale_database"}),
            ):
                self.assertEqual(mongo_settings(), (file_uri, "example_factory"))

    def test_mongodb_settings_fall_back_to_process_environment_without_dotenv(self):
        with (
            patch("workforce_store.dotenv_values", return_value={}),
            patch.dict("os.environ", {"MONGODB_URI": "mongodb://localhost:27017/"}, clear=True),
        ):
            self.assertEqual(mongo_settings(), ("mongodb://localhost:27017/", "smart_apparel"))

    def test_mongodb_dotenv_settings_work_without_the_dotenv_package(self):
        uri = "mongodb+srv://user:p%40ss@db.example.invalid/"
        with TemporaryDirectory() as directory:
            dotenv = Path(directory) / ".env"
            dotenv.write_text(
                f'# local database\nexport MONGODB_URI=\'{uri}\' # verified URI\n'
                'MONGODB_DATABASE="example_factory"\nOTHER_SETTING=untouched\n',
                encoding="utf-8-sig",
            )
            with (
                patch("workforce_store.dotenv_values", None),
                patch("workforce_store.MONGODB_ENV_FILE", dotenv),
                patch.dict("os.environ", {"MONGODB_URI": "mongodb://localhost:27017/"}),
            ):
                self.assertEqual(mongo_settings(), (uri, "example_factory"))

    @patch("workforce_store.dotenv_values", return_value={})
    @patch.dict("os.environ", {"MONGODB_URI": "mongodb+srv://<user>:<password>@example.invalid/"})
    def test_placeholder_uri_fails_before_connecting(self, _dotenv):
        with self.assertRaisesRegex(StoreUnavailable, "MONGODB_URI"):
            WorkforceStore().list_employees()

    def test_certifi_bundle_is_used_only_for_tls_without_a_custom_ca(self):
        for uri, uses_certifi in (
            ("mongodb+srv://db.example.invalid/", True),
            ("mongodb://db.example.invalid/?tls=true", True),
            ("mongodb://localhost:27017/", False),
            ("mongodb+srv://db.example.invalid/?tlsCAFile=custom.pem", False),
        ):
            with self.subTest(uri=uri), patch.dict("os.environ", {"MONGODB_URI": uri}):
                with (
                    patch("workforce_store.dotenv_values", return_value={}),
                    patch("workforce_store.MongoClient", return_value=MagicMock()) as client,
                    patch("workforce_store.certifi.where", return_value="certifi.pem"),
                ):
                    WorkforceStore().db
                if uses_certifi:
                    self.assertEqual(client.call_args.kwargs["tlsCAFile"], "certifi.pem")
                else:
                    self.assertNotIn("tlsCAFile", client.call_args.kwargs)

    def test_write_only_reserves_shifts_and_publishes_an_order_for_passing_report(self):
        for passed in (False, True):
            with self.subTest(passed=passed):
                db = Mock()
                db.stage1_assessments.find_one.return_value = None
                db.orders.find_one.return_value = None
                db.planning_state.update_one.return_value.matched_count = 1
                store = WorkforceStore()
                session = object()
                report = {
                    "input": {"order_reference": "TEST-ONE", "order": {"style": "Polo"},
                              "production_start_date": "2026-12-05"},
                    "production_handover_date": "2026-12-06",
                    "roster_revision": 3,
                    "stage_one": {"eligible_for_onboarding": passed},
                    "workforce": {
                        "filled_slots": 1, "missing_slots": int(not passed), "jumper_substitutions": 0,
                        "unique_employees": 1,
                        "shift_plans": [{"date": "2026-12-05", "shift": "Day",
                                         "assignments": [{"employee_id": "employee-1"}]}],
                    },
                }
                with (
                    patch.object(store, "_transact", side_effect=lambda write: write(db, session)),
                    patch.object(store, "saved_assessment", return_value={}) as saved,
                ):
                    store.save_assessment("request-1", report)
                if passed:
                    db.planning_state.update_one.assert_called_once_with(
                        {"_id": "workforce", "revision": 3}, {"$inc": {"revision": 1}}, session=session,
                    )
                else:
                    db.planning_state.update_one.assert_not_called()
                    db.planning_state.find_one.assert_called_once_with(
                        {"_id": "workforce", "revision": 3}, {"_id": 1}, session=session,
                    )
                saved.assert_called_once_with("request-1")
                assessment = db.stage1_assessments.insert_one.call_args.args[0]
                self.assertEqual(assessment["onboarded"], passed)
                shift = db.workforce_shifts.insert_many.call_args.args[0][0]
                self.assertEqual(shift["reserved"], passed)
                self.assertEqual(shift["employee_ids"], ["employee-1"])
                if passed:
                    onboarded = db.orders.insert_one.call_args.args[0]
                    self.assertEqual(onboarded["current_stage"], 2)
                    self.assertEqual(onboarded["stages"][0]["status"], "passed")
                    self.assertEqual(onboarded["stages"][1]["status"], "ready")
                else:
                    db.orders.insert_one.assert_not_called()

    def test_stale_dry_run_fails_before_any_documents_are_saved(self):
        db = Mock()
        db.stage1_assessments.find_one.return_value = None
        db.planning_state.update_one.return_value.matched_count = 0
        store = WorkforceStore()
        report = {"input": {"order_reference": "STALE"}, "roster_revision": 3,
                  "stage_one": {"eligible_for_onboarding": True}, "workforce": {"shift_plans": []}}
        with patch.object(store, "_transact", side_effect=lambda write: write(db, object())):
            with self.assertRaises(StoreConflict):
                store.save_assessment("request-2", report)
        db.stage1_assessments.insert_one.assert_not_called()
        db.workforce_shifts.insert_many.assert_not_called()
        db.orders.insert_one.assert_not_called()


if __name__ == "__main__":
    unittest.main()
