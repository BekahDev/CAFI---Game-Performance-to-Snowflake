
# GP Game Performance Ingestion Pipeline - Architecture

A template-driven pipeline for ingesting slot machine performance data from Excel (.xlsx/.xlsm),
legacy Excel (.xls), and CSV files into `GP_RAW_GAME_PERFORMANCE` using deterministic column
mappings, email metadata extraction, and Snowflake Cortex AI functions for customer/period identification.

**Database:** `EDI_BU_EDI_LB_GAMING_DB`
**Schema:** `GAME_PERFORMANCE`
**Stage:** `@EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_OUTLOOK_EMAIL_ATTACHMENTS_STAGE`

---

## Architecture Overview

```
 .msg Email File                       Excel/CSV Attachment
 (Outlook format)                      (.xlsx/.xlsm/.xls/.csv)
       |                                       |
       v                                       v
 +-----------------------+             +------------------------+
 | extract-msg (Python)  |             | Upload to Stage (PUT)  |
 | Parse: subject, from, |             | AUTO_COMPRESS=FALSE    |
 | date, body, attach    |             +------------------------+
 +-----------------------+                     |
       |                                       v
       v                            +---------------------------+
 +-------------------------+        | GP_EXTRACT_EXCEL_TO_JSON()|
 | Create JSON sidecar     |        | .xlsx/.xlsm: openpyxl    |
 | *_metadata.json         |        | GP_EXTRACT_LEGACY_TO_JSON|
 +-------------------------+        | .xls: xlrd 1.2.0         |
       |                            | .csv: Python csv module  |
       v                            | -> GP_RAW_DOCUMENTS       |
 +-------------------------+        +---------------------------+
 | Upload to Stage (PUT)   |                    |
 +-------------------------+                    v
        |                            +---------------------------+
        v                            | GP_RAW_DOCUMENTS          |
 +-------------------------+         | DOC_ID, RAW_JSON,         |
 | GP_INGEST_EMAIL_METADATA()|       | SAMPLE_CONTENT, etc.      |
 | -> GP_EMAIL_METADATA table|       +---------------------------+
 +-------------------------+                    |
       |                                        |
       +-------------------+--------------------+
                           |
                           v
         +----------------------------------+
         |   TEMPLATE MATCHING              |
         |   GP_DISCOVER_SCHEMA             |
         |   Score-based multi-field:       |
         |   1. ORIGINALFILENAMESTRINGMATCH |
         |   2. SUBJECTSTRINGMATCH (confirm)|
         |   3. EMAILDOMAINSTRINGMATCH      |
         |   Requires positive score to     |
         |   accept (prevents false matches)|
         +----------------------------------+
                           |
              +------------+------------+
              |                         |
     TEMPLATE match              AI_DISCOVERED
              |                         |
              v                         v
   +--------------------+    +------------------------+
   | GP_EXTRACTED_DATA  |    | GP_EXTRACTED_DATA      |
   | (deterministic     |    | (AI-inferred mapping)  |
   |  column mapping)   |    +------------------------+
   +--------------------+              |
              |                         v
              |            +----------------------------+
              |            | GP_RAW_GAME_PERFORMANCE    |
              |            |        _REVIEW             |
              |            | (needs validation)         |
              |            +----------------------------+
              |                         |
              |                         v
              |            +----------------------------+
              |            | GP_VALIDATE_REVIEW_        |
              |            |   AGAINST_INSIGHTS()       |
              |            | Serial-match vs insights   |
              |            | -> PROMOTE / PROMOTE_MULTI |
              |            |    / REVIEW / NO_MATCH     |
              |            +----------------------------+
              |                         |
              |                         v
              |            +----------------------------+
              |            | GP_PROMOTE_REVIEWED_FILES()|
              |            | Auto-creates templates     |
              |            | Moves data to RAW          |
              |            +----------------------------+
              |                         |
              +------------+------------+
                           |
              (For MULTI accounts: resolve inline)
                           v
   +----------------------------------+
   |   ACCOUNT RESOLUTION (inline)    |
   |   GP_MAP_ACCOUNT_FROM_FILE       |
   |   Property code -> Account #     |
   |   (e.g., Boyd "BPC" -> AM0135880)|
   +----------------------------------+
              |
              v
   +----------------------------------+
   |   INSERT INTO                    |
   |   GP_RAW_GAME_PERFORMANCE        |
   |   (immutable landing zone)       |
   +----------------------------------+
                             |
                             v
           +----------------------------------+
           |   GP_PROMOTE_TO_GAME_PERFORMANCE()  |
           |   1. Hard validation (block):    |
           |      - Missing reporting date    |
           |      - Missing/unresolved acct   |
           |      - Missing serial number     |
           |   2. Soft validation (flag only):|
           |      - Impossible hold %         |
           |      - Negative coin_in/days     |
           |   3. Dedup: One serial per       |
           |      account/month (keep highest |
           |      Reporting Days, then CIPD)  |
           +----------------------------------+
                     /              \
                    v                v
     +-------------------------+  +---------------------------+
     | GP_GAME_PERFORMANCE      |  | GP_EXCLUDED_FROM_STAGE   |
     | (clean, validated data)  |  | (failures + dup losers)  |
     +-------------------------+  +---------------------------+
```

---

## Core Mapping Tables

### GP_MAP_ACCOUNT_TEMPLATE

Links customers to templates. This is the **first lookup** when a file arrives.

| Column | Purpose |
|--------|---------|
| PROGRAMTYPE | Regional program (NA Class 3, EMEA, APAC, LATAM, HHR) |
| ACCOUNTNAME | Customer display name |
| ACCOUNTNUMBER | D365 account code (AM0XXXXXX) or MULTI for multi-property |
| TEMPLATEID | Which column mapping template to use (e.g., BAI-01, ATI-02) |
| EMAILDOMAINSTRINGMATCH | Match sender email domain |
| ORIGINALFILENAMESTRINGMATCH | Match pattern in filename |
| TITLESTRINGMATCH | Match in file content/title |
| SUBJECTSTRINGMATCH | Match in email subject |
| ISACTIVE | Enable/disable this mapping |
| DESTINATIONTABLE | Override target table (NULL = GP_RAW_GAME_PERFORMANCE) |

**Example:**
```sql
-- Miami Valley Gaming: files with "ATI" in filename or from mvgrllc.com -> ATI-02 template
PROGRAMTYPE=NA Class 3, ACCOUNTNUMBER=AM0127520, TEMPLATEID=ATI-02,
EMAILDOMAINSTRINGMATCH=mvgrllc.com, ORIGINALFILENAMESTRINGMATCH=ATI
```

### GP_MAP_TEMPLATE_MAPPING

Defines **which column in the Excel maps to which field** in GP_RAW_GAME_PERFORMANCE.

| Column | Purpose |
|--------|---------|
| TEMPLATEID | Links to GP_MAP_ACCOUNT_TEMPLATE |
| ROWSTART | Row number where data begins (0-indexed, skip headers) |
| COLUMNMAPFROMNAME | Source column header name in Excel |
| COLUMNMAPTONAME | Target field in GP_RAW_GAME_PERFORMANCE (or "Not Used") |
| TABNAME | Which Excel sheet/tab to read |
| COLUMNPOSITION | Column position (1-indexed) |
| ISACTIVE | Enable/disable this mapping |

**Example (ATI-02 - Miami Valley Gaming):**
```
Position 1:  Asset -> Or_Asset_Number
Position 2:  Denom -> Or_Denomination
Position 5:  Theme -> Or_Game_Title
Position 7:  Coin In -> Or_Coin_In_Amount
Position 15: Zone Index -> Or_Theo_Win_Zone_Index
Position 28: Serial Number -> Or_Serial_Number
```

### GP_MAP_ACCOUNT_FROM_FILE

For **multi-property customers** (ACCOUNTNUMBER = 'MULTI'), resolves property codes
found in the data to specific account numbers.

| Column | Purpose |
|--------|---------|
| TEMPLATEID | Links to template |
| TABNAME | Which sheet contains the property code |
| COLUMNMAPFROMNAME | Which column type holds the code |
| COLUMNMAPVALUE | The code value (e.g., "AB", "GC") |
| ACCOUNTNAME | Resolved account name |
| ACCOUNTNUMBER | Resolved D365 account number |

**Example (Boyd Gaming - BOY-01):**
```
COLUMNMAPVALUE=AB -> Amelia Belle Casino (AM0122470)
COLUMNMAPVALUE=GC -> Gold Coast Hotel and Casino (AM0112410)
COLUMNMAPVALUE=OR -> The Orleans Hotel and Casino (AM0111300)
```

---

## Target Table: GP_RAW_GAME_PERFORMANCE

73 columns. All text fields except for ID, dates, and TEST_BANK boolean.

### Required Fields (NOT NULL)

| Field | Description |
|-------|-------------|
| OR_REPORTING_DATE | First of reporting month (e.g., 2026-04-01 for April 2026) |
| OR_D365_ACCOUNT_NUMBER | 10-char account code (AM0XXXXXX) |
| OR_SERIAL_NUMBER | Machine serial (e.g., MRXP053839, ARC200615, VIRWS919001) |
| OR_DATE_RECEIVED | **Date the email was received** - tracks ingestion latency |
| TEST_BANK | Boolean - is this test bank data? |
| FILE_NAME | Source Excel filename |
| AUDITROWCREATEDATE | Timestamp of row creation |
| AUDITROWCREATEUSERID | Who loaded the data |

### Key Data Fields

| Category | Fields |
|----------|--------|
| **Identification** | Or_Customer_Name, Or_Asset_Number, Or_Cabinet, Or_Manufacturer |
| **Game Info** | Or_Game_Title, Or_Game_Type, Or_Class, Or_Denomination, Or_Serial_Multi_Denom |
| **Location** | Or_Zone_Bank_Location, Or_Zone_Bank, Or_Bank_Location, Or_Zone, Or_Bank, Or_Location |
| **Activity** | Or_Reporting_Days, Or_Handle_Pulls, Or_Handle_Pulls_Per_Day, Or_Occupancy_Rate |
| **Financial (Totals)** | Or_Coin_In_Amount, Or_Theo_Win_Amount, Or_Actual_Win_Amount, Or_Total_Coin_Out, Or_Total_Jackpots |
| **Financial (Per Day)** | Or_Coin_In_Per_Day, Or_Theo_Win_Per_Day, Or_Actual_Win_Per_Day |
| **Hold %** | Or_Theo_Hold_Percentage, Or_Actual_Hold_Percent |
| **Averages** | Or_Average_Bet, Or_Max_Bet, Or_Coin_In_House_Average, Or_Theo_Win_House_Average, Or_Actual_Win_House_Average |
| **House Index** | Or_Coin_In_House_Index, Or_Theo_Win_House_Index, Or_Actual_Win_House_Index, Or_Unknown_House_Index |
| **Zone Index** | Or_Coin_In_Zone_Index, Or_Theo_Win_Zone_Index, Or_Actual_Win_Zone_Index, Or_Unknown_Zone_Index |
| **Bank Index** | Or_Coin_In_Bank_Index, Or_Theo_Win_Bank_Index, Or_Act_Win_Bank_Index |
| **Denom Index** | Or_Denom_Coin_In_Index, Or_Denom_Theo_Win_Index, Or_Denom_Actual_Win_Index |
| **Other** | Or_Leased_Or_Owned, Or_Smoking, Or_Variation, Or_Code, Or_Emailaddress, Or_Class |

### OR_CLASS Field — Program Region Classification

`OR_CLASS` identifies the regional program for each row. This replaces the legacy approach
of using separate tables per region (e.g., a separate EMEA table).

| OR_CLASS Value | When to Set |
|----------------|-------------|
| `EMEA` | All files from EMEA program customers. **Rule:** Any email from Riccardo Conteduca (`Riccardo.Conteduca@aristocrat.com`) is always EMEA. Also set based on `PROGRAMTYPE = 'EMEA'` in GP_MAP_ACCOUNT_TEMPLATE. |
| `LATAM` | Files from LATAM program customers (based on PROGRAMTYPE) |
| `NA Class 3` | North America Class III (default for most US casinos) |
| `HHR` | Historical Horse Racing |
| `APAC` | Asia-Pacific |
| NULL | Not yet classified, or not applicable |

**Key rule:** The legacy system used separate tables per region. In the new pipeline, all data goes into `GP_RAW_GAME_PERFORMANCE` with `OR_CLASS` distinguishing the program. This allows unified querying across all regions.

---

## Registered Templates (as of June 2026)

| Template ID | Customer(s) | File Pattern | Key Characteristics |
|-------------|-------------|--------------|---------------------|
| BAI-01 | Golden Ent, Hard Rock Sacramento | BankAnalysisVendor, Participation as of | Repeating bank headers, AI/FI/MDDI/SI/PPUI indexes, 12wk/6wk/12mo periods |
| ATI-02 | Miami Valley Gaming | ATI | Single header row, rich columns (46+), Coin In/Gross Win/Zone Index |
| ATI-03 | (Multi-site) | ATI Performance | Site, Location, Serial, Theme, WPD, CIPD, House Index |
| BOY-01 | Boyd Gaming | BGC - Boyd Recommendation Engine | Multi-property (MULTI account), Detail_2 tab, property codes |
| BOY-04 | Boyd Gaming | BGC - EOM Breakdown by MFG Model and Property | Multi-property (MULTI), Page1 tab, 29 cols, CIUD/WUD/TUD indexes |
| RMR-01 | Mill Casino, Fond-du-Luth, St. Croix, Jackpot Junction | RevMax Report | Year/Month/Casino in data, Row 9 start |
| ARS-01 | Monaco | ARISTOCRAT Rev Share | EMEA, French headers, monthly tab names, Coin In/Theo/Net Win per day, OR_CLASS=EMEA |
| MSC-01 | MSC Cruises (25 ships) | Short codes (_AR_, _BE_, etc.) | EMEA, from Riccardo.Conteduca@aristocrat.com, subject contains "MSC" |
| MGM-01 | MGM | MGMRI Aristocrat | Multi-property |
| PEN-01 | Penn | Penn_Aristocrat_ | Multi-property (MULTI), ReelMetrics SPR format, 19 cols |
| CRY-01 | Casino Royale | ATI_mtd, ATI_ytd | Legacy .xls format, header row 5, data row 9, 12 cols |
| ELC-01 | El Cortez | Games Ranked by CIPU | CSV format, 8 cols, header row 0, data row 2 |
| OYO-01 | OYO Hotel & Casino | Aristocrat Game Performance | .xls, Metered Slot Win Lease tab, 14 cols |
| SYC-01 | Sycuan Casino | Sycuan | Multi-sheet (monthly tabs), 17 cols, complex layout |
| ARI-02 | Loto Quebec | 3_ARISTOCRAT_ | Multi-property, French casino names |
| AVK-01 | 7 Clans Otoe (5 properties) | VGT | Multi-property (MULTI), Casino Name in col 2 |
| STN-01 | Stations Casino | Aristocrat_STN_Index_Monthly | Multi-property |
| CHU-01 | Churchill Downs | CDI MAY 2026 Aristocrat | Multi-property |

---

## Index Column Mapping Convention

**IMPORTANT FINDING:** Bank Analysis reports (BAI-01) have columns AI, FI, MDDI, SI, PPUI.
The correct semantic mapping per the template spec is:

| Report Column | Meaning | GP_RAW Field |
|---------------|---------|--------------|
| AI | Actual (Performance) Index | Not currently mapped (available) |
| FI | Floor Index (vs house average) | Or_Theo_Win_House_Index |
| MDDI | Multi-Denom/Display Index | Not Used |
| SI | Section Index (vs zone average) | Or_Theo_Win_Zone_Index |
| PPUI | Per Pull Unit Index | Not Used |

> **Note:** Some historical loads mapped AI -> House Index and FI -> Zone Index.
> The current pipeline uses the correct FI -> House, SI -> Zone mapping.

---

## Email Metadata Workflow

### Parsing .msg Files (Local, Pre-Upload)

Outlook .msg files cannot be parsed natively in Snowflake. Use Python `extract-msg` locally:

```python
import extract_msg, json

msg = extract_msg.Message('path/to/email.msg')
metadata = {
    'sharepoint_id': 'UNIQUE_ID',
    'email_subject': msg.subject,
    'email_body': msg.body[:2000],
    'email_from': str(msg.sender),
    'email_to': [str(msg.to)],
    'email_cc': [],
    'email_date': str(msg.date),
    'original_filename': 'attachment_name.xlsx',  # Match to Excel filename
    'use_email_body': False,
    'notes': 'Extracted from .msg file',
    'attachment_count': len(msg.attachments),
    'attachment_index': 5  # Which attachment is the data file
}
# Save as: attachment_name_metadata.json
```

### Key Fields from Email

| Field | Used For |
|-------|----------|
| email_date | OR_DATE_RECEIVED (tracks ingestion latency) |
| email_from (domain) | Customer identification via EMAILDOMAINSTRINGMATCH |
| email_subject | Customer/period identification via SUBJECTSTRINGMATCH |
| original_filename | Links metadata to the Excel file |

---

## OR_DATE_RECEIVED and Ingestion Latency

`OR_DATE_RECEIVED` = the date the email arrived (not the date we loaded it).
This enables tracking how quickly files are processed:

```sql
-- Average ingestion latency
SELECT AVG(DATEDIFF('day', OR_DATE_RECEIVED, AUDITROWCREATEDATE::DATE)) AS AVG_DAYS_TO_LOAD
FROM GP_RAW_GAME_PERFORMANCE
WHERE AUDITROWCREATEDATE > '2026-01-01';

-- Current average: ~17 days. Target: same-day or next-day.
```

---

## Pipeline Flow: RAW → Stage / Excluded

Data flows through three layers:

1. **GP_RAW_GAME_PERFORMANCE** — Immutable landing zone. All incoming data is inserted here
   and never deleted. This preserves the complete record of what was received.

2. **GP_GAME_PERFORMANCE** — Clean, validated, deduplicated data ready for downstream
   consumption. Populated by calling `GP_PROMOTE_TO_GAME_PERFORMANCE()`.

3. **GP_EXCLUDED_FROM_STAGE** — Rows that failed validation or lost deduplication. Stored
   with reason codes for auditing and reprocessing.

### Promotion Procedure: GP_PROMOTE_TO_GAME_PERFORMANCE()

Call this after loading new data into RAW. It:
1. Truncates GP_GAME_PERFORMANCE and Excluded_from_Stage (full refresh from RAW)
2. Applies validation rules — failures go to `GP_EXCLUDED_FROM_STAGE`
3. Applies dedup logic — duplicate losers go to `GP_EXCLUDED_FROM_STAGE`
4. Inserts all passing rows into `GP_GAME_PERFORMANCE`

```sql
CALL EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_PROMOTE_TO_GAME_PERFORMANCE();
```

### Dedup Rule

**One serial number per account per reporting month.** When duplicate serials exist
(same `OR_D365_ACCOUNT_NUMBER` + `OR_REPORTING_DATE` + `OR_SERIAL_NUMBER`), keep the
row with:
1. **Highest `OR_REPORTING_DAYS`** (more days on floor = more complete data)
2. **Tiebreaker: Highest `OR_COIN_IN_PER_DAY`** (higher activity = more representative)

### Exclusion Table: GP_EXCLUDED_FROM_STAGE

All 73 columns from `GP_RAW_GAME_PERFORMANCE` plus:

| Column | Type | Purpose |
|--------|------|---------|
| EXCLUSION_REASON | VARCHAR(500) | Why this row was excluded (see reason codes below) |
| EXCLUSION_AUDITROWCREATEDATE | TIMESTAMP_NTZ | When the exclusion was recorded |
| EXCLUSION_AUDITROWCREATEUSERID | VARCHAR | Who/what ran the exclusion |

### Exclusion Reason Codes

| Prefix | Meaning | Source |
|--------|---------|--------|
| `DUPLICATE_SERIAL:` | Serial number dedup loser | GP_PROMOTE_TO_GAME_PERFORMANCE |
| `AI_ANOMALY:` | AI-validated data quality issue | GP_VALIDATE_ANOMALIES_WITH_AI |
| `VALIDATION:` | Rule-based validation failure | GP_PROMOTE_TO_GAME_PERFORMANCE |

### Validation Rules

**Hard Rules (block promotion — row cannot enter GP_GAME_PERFORMANCE):**

| Rule | Reason Code |
|------|-------------|
| `OR_REPORTING_DATE IS NULL` | VALIDATION: MISSING_REPORTING_DATE |
| `OR_D365_ACCOUNT_NUMBER IN ('MULTI', 'UNKNOWN') OR IS NULL` | VALIDATION: UNRESOLVED_ACCOUNT |
| `OR_SERIAL_NUMBER IS NULL OR LENGTH(TRIM()) < 2` | VALIDATION: MISSING_SERIAL_NUMBER |

**Soft Rules (flagged in GP_EXCLUDED_FROM_STAGE for reporting, but rows still promoted):**

| Rule | Reason Code |
|------|-------------|
| `TRY_CAST(OR_COIN_IN_AMOUNT AS FLOAT) < 0` | VALIDATION: NEGATIVE_COIN_IN |
| `TRY_CAST(OR_REPORTING_DAYS AS NUMBER) < 0` | VALIDATION: NEGATIVE_REPORTING_DAYS |
| `TRY_CAST(OR_ACTUAL_HOLD_PERCENT AS FLOAT) > 100 or < -100` | VALIDATION: IMPOSSIBLE_ACTUAL_HOLD_PCT |
| `TRY_CAST(OR_THEO_HOLD_PERCENTAGE AS FLOAT) > 100 or < -100` | VALIDATION: IMPOSSIBLE_THEO_HOLD_PCT |
| Current month data (non-test bank) | VALIDATION: CURRENT_MONTH_NOT_ALLOWED |

---

## Schema Discovery: Score-Based Multi-Field Matching

`GP_DISCOVER_SCHEMA` uses a **score-based template matching** strategy:

1. **Template Match (score-based):** Finds all templates whose `ORIGINALFILENAMESTRINGMATCH`
   matches the filename. Each candidate is scored:
   - **Base score** = length of the filename pattern match
   - **+100** if `SUBJECTSTRINGMATCH` is confirmed in the email subject
   - **-50** if `SUBJECTSTRINGMATCH` is specified but doesn't match the email subject
   - **-100** for short patterns (≤5 chars) that lack subject confirmation
   - Only accepts matches with **positive scores** (prevents false positives from short patterns like MSC-01's `_OR_`, `_AM_`)
   - If accepted: reads column mappings from `GP_MAP_TEMPLATE_MAPPING`, writes to `GP_SCHEMA_CACHE` with `SCHEMA_SOURCE = 'TEMPLATE'` and `CONFIDENCE_SCORE = 1.0`

2. **AI Fallback:** If no template scores positive, falls back to AI inference (mistral-large2)
   to discover column positions. Sets `SCHEMA_SOURCE = 'AI_DISCOVERED'`.

**Key rule:** MSC-01 templates always come from Riccardo.Conteduca@aristocrat.com with "MSC" in the
subject. The scoring system ensures their short filename patterns only match when subject confirms.

### Routing by SCHEMA_SOURCE

| SCHEMA_SOURCE | Destination Table | Behavior |
|---------------|-------------------|----------|
| `TEMPLATE` | `GP_RAW_GAME_PERFORMANCE` | Trusted — loaded directly with inline multi-account resolution |
| `AI_DISCOVERED` | `GP_RAW_GAME_PERFORMANCE_REVIEW` | Needs human review before promotion |

### GP_RAW_DOCUMENTS New Columns

| Column | Type | Purpose |
|--------|------|---------|
| TEMPLATE_ID | VARCHAR(50) | Matched template ID (e.g., BOY-04) |
| SCHEMA_SOURCE | VARCHAR(20) | `'TEMPLATE'` or `'AI_DISCOVERED'` |

---

## Review Table: GP_RAW_GAME_PERFORMANCE_REVIEW

Same 73-column structure as `GP_RAW_GAME_PERFORMANCE` plus review workflow columns:

| Column | Type | Purpose |
|--------|------|---------|
| REVIEW_REASON | VARCHAR(500) | Why it needs review (e.g., "AI-discovered schema - no template match found") |
| REVIEW_STATUS | VARCHAR(50) | `'PENDING'`, `'APPROVED'`, `'REJECTED'` |
| REVIEW_NOTES | VARCHAR(16777216) | Analyst notes |
| REVIEWED_BY | VARCHAR(255) | Who reviewed |
| REVIEWED_AT | TIMESTAMP_NTZ | When reviewed |

Files routed here need an analyst to verify the AI-mapped columns are correct before the
data can be moved to `GP_RAW_GAME_PERFORMANCE`. This prevents mismapped data from entering
the production pipeline.

---

## Review Validation & Auto-Promotion

When files land in `GP_RAW_GAME_PERFORMANCE_REVIEW` (AI-discovered schema), they can be
automatically validated and promoted using serial number matching against the legacy
`INGESTED_INSIGHTS.RAW_GAME_PERFORMANCE` table.

### GP_VALIDATE_REVIEW_AGAINST_INSIGHTS()

Compares each file's serial numbers against all accounts in insights:
- **Single account match >= 90%** -> `PROMOTE` (correct account identified)
- **Multi-account aggregate >= 85%** -> `PROMOTE_MULTI` (multi-property file)
- **50-90%** -> `REVIEW` (needs manual check)
- **< 50%** -> `NO_MATCH` (new customer, no history)

Results stored in `GP_REVIEW_VALIDATION_RESULTS`.

### GP_PROMOTE_REVIEWED_FILES()

For `PROMOTE` files:
- Auto-creates template in `GP_MAP_ACCOUNT_TEMPLATE` + `GP_MAP_TEMPLATE_MAPPING`
- Corrects the account number and moves data from review to RAW

For `PROMOTE_MULTI` files:
- Creates template with `ACCOUNTNUMBER = 'MULTI'`
- Resolves per-row account numbers by matching serials back to insights
- Auto-creates `GP_MAP_ACCOUNT_FROM_FILE` entries for each property
- Moves data with correct per-property account numbers

### Usage
```sql
CALL GP_VALIDATE_REVIEW_AGAINST_INSIGHTS();
SELECT * FROM GP_REVIEW_VALIDATION_RESULTS;
CALL GP_PROMOTE_REVIEWED_FILES();
CALL GP_PROMOTE_TO_GAME_PERFORMANCE();
```

---

## Legacy File Support (.xls / .csv)

### GP_EXTRACT_LEGACY_TO_JSON(stage_name, file_path, file_name)

Handles file formats not supported by openpyxl:
- **`.xls`** (Excel 97-2003): Uses `xlrd` v1.2.0 (BIFF format support)
- **`.csv`**: Uses Python `csv` module with comma delimiter

Outputs in the exact same format as `GP_EXTRACT_EXCEL_TO_JSON` -- inserts into
`GP_RAW_DOCUMENTS` with RAW_JSON, SAMPLE_CONTENT, SHEET_NAMES, ROW_COUNT.

**Note:** Semicolon-delimited CSVs (e.g., Penn ReelMetrics SPR exports) are not
supported by the csv reader. These are handled via their `.xlsx` counterparts.

---

## ATI Mailbox to Snowflake (Local Script)

`ATI Mailbox to Snowflake.py` reads emails from a shared Outlook mailbox, extracts
attachments, uploads to the Snowflake stage, and loads email metadata.

### Key behaviors:
- Filenames are sanitized: all characters except `A-Za-z0-9._-` are replaced with `_`
  (prevents PUT command parse errors from spaces/commas/special chars)
- Emails are moved to "Loaded into Snowflake" folder on success, "Failed Emails" on failure
- Metadata loaded to `GP_OUTLOOK_EMAIL_METADATA` via `write_pandas`
- File path: `C:\temp\outlook_email_export\attachments\`

---

## Translation Rules

`GP_TRANSLATE_NON_ENGLISH` applies these rules:
- **Template-matched docs (`SCHEMA_SOURCE = 'TEMPLATE'`):** Game titles are translated if non-English.
  LOCATION field is **never** translated (contains property codes like "BPC", "OR" that would be corrupted).
- **AI-discovered docs:** Game titles are translated. Location values are only translated if
  longer than 4 characters (short codes are likely abbreviations, not foreign text).

---

## Known Issues

1. **Deprecated AI model:** `claude-3-7-sonnet` was deprecated April 28, 2026. All GP_ procedures now use `mistral-large2`.
2. ~~**Table name mismatch:**~~ **RESOLVED.** All procedures now use `GP_` prefix.
3. **GP_INGEST_EMAIL_METADATA:** Has syntax issues with filenames containing hyphens. Manual GP_EMAIL_METADATA insert works as a workaround.
4. **ATI-02 template:** Tab name is "April" - will need dynamic tab name handling for other months (or separate tab per month).
5. ~~**Schema discovery ignores templates:**~~ **RESOLVED** (June 2026) — now uses score-based multi-field matching.
6. ~~**Multi-account resolution wrong column:**~~ **RESOLVED** (June 2026).
7. ~~**Translation corrupts property codes:**~~ **RESOLVED** (June 2026).
8. ~~**MSC-01 false positive matches:**~~ **RESOLVED** (June 12, 2026) — Score-based matching now requires subject confirmation for short filename patterns. MSC-01 files always have "MSC" in the email subject.
9. **TEMPLATE_TO_EXTRACTED mapping gaps:** `Or_Zone_Bank_Location` is not in the mapping dictionary in `GP_DISCOVER_SCHEMA`. Location data extracts but may not reach the final table for some templates.
10. **Per-day vs total field ambiguity:** Both `Or_Coin_In_Amount` and `Or_Coin_In_Per_Day` map to the same extracted field `"coin_in"`. The load procedure only outputs to `Or_Coin_In_Amount`. For reports that provide per-day values, the data lands in the wrong column.

---

## Configuration

| Setting | Value |
|---------|-------|
| Connection | DATA_CLOUD |
| Database | EDI_BU_EDI_LB_GAMING_DB |
| Schema | GAME_PERFORMANCE |
| Stage | @EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_OUTLOOK_EMAIL_ATTACHMENTS_STAGE |
| Landing Table | GP_RAW_GAME_PERFORMANCE (template-matched, trusted) |
| Review Table | GP_RAW_GAME_PERFORMANCE_REVIEW (AI-discovered, needs validation) |
| Stage Table | GP_GAME_PERFORMANCE (validated, deduplicated) |
| Exclusion Table | GP_EXCLUDED_FROM_STAGE (validation/dedup failures) |
| Validation Results | GP_REVIEW_VALIDATION_RESULTS (serial-match scoring) |
| File Log | GP_STAGE_FILE_LOG (tracks processing status per file) |
| Promotion Proc | GP_PROMOTE_TO_GAME_PERFORMANCE() (run after each load) |
| Review Validation | GP_VALIDATE_REVIEW_AGAINST_INSIGHTS() |
| Review Promotion | GP_PROMOTE_REVIEWED_FILES() |
| Excel Extraction | GP_EXTRACT_EXCEL_TO_JSON() (.xlsx/.xlsm) |
| Legacy Extraction | GP_EXTRACT_LEGACY_TO_JSON() (.xls/.csv) |
| Schema Discovery | GP_DISCOVER_SCHEMA() (score-based template + AI fallback) |
| Data Extraction | GP_EXTRACT_DATA_WITH_SCHEMA() |
| Load to RAW | GP_LOAD_RAW_GAME_PERFORMANCE() |
| AI Model | mistral-large2 (or newer when available) |
| Python Packages | extract-msg (local), openpyxl (Snowflake), xlrd 1.2.0 (Snowflake) |
| Local Script | ATI Mailbox to Snowflake.py (Outlook -> Stage) |
