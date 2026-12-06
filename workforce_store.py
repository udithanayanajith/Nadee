"""MongoDB storage for the employee roster, Stage 1 assessments and onboarded orders."""
import os
import shlex
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from urllib.parse import parse_qsl
from uuid import uuid4

try:
    from dotenv import dotenv_values
except ImportError:
    dotenv_values = None

try:
    import certifi
    from pymongo import MongoClient, ReturnDocument
    from pymongo.errors import PyMongoError
    from pymongo.server_api import ServerApi
    from pymongo.write_concern import WriteConcern
except ImportError:
    MongoClient = None
    PyMongoError = None


class StoreUnavailable(Exception):
    pass


class StoreConflict(Exception):
    pass


class StoreNotFound(Exception):
    pass


MONGODB_ENV_FILE = Path(__file__).with_name(".env")

MONGODB_URI='mongodb+srv://smrtpprl_db_user:yCs0NcFkYrcf2W6g@cluster0.xvwwwwx.mongodb.net/?retryWrites=true&w=majority'
def mongo_file_settings():
    if dotenv_values is not None:
        return dotenv_values(MONGODB_ENV_FILE, encoding="utf-8-sig", interpolate=False)
    try:
        lines = MONGODB_ENV_FILE.read_text(encoding="utf-8-sig").splitlines()
    except FileNotFoundError:
        return {}

    settings = {}
    for line in lines:
        key, separator, value = line.partition("=")
        key = key.strip().removeprefix("export ").strip()
        if not separator or key not in ("MONGODB_URI", "MONGODB_DATABASE"):
            continue
        try:
            tokens = shlex.split(value, comments=True)
        except ValueError:
            raise StoreUnavailable(f"Check the quoting for {key} in the backend .env.") from None
        if len(tokens) > 1:
            raise StoreUnavailable(f"Check the quoting for {key} in the backend .env.")
        settings[key] = tokens[0] if tokens else ""
    return settings


def mongo_settings():
    settings = mongo_file_settings()
    uri = (settings.get("MONGODB_URI") or "").strip() or os.getenv("MONGODB_URI", "").strip()
    database = (settings.get("MONGODB_DATABASE") or "").strip() or os.getenv("MONGODB_DATABASE", "").strip()
    if not uri.startswith(("mongodb://", "mongodb+srv://")) or "<" in uri or ">" in uri:
        raise StoreUnavailable("Set a complete MONGODB_URI in the backend .env or process environment.")
    return uri, database or "smart_apparel"


def create_mongo_client(uri):
    if MongoClient is None:
        raise StoreUnavailable("Install the backend requirements to enable MongoDB with TLS certificates.")
    options = {key.casefold(): value for key, value in parse_qsl(uri.partition("?")[2])}
    default_tls = "true" if uri.startswith("mongodb+srv://") else "false"
    tls_enabled = options.get("tls", options.get("ssl", default_tls)).casefold() == "true"
    tls_options = {"tlsCAFile": certifi.where()} if tls_enabled and "tlscafile" not in options else {}
    return MongoClient(
        uri, connect=False, server_api=ServerApi("1"),
        serverSelectionTimeoutMS=5000, connectTimeoutMS=5000,
        tz_aware=True, **tls_options,
    )


def public(document):
    return {"id": document["_id"], **{key: value for key, value in document.items() if key != "_id"}}


class WorkforceStore:
    def __init__(self):
        self._client = None
        self._db = None
        self._initializing = Lock()

    def close(self):
        if self._client is not None:
            self._client.close()

    @property
    def db(self):
        if self._db is not None:
            return self._db
        with self._initializing:
            if self._db is not None:
                return self._db
            uri, database = mongo_settings()
            client = create_mongo_client(uri)
            try:
                db = client[database]
                db.planning_state.update_one({"_id": "workforce"}, {"$setOnInsert": {"revision": 0}}, upsert=True)
                db.employees.create_index([("active", 1), ("full_name", 1)])
                db.stage1_assessments.create_index([("saved_at", -1), ("_id", -1)])
                db.stage1_assessments.create_index([("input.order_reference", 1), ("saved_at", -1)])
                db.orders.create_index([("onboarded_at", -1), ("_id", -1)])
                db.workforce_shifts.create_index([("assessment_id", 1), ("starts_at", 1)])
                db.workforce_shifts.create_index([("reserved", 1), ("date", 1)])
            except Exception:
                client.close()
                raise
            self._client = client
            self._db = db
            return db

    def _transact(self, write):
        db = self.db
        # Roster edits and Stage 1 commits share an optimistic scheduling revision.
        with db.client.start_session() as session:
            return session.with_transaction(
                lambda tx: write(db, tx), write_concern=WriteConcern("majority")
            )

    @staticmethod
    def _advance_revision(db, session, expected=None):
        where = {"_id": "workforce"}
        if expected is not None:
            where["revision"] = expected
        result = db.planning_state.update_one(where, {"$inc": {"revision": 1}}, session=session)
        if result.matched_count != 1:
            raise StoreConflict("Employees or bookings changed. Run the dry run again before saving.")

    def list_employees(self):
        return [public(row) for row in self.db.employees.find().sort([("full_name", 1), ("_id", 1)])]

    def create_employee(self, details):
        now = datetime.now(timezone.utc)
        document = {
            "_id": str(uuid4()), **details.model_dump(mode="json"),
            "employment_type": "long_term_contract", "revision": 1,
            "created_at": now, "updated_at": now,
        }

        def write(db, session):
            self._advance_revision(db, session)
            db.employees.insert_one(document, session=session)
            return public(document)

        return self._transact(write)

    def update_employee(self, employee_id, details):
        updates = details.model_dump(mode="json", exclude={"revision"})
        updates["updated_at"] = datetime.now(timezone.utc)

        def write(db, session):
            self._advance_revision(db, session)
            updated = db.employees.find_one_and_update(
                {"_id": employee_id, "revision": details.revision},
                {"$set": updates, "$inc": {"revision": 1}},
                return_document=ReturnDocument.AFTER, session=session,
            )
            if updated is None:
                if db.employees.find_one({"_id": employee_id}, {"_id": 1}, session=session) is None:
                    raise StoreNotFound("Employee not found.")
                raise StoreConflict("This employee was edited by someone else. Reload the roster and try again.")
            return public(updated)

        return self._transact(write)

    def roster_snapshot(self, first_date, last_date, expected_revision=None):
        db = self.db
        revision = db.planning_state.find_one({"_id": "workforce"})["revision"]
        if expected_revision is not None and revision != expected_revision:
            raise StoreConflict("Employees or bookings changed. Run the dry run again before saving.")
        employees = [public(row) for row in db.employees.find({"active": True})]
        reservations = list(db.workforce_shifts.find(
            {"reserved": True, "date": {"$gte": first_date.isoformat(), "$lte": last_date.isoformat()}},
            {"_id": 0, "starts_at": 1, "ends_at": 1, "shift": 1, "employee_ids": 1},
        ))
        if db.planning_state.find_one({"_id": "workforce"})["revision"] != revision:
            raise StoreConflict("The roster changed during the dry run. Run it again.")
        return {"revision": revision, "employees": employees, "reservations": reservations}

    def list_assessments(self, limit, offset):
        fields = {"input.order_reference": 1, "input.order.style": 1, "input.order.order_quantity": 1,
                  "stage_one.status": 1, "workforce.missing_slots": 1, "onboarded": 1, "saved_at": 1}
        rows = self.db.stage1_assessments.find({}, fields).sort([("saved_at", -1), ("_id", -1)])
        return self._page(rows, limit, offset)

    @staticmethod
    def _page(cursor, limit, offset):
        rows = [public(row) for row in cursor.skip(offset).limit(limit + 1)]
        return {"items": rows[:limit], "has_more": len(rows) > limit}

    def list_orders(self, limit, offset):
        rows = self.db.orders.find().sort([("onboarded_at", -1), ("_id", -1)])
        return self._page(rows, limit, offset)

    def get_order(self, order_reference):
        row = self.db.orders.find_one({"_id": order_reference})
        if row is None:
            raise StoreNotFound("Onboarded order not found.")
        return public(row)

    def cancel_order(self, order_reference):
        now = datetime.now(timezone.utc)

        def write(db, session):
            order = db.orders.find_one({"_id": order_reference}, session=session)
            if order is None:
                raise StoreNotFound("Order not found.")
            if order.get("status") == "cancelled":
                return public(order)
            if order.get("status") != "onboarded":
                raise StoreConflict("Only onboarded orders can be cancelled.")

            self._advance_revision(db, session)
            stages = [
                {**stage, "status": "cancelled"}
                if stage.get("stage", 0) >= order.get("current_stage", 1) and stage.get("status") != "passed"
                else stage
                for stage in order.get("stages", [])
            ]
            db.workforce_shifts.update_many(
                {"assessment_id": order["assessment_id"], "reserved": True},
                {"$set": {"reserved": False, "released_at": now}},
                session=session,
            )
            result = db.orders.update_one(
                {"_id": order_reference, "status": "onboarded"},
                {"$set": {
                    "status": "cancelled", "cancelled_at": now,
                    "physical_approval_status": "cancelled", "stages": stages,
                }},
                session=session,
            )
            if result.matched_count != 1:
                raise StoreConflict("This order changed while it was being cancelled. Refresh the order list.")
            db.stage1_assessments.update_one(
                {"_id": order["assessment_id"]}, {"$set": {"cancelled_at": now}}, session=session,
            )
            return public(db.orders.find_one({"_id": order_reference}, session=session))

        return self._transact(write)

    def _saved(self, db, assessment_id, record=None):
        if record is None:
            record = db.stage1_assessments.find_one({"_id": assessment_id})
        if record is None:
            return None
        shifts = list(db.workforce_shifts.find(
            {"assessment_id": assessment_id},
            {"_id": 0, "assessment_id": 0, "employee_ids": 0, "reserved": 0},
        ).sort("starts_at", 1))
        return {**public(record), "workforce": {**record["workforce"], "shift_plans": shifts}}

    def saved_assessment(self, assessment_id):
        result = self._saved(self.db, assessment_id)
        if result is None:
            raise StoreNotFound("Stage 1 assessment not found.")
        return result

    @staticmethod
    def _require_same_submission(saved, payload, roster_revision):
        if saved["input"] != payload or saved["roster_revision"] != roster_revision:
            raise StoreConflict("This save request was already used for a different assessment. Run a new dry run.")

    def find_submission(self, assessment_id, payload, roster_revision):
        db = self.db
        saved = db.stage1_assessments.find_one({"_id": assessment_id})
        if saved is None:
            return None
        self._require_same_submission(saved, payload, roster_revision)
        return self._saved(db, assessment_id, saved)

    def save_assessment(self, assessment_id, report):
        now = datetime.now(timezone.utc)
        onboarded = report["stage_one"]["eligible_for_onboarding"]
        reference = report["input"]["order_reference"]
        workforce = {key: value for key, value in report["workforce"].items() if key != "shift_plans"}
        saved = {
            **report, "_id": assessment_id, "schema_version": 1, "saved_at": now,
            "onboarded": onboarded, "workforce": workforce,
        }
        shifts = [
            {**shift, "_id": f"{assessment_id}:{shift['date']}:{shift['shift']}",
             "assessment_id": assessment_id, "reserved": onboarded,
             "employee_ids": [row["employee_id"] for row in shift["assignments"]]}
            for shift in report["workforce"]["shift_plans"]
        ]

        def write(db, session):
            existing = db.stage1_assessments.find_one({"_id": assessment_id}, session=session)
            if existing is not None:
                self._require_same_submission(existing, report["input"], report["roster_revision"])
                return
            if onboarded:
                self._advance_revision(db, session, report["roster_revision"])
                if db.orders.find_one({"_id": reference}, {"_id": 1}, session=session):
                    raise StoreConflict("This order reference is already onboarded.")
            elif db.planning_state.find_one(
                {"_id": "workforce", "revision": report["roster_revision"]}, {"_id": 1}, session=session,
            ) is None:
                raise StoreConflict("Employees or bookings changed. Run the dry run again before saving.")
            db.stage1_assessments.insert_one(saved, session=session)
            if shifts:
                db.workforce_shifts.insert_many(shifts, session=session)
            if onboarded:
                db.orders.insert_one({
                    "_id": reference, "order_reference": reference, "schema_version": 1,
                    "assessment_id": assessment_id, "order": report["input"]["order"],
                    "production_start_date": report["input"]["production_start_date"],
                    "production_handover_date": report["production_handover_date"],
                    "onboarded_at": now, "current_stage": 2, "status": "onboarded",
                    "physical_approval_status": "signature_pending",
                    "workforce": {key: workforce[key] for key in (
                        "filled_slots", "missing_slots", "jumper_substitutions", "unique_employees",
                    )},
                    "stages": [
                        {"stage": 1, "status": "passed", "completed_at": now, "assessment_id": assessment_id},
                        {"stage": 2, "status": "ready"},
                        {"stage": 3, "status": "pending"},
                        {"stage": 4, "status": "pending"},
                    ],
                }, session=session)

        self._transact(write)
        return self.saved_assessment(assessment_id)
