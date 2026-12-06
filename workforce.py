"""Allocate grade-aligned people against predicted shift demand, one work date at a time."""
from bisect import bisect_left
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone

import numpy as np
from scipy.optimize import linear_sum_assignment

from features import LINE_GRADE_MIX

FACTORY_ZONE = timezone(timedelta(hours=5, minutes=30), "Asia/Colombo")
SHIFT_STARTS = {"Day": time(6), "Night": time(22)}
SHIFT_DURATION = timedelta(hours=8)
MIN_REST = timedelta(hours=12)
SHIFT_NAMES = {"Shift 1": "Day", "Shift 2": "Night"}


@dataclass(frozen=True)
class Window:
    starts: datetime
    ends: datetime
    shift: str


def shift_window(work_date, shift):
    starts = datetime.combine(work_date, SHIFT_STARTS[shift], tzinfo=FACTORY_ZONE)
    return Window(starts, starts + SHIFT_DURATION, shift)


def factory_policy():
    return {
        "time_zone": "Asia/Colombo",
        "shifts": {shift: {"start": starts.strftime("%H:%M"),
                           "end": (datetime.combine(date.today(), starts) + SHIFT_DURATION).strftime("%H:%M")}
                   for shift, starts in SHIFT_STARTS.items()},
        "minimum_rest_hours": int(MIN_REST.total_seconds() / 3600),
        "grade_mix_per_line_shift": LINE_GRADE_MIX,
    }


class Availability:
    def __init__(self, reservations):
        by_employee = defaultdict(list)
        for reservation in reservations:
            window = Window(datetime.fromisoformat(reservation["starts_at"]),
                            datetime.fromisoformat(reservation["ends_at"]), reservation["shift"])
            for employee_id in reservation["employee_ids"]:
                by_employee[employee_id].append(window)
        self.bookings = {}
        for employee_id, windows in by_employee.items():
            windows.sort(key=lambda window: window.starts)
            self.bookings[employee_id] = ([window.starts for window in windows], windows)
        self.planned = {}

    def check(self, employee, window):
        previous = self.planned.get(employee["id"])
        worked = employee.get("last_shift")
        if worked:
            recent = shift_window(date.fromisoformat(worked["date"]), worked["shift"])
            if previous is None or recent.ends > previous.ends:
                previous = recent

        starts, bookings = self.bookings.get(employee["id"], ((), ()))
        position = bisect_left(starts, window.starts)
        before = bookings[position - 1] if position else None
        after = bookings[position] if position < len(bookings) else None
        if (before and before.ends > window.starts) or (after and after.starts < window.ends):
            return "booking_overlap", None
        if before and (previous is None or before.ends > previous.ends):
            previous = before
        if previous and window.starts - previous.ends < MIN_REST:
            return "minimum_rest", previous
        if after and after.starts - window.ends < MIN_REST:
            return "minimum_rest", previous
        return None, previous


@dataclass(frozen=True)
class Requirement:
    shift: str
    grade: str
    per_line: int
    lines: tuple[int, ...]

    @property
    def slots(self):
        return self.per_line * len(self.lines)


def _match_day(work_date, schedule, employees, availability, assigned_counts):
    requirements = []
    by_shift = {}
    for row in schedule:
        shift = SHIFT_NAMES[row["shift"]]
        window = shift_window(work_date, shift)
        lines = tuple(row["lines"])
        by_shift[shift] = {
            "date": work_date.isoformat(), "shift": shift,
            "starts_at": window.starts.isoformat(), "ends_at": window.ends.isoformat(),
            "lines": list(lines), "target_pieces": row["target_pieces"],
            "expected_pieces": row["expected_pieces"], "assignments": [], "exceptions": [],
        }
        requirements.extend(
            Requirement(shift, grade, count, lines)
            for grade, count in LINE_GRADE_MIX.items()
        )
    total = sum(group.slots for group in requirements)
    workers = sorted(employees, key=lambda worker: (
        worker["preferred_shift"] == "Either", -assigned_counts[worker["id"]], worker["id"],
    ))
    # Each slot can choose a unique person or an unfilled column. These weights
    # prioritize coverage, native Jumper slots, and exact grades in that order.
    tie = (total + 1) * (len(workers) + 1)
    jumper_gap = tie * (total + 1)
    vacancy = (jumper_gap + tie) * (total + 1)
    forbidden = vacancy * (total + 2)
    costs = np.full((total, len(workers) + total), forbidden, dtype=np.int64)
    group_data = []
    start = 0
    for group in requirements:
        stop = start + group.slots
        window = shift_window(work_date, group.shift)
        excluded = Counter()
        eligible = {}
        costs[start:stop, len(workers):] = vacancy + (jumper_gap if group.grade == "Jumper" else 0)
        for column, worker in enumerate(workers):
            if worker["grade"] not in (group.grade, "Jumper"):
                continue
            if worker["preferred_shift"] not in (group.shift, "Either"):
                excluded["preferred_shift"] += 1
                continue
            reason, previous = availability.check(worker, window)
            if reason:
                excluded[reason] += 1
                continue
            eligible[column] = previous
            substitution = worker["grade"] != group.grade
            costs[start:stop, column] = (tie if substitution else 0) + column
        group_data.append((group, start, stop, window, eligible, excluded))
        start = stop

    slot_ids, chosen_columns = linear_sum_assignment(costs)
    chosen = dict(zip(slot_ids, chosen_columns))
    occupied = {column for column in chosen_columns if column < len(workers)}
    for group, start, stop, window, eligible, excluded in group_data:
        shift_record = by_shift[group.shift]
        matched = 0
        for slot in range(start, stop):
            column = chosen[slot]
            if column not in eligible:
                continue
            worker = workers[column]
            prior = eligible[column]
            rest_hours = (window.starts - prior.ends).total_seconds() / 3600 if prior else None
            is_substitute = worker["grade"] != group.grade
            shift_record["assignments"].append({
                "employee_id": worker["id"], "full_name": worker["full_name"],
                "employee_grade": worker["grade"], "required_grade": group.grade,
                "line": group.lines[(slot - start) // group.per_line],
                "match": "jumper_substitution" if is_substitute else "exact_grade",
                "previous_shift": prior.shift if prior else None,
                "previous_shift_ended_at": prior.ends.isoformat() if prior else None,
                "rest_hours": rest_hours,
                "explanation": (
                    f"Jumper covers a {group.grade} slot." if is_substitute
                    else f"Employee matches grade {group.grade}."
                ) + " " + (
                    f"{rest_hours:g} hours since the preceding shift." if rest_hours is not None
                    else "No preceding worked or booked shift in the available records."
                ),
            })
            availability.planned[worker["id"]] = window
            assigned_counts[worker["id"]] += 1
            matched += 1
        if matched < group.slots:
            missing = group.slots - matched
            allocated_elsewhere = len(occupied.intersection(eligible)) - matched
            if allocated_elsewhere:
                excluded["assigned_to_other_slots"] = allocated_elsewhere
            shift_record["exceptions"].append({
                "code": "JUMPER_SHORTAGE" if group.grade == "Jumper" else "GRADE_SHORTAGE",
                "grade": group.grade, "required": group.slots, "filled": matched,
                "missing": missing, "eligible_candidates": len(eligible), "excluded_candidates": dict(excluded),
                "explanation": f"{missing} {group.grade} slot(s) could not be staffed within the shift, grade, shift preference and rest rules.",
            })
    return list(by_shift.values())


def allocate_workforce(start_date, daily_schedule, employees, reservations):
    roster = [worker for worker in employees if worker["active"]]
    by_day = defaultdict(list)
    for row in daily_schedule:
        if row["target_pieces"] > 0:
            by_day[row["day"]].append(row)
    result = []
    availability = Availability(reservations)
    assigned_counts = Counter()
    for day, schedule in sorted(by_day.items()):
        work_date = start_date + timedelta(days=day - 1)
        result.extend(_match_day(work_date, schedule, roster, availability, assigned_counts))
    employees_used = set(assigned_counts)
    filled = sum(len(shift["assignments"]) for shift in result)
    missing = sum(row["missing"] for shift in result for row in shift["exceptions"])
    substitutions = sum(
        row["match"] == "jumper_substitution" for shift in result for row in shift["assignments"]
    )
    return {
        "shift_plans": result, "active_roster": len(roster), "unique_employees": len(employees_used),
        "required_slots": filled + missing, "filled_slots": filled, "missing_slots": missing,
        "jumper_substitutions": substitutions, "complete": filled > 0 and missing == 0,
        "policy": factory_policy(),
        "method": (
            "Daily minimum-cost matching maximizes staffed slots across both shifts, protects native Jumper demand, "
            "favors exact grades, and reuses the same eligible crew across days to keep surplus employees free. "
            "Candidates must satisfy grade, shift preference, bookings and minimum rest."
        ),
    }
