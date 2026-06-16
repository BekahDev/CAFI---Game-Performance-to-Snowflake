

# Email Metadata Sidecar File Specification

A specification for the JSON metadata file that Power Automate produces alongside each Excel game performance file before uploading to the Snowflake stage.

## Purpose

When Excel files arrive via email, critical context needed for processing lives in the email itself (sender, subject, body) and in SharePoint tracking fields. This sidecar file captures that context so the Snowflake pipeline can use it for:

- **Customer identification** -- email domain, subject line patterns
- **Reporting period inference** -- dates mentioned in subject/body
- **Duplicate detection** -- tracking which emails produced which files
- **Audit trail** -- linking processed data back to source emails

## File Naming Convention

The JSON file must share the same base name as its corresponding Excel file with a `_metadata.json` suffix.

Examples:

| Excel File | Metadata File |
|------------|---------------|
| `ATI_January_2026_Customer3_Numbers.xlsx` | `ATI_January_2026_Customer3_Numbers_metadata.json` |
| `Boyd_Fremont_Jan2026_GP.xlsx` | `Boyd_Fremont_Jan2026_GP_metadata.json` |

Both files are uploaded to the same Snowflake stage (`@EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_OUTLOOK_EMAIL_ATTACHMENTS_STAGE`).

## JSON Schema

All fields are strings unless otherwise noted.

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `sharepoint_id` | string | Yes | Unique SharePoint library record ID for this file |
| `email_subject` | string | Yes | Full email subject line |
| `email_body` | string | No | Email body text (populated when `use_email_body` is true) |
| `email_from` | string | Yes | Sender email address |
| `email_to` | string[] | No | Recipient email addresses |
| `email_cc` | string[] | No | CC email addresses |
| `email_date` | string | Yes | Email received date in ISO 8601 format (`YYYY-MM-DDTHH:MM:SSZ`) |
| `original_filename` | string | Yes | Original attachment filename as received in email |
| `sharepoint_folder_path` | string | No | SharePoint folder the file was moved to |
| `use_email_body` | boolean | No | Flag indicating email body contains data values (e.g., house coin index). Default `false` |
| `notes` | string | No | Manual notes added by the team during SharePoint review |
| `attachment_count` | number | No | Total number of attachments in the source email |
| `attachment_index` | number | No | 1-based index of this file among the email's attachments |

### Field Details

**`sharepoint_id`** -- This is the list item ID assigned by SharePoint when the file is added to the document library. It serves as the primary cross-reference between SharePoint tracking and Snowflake ingestion.

**`email_date`** -- Must be in UTC. Power Automate should convert the email's received timestamp to UTC before writing. Example: `2026-02-12T09:34:00Z`.

**`use_email_body`** -- When `true`, the `email_body` field is populated with the full email body text. This applies to cases where operators include data values directly in the email (e.g., house coin index, notes about serial numbering changes) rather than solely in attachments. When `false`, `email_body` may be omitted or set to an empty string.

**`attachment_count` and `attachment_index`** -- These fields support multi-attachment emails. `attachment_index` is 1-based (the first attachment is `1`). When an email contains three attachments, Power Automate produces three separate metadata JSON files, each with `attachment_count: 3` and a distinct `attachment_index` (1, 2, or 3).

## Example Files

### Example 1: Single-Attachment Email

A standard monthly game performance file from a single operator property.

```json
{
  "sharepoint_id": "SP-2026-00847",
  "email_subject": "ATI January 2026 Customer3's Numbers",
  "email_body": "",
  "email_from": "reporting@customer3casino.com",
  "email_to": ["gameperformance@aristocrat.com"],
  "email_cc": ["david.pring@aristocrat.com"],
  "email_date": "2026-02-12T09:34:00Z",
  "original_filename": "ATI January 2026 Customer3's Numbers.xlsx",
  "sharepoint_folder_path": "/GamePerformance/Inbox/NorthAmerica",
  "use_email_body": false,
  "notes": "",
  "attachment_count": 1,
  "attachment_index": 1
}
```

### Example 2: Multi-Attachment Email with Body Data

An email containing three property files where the email body includes relevant data values (house coin index) and operational notes.

```json
{
  "sharepoint_id": "SP-2026-01203",
  "email_subject": "Boyd Gaming - Jan 2026 GP Files (3 properties)",
  "email_body": "Hi team, attached are January files for our 3 Nevada properties. House coin index for all: 1.15. Please note Fremont updated their serial numbering scheme this month.",
  "email_from": "john.smith@boydgaming.com",
  "email_to": ["gameperformance@aristocrat.com"],
  "email_cc": [],
  "email_date": "2026-02-05T14:22:00Z",
  "original_filename": "Boyd_Fremont_Jan2026_GP.xlsx",
  "sharepoint_folder_path": "/GamePerformance/Inbox/NorthAmerica",
  "use_email_body": true,
  "notes": "3 files from Boyd - Fremont, Orleans, Suncoast. Serial numbering changed for Fremont.",
  "attachment_count": 3,
  "attachment_index": 1
}
```

The other two attachments from this same email would produce their own metadata files (`Boyd_Orleans_Jan2026_GP_metadata.json` and `Boyd_Suncoast_Jan2026_GP_metadata.json`), each with `attachment_count: 3` and `attachment_index` values of `2` and `3` respectively. The `sharepoint_id`, `email_body`, and `notes` fields would differ per file based on their individual SharePoint records.

## Power Automate Implementation Notes

### Flow Trigger

The flow triggers when a new email arrives in the designated game performance inbox folder in Outlook. This is the same trigger used by the existing SharePoint filing process.

### Metadata File Generation

For each attachment in the incoming email:

1. Extract the attachment and save it to the appropriate SharePoint folder (existing behavior).
2. Capture the SharePoint list item ID assigned to the file.
3. Construct the JSON metadata object using fields from the email envelope and the SharePoint record.
4. Write the JSON to a file named `{attachment_base_name}_metadata.json`.
5. Upload both the Excel file and its metadata JSON to the Snowflake stage (`@EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_OUTLOOK_EMAIL_ATTACHMENTS_STAGE`).

### Field Population Rules

- **`sharepoint_id`** -- Use the SharePoint list item ID created when the file is saved to the document library.
- **`email_subject`** -- Use the `Subject` property from the trigger email. No transformation needed.
- **`email_from`** -- Use the `From` property from the trigger email.
- **`email_to`** and **`email_cc`** -- Parse the `To` and `CC` fields into arrays of email address strings.
- **`email_date`** -- Use the `ReceivedDateTime` property, converted to UTC ISO 8601 format.
- **`original_filename`** -- Use the attachment's `Name` property exactly as received.
- **`use_email_body`** -- Set based on the existing flag process. The team marks emails that contain body-level data before the flow processes them. If the flag is set, populate `email_body` with the plain-text body content; otherwise set `use_email_body` to `false` and leave `email_body` as an empty string.
- **`notes`** -- Populated from the SharePoint record if the team has added manual notes. Otherwise set to an empty string.
- **`attachment_count`** -- Use the length of the email's `Attachments` collection.
- **`attachment_index`** -- Use the 1-based position of the current attachment in the loop.

### Upload to Snowflake Stage

Files can reach the Snowflake stage through either of two paths:

1. **SharePoint-to-stage sync** -- If the existing sync process handles the upload, ensure it includes `*_metadata.json` files alongside `*.xlsx` files.
2. **Direct PUT** -- If the flow uploads directly, issue a PUT for both the Excel file and its metadata JSON in the same operation.

## Snowflake Ingestion

### Metadata Ingestion Procedure

The `GP_INGEST_EMAIL_METADATA` stored procedure is responsible for consuming sidecar files from the stage:

1. **Stage scan** -- Lists all files matching the pattern `*_metadata.json` on `@EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_OUTLOOK_EMAIL_ATTACHMENTS_STAGE`.
2. **JSON parse** -- Reads each JSON file and extracts all fields.
3. **Insert** -- Writes parsed records into the `GP_EMAIL_METADATA` table.
4. **File linkage** -- Links each metadata record to the corresponding Excel file in the `GP_RAW_DOCUMENTS` table by matching on `original_filename`.
5. **Cleanup** -- Optionally removes processed metadata files from the stage (or moves them to an archive path).

### Downstream Usage

The following procedures join to `GP_EMAIL_METADATA` for additional processing context:

- **`GP_IDENTIFY_CUSTOMER`** -- Uses `email_from` (domain matching), `email_subject` (pattern matching for operator names), and `sharepoint_folder_path` to determine which casino operator sent the file.
- **`GP_IDENTIFY_REPORTING_PERIOD`** -- Parses `email_subject` and `email_body` for date references (month names, date ranges) to infer the reporting period covered by the file.
- **Duplicate detection** -- Uses `sharepoint_id` and `original_filename` together to detect re-submissions or re-uploads of the same source file.
- **Audit queries** -- Analysts can trace any processed data row back to its source email via `GP_EMAIL_METADATA.sharepoint_id` and the linked `GP_RAW_DOCUMENTS` record.

### GP_EMAIL_METADATA Table Structure

The `GP_EMAIL_METADATA` table should mirror the JSON schema:

```sql
CREATE TABLE IF NOT EXISTS INGESTED_DB.PUBLIC.GP_EMAIL_METADATA (
    METADATA_ID         NUMBER AUTOINCREMENT PRIMARY KEY,
    SHAREPOINT_ID       VARCHAR NOT NULL,
    EMAIL_SUBJECT       VARCHAR NOT NULL,
    EMAIL_BODY          VARCHAR,
    EMAIL_FROM          VARCHAR NOT NULL,
    EMAIL_TO            ARRAY,
    EMAIL_CC            ARRAY,
    EMAIL_DATE          TIMESTAMP_TZ NOT NULL,
    ORIGINAL_FILENAME   VARCHAR NOT NULL,
    SHAREPOINT_FOLDER_PATH VARCHAR,
    USE_EMAIL_BODY      BOOLEAN DEFAULT FALSE,
    NOTES               VARCHAR,
    ATTACHMENT_COUNT    NUMBER,
    ATTACHMENT_INDEX    NUMBER,
    INGESTED_AT         TIMESTAMP_TZ DEFAULT CURRENT_TIMESTAMP(),
    RAW_DOCUMENT_ID     NUMBER,
    CONSTRAINT uq_sharepoint_id UNIQUE (SHAREPOINT_ID)
);
```
