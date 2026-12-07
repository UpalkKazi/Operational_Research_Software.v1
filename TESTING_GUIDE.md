# OR Studio — what to press, what to type, what you see

Open PowerShell in the project folder and start the app:

```
.\venv\Scripts\python.exe -m streamlit run app.py --server.port 8501
```

Open http://localhost:8501

Reload the page (F5) whenever a step says **reload**. That starts a new, empty chat; earlier chats stay in the **Chats** panel on the left (section 23).

---

## 1. Header

You see: blue **OR** square, **OR Studio**, switch **Chat | Model Playground**, **No model loaded**, **Settings**, **Help**.

Press: **Model Playground**
You see: address `/?view=playground`

Press: **Chat**
You see: address `/?view=chat`

---

## 2. Settings and Help

Press: **Settings**
You see:
- Default solver dropdown (Auto, CBC, OSQP, GLPK, SCIP)
- Time limit: **Until optimal** selected, with the note "No time limit: every solve runs until the solver proves the plan optimal (gap 0)…"
- Installed solvers table: CBC, OSQP, GLPK, SCIP all **Available**

Press: **Fixed**
You see: a Seconds box = `60`
Put: `30`
Close the panel. Press **Settings** again.
You see: still **Fixed**, `30`

Press: **Until optimal**
Close the panel.

Press: **Help**
You see: Formats, keyboard shortcuts, OR-Learn `0.1.0` commit `38355732`

Press: **Esc**
You see: panel closed

---

## 3. Empty Chat

You see: **What would you like to optimize?**
You see buttons: **Try a template**, **Load Problem**, **OR-Learn example**
You see the box at the bottom and the blue **Solve Problem** button.

Press: **Solve Problem** (box empty)
You see: **Type a problem or load one first.**

Press: **Try a template**
You see: Model Playground, Easy Start

Press: **Chat**

---

## 4. Solve the furniture model (OR-Learn)

Press: **OR-Learn example**
You see: code starting `from orlearn import OR`
You see: **Detected: OR-Learn**

Press: **Solve Problem**
You see:
- **Optimal**
- Objective **2,200**
- Solver **CBC**
- chairs = **24**
- tables = **14**

Press each expander on that card:

**Variables (2)** → chairs 24, tables 14

**Constraints (2)** → Wood and Labor, slack 0, binding True

**Charts** → two bar charts at 100%

**Interpretation** → bullets, “Generated offline…”

**Diagnostics** → OR-Learn cross-check **solve() → 2,200**

**Exports** → press each download:
- Result (JSON) → `"objective": 2200`
- Variables (CSV) → chairs 24, tables 14
- Constraints (CSV) → Wood, Labor
- Model (AMPL-style) → `.mod` file
- Model (LP format) → starts with `Maximize`

---

## 5. Load Problem → Examples (use each one in Chat)

Press: **Load Problem**
You see tabs: **Examples**, **Upload**, **MIPLIB**

For each row: press the category, press the title, press **Use in Chat**.

| Press category | Press this title | You see |
|---|---|---|
| Linear Programming | Quick start (OR-Learn README) | Optimal **9**, x1=1, x2=3 |
| Linear Programming | Production planning with sets · AMPL-style | Optimal **2,200**, make[chairs]=24, make[tables]=14 |
| Linear Programming | Diet blend · AMPL-style | Optimal **6.84**, oats≈6.667, soy≈5.333 |
| Knapsack | 0-1 knapsack (OR-Learn README) | Optimal **220** |
| Knapsack | Pack a 5 kg bag · AMPL-style | Optimal **700**, Laptop and Camera |
| Transportation | Transportation (OR-Learn README) | Optimal **4,000** |
| Transportation | Warehouses to stores · AMPL-style | Optimal **2,280** |
| Assignment | Workers to tasks (OR-Learn README) | Optimal **13** |
| Assignment | Workers to tasks · AMPL-style | Optimal **13** |
| Scheduling | Shortest route (OR-Learn README, network) | Value **10**, path A → C → B → D → E, no Open in Playground |
| Integer Programming | Integer purchase plan · AMPL-style | Optimal **40**, large=5, small=0 |
| Scheduling | Jobs on machines (makespan) · AMPL-style | Optimal **5** |

Press: **Load Problem** → Knapsack → **Pack a 5 kg bag · AMPL-style** → **Open in Algebraic**
You see: Playground Algebraic, **Valid AMPL-style**

---

## 6. Paste AMPL in Chat

Reload. Stay on Chat.

Put in the box:

```
# Furniture production (AMPL-style)
var chairs >= 0;
var tables >= 0;
maximize profit: 45*chairs + 80*tables;
subject to wood:  5*chairs + 20*tables <= 400;
subject to labor: 10*chairs + 15*tables <= 450;
```

You see: **Detected: AMPL-style**

Press: **Solve Problem**
You see: Optimal **2,200**, chairs **24**, tables **14**

---

## 7. Wrong format, parse error, pick a format

Put the same AMPL text in the box.

Press Format dropdown → **OR-Learn**
Press: **Solve Problem**
You see: **Parse error** (not a result)

Press Format → **AMPL-style**
Press: **Solve Problem**
You see: Optimal **2,200**

Press Format → **Auto**

Reload.

Put: `maximize 3x + 2y subject to x + y <= 4`
Press: **Solve Problem**
You see: **Which format is this?**
Press: **Treat as AMPL-style**
You see: **Parse error** (this text is not valid AMPL)

Reload.

Put:

```
var x >= 0;
maximize z: 3*x*x;
subject to c: x <= 4;
```

Press: **Solve Problem**
You see: **Parse error**, Line **2**, “Nonlinear term”, caret `^`, “Nothing was sent to an AI provider.”
The box still has your text.

Change `3*x*x` to `3*x`
Press: **Solve Problem**
You see: Optimal **12**, x=**4**

---

## 8. Solver menu (same AMPL furniture model each time)

Put the AMPL furniture model. Change **Solver**, then press **Solve Problem**.

| Press Solver | You see Solver | You see Objective |
|---|---|---|
| CBC | CBC | 2,200 |
| OSQP | OSQP | 2,200 |
| GLPK | GLPK | 2,200 |
| SCIP | SCIP | 2,200 |
| Auto | CBC | 2,200 |

Press Solver → **OSQP**
Press: **Load Problem** → Integer Programming → **Integer purchase plan · AMPL-style** → **Use in Chat**
You see: **Not run**, “OSQP solves continuous problems only…”
Press: **Solve with Auto instead**
You see: Optimal **40**

Press Solver → **Auto**

---

## 9. Text stays in the box

Put: `maximize z: 3*x + 2*y;`
Do not solve.

Press Format → **AMPL-style**
You see: text still there

Press Solver → **SCIP**
You see: text still there

Press: **Load Problem**, then **Esc**
You see: text still there

Press: **Model Playground**, then **Chat**
You see: same text, Format AMPL-style, Solver SCIP

Clear the box. Press Format **Auto**, Solver **Auto**.

---

## 10. Upload (Load Problem → Upload)

Press: **Load Problem** → **Upload**
Press: **Browse files** (or drop the file)

Use files in `test_files/`. After each file, close the dialog if needed, then open Upload again.

**01_ampl_model.txt**
You see: Found an AMPL-style model. 2 variables · 2 constraints
Press: **Solve in Chat**
You see: Optimal **2,200**

**02_orlearn_model.txt**
You see: Found an OR-Learn model. 2 variables · 2 constraints

**03_ampl_model.docx**
You see: AMPL-style model. 2 variables · 2 constraints

**04_furniture.mps**
You see: MPS model imported.
Press: **Open in Live Editor**
Press: **Solve Model**
You see: Optimal **2,200**

**05_furniture.mps.gz**
You see: MPS model imported.

**06_plan.csv**
You see: document, table preview, Extracted text
Press: **Put text in the composer** (optional) then clear the box

**07_plan.xlsx**
You see: sheet **Products**, 2 rows

**08_brief.pdf**
You see: 1 page(s) of text extracted.

**09_description.txt**
You see: Extracted text (not an error)

**10_legacy_word.doc**
You see: Extracted text

**11_legacy_excel.xls**
You see: Extracted text

First load **04_furniture.mps** → **Open in Live Editor** (model stays loaded).
Then Upload **12_corrupt.mps.gz**
You see: error, not a valid gzip archive, **Your active model is unchanged.**
Close dialog. Top bar still shows the furniture model.

**13_not_mps.gz**
You see: Only .mps.gz archives are supported.

**14_empty.txt**
You see: The file is empty.

**15_bad_ampl.txt**
You see: looks like AMPL-style but did not parse: Nonlinear term

---

## 11. MIPLIB (needs internet)

Press: **Load Problem** → **MIPLIB** → **By name**

Put Instance name: `flugpl`
Press: **Load**
You see: Loading… then **Model loaded**, **flugpl**, 18 variables

Press: **Solve**
You see: Optimal **1,201,500**

Press: **Solve** again
You see: **From cache**, Time **cached**

Press: **Re-solve (ignore cache)**
You see: Optimal **1,201,500** without From cache

Press: **Load Problem** → MIPLIB → **Browse**
Put Search: `neos`
You see: match list and a Load button

Press: **Cached**
You see: downloaded **flugpl**

Tick: **I understand cached data will be deleted**
Press: **Clear solution cache**
You see: Solution cache cleared.

Press: **Delete downloaded files**
You see: Deleted N file(s).

Press: **By name**
Put: `doesnotexist123`
Press: **Load**
You see: **Load failed**, Retry button, active model unchanged

---

## 12. Time limit and Cancel

Press: **Settings**
Press: **Fixed**, put Seconds: `5`
Close Settings.

Press: **Load Problem** → MIPLIB → By name
Put: `markshare_4_0`
Press: **Load**
You see: 34 variables
Press: **Solve**
Wait ~5–7 seconds.
You see: **Feasible (time limit)** (not Optimal). Objective is a number (often 8; it can differ).

Press: **Settings**
Put Time limit: `120`
Press Solver → **SCIP**
Close Settings.

Press: **Solve** on markshare
While it runs, press: **Cancel solve**
You see: Cancellation requested. Run stops.

Press Solver → **CBC**
Press: **Solve**
You see: no Cancel button. Text says it stops at the time limit.

Press: **Settings**
Press: **Until optimal**
Press Solver → **Auto**
Press: **Solve** on markshare
You see: **no time limit — runs until proven optimal**, a line like *best plan … · proven bound … · gap … · … nodes* that updates every second, and **Cancel solve**. markshare is built to be very hard; press **Cancel solve** — the best plan so far is kept.

---

## 13. Easy Start (six templates)

Press: **Model Playground** → **Easy Start**

For each card: press **Select**, then press **Solve Template**.

| Press Select on | You see Objective | You see decisions |
|---|---|---|
| Linear program | **2,200** | chairs 24, tables 14 |
| Integer program | **40** | large 5 |
| Transportation | **2,280** | ship[w1,s1] 80, ship[w1,s3] 20, ship[w2,s4] 110, ship[w3,s2] 120, ship[w3,s3] 70 |
| Assignment | **13** | Alice→t2, Bob→t1, Carol→t3, David→t4 |
| Knapsack | **700** | Laptop, Camera |
| Scheduling | **5** | makespan 5 |

Press **Select** on Linear program again.
You see: its **2,200** result still there.

Press Linear program **Select**
Press: **Edit in Live Editor**
You see: Live Editor, Constraints · 2, wood RHS **400**

In Wood **Right-hand side**, put `300`, press Tab
You see: **Unsolved edits**

Press: **Easy Start**
Press Knapsack **Select**
Press: **Edit in Live Editor**
You see: **Replace the model in the editor?**

Press: **Keep Editing**
You see: Live Editor, wood still **300**

Press Easy Start → Knapsack **Select** → **Edit in Live Editor**
Press: **Load Template**
You see: Knapsack in the editor

Press **Models** in the header
You see: the Linear program with the 300 edit still listed

---

## 14. Algebraic

Press: **Model Playground** → **Algebraic**

Press: **Load Example** → **Production planning with sets · AMPL-style**
You see: **Valid AMPL-style**, 2 variables · 2 constraints
Press: **Solve Model**
You see: Optimal **2,200**

At the end of the source, add a new line:

```
subject to bad: make[chairs] * make[tables] <= 3;
```

Click outside the box.
You see: **Not valid**, Nonlinear term
**Solve Model** is greyed out.

Delete that extra line.
You see: Valid again.

Press: **Load Example** → **Production planning (OR-Learn README)**
You see: **Valid OR-Learn**
Press: **Solve Model**
You see: **2,200**

Press: **Open in Live Editor**
You see: Wood RHS **400**

Press: **Algebraic**
Put this in the source (replace everything):

```
A bakery makes bread and cake and wants more profit.
```

You see: this reads like a description, not a model

Replace the source with:

```
import json
print(json.dumps({"hello": 1}))
```

You see: **Only 'import orlearn' is allowed (found 'json').**

---

## 15. Live Editor — full pass

Reload.
Press: **Chat** → **OR-Learn example** → **Solve Problem**
You see: 2,200
Press: **Open in Playground**

You see:
- Objective: Maximize, `45 chairs + 80 tables`
- Wood: `5 chairs + 20 tables` ≤ **400**
- Labor: `10 chairs + 15 tables` ≤ **450**
- Variables: chairs, tables, lower **0**, upper **+∞**
- Button: **Solve Model**
- Result: **2,200**

### Change wood

Wood Right-hand side: put `300`, press Tab
You see: **Unsolved edits**, button **Solve Edited Model**

Press: **Solve Edited Model**
You see: Optimal **2,100**, chairs **36**, tables **6**
You see Compare: Baseline **2,200**, Edited **2,100**, Difference **−100**, Wood 400 → 300

### Sweep

Open **Sensitivity sweep**
Constraint: **Wood**
Put Right-hand-side values: `300, 350, 400`
Press: **Run sweep**
You see:

- 300 → Optimal **2,100**
- 350 → Optimal **2,150**
- 400 → Optimal **2,200**

Wood box still shows **300**.

Put values: `abc`
Press: **Run sweep**
You see: Sweep values must be numbers separated by commas.

### History and reset

Open **Run history**
You see: Baseline 2,200 and Edit 1 2,100

Press: **Reset to Baseline**
You see: Wood **400**, chip **Baseline**

In Run history press **Open this version** on Edit 1
You see: Wood **300**

Press: **Chat**
On the first 2,200 card press **Open in Playground**
You see: Wood **400**

### Minimize

Press: **Reset to Baseline**
Press objective: **minimize**
Press: **Solve Edited Model**
You see: Optimal **0**, chairs 0, tables 0

Press: **maximize**

### Math keypad

Press the objective `45 chairs + 80 tables`
You see: math field + **∑±**

Press: **∑±**
You see: Common, Variables (chairs, tables), More
≤ ≥ = ∑ √ are struck through on the objective.

Press: **Esc** (keypad closes)

Click the field, press Ctrl+A
Put: `50chairs+80tables`
Click outside.
Press: **Solve Edited Model**
You see: Optimal **2,320**, chairs 24, tables 14

Press: **Close editor**

### Bad math

Click the objective, Ctrl+A
Put: `chairs*tables`
You see: **Not applied** (product of variables)

Press: **Solve Edited Model**
You see: Not solved. No new result.

Ctrl+A, put: `45chairs+80tables`

Put: `sofas`
You see: **Not applied**, unknown variable

### Constraint relation

Press: **Reset to Baseline**
Wood Relation dropdown → **≥**
Press: **Solve Edited Model**
You see: Optimal **2,400**, chairs **0**, tables **30**

Wood Relation → **=**, RHS `400`
Press: **Solve Edited Model**
You see: **2,200**

Press: **Reset to Baseline**

### Add / rename / remove constraint

Press: **Add Constraint**
Put Name: `Storage`
Put expression: `chairs` then keypad **≤** then `20`
Press: **Add**
You see: Constraints · 3, Storage

Press: **Solve Edited Model**
You see: Optimal **2,100**, chairs **20**, tables **15**

Press: **Add Constraint**
Put: `chairs*tables<=5`
Press: **Add**
You see: **Not added**
Press: **Discard**

Press **⋮** on Storage
Put Rename: `Warehouse`, press Enter
You see: name Warehouse

Press **⋮** → **Remove constraint**
You see: Constraints · 2

### Variables

Press: **Reset to Baseline**

In the variables table, tables **Upper bound**: put `10`, Enter
Press: **Solve Edited Model**
You see: Optimal **2,150**, chairs **30**, tables **10**

Tables Upper bound: put `inf`, Enter
You see: **+∞**

Both Domain → **integer**
Press: **Solve Edited Model**
You see: **2,200**, header says **MIP**

Name `chairs` → `stools`, Enter
You see: stools in objective and constraints
Rename back to `chairs`

Click **+** at the bottom of the table
Put Name: `benches`
You see: new variable, Used in 0

Tick the **chairs** row, press Delete
You see: Remove **chairs**? coefficient 45, Wood (5), Labor (10)

Press: **Keep it**
You see: chairs still there

Delete chairs again. Press: **Remove variable**
Press: **Solve Edited Model**
You see: Optimal **1,600**, tables **20**

Try to delete **tables** (last in objective)
You see: Remove variable **disabled**

Press: **Reset to Baseline**
You see: chairs is back

Press: **Preview Math**
You see: full model as equations
Press: **Hide Math**
You see: box gone

---

## 16. Plain English

Reload. Chat.

With a working key in `.env`, you get a real result card.
To test the no-key message instead, rename `.env` to `.env.off`, restart the app, then rename it back.
Setting placeholder keys in the terminal no longer works, because `.env` now overrides shell variables.

Put:

```
A bakery makes bread and cake. Bread earns 3 and cake earns 5. We have 40 hours of oven time.
```

You see: **Detected: Natural Language**
Press: **Solve Problem**
You see: step progress, then a result card built from the AI's model.
With no key configured you instead see **AI credentials required**, and the text stays in the box.

Press: **Switch format to AMPL-style**
You see: Format is AMPL-style, text still there

---

## 17. Phone width

Press F12 → device toolbar → width **390**

Chat: no sideways scroll. Top bar still works.

Live Editor: each constraint is a card. Keypad keys wrap.

Width **768**: Algebraic stacks source above preview.

Width **1440**: Chat centered.

Press Tab around the page.
You see: blue outline on the focused control.

Press Esc on Load Problem / Help / keypad → they close.

Reset zoom: Ctrl+0. Close device toolbar.

---

## 18. Command line

In the project folder:

```
.\venv\Scripts\python.exe cli.py solvers
```
You see: five solvers, all Yes

```
.\venv\Scripts\python.exe cli.py examples
```
You see: example list

```
.\venv\Scripts\python.exe cli.py solve -f test_files\01_ampl_model.txt
```
You see: Optimal · objective **2,200** · chairs 24, tables 14

```
.\venv\Scripts\python.exe cli.py solve -f test_files\04_furniture.mps -s cvxpy_scip
```
You see: Optimal **2,200** via SCIP

```
.\venv\Scripts\python.exe cli.py validate test_files\02_orlearn_model.txt
```
You see: Valid ORLEARN model, 2 variables · 2 constraints

```
.\venv\Scripts\python.exe cli.py solve -f test_files\15_bad_ampl.txt
```
You see: Error: line 2 … Nonlinear term

---

## 19. Old app

```
.\venv\Scripts\python.exe -m streamlit run legacy_app.py --server.port 8503
```

Open http://localhost:8503
You see: old tabs — Solve Problem, Results, Visualization, Model Playground, Algebraic form, MIPLIB Cache, Help — plus the sidebar.

Press: **Algebraic form** before solving anything
You see: **No model yet.**

Solve any example in **Solve Problem**, then press **Algebraic form** again
You see: Rows, Columns, Nonzeros, Density, Rank of A, Integer columns, and the same sub-tabs as section 20.

---

## 20. Matrix Form

Back on http://localhost:8501. Reload. Chat.

Put:

```
var x1 >= 0;
var x2;
var x3 >= 1, <= 5;
maximize z: 2*x1 - x2 + 3*x3;
subject to r1: x1 + x2 + x3 <= 10;
subject to r2: x1 - x2 <= 2;
subject to r3: x1 + 2*x3 = 8;
```

Press: **Solve Problem**
You see: Optimal **14**

Press: **Model Playground** → **Matrix Form**
You see: Rows **3**, Columns **3**, Nonzeros **7**, Density **77.78%**, Rank of A **3**, Integer columns **0**

Press: **Standard (Ax = b)**
You see: min −2x₁ + x₂⁺ − x₂⁻ − 3x₃′ − 3, four equations with slacks s₁ s₂ s₃, then the matrix A with a bar before the slack columns

Press: **Step log**
You see: 1 max → min, 2 free variable (x2 = x2⁺ − x2⁻), 3 lower bound (x3 = x3′ + 1, r1 10 → 9, r3 8 → 6, constant −3), 4 upper bound → row, then the slacks

Press: **As bounds** (top switch)
You see: Standard form now has three rows; x3′ ≤ 4 is kept as a bound instead of a row

Press: **As rows** to switch back

Press: **Reports**
You see: two tables, **As stated** and **Standard form**. As stated: Rows × columns **3 × 3**, Rank of A **3**, Free variables **x2**, Redundant equality rows **none**, Integer columns **none**

Press: **Check** → **Run the check**
You see: Canonical and Standard both **14**, worst violation **0**, Agree **yes**, and **All forms agree**

Press: **Export**
You see: **JSON**, **NumPy (.npz)**, **LaTeX (.tex)** buttons. Press **LaTeX (.tex)**
You see: `AMPL_Model_algebraic.tex` downloads

Press: **Live Editor**. Change r1's right side from `10` to `12`, Enter
Press: **Matrix Form**
You see: the step log now says r1 (12 → 11), without solving first

Press: **Live Editor** → **Reset to Baseline**

Open a new tab with no model (http://localhost:8501/?view=playground in a private window) → **Matrix Form**
You see: **No model is open**, with **Easy Start** and **Algebraic** buttons

---

## 21. OR-Library data file (capc.txt)

Download https://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/capc.txt

Press: **Load Problem** → **Upload**, choose `capc.txt`
You see (after a few seconds):
- **Capacity for the 100 warehouses marked 'capacity' in the file**, value **5000**
- **Found an OR-Library data model in the file. 100,100 variables · 101,100 constraints · 400,100 non-zeros (MIP)**
- the indexed model: min Σ fᵢyᵢ + ΣΣ cᵢⱼxᵢⱼ, then Σᵢ xᵢⱼ = 1 (assign), Σⱼ dⱼxᵢⱼ ≤ capᵢyᵢ (capacity), xᵢⱼ ≤ yᵢ (link)
- **Constraint families: assign … 1,000 rows · capacity … 100 rows · link … 100,000 rows · total 101,100 rows**

Put capacity `6000`, press Tab
You see: the note now says the placeholders were replaced with **6000**. Put `5000` back.

Press: **Open in Live Editor**
You see (after about half a minute): **Constraints · 101,100**, paged, starting with assign[1]

Press: **Matrix Form**
You see: **Indexed form (as read from the file)** with the same three families, then (after about half a minute) Rows **101,100**, Columns **100,100**, Nonzeros **400,100**, Integer columns **100**

Press: **Chat**. Press **Load Problem** → **Upload**, choose `capc.txt` again, press **Solve in Chat**
You see: the indexed model above the result and **no time limit — runs until proven optimal**, with the best plan, proven bound and gap updating while SCIP works. When it finishes: **Optimal**, objective **11,646,596.974** (the published optimum)

Put this in the Chat box (many numbers, no model) and press **Solve Problem**:

```
1.5 2.5 3.5 4.5 5.5 6.5 7.5 8.5 9.5 10.5 11.5 12.5 13.5 14.5 15.5 16.5 17.5 18.5 19.5 20.5 21.5 22.5 23.5 24.5 25.5 26.5 27.5 28.5 29.5 30.5 31.5 32.5 33.5 34.5 35.5 36.5 37.5 38.5 39.5 40.5 41.5 42.5 43.5 44.5 45.5 46.5 47.5 48.5 49.5 50.5 51.5 52.5 53.5 54.5 55.5 56.5 57.5 58.5 59.5 60.5 61.5 62.5 63.5 64.5 65.5 66.5 67.5 68.5 69.5 70.5 71.5 72.5 73.5 74.5 75.5 76.5 77.5 78.5 79.5 80.5 81.5 82.5 83.5 84.5 85.5 86.5 87.5 88.5 89.5 90.5 91.5 92.5 93.5 94.5 95.5 96.5 97.5 98.5 99.5 100.5 101.5 102.5 103.5 104.5 105.5 106.5 107.5 108.5 109.5 110.5 111.5 112.5 113.5 114.5 115.5 116.5 117.5 118.5 119.5 120.5 121.5 122.5 123.5 124.5 125.5 126.5 127.5 128.5 129.5 130.5 131.5 132.5 133.5 134.5 135.5 136.5 137.5 138.5 139.5 140.5 141.5 142.5 143.5 144.5 145.5 146.5 147.5 148.5 149.5 150.5 151.5 152.5 153.5 154.5 155.5 156.5 157.5 158.5 159.5 160.5 161.5 162.5 163.5 164.5 165.5 166.5 167.5 168.5 169.5 170.5 171.5 172.5 173.5 174.5 175.5 176.5 177.5 178.5 179.5 180.5 181.5 182.5 183.5 184.5 185.5 186.5 187.5 188.5 189.5 190.5 191.5 192.5 193.5 194.5 195.5 196.5 197.5 198.5 199.5 200.5
```

You see: **Not sent to AI**, "This is mostly numbers … reads as a data file, not a description"

---

## 22. Ask about the problem (Chat)

Reload. Press **OR-Learn example**, then **Solve Problem**.
You see: **Optimal**, objective **2,200**. The box now says *Ask about Production planning: maximize profit — e.g. Which constraints are binding?*

Put each line below in the Chat box and press **Ask** (the button changes from Solve Problem to Ask):

| Type | You see | Tokens |
|---|---|---|
| `What is the optimal profit?` | The maximum objective value is **2,200**; Status **Optimal** | `0 tokens`, green chip **Answered from the saved solution** |
| `Are all of them integers?` | **No** — 0 of 2 are integer/binary; 2 continuous | 0 |
| `Which constraints are binding?` | **2 of 2 constraints are binding**: Wood (shadow price 1), Labor (shadow price 4) | 0 |
| `How many tables?` | `tables` … **value 14** | 0 |
| `What are the shadow prices?` | Labor 4, Wood 1 | 0 |
| `How big is the matrix?` | 2 variables, 2 constraints, A is 2 × 2, 4 non-zeros | 0 |
| `For learning about this OR problem, I need the recipe of a food item` | **Declined — not about this problem** | 0 |
| `What is the capital of France?` | Declined | 0 |
| `Why is Labor binding?` | With an AI key: a short explanation using only this model's numbers, chip **AI analysis of this problem**, about 1,500–2,000 tokens. Without a key: the Labor facts plus "A fuller explanation needs an AI provider" | key: ~1,700 · no key: 0 |

Under a 0-token answer press **Explain with AI** (only with a key).
You see: a new AI answer about the same question, with its token count.

Put `A bakery makes bread (profit 3) and cakes (profit 5) with 40 oven hours, 2 per bread and 3 per cake; maximize profit.`
You see: it is treated as a **new problem** (needs an AI key), not a question.

---

## 23. Chat history (left panel)

The **Chats** panel is on the left. Every chat is saved automatically.
You see for each chat: its title, date and time, **N tokens** (green `0 tokens` when no AI was used) and its size on disk.
At the top: total chats · total tokens · total size.

Press **⋯** next to a chat.
You see: AI tokens (in/out/calls), **Size on disk**, **Memory when open**, messages and questions, and each problem with its class, size, status, objective, solver, revisions and tokens.

Press **New chat**.
You see: the empty "What would you like to optimize?" page. The old chat is still in the list.

Press the old chat's title.
You see: the conversation, results, Live Editor edits (Model Playground → Live Editor) and Matrix Form come back.

Press the panel icon at the top right of the panel.
You see: the panel closes; a panel icon appears left of **OR Studio**. Press it to open the panel again.

Press **⋯** → **Delete** on a chat.
You see: "Chat deleted." and it leaves the list.

Chats are files in `data/history/` (or `$ORSTUDIO_DATA_DIR/history`); delete that folder to clear all history.
