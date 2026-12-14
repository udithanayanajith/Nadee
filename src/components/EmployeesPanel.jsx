import { useCallback, useEffect, useMemo, useState } from "react";
import { addEmployee, editEmployee, listEmployees } from "../services/api";

export const grades = ["Jumper", "A+", "A", "B", "C"];
const shifts = ["Day", "Night"];
const blank = { full_name: "", grade: "Jumper", lastDate: "", lastShift: "", preferred_shift: "Either", active: true };
const columns = ["Full name", "Grade", "Last worked shift", "Preferred shift", "Available"];
const emptyFilters = { search: "", grade: "", lastShift: "", preferredShift: "", status: "" };
const rosterSelectFilters = [
  { key: "grade", label: "Grade", all: "All grades", options: grades },
  { key: "lastShift", label: "Last worked shift", all: "All shifts", options: [...shifts, "Unrecorded"] },
  { key: "preferredShift", label: "Preferred shift", all: "All shifts", options: ["Either", ...shifts] },
  { key: "status", label: "Availability", all: "All statuses", options: ["Active", "Inactive"] },
];
const pageSize = 10;

function toForm(employee) {
  return {
    ...employee,
    lastDate: employee.last_shift?.date || "",
    lastShift: employee.last_shift?.shift || "",
  };
}

function toData(form) {
  return {
    full_name: form.full_name,
    grade: form.grade,
    last_shift: form.lastShift ? { date: form.lastDate, shift: form.lastShift } : null,
    preferred_shift: form.preferred_shift,
    active: form.active,
  };
}

export default function EmployeesPanel() {
  const [employees, setEmployees] = useState([]);
  const [form, setForm] = useState(blank);
  const [draft, setDraft] = useState(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [filters, setFilters] = useState(emptyFilters);
  const [page, setPage] = useState(0);

  const matches = useMemo(() => {
    const query = filters.search.trim().toLowerCase();
    return employees.filter((employee) =>
      (!query || employee.full_name.toLowerCase().includes(query))
      && (!filters.grade || employee.grade === filters.grade)
      && (!filters.lastShift || (employee.last_shift?.shift || "Unrecorded") === filters.lastShift)
      && (!filters.preferredShift || employee.preferred_shift === filters.preferredShift)
      && (!filters.status || employee.active === (filters.status === "Active"))
    );
  }, [employees, filters]);
  const pageCount = Math.max(1, Math.ceil(matches.length / pageSize));
  const currentPage = Math.min(page, pageCount - 1);
  const start = currentPage * pageSize;
  const visibleEmployees = matches.slice(start, start + pageSize);
  const changingRosterViewDisabled = busy || draft !== null;

  useEffect(() => { setPage((value) => Math.min(value, pageCount - 1)); }, [pageCount]);

  function setFilter(name, value) {
    setFilters((current) => ({ ...current, [name]: value }));
    setPage(0);
  }

  function clearFilters() {
    setFilters(emptyFilters);
    setPage(0);
  }

  const reload = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const result = await listEmployees();
      setEmployees(result.items);
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => { reload(); }, [reload]);

  async function save(event, updateExisting) {
    event.preventDefault();
    const values = updateExisting ? draft : form;
    setError("");
    setNotice("");
    setBusy(true);
    try {
      const data = toData(values);
      const updated = updateExisting ? await editEmployee(draft.id, { ...data, revision: draft.revision }) : await addEmployee(data);
      setEmployees((current) => [
        ...current.filter((employee) => employee.id !== updated.id), updated,
      ].sort((a, b) => a.full_name.localeCompare(b.full_name)));
      if (updateExisting) setDraft(null);
      else setForm(blank);
      setNotice(updated.full_name + " saved.");
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="workflow-stack">
      <section className="card">
        <div className="section-heading"><div><h1>Employee roster</h1></div></div>
        <p className="section-description">Add long-term contract employees and record the last shift each person worked.</p>
        <form onSubmit={(event) => save(event, false)}>
          <fieldset className="workflow-fields" disabled={busy || loading}>
            <div className="employee-form-grid">
              {employeeFields(form, setForm, "new").map((field, index) => (
                <div className="field employee-input" key={columns[index]}>
                  <label htmlFor={"new-employee-" + index}>{columns[index]}</label>{field}
                </div>
              ))}
            </div>
            <button className="primary-button" type="submit">Add employee</button>
          </fieldset>
        </form>
      </section>
      <section className="card">
        <div className="section-heading">
          <div><h2>Current roster</h2><p className="section-description">Changes apply to the next workforce dry run.</p></div>
          <button className="secondary-button" type="button" disabled={busy || loading} onClick={() => { setDraft(null); reload(); }}>Refresh</button>
        </div>
        {/* {notice && <p className="note" role="status">{notice}</p>} */}
        {error && <p className="alert error" role="alert">{error}</p>}
        {loading ? <p role="status">Loading employees…</p> : employees.length > 0 ? (
          <>
            <fieldset className="roster-filters" aria-label="Filter employees" disabled={changingRosterViewDisabled}>
              <div className="field">
                <label htmlFor="roster-search">Search employees</label>
                <input id="roster-search" type="search" placeholder="Employee name" value={filters.search}
                  onChange={(event) => setFilter("search", event.target.value)} />
              </div>
              {rosterSelectFilters.map(({ key, label, all, options }) => (
                <div className="field" key={key}>
                  <label htmlFor={"roster-" + key}>{label}</label>
                  <select id={"roster-" + key} value={filters[key]} onChange={(event) => setFilter(key, event.target.value)}>
                    <option value="">{all}</option>
                    {options.map((option) => <option key={option}>{option}</option>)}
                  </select>
                </div>
              ))}
              <button className="secondary-button roster-clear-filters" type="button" onClick={clearFilters}>Clear filters</button>
            </fieldset>
            {visibleEmployees.length ? (
              <>
                <form onSubmit={(event) => save(event, true)}>
                  <fieldset className="workflow-fields" disabled={busy}>
                    <div className="table-wrap roster-table">
                      <table>
                        <thead><tr>{columns.map((label) => <th key={label}>{label}</th>)}<th>Actions</th></tr></thead>
                        <tbody>{visibleEmployees.map((employee) => draft?.id === employee.id ? (
                          <tr key={employee.id}>
                            {employeeFields(draft, setDraft, "edit").map((field, index) => <td key={columns[index]}>{field}</td>)}
                            <td><div className="workflow-actions">
                              <button className="secondary-button" type="submit">Save</button>
                              <button className="secondary-button" type="button" onClick={() => setDraft(null)}>Cancel</button>
                            </div></td>
                          </tr>
                        ) : (
                          <tr key={employee.id}>
                            <td><strong>{employee.full_name}</strong></td>
                            <td>{employee.grade}</td>
                            <td>{employee.last_shift ? employee.last_shift.date + " · " + employee.last_shift.shift : "Unrecorded"}</td>
                            <td>{employee.preferred_shift}</td><td>{employee.active ? "Active" : "Inactive"}</td>
                            <td><button type="button" className="secondary-button" onClick={() => { setDraft(toForm(employee)); setError(""); }}>Edit</button></td>
                          </tr>
                        ))}</tbody>
                      </table>
                    </div>
                  </fieldset>
                </form>
                <div className="roster-footer">
                  <p role="status">Showing {start + 1}–{start + visibleEmployees.length} of {matches.length} employees</p>
                  <nav className="schedule-pagination roster-pagination" aria-label="Employee roster pagination">
                    <button className="secondary-button" type="button" disabled={changingRosterViewDisabled || currentPage === 0}
                      onClick={() => setPage(currentPage - 1)}>Previous</button>
                    <span>Page {currentPage + 1} of {pageCount}</span>
                    <button className="secondary-button" type="button" disabled={changingRosterViewDisabled || currentPage + 1 >= pageCount}
                      onClick={() => setPage(currentPage + 1)}>Next</button>
                  </nav>
                </div>
              </>
            ) : <p className="note" role="status">No employees match these filters.</p>}
          </>
        ) : !error && <p className="note">The roster is empty. Add employees to generate named allocations.</p>}
      </section>
    </div>
  );
}

function employeeFields(form, setForm, prefix) {
  const label = (index) => ({ "aria-label": columns[index], id: prefix + "-employee-" + index });
  function field(name) {
    return { value: form[name], onChange: (event) => setForm({ ...form, [name]: event.target.value }) };
  }
  return [
    <input {...label(0)} {...field("full_name")} required maxLength={120} />,
    <select {...label(1)} {...field("grade")}>{grades.map((grade) => <option key={grade}>{grade}</option>)}</select>,
    <div className="shift-fields">
      <select {...label(2)} {...field("lastShift")}>
        <option value="">Unrecorded</option>{shifts.map((shift) => <option key={shift}>{shift}</option>)}
      </select>
      {form.lastShift && <input type="date" required aria-label="Last worked shift date" {...field("lastDate")} />}
    </div>,
    <select {...label(3)} {...field("preferred_shift")}>{["Either", ...shifts].map((shift) => <option key={shift}>{shift}</option>)}</select>,
    <label className="employee-active"><input {...label(4)} type="checkbox" checked={form.active}
      onChange={(event) => setForm({ ...form, active: event.target.checked })} /> Active</label>,
  ];
}
