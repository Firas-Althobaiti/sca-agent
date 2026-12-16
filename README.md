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
![eval](sca-agent/eval.png)
![pytest](sca-agent/pytest.png)
![demo](sca-agent/demo.png)
![health](sca-agent/health.png)
![pipeline](sca-agent/pipeline.png)


---

📖 **For full technical documentation, architecture, ADRs, and runbook, see [TECHNICAL_README.md](TECHNICAL_README.md).**
