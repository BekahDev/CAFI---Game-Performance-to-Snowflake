# GP Ingestion Pipeline — Migration Project Plan

**Document Type:** Executive Proposal  
**Author:** Aristocrat Data Insights Team  
**Date:** May 14, 2026  
**Status:** Draft — Pending Leadership Review  
**Version:** 1.0

---

## Table of Contents

1. [Executive Summary](#1-executive-summary)
2. [End-to-End Process Flow & Architecture](#2-end-to-end-process-flow--architecture)
3. [Business Value & Reporting Improvements](#3-business-value--reporting-improvements)
4. [Operational Ownership & Support Model](#4-operational-ownership--support-model)
5. [Risks, Dependencies & Governance](#5-risks-dependencies--governance)
6. [Phased Delivery Approach](#6-phased-delivery-approach)
7. [Runtime, Deployment Requirements & Dependencies](#7-runtime-deployment-requirements--dependencies)
8. [Documentation Index](#8-documentation-index)

---

## 1. Executive Summary

### The Problem

The current Game Performance (GP) data ingestion process is semi-automated and relies on 1–2 analysts to manually process Excel files received from 139 casino operators across 8 global program types. This creates:

- **Average 17-day latency** from file receipt to data availability in reporting
- **High risk of human error** in column mapping, duplicate detection, and customer identification
- **No scalable path** to onboard new customers without manual intervention
- **Limited auditability** — no automated tracking of what was processed, when, or by whom

### The Proposal

Migrate to the **GP Ingestion Pipeline** — a Snowflake-native, AI-augmented automation platform that uses deterministic template mappings combined with Cortex AI functions to ingest, validate, and load game performance data with minimal human intervention.

### Key Outcomes

| Metric | Current State | Future State |
|--------|--------------|--------------|
| Ingestion latency | ~17 days avg | Same-day / next-day |
| Manual touchpoints per file | 5–8 steps | 0–1 (exception review only) |
| Customer coverage | Ad-hoc | 139 registered, auto-expanding |
| Duplicate detection | Manual review | Automated with human override |
| Error rate | Untracked | <2% with AI validation |
| Audit trail | None | Full lineage per row |

---

## 2. End-to-End Process Flow & Architecture

### 2.1 Current State (As-Is)

```
Email arrives → Analyst manually saves attachment → Opens Excel →
Identifies customer/template → Manually maps columns → Copies data →
Pastes/loads into GP_RAW_GAME_PERFORMANCE → Spot-checks results
```

**Pain points:** No tracking of email receipt date, no standardized validation, no duplicate awareness, no support for non-English content, and single-person dependency.

### 2.2 Future State (To-Be)

```
┌─────────────────────────────────────────────────────────────────────────┐
│                        EMAIL / FILE INTAKE                               │
│  Outlook/Power Automate → .msg parse → JSON sidecar + Excel attachment  │
└─────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                         SNOWFLAKE STAGE                                  │
│             @GP_OUTLOOK_EMAIL_ATTACHMENTS_STAGE (internal, encrypted at rest)               │
│             Excel files + *_metadata.json sidecar files                  │
└─────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                   GP_PROCESS_NEW_DOCUMENTS (Orchestrator)                │
│                                                                         │
│  Step 1: GP_INGEST_EMAIL_METADATA    — Parse JSON sidecars              │
│  Step 2: GP_EXTRACT_EXCEL_TO_JSON    — Excel → JSON in GP_RAW_DOCUMENTS │
│  Step 3: GP_IDENTIFY_CUSTOMER        — AI + pattern matching            │
│  Step 4: GP_IDENTIFY_REPORTING_PERIOD — AI date inference               │
│  Step 5: GP_CLASSIFY_PROGRAM_TYPE    — AI classification                │
│  Step 6: GP_CHECK_DUPLICATES         — Serial overlap analysis          │
│  Step 7: GP_DISCOVER_SCHEMA          — AI column detection (fallback)   │
│  Step 8: GP_EXTRACT_DATA_WITH_SCHEMA — Bulk data extraction             │
│  Step 9: GP_TRANSLATE_NON_ENGLISH    — Cortex TRANSLATE for LATAM/EMEA  │
│  Step 10: GP_VALIDATE_ANOMALIES_WITH_AI — Quality flagging              │
└─────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│              TEMPLATE-DRIVEN COLUMN MAPPING & LOAD                       │
│                                                                         │
│  GP_MAP_ACCOUNT_TEMPLATE  → Customer → Template lookup (139 customers)  │
│  GP_MAP_TEMPLATE_MAPPING  → Column positions per template (62 templates)│
│  GP_MAP_ACCOUNT_FROM_FILE → Multi-property resolution (162 mappings)    │
│                                                                         │
│  INSERT INTO GP_RAW_GAME_PERFORMANCE (73 columns)                       │
│  Exclusions → GP_EXCLUDED_FROM_RAW (dupes, AI, validation)              │
└─────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                    DOWNSTREAM CONSUMPTION                                │
│  GP_FLAGGED_ANOMALIES view → Data quality monitoring                    │
│  GP_DUPLICATE_LOG → Duplicate resolution queue                          │
│  Reporting dashboards, D365 integration, Eilers cross-reference         │
└─────────────────────────────────────────────────────────────────────────┘
```

### 2.3 Key Design Principles

1. **Template-first, AI-second** — Deterministic mappings handle known customers; AI functions serve as fallback for unknown formats and enrichment tasks.
2. **Human-in-the-loop for exceptions** — Duplicates are never auto-deleted; anomalies are flagged, not corrected. Analysts resolve edge cases.
3. **Full traceability** — Every row carries `FILE_NAME`, `OR_DATE_RECEIVED`, `AUDITROWCREATEDATE`, and links back to `GP_RAW_DOCUMENTS.DOC_ID`.
4. **Test before production** — Process one file at a time to verify mappings before batch loading. Exclusions route to `GP_EXCLUDED_FROM_RAW`.

---

## 3. Business Value & Reporting Improvements

### 3.1 Quantified Benefits

| Benefit Area | Impact |
|-------------|--------|
| **Latency reduction** | From 17-day average to same-day ingestion. Reporting reflects current month data within 24 hours of receipt. |
| **Analyst time recovery** | Estimated 20–30 hours/month freed from manual file processing, redirected to analysis and customer engagement. |
| **Error elimination** | Template-driven mapping removes copy/paste errors. Serial number validation catches misaligned rows. |
| **Duplicate prevention** | Automated detection (filename match + 80% serial overlap) prevents double-counting in financial reports. |
| **Global coverage** | Single pipeline handles all 8 program types (NA Class 3, LATAM, EMEA, APAC, HHR, VLT, Class 2, Century Club). No separate processes needed per region. |
| **Non-English support** | Cortex TRANSLATE handles Spanish, Portuguese, and other language content automatically. |
| **Audit compliance** | `OR_DATE_RECEIVED` tracking enables SLA reporting; full row-level lineage supports audit requests. |

### 3.2 Reporting Improvements

- **Faster month-end close** — GP data available same-day instead of 2–3 weeks post-receipt
- **Ingestion SLA tracking** — `OR_DATE_RECEIVED` vs `AUDITROWCREATEDATE` enables dashboard showing processing speed per customer
- **Data quality dashboard** — `GP_FLAGGED_ANOMALIES` view provides real-time visibility into impossible values (negative coin-in, >100% hold, etc.)
- **Customer onboarding speed** — New customer setup reduced from days of manual work to a single template registration (1 SQL insert)

---

## 4. Operational Ownership & Support Model

### 4.1 RACI Matrix

| Activity | Responsible | Accountable | Consulted | Informed |
|----------|-------------|-------------|-----------|----------|
| Template registration (new customers) | Data Analyst | Data Insights Lead | Account Directors | — |
| Pipeline monitoring & exception review | Data Analyst | Data Insights Lead | — | Business stakeholders |
| Duplicate resolution | Data Analyst | Data Insights Lead | — | — |
| Snowflake infrastructure & access | Platform Engineering | IT Leadership | Data Insights Lead | — |
| AI model updates (when deprecated) | Data Engineer | Data Insights Lead | Snowflake Support | — |
| Template mapping changes | Data Analyst | Data Insights Lead | Customer contacts | — |
| Production load approval (new customers) | Data Insights Lead | Director | Data Analyst | Account Directors |

### 4.2 Support Model

| Tier | Scope | Owner |
|------|-------|-------|
| **Tier 1 — Daily operations** | Run pipeline, review exceptions, resolve duplicates, register simple new customers | Data Analyst (1–2 people) |
| **Tier 2 — Configuration changes** | New template creation, complex multi-property setups, column mapping adjustments | Data Analyst + Data Engineer |
| **Tier 3 — Platform issues** | Snowflake access, AI model deprecation, stored procedure bugs, performance tuning | Data Engineer + Platform team |

### 4.3 Monitoring & Alerting

| Monitor | Frequency | Action |
|---------|-----------|--------|
| Files on stage not processed within 24h | Daily | Auto-alert to Tier 1 |
| `GP_FLAGGED_ANOMALIES` count > threshold | Per-load | Review flagged records |
| `GP_DUPLICATE_LOG` with unresolved status | Weekly | Resolve or confirm |
| AI model deprecation notices | As-needed | Update procedure to new model |
| `GP_RAW_GAME_PERFORMANCE` row count anomalies | Monthly | Verify expected data volume |

---

## 5. Risks, Dependencies & Governance

### 5.1 Risk Register

| # | Risk | Likelihood | Impact | Mitigation |
|---|------|-----------|--------|------------|
| R1 | **AI model deprecation** — Snowflake Cortex models are deprecated without warning (already happened with `claude-3-7-sonnet` in April 2026) | High | Medium | Procedures use configurable model references. Maintain a fallback model. Monitor Snowflake release notes. |
| R2 | **Single-person dependency** — Only 1–2 analysts understand the pipeline end-to-end | High | High | Document all processes (this plan + architecture docs). Cross-train at least one backup. |
| R3 | **Template drift** — Customers change their file format without notice | Medium | Medium | AI schema discovery (`GP_DISCOVER_SCHEMA`) as fallback. Alert on extraction failures. Template versioning. |
| R4 | **Data volume scaling** — As more customers are onboarded, pipeline runtime may exceed acceptable windows | Low | Medium | Snowflake auto-scaling warehouse. Parallel file processing. Monitor per-file execution time. |
| R5 | **Security — data in transit** — Excel files contain sensitive financial data | Medium | High | All data remains within Snowflake encryption boundary. Stage is internal (not external). Access restricted via Snowflake RBAC. |
| R6 | **Duplicate false positives** — Legitimate resubmissions (corrections) flagged incorrectly | Medium | Low | Human-in-the-loop design. Status values distinguish corrections from true duplicates. |
| R7 | **Non-English translation accuracy** — Cortex TRANSLATE may not handle gaming-specific terms | Low | Low | Translated fields are additive (originals preserved). Human review available via `GP_EXTRACTED_DATA`. |

### 5.2 Dependencies

| Dependency | Type | Status | Owner |
|-----------|------|--------|-------|
| Snowflake `EDI_BU_EDI_LB_GAMING_DB` access | Infrastructure | Active | Platform Engineering |
| Snowflake Cortex AI functions (AI_COMPLETE, TRANSLATE, AI_CLASSIFY) | Platform Feature | Active | Snowflake (vendor) |
| `DATA_CLOUD` connection credentials | Access | Active | Data Insights team |
| Python `extract-msg` library (local, for .msg parsing) | Software | Available | Data Analyst workstation |
| Python `openpyxl` library (Snowflake-side, in stored procedures) | Software | Available (bundled) | Snowflake runtime |
| Power Automate flow (future — email → stage automation) | Integration | Not yet built | Phase 4 |
| D365 account number registry | Data | Available | Finance / ERP team |

### 5.3 Governance & Security

| Control | Implementation |
|---------|---------------|
| **Access control** | Snowflake RBAC: `EDI_BU_EDI_LB_GAMING_DB_USER` (read/write pipeline tables), `EDI_BU_EDI_LB_GAMING_DB_ADMIN` (DDL, production tables) |
| **Data classification** | Financial performance data — internal/confidential. No PII involved. |
| **Encryption** | At-rest: Snowflake default AES-256. In-transit: TLS 1.2+. Stage: internal (no external exposure). |
| **Audit logging** | `AUDITROWCREATEDATE` + `AUDITROWCREATEUSERID` on every production row. Snowflake `QUERY_HISTORY` for procedure calls. |
| **Change management** | Template changes via SQL with `AUDITROWCREATEDATE`/`AUDITROWCREATEUSERID`. Stored procedures versioned via `CREATE OR REPLACE` with documented DDL. |
| **Data retention** | Production data retained indefinitely. Stage files cleared after successful processing. `GP_RAW_DOCUMENTS` retained for audit/reprocessing. |

---

## 6. Phased Delivery Approach

### Phase 1: Foundation & NA Class 3 (Current → +4 weeks)

**Objective:** Establish the pipeline for the largest single-region program and validate end-to-end.

| Deliverable | Detail |
|-------------|--------|
| Pipeline infrastructure | All 12 GP_ stored procedures deployed and tested |
| Template coverage | 37 NA Class 3 customers with active templates (BAI-01, ATI-02, ATI-03, BOY-01, RMR-01, MGM-01) |
| Validation workflow | Load to `GP_RAW_GAME_PERFORMANCE`, verify accuracy, exclusions to `GP_EXCLUDED_FROM_RAW` |
| Email metadata integration | .msg parsing workflow documented and tested for NA Class 3 customers |
| Documentation | Architecture doc, CoCo prompts, ingestion rules — all complete |

**Success Criteria:**
- 5 representative NA Class 3 files ingested end-to-end with zero manual column mapping
- Results match existing production data within 99.5% accuracy
- Ingestion latency < 24 hours from file upload to data availability

---

### Phase 2: LATAM & EMEA Expansion (+4 → +8 weeks)

**Objective:** Extend pipeline to the two largest international programs, validating translation and multi-language support.

| Deliverable | Detail |
|-------------|--------|
| LATAM onboarding | 49 LATAM customers registered with templates, Spanish/Portuguese translation active |
| EMEA onboarding | 38 EMEA customers registered with templates |
| Translation validation | `GP_TRANSLATE_NON_ENGLISH` verified for accuracy on game titles and location names |
| Duplicate detection tuning | Refine serial overlap thresholds based on real-world LATAM/EMEA data patterns |
| Multi-property resolution | `GP_MAP_ACCOUNT_FROM_FILE` entries for all multi-site operators |

**Success Criteria:**
- All 87 LATAM + EMEA customers loaded successfully through pipeline
- Non-English translations reviewed and approved by regional analysts
- Zero unresolved duplicates older than 7 days

---

### Phase 3: APAC, HHR & Specialty Programs (+8 → +12 weeks)

**Objective:** Complete coverage of all program types including edge cases.

| Deliverable | Detail |
|-------------|--------|
| APAC onboarding | Remaining APAC customers with templates |
| HHR / VLT / Class 2 | Specialty programs with unique routing requirements |
| Multi-program files | Churchill Downs split-routing (HHR + NA Class 3 from single file) |
| Century Club / 100S | Legacy format support |
| Early Game Performance | Weekly ingestion cadence (vs. monthly) |
| Exception reporting | Dashboard for flagged anomalies and unresolved duplicates |

**Success Criteria:**
- All 139 active customers processable through the pipeline
- Weekly EGP files ingested within same-day SLA
- Multi-program split routing working for Churchill Downs

---

### Phase 4: Full Automation & Self-Service (+12 → +16 weeks)

**Objective:** Remove remaining manual steps; enable self-service for customer onboarding.

| Deliverable | Detail |
|-------------|--------|
| Power Automate integration | Emails auto-forwarded to Snowflake stage (no manual download) |
| Scheduled pipeline execution | Snowflake Task or cron job triggers `GP_PROCESS_NEW_DOCUMENTS` on file arrival |
| Self-service template tool | Simple UI or guided SQL for analysts to register new customers without engineering |
| Production cutover | Decommission manual process; pipeline becomes primary ingestion path |
| Monitoring dashboard | Streamlit or BI tool showing pipeline health, latency, anomaly rates |
| Runbook | Complete operational runbook for Tier 1 support |

**Success Criteria:**
- Zero manual file downloads required for routine ingestion
- New customer onboarding achievable in < 30 minutes by Tier 1 analyst
- Pipeline uptime > 99% over 30-day measurement period
- Manual process fully decommissioned

---

### Timeline Summary

```
Week 1–4:   ████████████████  Phase 1 — Foundation & NA Class 3
Week 5–8:   ████████████████  Phase 2 — LATAM & EMEA Expansion
Week 9–12:  ████████████████  Phase 3 — APAC, HHR & Specialty
Week 13–16: ████████████████  Phase 4 — Full Automation
```

---

## 7. Runtime, Deployment Requirements & Dependencies

### 7.1 Snowflake Infrastructure

| Component | Specification |
|-----------|--------------|
| **Database** | `EDI_BU_EDI_LB_GAMING_DB` |
| **Schema** | `GAME_PERFORMANCE` |
| **Warehouse** | Standard (X-Small to Small sufficient for current volume; auto-scale for batch loads) |
| **Stage** | `@GP_OUTLOOK_EMAIL_ATTACHMENTS_STAGE` (internal, directory-enabled) |
| **External Stage** | `EDI_BU_EDI_LB_GAMING_DB_GAME_PERFORMANCE_STAGE` (GCS-backed, for Power Automate integration) |

### 7.2 Snowflake Objects (Deployed)

| Category | Count | Objects |
|----------|-------|---------|
| **Stored Procedures** | 12 | GP_EXTRACT_EXCEL_TO_JSON, GP_IDENTIFY_CUSTOMER, GP_IDENTIFY_REPORTING_PERIOD, GP_CLASSIFY_PROGRAM_TYPE, GP_CHECK_DUPLICATES, GP_INGEST_EMAIL_METADATA, GP_PROCESS_NEW_DOCUMENTS, GP_DISCOVER_SCHEMA, GP_EXTRACT_DATA_WITH_SCHEMA, GP_TRANSLATE_NON_ENGLISH, GP_VALIDATE_ANOMALIES_WITH_AI, GP_GENERATE_TEST_FILES |
| **Pipeline Tables** | 7 | GP_RAW_DOCUMENTS, GP_EXTRACTED_DATA, GP_SCHEMA_CACHE, GP_EMAIL_METADATA, CUSTOMER_LOOKUP, PROGRAM_TYPES, GP_DUPLICATE_LOG |
| **Mapping Tables** | 3 | GP_MAP_ACCOUNT_TEMPLATE (139 rows), GP_MAP_TEMPLATE_MAPPING (1,429 rows), GP_MAP_ACCOUNT_FROM_FILE (162 rows) |
| **Target Tables** | 2 | GP_RAW_GAME_PERFORMANCE (production, 48,548 rows), GP_EXCLUDED_FROM_RAW (all exclusion types) |
| **Views** | 1 | GP_FLAGGED_ANOMALIES |
| **Stages** | 2 | GP_OUTLOOK_EMAIL_ATTACHMENTS_STAGE (internal), EDI_BU_EDI_LB_GAMING_DB_GAME_PERFORMANCE_STAGE (external/GCS) |

### 7.3 AI / Cortex Dependencies

| Function | Used By | Purpose | Cost Consideration |
|----------|---------|---------|-------------------|
| `SNOWFLAKE.CORTEX.AI_COMPLETE` | GP_IDENTIFY_CUSTOMER, GP_IDENTIFY_REPORTING_PERIOD, GP_DISCOVER_SCHEMA, GP_VALIDATE_ANOMALIES_WITH_AI | LLM inference for structured extraction | Token-based billing per call |
| `SNOWFLAKE.CORTEX.AI_CLASSIFY` | GP_CLASSIFY_PROGRAM_TYPE | Multi-label classification | Per-call billing |
| `SNOWFLAKE.CORTEX.AI_FILTER` | GP_TRANSLATE_NON_ENGLISH | Language detection | Per-call billing |
| `SNOWFLAKE.CORTEX.TRANSLATE` | GP_TRANSLATE_NON_ENGLISH | Text translation | Per-character billing |
| **Current model** | `mistral-large2` | Primary LLM for all AI_COMPLETE calls | Monitor for deprecation |

**Estimated AI cost:** Low — AI functions are called once per file (not per row). With ~50–100 files/month, costs are minimal relative to warehouse compute.

### 7.4 Local/Client-Side Requirements

| Requirement | Purpose | Alternative |
|-------------|---------|-------------|
| Python 3.11+ with `extract-msg` | Parse Outlook .msg email files locally | Power Automate flow (Phase 4) |
| Python `openpyxl` | Available in Snowflake runtime (no local install needed) | — |
| Snowflake CLI or SnowSQL | File PUT to stage | Snowsight UI upload |
| Cortex Code (CoCo) CLI | Interactive pipeline development and ad-hoc ingestion | Direct SQL execution |

### 7.5 Network & Access Requirements

| Requirement | Detail |
|-------------|--------|
| Snowflake account access | `DATA_CLOUD` connection with `EDI_BU_EDI_LB_GAMING_DB_USER` or `_ADMIN` role |
| No external network calls | All processing happens within Snowflake. No egress required. |
| Email access | Read access to GP-related email inbox (for .msg file extraction) |
| SharePoint/OneDrive (future) | Power Automate connector for Phase 4 automation |

---

## 8. Documentation Index

All documentation is maintained in the project folder and covers:

| Document | Coverage |
|----------|----------|
| `GP_INGESTION_PIPELINE_ARCHITECTURE.md` | End-to-end architecture, table schemas, template system, email workflow, validation |
| `GP_INGESTION_PIPELINE_COCO_PROMPT.md` | Step-by-step operator prompts for CoCo CLI (Sections A–Z) |
| `AI_DOCUMENT_PIPELINE_ARCHITECTURE.md` | AI procedure details, inputs/outputs, orchestration logic |
| `AI_DOCUMENT_PIPELINE_V2_COCO_PROMPT.md` | Procedure creation prompts and table DDL |
| `INGESTION_RULES.md` | Business rules for customer ID, period detection, duplicates, program classification |
| `EMAIL_METADATA_SPEC.md` | Email sidecar format, GP_EMAIL_METADATA schema, downstream usage |
| `V2_PIPELINE_IMPLEMENTATION_SUMMARY.md` | Implementation changelog, test results, object inventory |
| `Raw Game Performance Field Definitions.xlsx` | All 73 columns in GP_RAW_GAME_PERFORMANCE with descriptions |

---

## Appendix A: Glossary

| Term | Definition |
|------|-----------|
| **Template** | A registered column-mapping configuration (e.g., BAI-01, ATI-02) that defines how a specific Excel format maps to GP_RAW_GAME_PERFORMANCE fields |
| **Account Number** | D365 customer identifier in AM0XXXXXX format |
| **MULTI account** | A customer who sends one file containing data for multiple casino properties |
| **OR_DATE_RECEIVED** | The date the email was received — used to track ingestion latency |
| **Program Type** | Regional classification determining downstream routing (NA Class 3, LATAM, EMEA, etc.) |
| **CoCo CLI** | Cortex Code CLI — Snowflake's AI-powered development assistant |
| **Sidecar file** | A `*_metadata.json` file containing email metadata, uploaded alongside the Excel file |

---

## Appendix B: Approval & Sign-Off

| Role | Name | Date | Signature |
|------|------|------|-----------|
| Data Insights Lead | | | |
| Director / Sponsor | | | |
| IT / Platform Engineering | | | |
| Finance (data consumer) | | | |

---

*Document generated May 14, 2026. For questions or updates, contact the Data Insights team.*
