import os
import re
import json
import base64
import datetime
from pathlib import Path

import msal
import requests
import pandas as pd
import snowflake.connector
from snowflake.connector import pandas_tools
import snowflake.connector as sc


SHARED_MAILBOX = "ati.performance@aristocrat.com"
MAIL_FOLDER_NAME = "Performance Files"

TENANT_ID = "c70bd33c-499a-46b7-aa9d-b0ff7510fc93"
CLIENT_ID = "your-app-client-id"
CLIENT_SECRET = "your-client-secret"

SNOWFLAKE_ACCOUNT = "your-snowflake-account"
SNOWFLAKE_USER = "your-snowflake-user"
SNOWFLAKE_PASSWORD = "your-snowflake-password"
SNOWFLAKE_ROLE = "your-role"

SNOWFLAKE_WAREHOUSE = "EDI_BU_EDI_LB_GAMING_DB_WH"
SNOWFLAKE_DATABASE = "EDI_BU_EDI_LB_GAMING_DB"
SNOWFLAKE_SCHEMA = "GAME_PERFORMANCE"
SNOWFLAKE_METADATA_TABLE = "GP_OUTLOOK_EMAIL_METADATA"
SNOWFLAKE_STAGE = "@EDI_BU_EDI_LB_GAMING_DB.GAME_PERFORMANCE.GP_OUTLOOK_EMAIL_ATTACHMENTS_STAGE"

LOCAL_EXPORT_DIR = Path(r"C:\temp\outlook_email_export")
ATTACHMENT_DIR = LOCAL_EXPORT_DIR / "attachments"

def get_snowflake_connection(snowflake_warehouse,snowflake_database,snowflake_schema,snowflake_table_name):
    
    """
    This function returs ctx(context) for Snowflake 
    """
    private_key_file = r"\\uslv-ctab-01\SSDT Projects\Utilities\SnowflakeKey\global_data_solution_sa_rsa_key.p8"
    private_key_file_pwd = 'xQIcFRTCVSVCPSNOWSOL'

    conn_params = {
        'account': 'ARISTOCRAT-DATA_CLOUD',
        'user': 'GLOBAL_DATA_SOLUTIONS_SA',
        'authenticator': 'SNOWFLAKE_JWT',
        'private_key_file': private_key_file,
        'private_key_file_pwd':private_key_file_pwd,
        'warehouse': snowflake_warehouse,
        'database': snowflake_database,
        'schema': snowflake_schema,
        'table' : snowflake_table_name
    }

    ctx = sc.connect(**conn_params)
    return ctx;


def safe_filename(value, max_len=120):
    value = value or "unknown"
    value = re.sub(r'[<>:"/\\|?*]', "_", value)
    value = re.sub(r"\s+", " ", value).strip()
    return value[:max_len]


def get_graph_token():
    app = msal.ConfidentialClientApplication(
        CLIENT_ID,
        authority=f"https://login.microsoftonline.com/{TENANT_ID}",
        client_credential=CLIENT_SECRET
    )

    result = app.acquire_token_for_client(
        scopes=["https://graph.microsoft.com/.default"]
    )

    if "access_token" not in result:
        raise RuntimeError(f"Could not get Graph token: {result}")

    return result["access_token"]


def graph_get(url, token):
    response = requests.get(
        url,
        headers={"Authorization": f"Bearer {token}"}
    )
    response.raise_for_status()
    return response.json()


def find_child_folder_id(token, parent_folder_id, folder_name):
    url = (
        f"https://graph.microsoft.com/v1.0/users/{SHARED_MAILBOX}"
        f"/mailFolders/{parent_folder_id}/childFolders"
        f"?$select=id,displayName"
    )

    while url:
        data = graph_get(url, token)

        for folder in data.get("value", []):
            if folder["displayName"].lower() == folder_name.lower():
                return folder["id"]

        url = data.get("@odata.nextLink")

    raise ValueError(f"Could not find folder: {folder_name}")


def get_performance_folder_id(token):
    inbox_url = (
        f"https://graph.microsoft.com/v1.0/users/{SHARED_MAILBOX}"
        f"/mailFolders/inbox?$select=id,displayName"
    )

    inbox = graph_get(inbox_url, token)
    return find_child_folder_id(token, inbox["id"], MAIL_FOLDER_NAME)


def get_messages(token, folder_id, limit=50):
    url = (
        f"https://graph.microsoft.com/v1.0/users/{SHARED_MAILBOX}"
        f"/mailFolders/{folder_id}/messages"
        f"?$top={limit}"
        f"&$orderby=receivedDateTime desc"
        f"&$select=id,subject,from,sender,receivedDateTime,sentDateTime,"
        f"bodyPreview,hasAttachments,isRead,internetMessageId"
    )

    return graph_get(url, token).get("value", [])


def save_message_attachments(token, message_id, message_key):
    saved_files = []

    url = (
        f"https://graph.microsoft.com/v1.0/users/{SHARED_MAILBOX}"
        f"/messages/{message_id}/attachments"
    )

    data = graph_get(url, token)

    for i, attachment in enumerate(data.get("value", []), start=1):
        if attachment.get("@odata.type") != "#microsoft.graph.fileAttachment":
            continue

        filename = safe_filename(attachment.get("name"))
        local_path = ATTACHMENT_DIR / f"{message_key}_{i}_{filename}"

        content_bytes = attachment.get("contentBytes")
        if not content_bytes:
            continue

        with open(local_path, "wb") as f:
            f.write(base64.b64decode(content_bytes))

        saved_files.append(str(local_path))

    return saved_files


def create_metadata_table_if_needed(cur):
    cur.execute(f"""
        CREATE TABLE IF NOT EXISTS {SNOWFLAKE_DATABASE}.{SNOWFLAKE_SCHEMA}.{SNOWFLAKE_METADATA_TABLE} (
            MESSAGE_ID VARCHAR,
            INTERNET_MESSAGE_ID VARCHAR,
            SUBJECT VARCHAR,
            SENDER_NAME VARCHAR,
            SENDER_EMAIL VARCHAR,
            SENT_ON TIMESTAMP_NTZ,
            RECEIVED_TIME TIMESTAMP_NTZ,
            IS_READ BOOLEAN,
            HAS_ATTACHMENTS BOOLEAN,
            ATTACHMENT_COUNT NUMBER,
            ATTACHMENT_PATHS VARCHAR,
            BODY_PREVIEW VARCHAR,
            ETL_LOAD_TS TIMESTAMP_NTZ
        )
    """)


def create_stage_if_needed(cur):
    cur.execute(f"""
        CREATE STAGE IF NOT EXISTS {SNOWFLAKE_DATABASE}.{SNOWFLAKE_SCHEMA}.GP_OUTLOOK_EMAIL_ATTACHMENTS_STAGE
    """)


def upload_file_to_stage(cur, file_path):
    file_uri = Path(file_path).as_posix()

    cur.execute(f"""
        PUT 'file://{file_uri}'
        {SNOWFLAKE_STAGE}/attachments
        AUTO_COMPRESS=FALSE
        OVERWRITE=TRUE
    """)


def main():
    LOCAL_EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    ATTACHMENT_DIR.mkdir(parents=True, exist_ok=True)

    token = get_graph_token()
    folder_id = get_performance_folder_id(token)
    messages = get_messages(token, folder_id, limit=50)

    rows = []
    files_from_this_run = []

    for msg in messages:
        received = msg.get("receivedDateTime")
        message_id = msg["id"]

        message_key = safe_filename(
            f"{received.replace(':', '').replace('-', '')[:15]}_{message_id[:12]}"
        )

        attachment_paths = []
        if msg.get("hasAttachments"):
            attachment_paths = save_message_attachments(token, message_id, message_key)
            files_from_this_run.extend(attachment_paths)

        sender = msg.get("from", {}).get("emailAddress", {})

        rows.append({
            "MESSAGE_ID": message_id,
            "INTERNET_MESSAGE_ID": msg.get("internetMessageId"),
            "SUBJECT": msg.get("subject"),
            "SENDER_NAME": sender.get("name"),
            "SENDER_EMAIL": sender.get("address"),
            "SENT_ON": msg.get("sentDateTime"),
            "RECEIVED_TIME": received,
            "IS_READ": msg.get("isRead"),
            "HAS_ATTACHMENTS": msg.get("hasAttachments"),
            "ATTACHMENT_COUNT": len(attachment_paths),
            "ATTACHMENT_PATHS": json.dumps(attachment_paths),
            "BODY_PREVIEW": msg.get("bodyPreview"),
            "ETL_LOAD_TS": datetime.datetime.now()
        })

    df = pd.DataFrame(rows)

    # ctx = snowflake.connector.connect(
    #     account=SNOWFLAKE_ACCOUNT,
    #     user=SNOWFLAKE_USER,
    #     password=SNOWFLAKE_PASSWORD,
    #     role=SNOWFLAKE_ROLE,
    #     warehouse=SNOWFLAKE_WAREHOUSE,
    #     database=SNOWFLAKE_DATABASE,
    #     schema=SNOWFLAKE_SCHEMA
    # )
    ctx = get_snowflake_connection(
        SNOWFLAKE_WAREHOUSE,
        SNOWFLAKE_DATABASE,
        SNOWFLAKE_SCHEMA,
        SNOWFLAKE_METADATA_TABLE
    )
#     
    cur = ctx.cursor()

    try:
        create_stage_if_needed(cur)
        create_metadata_table_if_needed(cur)

        success, nchunks, nrows, _ = pandas_tools.write_pandas(
            ctx,
            df,
            table_name=SNOWFLAKE_METADATA_TABLE,
            database=SNOWFLAKE_DATABASE,
            schema=SNOWFLAKE_SCHEMA,
            use_logical_type=True
        )

        print(f"Loaded {nrows} metadata rows.")

        for file_path in files_from_this_run:
            upload_file_to_stage(cur, file_path)

        print(f"Uploaded {len(files_from_this_run)} attachments to Snowflake stage.")

    finally:
        cur.close()
        ctx.close()


if __name__ == "__main__":
    main()
