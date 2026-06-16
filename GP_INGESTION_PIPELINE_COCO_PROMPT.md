# GP Game Performance Ingestion Pipeline - CoCo CLI Prompts

Use these prompts in Cortex Code (CoCo) CLI to ingest slot machine performance data
from Excel files into GP_RAW_GAME_PERFORMANCE using the template mapping system.

---

## Current State (as of June 15, 2026)

- **GP_GAME_PERFORMANCE**: ~192,100 rows promoted
- **GP_RAW_GAME_PERFORMANCE**: ~334,900 rows (raw, unmodified from source)
- **GP_RAW_GAME_PERFORMANCE_REVIEW**: ~73,100 rows (AI-discovered, pending review)
- **GP_FILE_STATUS**: Tracking table for all file ingestion status (see File Status Tracking below)
- **Connection**: `DATA_CLOUD`
- **Schema**: `EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE`
- **Stage**: `@EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_OUTLOOK_EMAIL_ATTACHMENTS_STAGE`

---

## Automated Pipeline Steps (per file)

The pipeline processes files through these steps in order:

1. **Extract to JSON**: `GP_EXTRACT_EXCEL_TO_JSON` (xlsx/xlsm) or `GP_EXTRACT_LEGACY_TO_JSON` (xls/csv)
2. **Identify Customer**: `GP_IDENTIFY_CUSTOMER(doc_id)`
3. **Identify Reporting Period**: `GP_IDENTIFY_REPORTING_PERIOD(doc_id)`
4. **Discover Schema**: `GP_DISCOVER_SCHEMA(doc_id)` — matches template or AI-discovers columns
5. **Extract Data**: `GP_EXTRACT_DATA_WITH_SCHEMA(doc_id)` — reads from GP_SCHEMA_CACHE
6. **Load to Raw**: `GP_LOAD_RAW_GAME_PERFORMANCE()` — template-matched → raw, AI-discovered → review
7. **Promote**: `GP_PROMOTE_TO_GAME_PERFORMANCE()` — validates, dedupes within class, standardizes OR_CLASS/OR_PROGRAM_TYPE

### Batch Processing Pattern
```sql
-- For new files, run the full automated pipeline:
CALL GP_PROCESS_NEW_DOCUMENTS('@EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_OUTLOOK_EMAIL_ATTACHMENTS_STAGE');

-- Or for individual files:
CALL GP_EXTRACT_EXCEL_TO_JSON('@...STAGE', 'attachments/filename.xlsx', 'attachments/filename.xlsx');
-- Note the DOC_ID returned, then:
CALL GP_IDENTIFY_CUSTOMER(<doc_id>);
CALL GP_IDENTIFY_REPORTING_PERIOD(<doc_id>);
CALL GP_DISCOVER_SCHEMA(<doc_id>);
CALL GP_EXTRACT_DATA_WITH_SCHEMA(<doc_id>);
-- After batch:
CALL GP_LOAD_RAW_GAME_PERFORMANCE();
CALL GP_PROMOTE_TO_GAME_PERFORMANCE();

-- Check file status:
SELECT STATUS, COUNT(*) FROM GP_FILE_STATUS GROUP BY STATUS;
```

### Review File Promotion (after loading to review table)
```sql
CALL GP_VALIDATE_REVIEW_AGAINST_INSIGHTS();  -- checks serial overlap with insights
CALL GP_PROMOTE_REVIEWED_FILES();            -- promotes matches, creates templates
CALL GP_PROMOTE_TO_GAME_PERFORMANCE();       -- re-promotes with new data
```

---

## File Status Tracking (GP_FILE_STATUS)

Every file processed by the pipeline is tracked in `GP_FILE_STATUS`:

| Column | Description |
|--------|-------------|
| FILE_NAME | Full file path (e.g., `attachments/20260613_...xlsx`) |
| STATUS | `LOADED`, `FAILED`, `EXCLUDED`, `DUPLICATE`, `PROCESSING` |
| ERROR_MESSAGE | Why it failed (NULL if successful) |
| DOC_ID | Link to GP_RAW_DOCUMENTS |
| PIPELINE_STEP | Where it stopped: `EXTRACT`, `PROCESSING`, `COMPLETE` |
| ATTEMPT_NUMBER | For tracking retries |
| CREATED_AT / UPDATED_AT | Timestamps |

### Quick status check
```sql
SELECT STATUS, COUNT(*) as FILE_COUNT
FROM EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_FILE_STATUS
GROUP BY STATUS ORDER BY FILE_COUNT DESC;
```

### See why files failed
```sql
SELECT FILE_NAME, ERROR_MESSAGE, PIPELINE_STEP
FROM EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_FILE_STATUS
WHERE STATUS = 'FAILED';
```

The `GP_PROCESS_NEW_DOCUMENTS` procedure automatically logs to this table for both successes and failures.

---

## Reporting Period Guardrails

`GP_IDENTIFY_REPORTING_PERIOD` uses Cortex AI to infer reporting months. It has two guardrails:

1. **Ingestion timestamp prefix is stripped** — The file path prefix `attachments/YYYYMMDD_HHMMSS_HEX_N_` is the SharePoint ingestion timestamp, NOT the reporting period. The procedure strips it before sending to the AI.

2. **Current-month cap** — For non-VLT/non-Test Bank data, monthly data is only available after month-end. If the AI returns the current month or a future month, the procedure automatically caps it to the most recent completed month and flags it with `confidence = LOW` and `source = guardrail_capped_from_X/Y`.

If a file gets flagged with the guardrail, review it manually — the correct period might not be the prior month (it could be older).

---

## Key Business Rules

### 1-Month vs Multi-Month Rule
When an email contains both a 1-month file and a 3-month (or multi-month/YTD/90-day) file, 
**process the 1-month file and skip the multi-month file** since it overlaps with data 
already received monthly. Examples to skip:
- Files with "3_month" or "90" in name
- Files with date ranges like "2025-11-01___2026-01-31"
- YTD files (ATI_ytd_*)

### Test Bank Data
Test bank data can be partial-month (a few weeks), not always a full month. This is normal.

### OR_CLASS (Game Class) — Set During Promotion
Raw data keeps original values. Promotion standardizes to:
- `Class III` — most NA casinos, LATAM, EMEA, APAC, Century Club
- `Class II` — tribal VGT machines (e.g., 7 Clans AVK-01)
- `HHR` — Historical Horse Racing (Churchill Downs subset)
- `VLT` — Video Lottery Terminals (Atlantic Lottery, Quebec)
- `Test Banks` — test bank programs

### OR_PROGRAM_TYPE (Business Program) — Set During Promotion
Derived from template PROGRAMTYPE or raw OR_CLASS:
- `Class III`, `LATAM`, `EMEA`, `APAC`, `HHR`, `Class II`, `VLT`, `Test Banks`, `Century Club`

### Dedup Logic
Deduplication happens **within class** (PARTITION BY account, date, serial, OR_CLASS).
This means Churchill Downs can have the same serial as both Class III and HHR — both survive.

### Churchill Downs Exception
Churchill (CHU-01) has mixed Class III + HHR in the same file. The raw OR_CLASS field 
differentiates them. Dedup within class preserves both versions.

### OR_SERIAL_NUMBER Length
The column is VARCHAR(200) on GP_RAW_GAME_PERFORMANCE, GP_GAME_PERFORMANCE, and GP_EXCLUDED_FROM_STAGE.
Previously VARCHAR(20) — widened June 15, 2026 to handle files where game titles map to serial column.
No truncation needed for the load procedures.

### MGM-01 Template
Schema discovery sometimes fails to match MGM files. If DOC has sheet "MGMRI Aristocrat Performance Re" 
but schema_source = AI_DISCOVERED, manually assign:
```sql
UPDATE GP_RAW_DOCUMENTS SET TEMPLATE_ID = 'MGM-01', SCHEMA_SOURCE = 'TEMPLATE' WHERE DOC_ID = <id>;
INSERT INTO GP_SCHEMA_CACHE (DOC_ID, SHEET_NAME, HEADER_ROW, DATA_START_ROW, COLUMN_MAPPINGS)
SELECT <id>, 'MGMRI Aristocrat Performance Re', 22, 23, 
    PARSE_JSON('{"actual_hold_pct":40,"ai_index":57,"days_on_floor":37,"denom":9,"display_type":24,"fi_index":60,"game_title":12,"location":1,"serial_number":6,"theo_hold_pct":34,"win_per_unit":47}');
CALL GP_EXTRACT_DATA_WITH_SCHEMA(<id>);
```

### RevMax Reports (RMR-01)
Similar issue — if RevMax files get AI_DISCOVERED instead of RMR-01, manually assign using 
the same schema cache pattern (HEADER_ROW=8, DATA_START_ROW=9, serial_number=5, manufacturer=4, game_title=6).

---

## Prerequisites

Before running these prompts, ensure you have:

1. A Snowflake connection configured in CoCo CLI (connection: `DATA_CLOUD`)
2. Access to `EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE` schema
3. Python with `extract-msg` and `openpyxl` packages installed locally
4. The source .msg email file and/or Excel attachment available locally
5. The account's D365 account number (AM0XXXXXX format)

---

## Important Context: Email Forwarding & Domain Matching

**Current state**: Bekah Russell (bekah.russell@aristocrat.com) is forwarding emails from 
the shared mailbox (Saus-AmigoTab-Pro@aristocrat.com) until direct access is granted. When 
a file appears to come from Bekah, always check the **original email metadata** (subject, 
body, original sender) to identify the true source — she is just the relay.

**Email domain matching rules**:
- **Ignore `@aristocrat.com`** for template matching — it's internal and doesn't identify 
  the customer. The template `EMAILDOMAINSTRINGMATCH` should match the original external 
  sender (e.g., `@reelmetrics.com`, `@stationcasinos.com`), not the forwarder.
- **Exception: Riccardo** — His `@aristocrat.com` address IS a valid signal for EMEA files, 
  since he exclusively handles that region.
- Once shared mailbox access is restored, emails will arrive directly from customers and 
  domain matching will work correctly without this workaround.

---

## Workshop Approach

These prompts are designed to be run **one section at a time** during hands-on
ingestion of a new file. Each section builds on the previous one.

For repeat ingestion of known customers with existing templates, skip to Section F
(the single-command extraction and load).

---

## Section A: Parse Email and Create Metadata Sidecar

This extracts metadata from the .msg email file so we can track OR_DATE_RECEIVED
and use email signals for customer identification.

```
Please parse the Outlook .msg email file at:
[PATH_TO_MSG_FILE]

Using Python extract-msg, extract:
- Subject
- From (sender name and email)
- To
- CC
- Date (this becomes OR_DATE_RECEIVED)
- Body (first 2000 chars)
- Attachment list (filename and size for each)

Then create a JSON metadata sidecar file named "[EXCEL_FILENAME]_metadata.json"
in the same directory with this structure:
{
  "sharepoint_id": "[UNIQUE_ID]",
  "email_subject": "...",
  "email_body": "...",
  "email_from": "...",
  "email_to": [...],
  "email_cc": [...],
  "email_date": "ISO format",
  "original_filename": "[EXCEL_FILENAME.xlsx]",
  "use_email_body": false,
  "notes": "Extracted from .msg file by CoCo CLI",
  "attachment_count": N,
  "attachment_index": N
}

Show me the extracted metadata so I can verify it's correct.
```

---

## Section B: Analyze Excel File Structure

This reads the Excel file to understand its layout, identify the correct template,
and determine column mappings.

```
Please read the Excel file at:
[PATH_TO_EXCEL_FILE]

Show me:
1. All sheet/tab names
2. The first 15 rows of the primary data sheet
3. Column headers with their positions (0-indexed)
4. Total number of data rows
5. Any repeating header patterns (e.g., bank headers in Bank Analysis files)

Then check GP_MAP_ACCOUNT_TEMPLATE in EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE
to see if this customer/file pattern is already registered:

SELECT * FROM EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_MAP_ACCOUNT_TEMPLATE
WHERE ORIGINALFILENAMESTRINGMATCH ILIKE '%[PATTERN]%'
   OR EMAILDOMAINSTRINGMATCH = '[SENDER_DOMAIN]'
   OR ACCOUNTNAME ILIKE '%[CUSTOMER_NAME]%';

If a template exists, show me the column mapping:
SELECT * FROM EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_MAP_TEMPLATE_MAPPING
WHERE TEMPLATEID = '[FOUND_TEMPLATE]' AND ISACTIVE = TRUE
ORDER BY COLUMNPOSITION;
```

---

## Section C: Register New Customer (if needed)

Skip this section if the customer already exists in GP_MAP_ACCOUNT_TEMPLATE.

```
Please register a new customer in the mapping tables.

## Customer Details
- Account Name: [CUSTOMER_NAME]
- D365 Account Number: [AM0XXXXXX]
- Program Type: [NA Class 3 | EMEA | APAC | LATAM | HHR]
- Template ID: [EXISTING_TEMPLATE or NEW_TEMPLATE_ID]
- Email Domain: [domain.com] (from sender email)
- Filename Pattern: [pattern to match in filenames]
- Subject Pattern: [pattern to match in email subjects]

## Insert into GP_MAP_ACCOUNT_TEMPLATE
INSERT INTO EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_MAP_ACCOUNT_TEMPLATE
  (PROGRAMTYPE, ACCOUNTNAME, ACCOUNTNUMBER, TEMPLATEID, EMAILDOMAINSTRINGMATCH,
   ORIGINALFILENAMESTRINGMATCH, TITLESTRINGMATCH, SUBJECTSTRINGMATCH, ISACTIVE,
   AUDITROWCREATEDATE, AUDITROWCREATEUSERID)
SELECT
  '[PROGRAM_TYPE]', '[ACCOUNT_NAME]', '[AM0XXXXXX]', '[TEMPLATE_ID]',
  '[EMAIL_DOMAIN]', '[FILENAME_PATTERN]', '[TITLE_PATTERN]', '[SUBJECT_PATTERN]',
  TRUE, CURRENT_TIMESTAMP(), CURRENT_USER();

## Also add to CUSTOMER_LOOKUP (for AI pipeline)
INSERT INTO EDI_BU_EDI_LB_GAMING_DB.INGESTED_INSIGHTS.CUSTOMER_LOOKUP
  (CUSTOMER_NAME, PARENT_CUSTOMER, FILENAME_PATTERN, EMAIL_DOMAIN, PROGRAM_TYPE, NOTES)
VALUES ('[CUSTOMER_NAME]', '[PARENT_COMPANY]', '[FILENAME_PATTERN]', '[EMAIL_DOMAIN]',
        '[PROGRAM_TYPE]', '[NOTES]');
```

---

## Section D: Register New Template (if needed)

Skip this section if the template already exists in GP_MAP_TEMPLATE_MAPPING.

```
Please register a new template mapping in EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.

## Template Details
- Template ID: [NEW_TEMPLATE_ID]  (convention: 3-letter prefix + 2-digit number, e.g., ATI-02, BAI-01)
- Row Start: [ROW_NUMBER where data begins, 0-indexed]
- Tab Name: [EXCEL_SHEET_NAME]

## Column Mappings
Based on the Excel structure analysis from Section B, create the column mapping.
Each column in the Excel file maps to either a GP_RAW_GAME_PERFORMANCE field or "Not Used".

Reference the field definitions:
- REQUIRED: Or_Serial_Number, Or_Game_Title, Or_Reporting_Days
- IDENTIFICATION: Or_Customer_Name, Or_Asset_Number, Or_Manufacturer, Or_Cabinet
- FINANCIAL: Or_Coin_In_Amount, Or_Theo_Win_Amount, Or_Actual_Win_Amount
- INDICES: Or_Theo_Win_House_Index, Or_Theo_Win_Zone_Index, Or_Coin_In_House_Index
- LOCATION: Or_Zone_Bank_Location, Or_Zone, Or_Bank, Or_Location
- OTHER: Or_Denomination, Or_Game_Type, Or_Average_Bet, Or_Handle_Pulls, etc.

Insert all column mappings:
INSERT INTO EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_MAP_TEMPLATE_MAPPING
(TEMPLATEID, ROWSTART, COLUMNMAPFROMNAME, COLUMNMAPTONAME, TABNAME, COLUMNPOSITION, ISACTIVE, AUDITROWCREATEDATE, AUDITROWCREATEUSERID)
SELECT '[TEMPLATE_ID]', [ROWSTART], '[COL_HEADER]', '[TARGET_FIELD]', '[TAB]', [POS], TRUE, CURRENT_TIMESTAMP(), CURRENT_USER()
UNION ALL SELECT ...
-- One row per column in the Excel file

Verify the registration:
SELECT COLUMNPOSITION, COLUMNMAPFROMNAME, COLUMNMAPTONAME
FROM EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_MAP_TEMPLATE_MAPPING
WHERE TEMPLATEID = '[NEW_TEMPLATE_ID]' AND ISACTIVE = TRUE
ORDER BY COLUMNPOSITION;
```

---

## Section E: Upload Files and Extract to JSON

This uploads the Excel file to the Snowflake stage and parses it into GP_RAW_DOCUMENTS.

```
Please upload and extract the Excel file.

## 1. Upload files to stage
PUT 'file://[PATH_TO_EXCEL_FILE]'
  @EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_OUTLOOK_EMAIL_ATTACHMENTS_STAGE
  AUTO_COMPRESS=FALSE OVERWRITE=TRUE;

PUT 'file://[PATH_TO_METADATA_JSON]'
  @EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_OUTLOOK_EMAIL_ATTACHMENTS_STAGE
  AUTO_COMPRESS=FALSE OVERWRITE=TRUE;

## 2. Verify upload
LIST @EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_OUTLOOK_EMAIL_ATTACHMENTS_STAGE
  PATTERN = '.*[FILENAME_PATTERN].*';

## 3. Extract Excel to JSON
CALL EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_EXTRACT_EXCEL_TO_JSON(
  BUILD_SCOPED_FILE_URL(@EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_OUTLOOK_EMAIL_ATTACHMENTS_STAGE, '[FILENAME.xlsx]'),
  '[FILENAME.xlsx]'
);

## 4. Note the DOC_ID from the result for subsequent steps

## 5. Insert email metadata and link to document
-- Insert GP_EMAIL_METADATA row (see Section A for values)
-- Then link: UPDATE GP_RAW_DOCUMENTS SET EMAIL_METADATA_ID = [METADATA_ID] WHERE DOC_ID = [DOC_ID];
```

---

## Section F: Extract Data Using Template Mapping

This is the core extraction step - reads the JSON from GP_RAW_DOCUMENTS and inserts
into GP_RAW_GAME_PERFORMANCE using the template's column mapping.

```
Please extract data from DOC_ID [DOC_ID] using template [TEMPLATE_ID] and insert
into GP_RAW_GAME_PERFORMANCE.

## Key Parameters
- DOC_ID: [DOC_ID]
- Template: [TEMPLATE_ID]
- Account Number: [AM0XXXXXX]
- Customer Name: [CUSTOMER_NAME]
- Reporting Date: [YYYY-MM-01] (first of reporting month)
- Date Received: [YYYY-MM-DD] (email date from .msg file)
- Sheet/Tab: [TAB_NAME] (from template TABNAME)
- Row Start: [N] (from template ROWSTART - skip this many header rows)
- File Name: [FILENAME.xlsx]

## Extraction SQL Pattern
INSERT INTO EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_RAW_GAME_PERFORMANCE
(OR_REPORTING_DATE, OR_D365_ACCOUNT_NUMBER, OR_SERIAL_NUMBER, OR_DATE_RECEIVED,
 OR_CUSTOMER_NAME, [OTHER MAPPED FIELDS],
 TEST_BANK, FILE_NAME, AUDITROWCREATEDATE, AUDITROWCREATEUSERID)
WITH raw_rows AS (
    SELECT f.INDEX AS row_idx, f.VALUE AS row_data
    FROM EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_RAW_DOCUMENTS,
         LATERAL FLATTEN(input => RAW_JSON:"[TAB_NAME]") f
    WHERE DOC_ID = [DOC_ID]
)
SELECT
    '[YYYY-MM-01]'::DATE,
    '[AM0XXXXXX]',
    row_data[SERIAL_COL_INDEX]::VARCHAR,
    '[EMAIL_DATE]'::DATE,
    '[CUSTOMER_NAME]',
    -- Map each column per template: row_data[INDEX]::VARCHAR
    FALSE,
    '[FILENAME.xlsx]',
    CURRENT_TIMESTAMP(),
    CURRENT_USER()
FROM raw_rows
WHERE row_idx >= [ROWSTART]
  AND row_data[SERIAL_COL_INDEX]::VARCHAR IS NOT NULL
  AND LENGTH(TRIM(row_data[SERIAL_COL_INDEX]::VARCHAR)) > 2;

## Special handling for Bank Analysis files (BAI-01 template):
-- Skip bank header rows: col0 NOT LIKE 'Bank :%'
-- Skip column headers: col0 != 'Loc'
-- Skip summaries: col1 NOT LIKE 'Bank Summary%'
-- Skip section headers: col0 NOT LIKE 'Section Summary%'
```

---

## Section F2: Promote to Stage (Validate + Deduplicate)

After loading into GP_RAW_GAME_PERFORMANCE, run the promotion procedure to validate
and deduplicate data into GP_GAME_PERFORMANCE. Rows that fail validation or
lose deduplication go to GP_EXCLUDED_FROM_STAGE. RAW is never modified.

```
Please promote data from GP_RAW_GAME_PERFORMANCE to GP_GAME_PERFORMANCE.

This runs validation (negative coin-in, impossible hold %, missing serials) and
deduplication (one serial per account per month — keep highest Reporting Days,
tiebreaker highest Coin In Per Day).

## Run the promotion procedure
CALL EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_PROMOTE_TO_GAME_PERFORMANCE();

## Verify results
-- Check promotion counts
SELECT
    (SELECT COUNT(*) FROM EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_RAW_GAME_PERFORMANCE) AS RAW_COUNT,
    (SELECT COUNT(*) FROM EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_GAME_PERFORMANCE) AS STAGE_COUNT,
    (SELECT COUNT(*) FROM EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_EXCLUDED_FROM_STAGE) AS EXCLUDED_COUNT;
-- RAW_COUNT should equal STAGE_COUNT + EXCLUDED_COUNT

-- Check exclusion reasons
SELECT EXCLUSION_REASON, COUNT(*) AS CNT
FROM EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_EXCLUDED_FROM_STAGE
GROUP BY EXCLUSION_REASON
ORDER BY CNT DESC;

-- Verify no duplicates in Stage
SELECT COUNT(*) AS REMAINING_DUPES FROM (
  SELECT OR_D365_ACCOUNT_NUMBER, OR_REPORTING_DATE, OR_SERIAL_NUMBER, COUNT(*)
  FROM EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_GAME_PERFORMANCE
  GROUP BY 1,2,3 HAVING COUNT(*) > 1
);
-- Should return 0
```

---

## Section G: Verify Results

```
Please verify the data loaded correctly.

## 1. Row count in RAW
SELECT COUNT(*) AS LOADED_ROWS
FROM EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_RAW_GAME_PERFORMANCE
WHERE FILE_NAME = '[FILENAME.xlsx]';

## 2. Sample data
SELECT OR_SERIAL_NUMBER, OR_GAME_TITLE, OR_MANUFACTURER, OR_DENOMINATION,
       OR_REPORTING_DAYS, OR_DATE_RECEIVED, OR_REPORTING_DATE
FROM EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_RAW_GAME_PERFORMANCE
WHERE FILE_NAME = '[FILENAME.xlsx]'
LIMIT 10;

## 3. Check ingestion latency for this file
SELECT
    OR_REPORTING_DATE,
    OR_DATE_RECEIVED,
    AUDITROWCREATEDATE::DATE AS LOADED_DATE,
    DATEDIFF('day', OR_DATE_RECEIVED, AUDITROWCREATEDATE::DATE) AS DAYS_TO_LOAD
FROM EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_RAW_GAME_PERFORMANCE
WHERE FILE_NAME = '[FILENAME.xlsx]'
LIMIT 1;

## 4. Promote to Stage and verify
CALL EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_PROMOTE_TO_GAME_PERFORMANCE();

## 5. Confirm Stage counts
SELECT
    (SELECT COUNT(*) FROM EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_RAW_GAME_PERFORMANCE) AS RAW_COUNT,
    (SELECT COUNT(*) FROM EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_GAME_PERFORMANCE) AS STAGE_COUNT,
    (SELECT COUNT(*) FROM EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_EXCLUDED_FROM_STAGE) AS EXCLUDED_COUNT;
```

---

## Section H: Full End-to-End Example (Hard Rock Sacramento)

A complete worked example showing all steps.

```
I have an Outlook email at:
C:\Users\BR112384\Documents\Snowflake GP File Ingestion\LATAM Files\FW_ Hard Rock Sacramento - Aristocrat Bank Analysis 04_2026.msg

With Excel attachment:
C:\Users\BR112384\Documents\Snowflake GP File Ingestion\LATAM Files\rpt_BankAnalysisVendorv - Aristocrat.xlsx

Please ingest this file into GP_RAW_GAME_PERFORMANCE using the following details:
- Customer: Hard Rock Sacramento
- Parent: Hard Rock International
- D365 Account: AM0145037
- Template: BAI-01 (Bank Analysis Index)
- Program: NA Class 3
- Email domain: hrhcsac.com
- Reporting period: April 2026 (from "04.2026" in email subject)

Steps:
1. Parse the .msg file for email date (OR_DATE_RECEIVED) and metadata
2. Upload the Excel to stage
3. Extract to GP_RAW_DOCUMENTS using GP_EXTRACT_EXCEL_TO_JSON
4. Apply BAI-01 template mapping:
   - Tab: rpt_BankAnalysisVendorv2404a
   - Skip: Bank headers, column headers, summary rows, blank rows
   - Data rows: those with serial numbers in column index 2
   - Map: Loc(0)->Location, Asset(1)->Asset#, Serial(2)->Serial#,
     $(3)->Denom, GameDesc(4)->GameTitle, MFR(5)->Manufacturer,
     Display(6)->GameType, FI(8)->TheoWinHouseIndex,
     SI(10)->TheoWinZoneIndex, Days(13)->ReportingDays
5. Insert 491 rows into GP_RAW_GAME_PERFORMANCE
6. Verify and compare to original table
```

---

## Section I: Full End-to-End Example (Miami Valley Gaming)

```
I have an Outlook email at:
C:\Users\BR112384\Documents\Snowflake GP File Ingestion\LATAM Files\_EXTERNAL_ MVG - ATI April 2026 Data.msg

With Excel attachment:
C:\Users\BR112384\Documents\Snowflake GP File Ingestion\LATAM Files\ATI 04-26.xlsx

Please ingest this file into GP_RAW_GAME_PERFORMANCE using the following details:
- Customer: Miami Valley Gaming
- D365 Account: AM0127520
- Template: ATI-02
- Program: NA Class 3
- Email domain: mvgrllc.com
- Reporting period: April 2026
- Email date: May 2, 2026 (OR_DATE_RECEIVED)

Steps:
1. Parse the .msg file for email date
2. Upload to stage
3. Extract to GP_RAW_DOCUMENTS (DOC_ID will be returned)
4. Apply ATI-02 template mapping:
   - Tab: April
   - Row start: 1 (row 0 is header)
   - Data rows: where Asset (col 0) is not null and Serial (col 27) has value
   - Full mapping: Asset(0), Denom(1), Location(2), Manu(3), Theme(4),
     CoinIn(6), GrossWin(7), GrossHold(8), TheoWin(9), TheoHold(10),
     GrossWPU(12), TheoWPU(13), ZoneIndex(14), AvgBet(17), Pulls(19),
     Days(20), Jackpot(22), Lease(23), Serial(27), Type(28), MD(29),
     Model(31), MaxBet(32), Lines(33), Zone(36)
5. Insert 630 rows into GP_RAW_GAME_PERFORMANCE
6. Verify - should be exact match to existing data
```

---

## Section Z: Combined Quick-Ingest Prompt

For experienced users who want to ingest a file in one shot:

```
Please ingest this game performance file end-to-end:

Email: [PATH_TO_MSG_FILE]
Excel: [PATH_TO_EXCEL_FILE]
Customer: [CUSTOMER_NAME]
Account: [AM0XXXXXX]
Template: [TEMPLATE_ID]
Program: [PROGRAM_TYPE]

Steps: Parse .msg for date -> Upload Excel to stage -> Extract to JSON ->
Apply [TEMPLATE_ID] column mapping -> Insert into GP_RAW_GAME_PERFORMANCE
-> Verify row count and compare to original.

Use OR_DATE_RECEIVED = email date to track ingestion speed.
```

---

## Useful Queries

### Check all registered templates
```sql
SELECT TEMPLATEID, COUNT(*) AS COLUMNS_MAPPED
FROM EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_MAP_TEMPLATE_MAPPING
WHERE ISACTIVE = TRUE
GROUP BY TEMPLATEID
ORDER BY TEMPLATEID;
```

### Check all registered customers
```sql
SELECT PROGRAMTYPE, ACCOUNTNAME, ACCOUNTNUMBER, TEMPLATEID, EMAILDOMAINSTRINGMATCH
FROM EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_MAP_ACCOUNT_TEMPLATE
WHERE ISACTIVE = TRUE
ORDER BY ACCOUNTNAME;
```

### Ingestion latency report
```sql
SELECT
    OR_D365_ACCOUNT_NUMBER,
    OR_REPORTING_DATE,
    OR_DATE_RECEIVED,
    AUDITROWCREATEDATE::DATE AS LOADED_DATE,
    DATEDIFF('day', OR_DATE_RECEIVED, AUDITROWCREATEDATE::DATE) AS DAYS_TO_LOAD
FROM EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_RAW_GAME_PERFORMANCE
WHERE AUDITROWCREATEDATE > DATEADD('month', -3, CURRENT_DATE())
ORDER BY DAYS_TO_LOAD DESC;
```

### Find files not linked to a template
```sql
SELECT gp.FILE_NAME, COUNT(*) AS ROWS
FROM EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_RAW_GAME_PERFORMANCE gp
WHERE NOT EXISTS (
    SELECT 1
    FROM EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_MAP_ACCOUNT_TEMPLATE t
    WHERE gp.FILE_NAME ILIKE '%' || t.ORIGINALFILENAMESTRINGMATCH || '%'
      AND t.ISACTIVE = TRUE
)
GROUP BY gp.FILE_NAME
ORDER BY ROWS DESC
LIMIT 20;
```

---

## Adding New Customers / Templates

### Quick-Add Customer (existing template format)
```sql
INSERT INTO EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_MAP_ACCOUNT_TEMPLATE
  (PROGRAMTYPE, ACCOUNTNAME, ACCOUNTNUMBER, TEMPLATEID, EMAILDOMAINSTRINGMATCH,
   ORIGINALFILENAMESTRINGMATCH, TITLESTRINGMATCH, SUBJECTSTRINGMATCH, ISACTIVE,
   AUDITROWCREATEDATE, AUDITROWCREATEUSERID)
SELECT 'NA Class 3', 'New Casino Name', 'AM01XXXXX', 'ATI-02',
  'newcasino.com', 'New Casino', 'New Casino', 'New Casino',
  TRUE, CURRENT_TIMESTAMP(), CURRENT_USER();
```

### Quick-Add Multi-Property Account Mapping
```sql
INSERT INTO EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_MAP_ACCOUNT_FROM_FILE
  (TEMPLATEID, TABNAME, COLUMNMAPFROMNAME, COLUMNMAPVALUE, ACCOUNTNAME, ACCOUNTNUMBER,
   ISACTIVE, AUDITROWCREATEDATE, AUDITROWCREATEUSERID)
SELECT 'BOY-01', 'Detail_2', 'Or_Customer_Name', 'XX',
  'New Boyd Property', 'AM01XXXXX', TRUE, CURRENT_TIMESTAMP(), CURRENT_USER();
```

---

## OR_CLASS & OR_PROGRAM_TYPE — Classification Rules

**Best practice**: Keep raw data as close as possible to what we received. Classification 
standardization happens ONLY during promotion to GP_GAME_PERFORMANCE.

### Raw Table (GP_RAW_GAME_PERFORMANCE)
OR_CLASS is written as-is from the load procedure's CASE on GP_RAW_DOCUMENTS.PROGRAM_TYPE:
- `NA Class 3`, `LATAM`, `EMEA`, `APAC`, `HHR`, `NA_CLASS_II`, `CLASS 3`, etc.

### Promoted Table (GP_GAME_PERFORMANCE)
GP_PROMOTE_TO_GAME_PERFORMANCE standardizes both fields:

**OR_CLASS** (game class — what type of machine):
- `Class III` — default for most programs
- `Class II` — from raw OR_CLASS containing 'CLASS_II' or 'Class 2', or template PROGRAMTYPE='Class 2'
- `HHR` — from raw OR_CLASS = 'HHR' (e.g., Churchill Downs HHR rows)
- `VLT` — from template PROGRAMTYPE = 'VLT'
- `Test Banks` — from template PROGRAMTYPE = 'Test Bank'

**OR_PROGRAM_TYPE** (business program — which team/region owns it):
Priority: raw OR_CLASS (HHR, NA_CLASS_II, LATAM, EMEA, APAC) → template PROGRAMTYPE → default
- `Class III`, `LATAM`, `EMEA`, `APAC`, `HHR`, `Class II`, `VLT`, `Test Banks`, `Century Club`

### Template PROGRAMTYPE values (in GP_MAP_ACCOUNT_TEMPLATE)
- `NA Class 3` → promotes to Class III / Class III
- `LATAM` → promotes to Class III / LATAM
- `EMEA` → promotes to Class III / EMEA
- `HHR` → promotes to HHR / HHR
- `Class 2` → promotes to Class II / Class II
- `Test Bank` → promotes to Test Banks / Test Banks
- `Century Club/ 100S` → promotes to Class III / Century Club
- `VLT` → promotes to VLT / VLT

### Dedup
Partition: `OR_D365_ACCOUNT_NUMBER, OR_REPORTING_DATE, OR_SERIAL_NUMBER, OR_CLASS`
Order: `OR_REPORTING_DAYS DESC, OR_COIN_IN_PER_DAY DESC, ID DESC`

---

## Known Issues & Workarounds

| Issue | Workaround |
|-------|-----------|
| `claude-3-7-sonnet` deprecated | Use `mistral-large2` in AI procedures |
| Procedures reference `RAW_DOCUMENTS` | Fixed procedures use `GP_RAW_DOCUMENTS` |
| GP_INGEST_EMAIL_METADATA syntax error with hyphens | Insert GP_EMAIL_METADATA manually via SQL |
| ATI-02 tab name "April" is month-specific | May need dynamic tab detection for other months |
| BAI-01 repeating bank headers | Filter: col0 NOT LIKE 'Bank :%' AND col0 != 'Loc' AND col1 NOT LIKE 'Bank Summary%' |
| BAI-01 index column confusion (AI vs FI) | Template spec: FI=House, SI=Zone (correct) |
| OR_SERIAL_NUMBER VARCHAR(20) truncation | FIXED: Column widened to VARCHAR(200) on all 3 tables (June 15, 2026) |
| GP_IDENTIFY_REPORTING_PERIOD assigns current month | FIXED: Guardrail added to strip ingestion prefix + cap at prior month (June 15, 2026) |
| GP_PROCESS_NEW_DOCUMENTS times out on full stage | Process files individually via GP_EXTRACT_EXCEL_TO_JSON |
| MGM-01 template not auto-matched | Manually assign template + schema cache (see Key Business Rules) |
| RMR-01 (RevMax) not auto-matched | Manually assign template + schema cache |
| Files with spaces vs underscores | Stage has multiple encodings of same file — track by DOC_ID, mark dupes |
| 3-month files mixed with 1-month | Skip 3-month per rule; if in same workbook, delete 3-month sheet from GP_EXTRACTED_DATA |
| Eilers & Krejcik uploads | Different data format — not game performance data, skip |
| GP_PROMOTE_TO_GAME_PERFORMANCE truncates tables | It does a full rebuild each run — safe to re-run anytime |
| .xls files fail extraction | 6 files fail with "not a zip file" / "no valid workbook part" — need resave as .xlsx |

---

## Cost-Saving Tips

- Process one file at a time to verify mappings before batch loading
- Check if data already exists before loading (avoid duplicates)
- OR_DATE_RECEIVED tracking helps identify bottlenecks in the process
