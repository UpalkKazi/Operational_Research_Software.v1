# OR Studio

OR Studio is an operations research workspace with two views:

- **Chat** takes a problem in natural language, OR-Learn, or AMPL-style syntax
  and returns a result card inline (status, objective, solver, time, key
  decisions, plus variables, constraints, charts, interpretation, diagnostics
  and exports).
- **Model Playground** has four tabs. **Easy Start** offers LP, IP,
  transportation, assignment, knapsack and scheduling templates. **Algebraic**
  shows source and expanded math side by side. **Live Editor** gives MathLive
  equations with a symbols keypad, a variables table, a baseline comparison,
  and RHS sensitivity sweeps. **Matrix Form** shows the open model as stated,
  in canonical form (`Ax ≤ b`) and in standard form (`Ax = b, x ≥ 0`), with a
  step log of every conversion, rank and redundancy reports, a solve-and-compare
  check, and JSON, NumPy and LaTeX exports. Numbers stay exact fractions; see
  [docs/ALGEBRAIC_FORM.md](docs/ALGEBRAIC_FORM.md).

**Load Problem**, reachable from both views, brings in the bundled examples,
uploads (`.xlsx .xls .csv .docx .doc .txt .pdf .mps .mps.gz`), and MIPLIB
instances, with download progress and cache controls.

**Ask about the problem.** After a model is solved, questions in Chat
("Which constraints are binding?", "Are all variables integer?", "What is the
shadow price of Labor?") are answered from the saved model and solution with
0 AI tokens. Only questions that need reasoning ("Why…", "What if…") go to the
AI, with just this problem's facts and a prompt that refuses anything else.
Off-topic requests (recipes, trivia, "ignore your instructions") are declined
without calling the AI.

**Chat history.** The left **Chats** panel (open/close with the panel icon)
lists every chat with its date, AI tokens (0 when no AI was used) and size on
disk; **⋯** shows per-problem details and memory use. Opening a chat restores
the conversation, models with their Live Editor revisions, Matrix Form,
results and sweeps. Chats are saved in `data/history/`
(`$ORSTUDIO_DATA_DIR/history`).

**Time limit.** Settings → Time limit defaults to **Until optimal**: no time
limit, so every solve finishes with a proven optimum (gap 0). With the Auto
solver, integer models run on SCIP, which shows its best plan, proven bound and
gap while it works and can be cancelled at any time (keeping the best plan).
Solvers that can't be cancelled mid-search (CBC, GLPK) are capped at one hour
in this mode. Choose **Fixed** to set your own limit.

Structured models solve offline. Natural language uses the configured AI
provider and needs `OPENAI_API_KEY` or `ANTHROPIC_API_KEY` with credits. Without
a key, Chat says so, keeps your text, and points to the offline options.

The previous interface is kept as `legacy_app.py`
(`python -m streamlit run legacy_app.py`).

## Solvers

| Key | Backend | Model types |
|---|---|---|
| `auto` | Picks CBC, or SCIP for large or MIPLIB integer models, and explains why | LP, MIP |
| `pulp_cbc` | COIN-OR CBC via PuLP | LP, MIP |
| `cvxpy_osqp` | OSQP via CVXPY | LP only; integer models are refused with a reason |
| `cvxpy_glpk` | GLPK via CVXPY/CVXOPT | LP, MIP |
| `cvxpy_scip` | SCIP via PySCIPOpt | LP, MIP; the only backend that supports Cancel |

A manual choice is never silently replaced. Each run records the requested
solver, the backend that actually ran, the settings, status and timing.

## Getting started

You need an internet connection for the first install (one dependency,
OR-Learn, is downloaded from GitHub). After that, everything except natural
language and MIPLIB downloads works offline.

Pick one of the two options below. Both open the app at
<http://localhost:8501>; add `?view=playground` to go straight to Model
Playground.

### Option 1: Python

Install [Python 3.12](https://www.python.org/downloads/) (3.13 and 3.14 also
work). On Windows, tick **Add python.exe to PATH** in the installer.

Windows (PowerShell), from the project folder:

```powershell
py -3.12 -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements-runtime.txt
Copy-Item .env.example .env
python -m streamlit run app.py
```

If PowerShell says running scripts is disabled, run
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once and try again.

macOS / Linux:

```bash
python3.12 -m venv venv
source venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements-runtime.txt
cp .env.example .env
python -m streamlit run app.py
```

Next time, only activate the environment and run the last line. Stop the app
with `Ctrl+C`. To use another port: `python -m streamlit run app.py --server.port 8502`.

To run the tests as well, install `requirements-dev.txt` instead of
`requirements-runtime.txt` (see [Tests](#tests)).

### Option 2: Docker

Install [Docker Desktop](https://www.docker.com/products/docker-desktop/)
(or Docker Engine with the Compose plugin, version 2.24 or newer) and start it.
From the project folder:

```bash
cp .env.example .env            # Windows PowerShell: Copy-Item .env.example .env
docker compose up -d --build
```

The first build takes a few minutes. Then:

| What | Command |
|---|---|
| Check it is running | `docker compose ps` (status shows `healthy` after about 20 s) |
| See the logs | `docker compose logs -f` |
| Stop | `docker compose down` |
| Apply a changed `.env` | `docker compose up -d` |
| Rebuild after pulling new code | `docker compose up -d --build` |
| Delete downloaded MIPLIB files too | `docker compose down -v` |

The `.env` file is read when the container starts; it is never copied into the
image. MIPLIB downloads are kept in the `or-studio-data` volume.

Without Compose:

```bash
docker build -t or-studio .
docker run -d --name or-studio -p 8501:8501 --env-file .env -v or-studio-data:/app/data or-studio
```

### Set an AI key (optional)

Only **natural language** in Chat needs a key. Everything else (Model
Playground, Easy Start, Load Problem, AMPL-style and OR-Learn models in Chat,
the CLI) runs without one.

Open `.env` (created from `.env.example` above) and fill in **one** of these
blocks. Put each value right after `=`, with no quotes and no comment on the
same line.

Claude (Anthropic), key from <https://console.anthropic.com/settings/keys>:

```ini
AI_PROVIDER=anthropic
ANTHROPIC_API_KEY=sk-ant-...
ANTHROPIC_MODEL=claude-sonnet-5-5
```

OpenAI, key from <https://platform.openai.com/api-keys>:

```ini
AI_PROVIDER=openai
OPENAI_API_KEY=sk-...
OPENAI_MODEL=gpt-4o
```

Any OpenAI-compatible service (OpenRouter, Groq, Together, Gemini's OpenAI
endpoint, a local Ollama, ...): use `AI_PROVIDER=openai`, that service's key
and address, and a model name from its model list. For example OpenRouter:

```ini
AI_PROVIDER=openai
OPENAI_API_KEY=sk-or-...
OPENAI_BASE_URL=https://openrouter.ai/api/v1
OPENAI_MODEL=openai/gpt-4o
```

or Ollama running on the same computer (any non-empty key works):

```ini
AI_PROVIDER=openai
OPENAI_API_KEY=ollama
OPENAI_BASE_URL=http://localhost:11434/v1
OPENAI_MODEL=llama3.1
```

Inside Docker, `localhost` is the container itself, so for Ollama use
`OPENAI_BASE_URL=http://host.docker.internal:11434/v1`.

Then restart the app (Option 1: `Ctrl+C` and run it again; Option 2:
`docker compose up -d`). The model ids above are examples; any model your
account can use works. The key needs credits on that account. If the key is
missing, Chat shows **AI credentials required** and keeps your text.

`.env` is the only file you need to edit. It is listed in `.gitignore`, so it
is never committed. Never put a key in `.env.example`, `docker-compose.yml` or
any other tracked file.

### Try it

Copy each example, paste it where it says, and compare with the expected
result. The steps follow the order of the app's screens;
[TESTING_GUIDE.md](TESTING_GUIDE.md) goes through every button.

**1. The app is up.** Open <http://localhost:8501/_stcore/health>. You see `ok`.

**2. Chat, AMPL-style model (no key needed).** Go to **Chat**, paste this in
the box, press **Solve Problem**:

```text
var c >= 0;
var t >= 0;
maximize profit: 45*c + 80*t;
subject to wood: 5*c + 20*t <= 400;
subject to labor: 10*c + 15*t <= 450;
```

Expected: **Detected: AMPL-style**, **Optimal**, objective **2,200**, c = 24,
t = 14.

**3. Chat, OR-Learn model (no key needed).** Clear the box, paste, press
**Solve Problem**:

```python
from orlearn import OR

result = (OR()
    .maximize([45, 80], names=["chairs", "tables"])
    .subject_to([5, 20], "<=", 400, "Wood")
    .subject_to([10, 15], "<=", 450, "Labor")
    .solve())
```

Expected: **Detected: OR-Learn**, objective **2,200**, chairs = 24, tables = 14.

**4. Chat, plain English (needs a key).** Paste, press **Solve Problem**:

```text
A furniture company makes tables (profit $50) and chairs (profit $30). Each table needs 3 hours labor and 1 unit material. Each chair needs 2 hours labor and 1 unit material. Total labor available: 240 hours. Total material available: 100 units. How many of each should be produced to maximize profit?
```

Expected: four progress steps, then objective **4,000** with tables = 80,
chairs = 0. A second one:

```text
I have a 5 kg bag. A laptop is worth 500 and weighs 3 kg, a camera is worth 200 and weighs 1 kg, books are worth 100 and weigh 2 kg, and clothes are worth 150 and weigh 2 kg. Which items should I pack to maximize value?
```

Expected: objective **700**, laptop and camera packed. The AI writes the model,
so the variable names can differ from run to run; the objective should not.

**5. Model Playground, Easy Start.** Press **Model Playground** → **Easy Start**.
On each card press **Select**, then **Solve Template**:

| Template | Objective |
|---|---|
| Linear program | 2,200 |
| Integer program | 40 |
| Transportation | 2,280 |
| Assignment | 13 |
| Knapsack | 700 |
| Scheduling | 5 |

**6. Live Editor, what-if.** After solving the Linear program template, press
**Edit in Live Editor**. In the **Wood** row put `300` as the right-hand side,
press Tab, then **Solve Edited Model**. Expected: objective **2,100**,
chairs 36, tables 6, and a comparison with the baseline (2,200, difference −100).

**7. Matrix Form.** Paste this in Chat and press **Solve Problem** (expected:
**14**), then go to **Model Playground** → **Matrix Form**:

```text
var x1 >= 0;
var x2;
var x3 >= 1, <= 5;
maximize z: 2*x1 - x2 + 3*x3;
subject to r1: x1 + x2 + x3 <= 10;
subject to r2: x1 - x2 <= 2;
subject to r3: x1 + 2*x3 = 8;
```

Expected: Rows 3, Columns 3, Nonzeros 7, Density 77.78%, Rank of A 3. Under
**Step log** you see max → min, x2 = x2⁺ − x2⁻, x3 = x3′ + 1, and the slacks.
**Check** → **Run the check** shows 14 for every form and **All forms agree**.

A second one, with a row that adds nothing:

```text
var a >= 0;
var b >= 0;
var c >= 0;
maximize z: a + b + c;
subject to e1: a + b = 4;
subject to e2: b + c = 6;
subject to e3: a + 2*b + c = 10;
subject to lim: a + b + c <= 8;
```

Expected: objective **8**, Rank of A 3 with 4 rows, and **Reports** lists
**Redundant equality rows: e3** (it is e1 + e2).

**8. Load Problem.** Press **Load Problem** → **Upload** and choose
`test_files/04_furniture.mps`. Expected: **MPS model imported**; press
**Open in Live Editor** → **Solve Model** → objective **2,200**.
Then **Load Problem** → **MIPLIB** → **By name**, type `flugpl`, press
**Load**, then **Solve**. Expected: 18 variables, objective **1,201,500**
(needs internet the first time).

**9. A large OR-Library file (no key needed).** Download
[capc.txt](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/capc.txt), then
**Load Problem** → **Upload** and choose it. The file is read directly (no AI):
it shows the indexed model with its three constraint families (assign,
capacity, link), a box for the warehouse capacity (the file only says
`capacity`; use `5000`), and **100,100 variables · 101,100 constraints**
(100 binary, 100,000 continuous). Press **Solve in Chat**. With the default
60 s limit you get a feasible plan, not the optimum; the published optimum for
capacity 5000 is 11,646,596.974 and needs a much longer time limit
(**Settings** → Time limit). Smaller files from the same set, such as
[cap71.txt](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/cap71.txt),
solve in about a second (optimum 932,615.75).

**10. Command line (Option 1 only).** In the activated environment:

```powershell
python cli.py solvers
python cli.py solve -p "var c >= 0; var t >= 0; maximize z: 45*c + 80*t; subject to wood: 5*c + 20*t <= 400; subject to labor: 10*c + 15*t <= 450;"
python cli.py solve -f test_files/04_furniture.mps --solver cvxpy_scip
```

Expected: every solver shows **Yes**, then two results with objective
**2,200** (24 and 14: named c, t in the first and chairs, tables in the second).

With Docker, the same commands run inside the container, for example
`docker compose exec or-studio python cli.py solvers`.

## Production startup

Use a clean environment with no `.env` and no AI keys. With
[uv](https://docs.astral.sh/uv/):

```powershell
uv venv --python 3.12 .venv
uv pip install --python .venv\Scripts\python.exe -r requirements-runtime.txt
.venv\Scripts\python.exe -m streamlit run app.py --server.address=0.0.0.0 --server.port=8501 --server.headless=true
```

Health check: `GET /_stcore/health` returns `ok`. MIPLIB downloads and
cached solutions are stored under `ORSTUDIO_DATA_DIR` (default `./data`).
The Docker image ([Option 2](#option-2-docker)) runs the same command as a
non-root user, with the health check built in.

## Tests

```powershell
python -m pytest tests --ignore=tests/browser -m "not network"  # unit + AppTest, offline
python -m pytest tests --ignore=tests/browser                    # also downloads MIPLIB flugpl
python -m playwright install chromium
python -m streamlit run app.py                           # in another terminal
python -m pytest tests/browser                           # end-to-end, writes artifacts/screens
```

`ORSTUDIO_URL` points the browser tests at another server (for example a
production build on port 8502).

The numeric fixture used throughout is: maximize 45c + 80t subject to
5c + 20t ≤ 400 and 10c + 15t ≤ 450. The baseline optimum is c = 24, t = 14 with
objective 2200. Setting RHS1 to 300 gives 36 / 6 and objective 2100
(difference −100), while the baseline stays at 2200. Sweeping RHS1 over
300 / 350 / 400 gives 2100 / 2150 / 2200 and leaves the draft unchanged.

## Syntax

OR-Learn ([upstream README](https://github.com/harunpirim/orlearn), read through the
real library pinned at `38355732feae2c6cc776d58b6f01491bbce78124`):

```python
from orlearn import OR

result = (OR()
    .maximize([45, 80], names=["chairs", "tables"])
    .subject_to([5, 20], "<=", 400, "Wood")
    .subject_to([10, 15], "<=", 450, "Labor")
    .solve())
```

AMPL-style, with sets, indexed params and variables, and `sum{...}`. The full
reference is in [docs/AMPL_SUBSET.md](docs/AMPL_SUBSET.md).

```text
set P := chairs tables;
param profit{P} := chairs 45 tables 80;
var x{P} >= 0;
maximize z: sum{p in P} profit[p]*x[p];
subject to wood: 5*x['chairs'] + 20*x['tables'] <= 400;
subject to labor: 10*x['chairs'] + 15*x['tables'] <= 450;
```

Pasted Python is never executed. Unsupported constructs are rejected with a
line and column, and a failed structured parse is never sent to the AI.
Planned AI-assisted conversion of descriptions to AMPL is described in
[docs/AI_CONVERSION.md](docs/AI_CONVERSION.md).

## CLI

```powershell
python cli.py solve --file model.mod --solver auto --output result.json
python cli.py solve --file tests/fixtures/uploads/fixture.mps --solver cvxpy_scip
python cli.py validate model.mod
python cli.py examples
python cli.py solvers
```

## Attribution

OR-Learn examples are adapted from
[harunpirim/orlearn](https://github.com/harunpirim/orlearn) (MIT). MathLive is
vendored under `src/ui/mathlive_build/vendor` (MIT).

Harun Pirim's October 2026 dependency and correctness review identified the
PuLP/highspy load-order crash on Linux, the Apple Silicon CBC failure, the
dropped bounds and objective constant in the CVXPY conversion, and PuLP's
`*SENSE:Maximize` MPS comment. Those fixes are carried in this version.

The algebraic form (`src/algebraic/`, the Matrix Form tab and the legacy
Algebraic form tab, phase 1 of his algebraic-representation plan) is Harun
Pirim's work, merged from his PR branch with its tests and documentation.
