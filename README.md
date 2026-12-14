# Smart Apparel planning API

This folder is a standalone inference service. Copy the entire folder to the host. It contains the four fitted models used by the prediction endpoint, aggregate factory reference values, and the code and language templates needed to serve requests.

## Run

Use one Python 3.11 environment. The PowerShell commands below were exercised in a clean Miniconda environment on Windows. From this folder, create the environment once and install the pinned requirements:

```powershell
$condaExe = 'C:\ProgramData\Miniconda3\Scripts\conda.exe'
$envPath = Join-Path $env:USERPROFILE '.conda\envs\smart-apparel-py311'
& $condaExe create --prefix $envPath --override-channels -c conda-forge python=3.11 pip -y
$pythonExe = Join-Path $envPath 'python.exe'
& $pythonExe -m pip install -r .\requirements.txt
& $pythonExe -m uvicorn main:app --host 0.0.0.0 --port 8000
```

For later starts in the same VS Code terminal, run only:

```powershell
$pythonExe = Join-Path $env:USERPROFILE '.conda\envs\smart-apparel-py311\python.exe'
& $pythonExe -m uvicorn main:app --host 0.0.0.0 --port 8000
```

On a Linux host:

```sh
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn main:app --host 0.0.0.0 --port "${PORT:-8000}"
```

Use `GET /health` for readiness and `/docs` for the interactive request form. Model loading completes before the service accepts requests. Set `CORS_ORIGINS` to your hosted frontend origin before startup. Multiple origins can be comma-separated. The default allows the local Vite frontend on port 5173 and this workspace's ngrok frontend host. Update `CORS_ORIGINS` if that tunnel hostname changes; origins must include the scheme and any port.

## Prediction request

Send JSON to `POST /api/predict` or `POST /predict`.

```json
{
  "order_quantity": 10000,
  "handover_days": 10,
  "required_smv_total": 12.5,
  "order_value": 2500000,
  "available_lines": 4,
  "style": "Polo"
}
```

New order assessments use the model's `Normal` priority by default. The order form omits the field. Existing API clients can still send `Low`, `Normal`, or `High`, and saved assessments retain their submitted value.

The React results panel displays the fitted order **acceptance** score and the production capacity decision separately. `n1_analysis` includes the acceptance threshold, the assumed lines and shifts, and any inputs outside the training ranges. Each production allocation exposes `projection` with expected and lower output, shortfall at handover, and projected completion days. Schedule rows report both the assigned target and median forecast. `n2_analysis` contains historical intervention selection and cost estimates.

Start the React application from the `frontend` directory with `npm install` and `npm run dev`. Requests to `/api` use the Vite proxy to port 8000. For a different local backend port, set `API_PROXY_TARGET` before starting Vite. A deployed frontend can use `VITE_API_BASE_URL` at build time or a same-origin reverse proxy for `/api`.

## What-if planner

Send `POST /api/what-if` with an `order` using the prediction fields above and a `constraints` object:

```json
{
  "max_lines": 6,
  "max_shifts": 2,
  "extra_handover_days": 5,
  "grade_slots": {"Jumper": 50, "A+": 40, "A": 40, "B": 30, "C": 10},
  "cost_per_extra_line_shift": 1000,
  "cost_per_extended_day": 500
}
```

The current comparison uses the order's entered lines capped by the constraint values. Alternatives can allocate up to `max_lines`, `max_shifts`, and the allowed extension. Daily grade limits are optional and bound the number of staffed line-shifts through the fixed factory mix. Each plan reports its shift allocation, grade requirements, expected and lower output and shortages, benchmark source, and a generated explanation.

The cost comparison uses the entered LKR rates on additional staffed line-shifts over the full planning horizon and extended days. A missing rate for a cost-bearing change yields a null cost. The ranking favors lower-output capacity fit, then median-only fit, then the least expected shortfall. With both required rates supplied, ties favor lower estimated cost. Remaining ties favor shorter extensions and fewer staffed line-shifts. Allocations use pooled rates and planner-entered capacity. The factory confirms live roster and machine availability.

## Factory validation and cohort explanations

Run the existing fitted models on a chronological holdout CSV:

```powershell
& $pythonExe evaluate.py C:\path\factory_orders.csv --holdout-from 2026-09-01 --output C:\path\validation.json
```

Required columns are `order_id`, `assessed_on` (ISO date), `accepted` (0 or 1), and the seven prediction fields. Use one row per order, with inputs available at assessment time. `required_smv_total` uses decimal minutes. Include `actual_pieces_per_line_shift` when you have observed good pieces per staffed line-shift, averaged for the comparable order window. Leave it blank for unknown output.

The cutoff is inclusive for evaluation. Earlier rows build an alternate explanation reference when available. The report includes acceptance AUC, Brier score, threshold accuracy and reliability bins, production MAE and observed output range coverage, and global attribution summaries overall, by style and by capacity status. It also reports how often the most influential acceptance features match under the two references. Planner effects aggregate the same input changes used in the local Feature Ablation results. Keep any future training or calibration data separate from the final holdout. A real factory planner study requires observed planner decisions and task durations.

## MongoDB roster and Stage 1 onboarding

Install the updated requirements in the same Python environment used by the model service. Copy `.env.example` to `.env` in this backend folder. Replace the URI placeholders locally with the Atlas database username and password. Percent-encode special characters in the credentials. Set `MONGODB_DATABASE` to the shared application database, or use the default `smart_apparel`. Atlas must allow the backend host and the database user must have read and write access for this database. Restart FastAPI after changing the environment.

FastAPI and `test.py` read MongoDB settings from this backend's `.env` regardless of the terminal's working directory. Process environment variables are the fallback for any unset MongoDB settings. Run `python test.py` from this folder to check authentication and database access with the same client settings as FastAPI.

On this workspace's local Windows environment, the backend can start from this directory with `& .\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000`.

1. In **Employees**, add long-term contract workers. Enter their grade, preferred shift, and last worked shift and date when known. Use **Edit** in the roster table to change these inputs.
2. Run an order assessment. In **Stage 1**, enter the order reference and production start date. The dry run creates named assignments from the grade counts predicted for the recommended shifts.
3. **Run dry run** matches the live roster without writing the assessment or reserving staff. **Save and onboard** publishes the order only when model acceptance, capacity and full workforce coverage pass. **Save failed assessment** keeps the failed result in history. The PDF can be downloaded from the dry run or from a saved record.

The planner uses Sri Lanka factory time (UTC+05:30). Day runs 06:00–14:00 and Night runs 22:00–06:00 the following day. It requires 12 hours of rest before or after another booking and checks the latest recorded worked shift. A Night shift date is the date it starts. The planner matches each day's slots jointly by grade and uses Jumpers for gaps while protecting native Jumper slots. It reuses the same eligible crew across days when the shift rules allow, so employees beyond the predicted grade demand stay free. It prints each allocation's grade and rest evidence, and reports unfilled slots in red. Confirming a passing dry run saves the order and reserves its assigned employees. Cancelling an order releases those reservations. Roster edits affect subsequent assessments. Saved reports retain the roster evidence captured at the time of the assessment.

| MongoDB collection | Purpose |
| --- | --- |
| `employees` | Employee identity, grade, last worked shift, preferred shift, availability and edit revision |
| `stage1_assessments` | Passed and failed Stage 1 assessments with order inputs, predictions, XAI and workforce totals |
| `workforce_shifts` | Shift-level named allocations and exceptions linked by `assessment_id`. Only onboarded assessments create reserved shifts. |
| `orders` | Shared order documents keyed by normalized order reference. Stage 1 is passed, Stage 2 is ready, and Stages 3–4 are pending at onboarding. |
| `planning_state` | Revision used to coordinate roster edits, previews and concurrent onboarding |

Read the shared order queue through `GET /api/orders`, a specific order through `GET /api/orders/{order_reference}`, and the linked report through `GET /api/stage-one/assessments/{assessment_id}` or its `/report` PDF endpoint. Collection reads use the same database. Employee edits and onboarding use MongoDB transactions, which Atlas supports. The printed signature section is for physical approval. The order records keep physical approval pending.

On Windows, PDFs use Nirmala UI when present. On another host, set `SMART_APPAREL_PDF_FONT` to an installed TrueType font with the scripts used in employee names.

## How to read and reproduce an explanation

| Response section | Calculation and interpretation |
| --- | --- |
| `xai.predicted_probability` | Captum `IntegratedGradients` follows a straight path from the packaged reference order's engineered features to the submitted order's engineered features. The differentiable calculation uses the fitted logistic coefficients, intercept and scaler values from the packaged pipeline. Each engineered feature has a signed contribution in percentage points; the contributions reconstruct the probability difference. The section reports reference and submitted probabilities, convergence delta in log-odds, probability reconstruction error, and the largest positive and negative contributions. |
| `one_input_contrasts` and `counterfactual_search` inside the probability explanation | Raw-input contrasts are separate from the additive Integrated Gradients contributions. Each contrast replaces one submitted input with its reference value, rebuilds linked features such as workload coverage and unit value, then scores the real fitted model. Contrasts can overlap. The established boundary search still tests integer line/day combinations inside fitted ranges, recomputes every engineered feature, and returns the nearest modeled decision switch under its existing constraints. |
| `xai.recommended_lines` | Captum `FeatureAblation` changes each raw order input to its packaged reference value one at a time and reruns the actual capacity planner. `target_effects` reports the original and recalculated active-line and line-shift outputs, plus the signed difference for each raw input. Capacity-rate evidence and the planner's buffered/median/shortage decision are included. |
| `xai.shift_plan` | The same one-input planner replay explains shifts per day and the number of lines allocated to Shift 1 and Shift 2. An inactive shift is explicitly reported with zero staffed lines. Because shift counts and allocations are separate targets, the explanation can show a changed split even when the number of operating shifts stays the same. |
| `xai.grade_combination` | The section explains each daily grade total with one-input planner replays. The fixed 5 Jumper, 4 A+, 4 A, 3 B and 1 C mix per staffed line-shift is factory policy; multiplying that mix by the selected line-shifts gives the grade totals. |

Every XAI section reports its Captum algorithm, version and reference inputs. The top-level `explanation` list remains populated for the current frontend. The reference order uses medians for numeric fields and modes for style and priority among orders within the factory's shift limit. It is a constructed comparison order. Path attributions describe a specific mathematical path and the fitted model's behavior. Raw-input replays show model or planner changes after dependent features are rebuilt; neither calculation establishes a causal effect or proves real-world prediction accuracy.

For a capacity input outside the fitted feature ranges, the service uses the style's historical benchmark. It trims the outer 5% at each end of normalized standard minutes before storing the 10th, 50th and 90th percentiles. Styles with fewer than 30 usable orders use the pooled benchmark. The response identifies the source. Output bands summarize residuals or historical variation and carry no guaranteed coverage for a new order.

The supplied artifacts and reference values originate from generated sample records. Research evaluation on actual factory orders should assess acceptance calibration and check output bands and staffing recommendations against observed production. The service returns grade requirements from policy and aggregate output estimates. The training target and available records do not establish the productivity of alternative grade proportions.

## Runtime files

- `main.py` defines the FastAPI routes and startup. `schemas.py` defines request validation. The schedule horizon is limited to 3,660 days because the response materializes each day.
- `service.py` loads artifacts and assembles the response. `features.py`, `capacity.py` and `interventions.py` implement the existing inference and planning logic.
- `artifacts/` contains the acceptance classifier, capacity regressor, intervention classifier, cost regressor, and `reference.json`. That JSON contains aggregate benchmarks, scenario medians, reference-order inputs, and validation metrics.
- `xai/probability.py`, `xai/capacity.py` and `xai/planning.py` compute explanation evidence. `xai/sentences.json` maps observed branches and effects to user-facing sentences. Identical inputs produce reproducible explanations.
