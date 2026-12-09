const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/+$/, "");

export function predictOrder(payload) {
  return json("/api/predict", "POST", payload);
}

export const listEmployees = () => json("/api/employees");
export const addEmployee = (data) => json("/api/employees", "POST", data);
export const editEmployee = (id, data) => json("/api/employees/" + encodeURIComponent(id), "PUT", data);
export const previewStageOne = (data) => json("/api/stage-one/preview", "POST", data);
export const saveStageOne = (data) => json("/api/stage-one/assessments", "POST", data);
export const listAssessments = (pageSize, offset) => json("/api/stage-one/assessments?limit=" + pageSize + "&offset=" + offset);
export const listOrders = (pageSize, offset) => json("/api/orders?limit=" + pageSize + "&offset=" + offset);
export const getAssessment = (id) => json("/api/stage-one/assessments/" + encodeURIComponent(id));
export const cancelOrder = (reference) => json("/api/orders/" + encodeURIComponent(reference) + "/cancel", "POST");

export async function downloadStageOnePdf(report) {
  const path = report.id
    ? "/api/stage-one/assessments/" + encodeURIComponent(report.id) + "/report"
    : "/api/stage-one/preview/report";
  const response = await request(path, report.id ? "GET" : "POST", report.id ? undefined : {
    assessment: report.input,
    roster_revision: report.roster_revision,
  }, "application/pdf");
  if (!response.headers.get("Content-Type")?.includes("application/pdf")) {
    throw new Error("The planning service did not return a PDF.");
  }
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = "Stage-1-" + report.input.order_reference + (report.id ? "" : "-dry-run") + ".pdf";
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export async function downloadWorkforceExcel(report) {
  const path = report.id
    ? "/api/stage-one/assessments/" + encodeURIComponent(report.id) + "/workforce.xlsx"
    : "/api/stage-one/preview/workforce.xlsx";
  const response = await request(path, report.id ? "GET" : "POST", report.id ? undefined : {
    assessment: report.input,
    roster_revision: report.roster_revision,
  }, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet");
  if (!response.headers.get("Content-Type")?.includes("spreadsheetml.sheet")) {
    throw new Error("The planning service did not return an Excel workbook.");
  }
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = "Workforce-Allocation-" + report.input.order_reference + (report.id ? "" : "-preview") + ".xlsx";
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function json(path, method = "GET", payload) {
  const response = await request(path, method, payload);
  const data = await response.json().catch(() => null);
  if (!data || typeof data !== "object") {
    throw new Error("The planning service returned an invalid response. Check the API URL.");
  }
  return data;
}

async function request(path, method, payload, accept = "application/json") {
  let response;
  const headers = { Accept: accept };
  if (payload !== undefined) headers["Content-Type"] = "application/json";
  try {
    response = await fetch(API_BASE_URL + path, {
      method,
      headers,
      body: payload === undefined ? undefined : JSON.stringify(payload),
    });
  } catch {
    throw new Error("Cannot reach the planning service. Check the FastAPI server and API URL.");
  }

  if (!response.ok) {
    const data = await response.json().catch(() => null);
    const validationMessages = Array.isArray(data?.detail)
      ? data.detail.map((item) => {
          const field = item.field || (Array.isArray(item.loc) ? item.loc.at(-1) : null);
          const message = item.message || item.msg || "Invalid value";
          return (field ? String(field) + ": " : "") + message;
        })
      : [];
    const message = validationMessages.length
      ? validationMessages.join("; ")
      : typeof data?.detail === "string"
        ? data.detail
        : response.status >= 500
          ? "The planning service returned " + response.status + ". Check the FastAPI terminal log."
          : data?.error || "The planning service returned an error.";
    const error = new Error(message);
    error.status = response.status;
    throw error;
  }
  return response;
}
