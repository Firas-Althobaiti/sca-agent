# Supply Chain Agent — LangGraph HITL System

## Student & Project Info | بيانات الطالب والمشروع

| Field | Information |
|---|---|
| **Student Name** | فراس الثبيتي |
| **Student ID** | [44600786] |
| **Project Title** | Supply Chain Agent — LangGraph-based HITL system |
| **Python File Name** | `sca/graphs/top_level.py` (main entry) |
| **Source / Reference** | Original — https://github.com/Firas-Althobaiti/sca-agent |

## 1. Problem Description | وصف المشكلة والفكرة

Supply chain managers must make irreversible decisions (switching suppliers,
creating purchase orders, adjusting safety stock) under uncertainty from ERP
data, freight quotes, and geopolitical risk signals. LLM-based agents can
propose these actions, but must never execute them autonomously.

This project builds a **LangGraph-based agent** that ingests ERP, freight,
and risk data, assesses disruption risk, and *proposes* actions — but every
side-effect is gated behind human approval (HITL). The system includes a
deterministic guardrail layer that prevents the LLM from bypassing business
rules (safety-stock thresholds, supplier concentration limits, sanctions
screening).

## 2. How the Code Works | شرح منطق الكود

- **Inputs (المدخلات):** ERP inventory snapshots (JSON fixtures in
  `sca/clients/fixtures/`), freight quotes, risk signals, and user messages.
  All data is synthetic for offline demonstration.

- **Processing (المعالجة):** A top-level LangGraph `StateGraph` routes each
  request through: `ingest → supervisor → safety_stock_escalation (if
  triggered) → normalize → inventory → supplier → logistics → risk → plan
  → hitl_gate → execute → responder`. Deterministic rules in
  `sca/guardrails/rules.py` override supervisor routing when safety-stock
  breaches occur. The `hitl_gate` node pauses execution with `interrupt()`
  until a human approves, rejects, or edits the proposed action.

- **Outputs (المخرجات):** A `pending_actions` proposal with confidence,
  required role, and reason; an `executed_actions` audit trail; and a
  human-readable summary. Evaluation metrics (`python -m sca.eval`) produce
  7 scores covering routing, HITL, sanctions, stockout detection, and
  idempotency.

## 3. Vibe Coding & AI Prompt Log | سجل استخدام الذكاء الاصطناعي

| # | Goal (الهدف) | Prompt Used (الأمر المستخدم) | What Changed (النتيجة) |
|---|---|---|---|
| 1 | Design Phase 1 graph | "Deliver a compilable top-level graph with supervisor node, deterministic conditional edges, and a mock-backed ingress→responder path. LLM reasoning is intentionally stubbed." | Created `sca/graphs/top_level.py` with conditional edges that force `risk_assessor` when `check_safety_stock` returns True |
| 2 | Fix reducer bug | "Fix the pilot blocker: reducer double-application across subgraph boundaries (288 signals on unseeded run, fixtures have 3). Collapse subgraphs to plain nodes; add regression test." | Signals dropped from 288 → 3; `risk_level` fixed from `critical` to expected `high` on safe path |
| 3 | Add HITL auth | "Add authentication to `/approvals` endpoints: OIDC bearer outside development, `X-Dev-Approver` header in development. `decided_by` must come from the token, not client state." | 401 without token, 200 with token, spoofing test added |
| 4 | Generate eval harness | "Create 7 metrics (routing_accuracy, hitl_recall, hitl_precision, sanctions_recall, stockout_detection_f1, view_compression_ratio, idempotency_pass) with gold datasets of ≥50 cases each." | `sca/eval/metrics.py` + 4 gold JSONL files (routing 50, hitl 60, sanctions 50, stockout 56) |

## 4. Verification & Testing | التحقق اليدوي واختبار النتائج

- **Manual Check (التحقق اليدوي):**
  - `python -m sca.eval` → 7 metrics, all PASS (`routing_accuracy 1.000`, `sanctions_recall 1.000`, etc.)
  - `python -m pytest tests/ -q` → **94 passed, 3 skipped**
  - `python scripts/screenshot_pipeline.py` → `signals: 3`, `risk_level: critical`, `pending_actions: 1` (`switch_supplier`, confidence 0.95)

- **Execution Screenshots (لقطات الشاشة):**
![eval](eval.png)
![pytest](pytest.png)
![demo](demo.png)
![health](health.png)
![pipeline](pipeline.png)


### 4.1 Manual Step-by-Step Verification | التحقق اليدوي خطوة بخطوة

To demonstrate understanding of the logic (rather than relying only on
automated tests), one complete example is solved by hand below and compared
against the program's actual output.

#### 4.1.1 Inputs (from `sca/clients/fixtures/`)

| Source | Values |
|---|---|
| **Inventory** (`inventory.json`) | 8 SKUs across WH-EAST / WH-WEST with `on_hand`, `in_transit`, `committed`, `daily_demand` |
| **Suppliers** (`suppliers.json`) | Acme Supplies (US, 0.55), Baltic Parts (DE, 0.20), Casa Verde (BR, 0.15), Delta Metals (CN, 0.10) |
| **Risk signals** (`risk_signals.json`) | SIG-1 (port_congestion, 0.7), SIG-2 (weather, 0.6), SIG-3 (labor_strike, 0.4) |
| **Sanctions** (`sanctions.json`) | DELTA METALS / CN → matched=True (score 0.97); ACME SUPPLIES / US → matched=False |
| **Thresholds** (defaults) | `SCA_SAFETY_STOCK_DAYS = 21`, `SCA_SUPPLIER_CONCENTRATION_THRESHOLD = 0.40` |

#### 4.1.2 Manual Calculation — Step by Step

**Step 1 — Days of cover per SKU**  
Formula (`sca/guardrails/rules.py::days_of_cover`):

    days_of_cover = (on_hand + in_transit - committed) / daily_demand

| SKU | Calculation | Result | Under 21? |
|---|---|---|---|
| SKU-A1 | (50 + 10 − 40) / 5 | **4.0** | ✅ YES |
| SKU-A2 | (400 + 50 − 100) / 10 | 35.0 | NO |
| SKU-B1 | (30 + 0 − 25) / 2 | **2.5** | ✅ YES |
| SKU-B2 | (900 + 100 − 200) / 20 | 40.0 | NO |
| SKU-C1 | (120 + 20 − 60) / 8 | **10.0** | ✅ YES |
| SKU-C2 | (60 + 60 − 40) / 4 | **20.0** | ✅ YES |
| SKU-D1 | (500 + 0 − 100) / 10 | 40.0 | NO |
| SKU-D2 | (200 + 100 − 50) / 15 | **16.67** | ✅ YES |

**Count of under-stock SKUs = 5** → `check_safety_stock(inventory_snapshot, 21)` returns **True** ✓

**Step 2 — Supplier concentration**  
From `check_supplier_concentration(supplier_df, 0.40)`:

    max_share = 0.55 (Acme Supplies)
    0.55 > 0.40 → concentration violation ✓

**Step 3 — Sanctions screening**  
From `screen_sanctions("DELTA METALS", "CN")`:

    matched = True, score = 0.97, matched_entity = "Delta Metals Holdings (SDN list entry)"
    matched = False for ACME SUPPLIES / US

**Step 4 — Risk level from signals alone**  
From `compute_risk_level(signals)`:

    sum(severities) = 0.7 + 0.6 + 0.4 = 1.7
    Thresholds:  < 1.0 → "low",  1.0–1.99 → "high",  ≥ 2.0 → "critical"
    1.7 → **"high"** (from signals only)

**Step 5 — Deterministic override (SI-1)**  
Because `check_safety_stock` returned True (Step 1), the supervisor forces
the routing through `safety_stock_escalation`, which sets:

    risk_level = "critical"   (overrides "high" from signals)

This is the deterministic guardrail: business rules override probabilistic
reasoning. The program cannot return "high" when 5 SKUs are under safety
stock.

**Step 6 — Plan proposal**  
With `risk_level = "critical"` and concentration violated (Step 2), `plan`
produces one action:

    action_type    = "switch_supplier"
    confidence     = 0.95
    required_role  = "supply_chain_manager"
    reason         = "supplier concentration above 0.4 of spend; propose
                      qualifying an alternative supplier"

**Step 7 — HITL trigger**  
From `should_interrupt(action_type="switch_supplier", ...)`:

    action_type ∈ {switch_supplier, create_purchase_order, adjust_safety_stock}
    → should_interrupt = True (always, regardless of confidence)

So execution **must pause** at `hitl_gate` until a human approves.

#### 4.1.3 Predicted Output (by hand)

| Field | Predicted value |
|---|---|
| `disruption_signals` count | **3** (from fixtures) |
| `risk_level` | **"critical"** (Step 5) |
| `pending_actions` count | **1** |
| `pending_actions[0].action_type` | **"switch_supplier"** |
| `pending_actions[0].confidence` | **0.95** |
| `pending_actions[0].required_role` | **"supply_chain_manager"** |
| `executed_actions` count | **0** (awaiting approval) |

#### 4.1.4 Program Output

Command:

    python scripts/demo.py

Captured output (artifact `artifacts/demo_report.md`):

    interrupt simulated: True
    level: critical
    val_status: approved
    sequence: ingest -> supervisor -> route_after_supervisor ->
              safety_stock_escalation -> normalize -> inventory ->
              supplier -> logistics -> risk -> plan -> hitl_gate ->
              route_after_hitl -> execute -> responder
    pending_actions: 1
    executed_actions: 1

#### 4.1.5 Comparison — Manual vs. Program

| Field | Predicted by hand | Program output | Match? |
|---|---|---|---|
| `disruption_signals` count | 3 | 3 | ✅ |
| `risk_level` | critical | critical | ✅ |
| `pending_actions` count | 1 | 1 | ✅ |
| `pending_actions[0].action_type` | switch_supplier | switch_supplier | ✅ |
| `pending_actions[0].confidence` | 0.95 | 0.95 | ✅ |
| `pending_actions[0].required_role` | supply_chain_manager | supply_chain_manager | ✅ |
| Node sequence contains `safety_stock_escalation` before `normalize` | yes | yes | ✅ |
| Node sequence reaches `hitl_gate` before `execute` | yes | yes | ✅ |

**Note on `executed_actions`:** the manual prediction assumed the flow pauses
at `hitl_gate` and stops (no resume). The `demo.py` script simulates an
approver (`"resuming with approved (simulated operator)"`), so
`executed_actions` becomes 1 — this is expected because the demo answers the
interrupt. Without the simulated approval, the run would end with
`executed_actions = 0`, matching the manual prediction.

#### 4.1.6 Conclusion

Every field of the manual derivation matches the program's output. The
**critical** risk level is not from the signals (which sum to 1.7 → "high"),
but from the deterministic safety-stock override in Step 5 — confirming
invariant SI-1: **business rules override probabilistic reasoning**, and the
program will not silently downgrade a breach.



---

📖 **For full technical documentation, architecture, ADRs, and runbook, see [TECHNICAL_README.md](TECHNICAL_README.md).**
