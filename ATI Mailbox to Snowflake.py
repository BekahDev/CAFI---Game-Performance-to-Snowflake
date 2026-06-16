import os
import re
import json
import datetime
from pathlib import Path

import pandas as pd
import win32com.client
import snowflake.connector
from snowflake.connector import pandas_tools
import keyring
#import gds_tools a
import snowflake.connector as sc


# -----------------------------
# CONFIG
# -----------------------------
SHARED_MAILBOX = "Saus-AmigoTab-Pro@aristocrat.com"
FOLDER_PATH = ["Inbox", "Bekah Test"]

# SNOWFLAKE_ROLE = "EDI_BU_EDI_LB_GAMING_DB_USER_AR"
# SNOWFLAKE_ACCOUNT = "ARISTOCRAT-DATA_CLOUD"
# SNOWFLAKE_USER = "BEKAH.RUSSELL@ARISTOCRAT.COM"
# #SNOWFLAKE_PASSWORD = os.getenv("SNOWFLAKE_PASSWORD")

#SNOWFLAKE_PASSWORD = keyring.get_password("snowflake", "BEKAH.RUSSELL@ARISTOCRAT.COM")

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


def get_shared_outlook_folder(outlook, mailbox_name, folder_path):
    recipient = outlook.CreateRecipient(mailbox_name)
    recipient.Resolve()

    if not recipient.Resolved:
        raise ValueError(f"Could not resolve mailbox: {mailbox_name}")

    folder = outlook.GetSharedDefaultFolder(recipient, 6)  # 6 = Inbox

    # Already starts at Inbox
    parts = folder_path[1:] if folder_path[0].lower() == "inbox" else folder_path

    for part in parts:
        folder = folder.Folders[part]

    return folder


def save_attachments(msg, message_key):
    saved_files = []

    for i in range(1, msg.Attachments.Count + 1):
        attachment = msg.Attachments.Item(i)
        filename = safe_filename(attachment.FileName)
        local_path = ATTACHMENT_DIR / f"{message_key}_{i}_{filename}"

        attachment.SaveAsFile(str(local_path))
        saved_files.append(str(local_path))

    return saved_files


def create_metadata_table_if_needed(cur):
    cur.execute(f"""
        CREATE TABLE IF NOT EXISTS {SNOWFLAKE_DATABASE}.{SNOWFLAKE_SCHEMA}.{SNOWFLAKE_METADATA_TABLE} (
            ENTRY_ID VARCHAR,
            SUBJECT VARCHAR,
            SENDER_NAME VARCHAR,
            SENDER_EMAIL VARCHAR,
            SENT_ON TIMESTAMP_NTZ,
            RECEIVED_TIME TIMESTAMP_NTZ,
            SIZE NUMBER,
            UNREAD BOOLEAN,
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
    p = Path(file_path)
    clean_name = re.sub(r'[^A-Za-z0-9._\-]', '_', p.name)
    if clean_name != p.name:
        new_path = p.parent / clean_name
        p.rename(new_path)
        p = new_path
    normalized = str(p).replace("\\", "/")
    cur.execute(f"PUT file://{normalized} {SNOWFLAKE_STAGE}/attachments AUTO_COMPRESS=FALSE OVERWRITE=TRUE")

def get_or_create_subfolder(parent_folder, folder_name):
    """
    Returns an Outlook subfolder under parent_folder.
    Creates it if it does not already exist.
    """
    try:
        return parent_folder.Folders[folder_name]
    except Exception:
        return parent_folder.Folders.Add(folder_name)
def move_messages(messages_to_move, destination_folder):
    """
    Moves Outlook messages to destination_folder.
    Keeps going if one message fails to move.
    """
    for msg in messages_to_move:
        try:
            msg.Move(destination_folder)
        except Exception as e:
            try:
                subject = msg.Subject
            except Exception:
                subject = "Unknown subject"

            print(f"Failed to move email '{subject}': {e}")

def main():
    LOCAL_EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    ATTACHMENT_DIR.mkdir(parents=True, exist_ok=True)

    outlook = win32com.client.Dispatch("Outlook.Application").GetNamespace("MAPI")
    folder = get_shared_outlook_folder(outlook, SHARED_MAILBOX, FOLDER_PATH)

    loaded_folder = get_or_create_subfolder(folder, "Loaded into Snowflake")
    failed_folder = get_or_create_subfolder(folder, "Failed Emails")

    messages = folder.Items
    messages.Sort("[ReceivedTime]", True)

    rows = []
    successful_messages = []
    failed_messages = []

    for idx, msg in enumerate(messages):
       # print("WE here now.")

        if idx >= 50:
            break

        try:
            received = msg.ReceivedTime
            sent = msg.SentOn

            message_key = safe_filename(
                f"{received.strftime('%Y%m%d_%H%M%S')}_{msg.EntryID[:12]}"
            )

            attachment_paths = save_attachments(msg, message_key)

            rows.append({
                "MESSAGE_ID": msg.EntryID,
                "SUBJECT": msg.Subject,
                "SENDER_NAME": msg.SenderName,
                "SENDER_EMAIL": msg.SenderEmailAddress,
                "RECEIVED_TS": received.replace(tzinfo=None) if received else None,
                "SIZE": msg.Size,
                "HAS_ATTACHMENTS": msg.Attachments.Count > 0,
                "ATTACHMENT_COUNT": msg.Attachments.Count,
                "ATTACHMENT_PATHS": json.dumps(attachment_paths),
                "BODY_PREVIEW": msg.Body[:500] if msg.Body else None,
                "ETL_LOAD_TS": datetime.datetime.now()
            })

            successful_messages.append(msg)

        except Exception as e:
            print(f"Error reading message: {e}")
            failed_messages.append(msg)

    df = pd.DataFrame(rows)

    ctx = None
    cur = None
    snowflake_error = None
    load_succeeded = False

    try:
        ctx = get_snowflake_connection(
            SNOWFLAKE_WAREHOUSE,
            SNOWFLAKE_DATABASE,
            SNOWFLAKE_SCHEMA,
            SNOWFLAKE_METADATA_TABLE
        )

        cur = ctx.cursor()

        create_stage_if_needed(cur)
        create_metadata_table_if_needed(cur)

        if not df.empty:
            success, nchunks, nrows, _ = pandas_tools.write_pandas(
                ctx,
                df,
                table_name=SNOWFLAKE_METADATA_TABLE,
                database=SNOWFLAKE_DATABASE,
                schema=SNOWFLAKE_SCHEMA,
                use_logical_type=True
            )

            if not success:
                raise RuntimeError("write_pandas returned success=False")

            print(f"Loaded {nrows} metadata rows.")

            for file_path in ATTACHMENT_DIR.glob("*"):
                upload_file_to_stage(cur, file_path)
            print("Uploaded attachments to Snowflake stage.")
        else:
            print("No metadata rows to load.")

        load_succeeded = True

    except Exception as e:
        snowflake_error = e
        print(f"Snowflake load/upload failed: {e}")

    finally:
        if cur is not None:
            cur.close()

        if ctx is not None:
            ctx.close()

    # Move emails only after processing is complete so the Outlook collection
    # is not changed while we are looping through it.
    if load_succeeded:
        move_messages(successful_messages, loaded_folder)
        print(f"Moved {len(successful_messages)} emails to 'Loaded into Snowflake'.")
    else:
        failed_messages.extend(successful_messages)

    move_messages(failed_messages, failed_folder)
    print(f"Moved {len(failed_messages)} emails to 'Failed Emails'.")

    if snowflake_error:
        raise snowflake_error

if __name__ == "__main__":
    main()
#meow