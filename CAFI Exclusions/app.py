import streamlit as st
import pandas as pd
from pathlib import Path
import snowflake.connector
from snowflake.connector import pandas_tools
#from gds_tools import get_snowflake_connection
import snowflake.connector as sc
from datetime import date

SNOWFLAKE_WAREHOUSE = "EDI_BU_EDI_LB_GAMING_DB_WH"
SNOWFLAKE_DATABASE = "EDI_BU_EDI_LB_GAMING_DB"
SNOWFLAKE_SCHEMA = "GAME_PERFORMANCE"
INSIGHTS_SCHEMA = "INGESTED_INSIGHTS"

DB_SCHEMA = f"{SNOWFLAKE_DATABASE}.{SNOWFLAKE_SCHEMA}"
INSIGHTS_DB_SCHEMA = f"{SNOWFLAKE_DATABASE}.{INSIGHTS_SCHEMA}"

EXCLUDED_TABLE = f"{DB_SCHEMA}.GP_EXCLUDED_FROM_STAGE"
RAW_TABLE = f"{DB_SCHEMA}.GP_RAW_GAME_PERFORMANCE"
STAGE_TABLE = f"{DB_SCHEMA}.GP_GAME_PERFORMANCE"

INSIGHTS_TABLE = f"{INSIGHTS_DB_SCHEMA}.RAW_GAME_PERFORMANCE"
COMPARE_TABLE = f"{DB_SCHEMA}.GP_COMPARE_RAW_TO_INSIGHTS"
REVIEW_TABLE = f"{DB_SCHEMA}.GP_RAW_GAME_PERFORMANCE_REVIEW"
FILE_STATUS_TABLE = f"{DB_SCHEMA}.GP_FILE_STATUS"

PROGRAM_TYPE_TABLE_MAP = {
    "Class II": f"{INSIGHTS_DB_SCHEMA}.RAW_GAME_PERFORMANCE",
    "Class III": f"{INSIGHTS_DB_SCHEMA}.RAW_GAME_PERFORMANCE",
    "Test Bank": f"{INSIGHTS_DB_SCHEMA}.RAW_GAME_PERFORMANCE_TEST_BANK",
    "Century Club": f"{INSIGHTS_DB_SCHEMA}.RAW_GAME_PERFORMANCE_TEST_BANK",
    "EMEA": f"{INSIGHTS_DB_SCHEMA}.RAW_EMEA_GAME_PERFORMANCE",
}

PROGRAM_TYPE_OPTIONS = ["All"] + list(PROGRAM_TYPE_TABLE_MAP.keys())


def get_insights_query_source(program_type="All"):
    if program_type != "All":
        table = PROGRAM_TYPE_TABLE_MAP.get(program_type)
        if not table:
            return None, None
        if program_type == "EMEA":
            return table, "OR_ACCOUNT_NUMBER"
        return table, "OR_D365_ACCOUNT_NUMBER"

    parts = []
    seen_tables = set()
    for pt, table in PROGRAM_TYPE_TABLE_MAP.items():
        if table in seen_tables:
            continue
        seen_tables.add(table)
        if pt == "EMEA":
            parts.append(
                f"SELECT OR_REPORTING_DATE, OR_ACCOUNT_NUMBER AS OR_D365_ACCOUNT_NUMBER, "
                f"OR_CUSTOMER_NAME, FILE_NAME, AUDITROWCREATEDATE, OR_CLASS FROM {table}"
            )
        else:
            parts.append(
                f"SELECT OR_REPORTING_DATE, OR_D365_ACCOUNT_NUMBER, "
                f"OR_CUSTOMER_NAME, FILE_NAME, AUDITROWCREATEDATE, OR_CLASS FROM {table}"
            )
    union_sql = " UNION ALL ".join(parts)
    return f"({union_sql})", "OR_D365_ACCOUNT_NUMBER"

COMPARE_DISPLAY_COLUMNS = [
    "ID",
    "RAW_ID",
    "INSIGHTS_ID",
    "OR_REPORTING_DATE",
    "OR_D365_ACCOUNT_NUMBER",
    "OR_SERIAL_NUMBER",
    "OR_CUSTOMER_NAME",
    "OR_GAME_TITLE",
    "MISMATCH_DETAILS",
    "RAW_FILE_NAME",
    "INSIGHTS_FILE_NAME",
    "COMPARISON_TYPE",
]

COMPARE_SELECT_COLUMNS = [
    "ID",
    "RAW_ID",
    "INSIGHTS_ID",
    "OR_REPORTING_DATE",
    "OR_D365_ACCOUNT_NUMBER",
    "OR_SERIAL_NUMBER",
    "OR_CUSTOMER_NAME",
    "OR_GAME_TITLE",
    "MISMATCH_DETAILS::STRING AS MISMATCH_DETAILS",
    "RAW_FILE_NAME",
    "INSIGHTS_FILE_NAME",
    "COMPARISON_TYPE",
]

st.set_page_config(page_title="CAFI - Exclusions", layout="wide")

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
        'client_session_keep_alive': True,
        'warehouse': snowflake_warehouse,
        'database': snowflake_database,
        'schema': snowflake_schema,
        'table' : snowflake_table_name
    }

    ctx = sc.connect(**conn_params)
    return ctx;

@st.cache_resource
def get_connection():
    return get_snowflake_connection(
        SNOWFLAKE_WAREHOUSE, SNOWFLAKE_DATABASE, SNOWFLAKE_SCHEMA, ""
    )


def run_query(sql, params=None):
    try:
        ctx = get_connection()
        cur = ctx.cursor()
        if params:
            cur.execute(sql, params)
        else:
            cur.execute(sql)
        return cur
    except snowflake.connector.errors.ProgrammingError as e:
        if e.errno == 390114:
            get_connection.clear()
            ctx = get_connection()
            cur = ctx.cursor()
            if params:
                cur.execute(sql, params)
            else:
                cur.execute(sql)
            return cur
        raise


def query_to_df(sql, params=None):
    cur = run_query(sql, params)
    columns = [desc[0] for desc in cur.description]
    rows = cur.fetchall()
    return pd.DataFrame(rows, columns=columns)


EDITABLE_COLUMNS = [
    "OR_D365_ACCOUNT_NUMBER", "OR_SERIAL_NUMBER", "OR_CUSTOMER_NAME",
    "OR_GAME_TITLE", "OR_REPORTING_DAYS", "OR_CABINET", "OR_DENOMINATION",
    "OR_COIN_IN_AMOUNT", "OR_ACTUAL_WIN_AMOUNT", "OR_THEO_WIN_AMOUNT",
    "OR_MANUFACTURER", "OR_ASSET_NUMBER",
]

ALL_DATA_COLUMNS = [
    "OR_REPORTING_DATE", "OR_D365_ACCOUNT_NUMBER", "OR_SERIAL_NUMBER",
    "OR_DATE_RECEIVED", "OR_CUSTOMER_NAME", "OR_MANUFACTURER", "OR_GAME_TITLE",
    "OR_REPORTING_DAYS", "OR_ASSET_NUMBER", "OR_CABINET", "OR_DENOMINATION",
    "OR_ZONE_BANK_LOCATION", "OR_ZONE_BANK", "OR_BANK_LOCATION", "OR_ZONE",
    "OR_BANK", "OR_LOCATION", "OR_OCCUPANCY_RATE", "OR_MAX_BET",
    "OR_AVERAGE_BET", "OR_PAY_LINES", "OR_HANDLE_PULLS",
    "OR_SERIAL_MULTI_DENOM", "OR_LEASED_OR_OWNED", "OR_GAME_TYPE", "OR_CLASS",
    "OR_COIN_IN_AMOUNT", "OR_THEO_WIN_AMOUNT", "OR_ACTUAL_WIN_AMOUNT",
    "OR_COIN_IN_HOUSE_AVERAGE", "OR_THEO_WIN_HOUSE_AVERAGE",
    "OR_ACTUAL_WIN_HOUSE_AVERAGE", "OR_COIN_IN_ZONE_AVERAGE",
    "OR_THEO_WIN_ZONE_AVERAGE", "OR_ACTUAL_WIN_ZONE_AVERAGE",
    "OR_COIN_IN_PER_DAY", "OR_THEO_HOLD_PERCENTAGE", "OR_THEO_WIN_PER_DAY",
    "OR_ACTUAL_HOLD_PERCENT", "OR_ACTUAL_WIN_PER_DAY",
    "OR_COIN_IN_HOUSE_INDEX", "OR_THEO_WIN_HOUSE_INDEX",
    "OR_ACTUAL_WIN_HOUSE_INDEX", "OR_UNKNOWN_HOUSE_INDEX",
    "OR_COIN_IN_ZONE_INDEX", "OR_THEO_WIN_ZONE_INDEX",
    "OR_ACTUAL_WIN_ZONE_INDEX", "OR_UNKNOWN_ZONE_INDEX",
    "OR_ACT_WIN_BA", "OR_ACT_WIN_BANK_INDEX", "OR_COIN_IN_BA",
    "OR_COIN_IN_BANK_INDEX", "OR_DENOM_ACTUAL_WIN_HA",
    "OR_DENOM_ACTUAL_WIN_INDEX", "OR_DENOM_COIN_IN_HA",
    "OR_DENOM_COIN_IN_INDEX", "OR_DENOM_THEO_WIN_HA", 
    "OR_DENOM_THEO_WIN_INDEX", "OR_SMOKING", "OR_THEO_WIN_BA",
    "OR_THEO_WIN_BANK_INDEX", "OR_TOTAL_COIN_OUT", "OR_TOTAL_JACKPOTS",
    "OR_VARIATION", "OR_HANDLE_PULLS_PER_DAY", "OR_EMAILADDRESS",
    "OR_CODE", "OR_SHAREPOINT_LINK",
]


@st.cache_data(ttl=300)
def load_excluded_records():
    sql = f"""
        SELECT ID, {', '.join(ALL_DATA_COLUMNS)}, EXCLUSION_REASON, FILE_NAME,
               EXCLUSION_AUDITROWCREATEDATE
        FROM {EXCLUDED_TABLE}
        ORDER BY OR_REPORTING_DATE DESC, OR_D365_ACCOUNT_NUMBER
    """
    return query_to_df(sql)


@st.cache_data(ttl=300)
def load_filter_options():
    sql = f"""
        SELECT DISTINCT OR_D365_ACCOUNT_NUMBER, OR_CUSTOMER_NAME,EXCLUSION_REASON
        FROM {EXCLUDED_TABLE}
        ORDER BY OR_CUSTOMER_NAME
    """
    return query_to_df(sql)
def clean_select_options(df, column_name):
    if df.empty or column_name not in df.columns:
        return ["All"]

    values = df[column_name].dropna().unique().tolist()
    return ["All"] + sorted(values, key=lambda x: str(x))


def to_int(value):
    if pd.isna(value):
        return 0
    return int(value)


def build_gp_filter_where(start_date, account="All", customer="All", exclusion_reason="All", single_month=False):
    clauses = []
    params = []

    if start_date != "All":
        if single_month:
            clauses.append("OR_REPORTING_DATE >= %s")
            params.append(start_date)
            end_date = (pd.Timestamp(start_date) + pd.DateOffset(months=1)).strftime("%Y-%m-%d")
            clauses.append("OR_REPORTING_DATE < %s")
            params.append(end_date)
        else:
            clauses.append("OR_REPORTING_DATE >= %s")
            params.append(start_date)

    if account != "All":
        clauses.append("OR_D365_ACCOUNT_NUMBER = %s")
        params.append(account)

    if customer != "All":
        clauses.append("OR_CUSTOMER_NAME = %s")
        params.append(customer)
    
    if exclusion_reason != "All":
        clauses.append("EXCLUSION_REASON = %s")
        params.append(exclusion_reason)

    if not clauses:
        clauses.append("1=1")

    return " AND ".join(clauses), params


@st.cache_data(ttl=300)
def load_compare_filter_options(start_date):
    all_insights_source, _ = get_insights_query_source("All")
    if start_date != "All":
        date_clause = "WHERE OR_REPORTING_DATE >= %s"
        params = (start_date, start_date, start_date)
    else:
        date_clause = ""
        params = None

    sql = f"""
        SELECT DISTINCT OR_D365_ACCOUNT_NUMBER, OR_CUSTOMER_NAME
        FROM (
            SELECT OR_D365_ACCOUNT_NUMBER, OR_CUSTOMER_NAME
            FROM {COMPARE_TABLE}
            {date_clause}

            UNION

            SELECT OR_D365_ACCOUNT_NUMBER, OR_CUSTOMER_NAME
            FROM {STAGE_TABLE}
            {date_clause}

            UNION

            SELECT OR_D365_ACCOUNT_NUMBER, OR_CUSTOMER_NAME
            FROM {all_insights_source} insights_src
            {date_clause}
        )
        ORDER BY OR_CUSTOMER_NAME, OR_D365_ACCOUNT_NUMBER
    """
    return query_to_df(sql, params=params)


@st.cache_data(ttl=300)
def load_parent_account_options():
    sql = """
        SELECT DISTINCT parent.D_ACCOUNT_NAME AS PARENT_ACCOUNT_NAME
        FROM EDI_BU_EDI_LB_GAMING_DB.INGESTED_INSIGHTS.DIM_ACCOUNT_DETAIL child
        INNER JOIN EDI_BU_EDI_LB_GAMING_DB.INGESTED_INSIGHTS.DIM_ACCOUNT_DETAIL parent
            ON TRIM(child.D_PARENT_CORP_ACCOUNT_NUMBER) = TRIM(parent.D_ACCOUNT_NUMBER)
        WHERE TRIM(child.D_PARENT_CORP_ACCOUNT_NUMBER) != ''
        ORDER BY PARENT_ACCOUNT_NAME
    """
    df = query_to_df(sql)
    if df.empty:
        return ["All"]
    return ["All"] + df["PARENT_ACCOUNT_NAME"].dropna().tolist()


@st.cache_data(ttl=300)
def load_compare_records(start_date, account="All", customer="All", exclusion_reason="All"):
    where_clause, params = build_gp_filter_where(start_date, account, customer, exclusion_reason, single_month=True)

    sql = f"""
        SELECT {', '.join(COMPARE_SELECT_COLUMNS)}
        FROM {COMPARE_TABLE}
        WHERE {where_clause}
        ORDER BY
            OR_REPORTING_DATE DESC,
            OR_D365_ACCOUNT_NUMBER,
            OR_CUSTOMER_NAME,
            ID
        LIMIT 50
    """
    return query_to_df(sql, params=tuple(params))


@st.cache_data(ttl=300)
def load_raw_vs_insights_metric_counts(start_date, account="All", customer="All", exclusion_reason="All", parent_account="All", program_type="All"):
    stage_where, stage_params = build_gp_filter_where(start_date, account, customer, exclusion_reason, single_month=True)
    insights_where, insights_params = build_gp_filter_where(start_date, account, customer, exclusion_reason, single_month=True)

    stage_program_filter = ""
    stage_program_params = []
    if program_type != "All":
        stage_program_filter = "AND OR_PROGRAM_TYPE = %s"
        stage_program_params = [program_type]

    insights_source, insights_acct_col = get_insights_query_source(program_type)

    dim_join = ""
    dim_params = []

    if parent_account != "All":
        dim_join = """
            INNER JOIN EDI_BU_EDI_LB_GAMING_DB.INGESTED_INSIGHTS.DIM_ACCOUNT_DETAIL dim
                ON TRIM(TO_VARCHAR(dim.D_ACCOUNT_NUMBER)) = TRIM(TO_VARCHAR(OR_D365_ACCOUNT_NUMBER))
            INNER JOIN EDI_BU_EDI_LB_GAMING_DB.INGESTED_INSIGHTS.DIM_ACCOUNT_DETAIL parent_dim
                ON TRIM(dim.D_PARENT_CORP_ACCOUNT_NUMBER) = TRIM(parent_dim.D_ACCOUNT_NUMBER)
                AND parent_dim.D_ACCOUNT_NAME = %s
        """
        dim_params = [parent_account]

    insights_acct_filter = insights_where.replace("OR_D365_ACCOUNT_NUMBER", insights_acct_col) if insights_acct_col != "OR_D365_ACCOUNT_NUMBER" else insights_where

    sql = f"""
        WITH counts AS (
            SELECT
                (
                    SELECT COUNT(*)
                    FROM {STAGE_TABLE}
                    {dim_join}
                    WHERE {stage_where} {stage_program_filter}
                ) AS STAGE_ROW_COUNT,

                (
                    SELECT COUNT(*)
                    FROM {insights_source} insights_src
                    {dim_join}
                    WHERE {insights_acct_filter}
                ) AS INSIGHTS_ROW_COUNT,

                (
                    SELECT COUNT(DISTINCT FILE_NAME)
                    FROM {STAGE_TABLE}
                    {dim_join}
                    WHERE {stage_where} {stage_program_filter}
                ) AS STAGE_FILE_COUNT,

                (
                    SELECT COUNT(DISTINCT FILE_NAME)
                    FROM {insights_source} insights_src
                    {dim_join}
                    WHERE {insights_acct_filter}
                ) AS INSIGHTS_FILE_COUNT
        )
        SELECT
            STAGE_ROW_COUNT,
            INSIGHTS_ROW_COUNT,
            STAGE_ROW_COUNT - INSIGHTS_ROW_COUNT AS ROW_COUNT_DIFFERENCE,
            STAGE_FILE_COUNT,
            INSIGHTS_FILE_COUNT
        FROM counts
    """

    params = tuple(dim_params + stage_params + stage_program_params + dim_params + insights_params + dim_params + stage_params + stage_program_params + dim_params + insights_params)
    return query_to_df(sql, params=params)


@st.cache_data(ttl=300)
def load_raw_vs_insights_breakdown(start_date, account="All", customer="All", exclusion_reason="All", parent_account="All", program_type="All"):
    stage_where, stage_params = build_gp_filter_where(start_date, account, customer, exclusion_reason, single_month=True)
    insights_where, insights_params = build_gp_filter_where(start_date, account, customer, exclusion_reason, single_month=True)

    stage_program_filter = ""
    stage_program_params = []
    if program_type != "All":
        stage_program_filter = "AND OR_PROGRAM_TYPE = %s"
        stage_program_params = [program_type]

    insights_source, insights_acct_col = get_insights_query_source(program_type)
    insights_acct_filter = insights_where.replace("OR_D365_ACCOUNT_NUMBER", insights_acct_col) if insights_acct_col != "OR_D365_ACCOUNT_NUMBER" else insights_where

    dim_join = ""
    dim_params_stage = []
    dim_params_insights = []

    if parent_account != "All":
        dim_join = """
            INNER JOIN EDI_BU_EDI_LB_GAMING_DB.INGESTED_INSIGHTS.DIM_ACCOUNT_DETAIL dim
                ON TRIM(TO_VARCHAR(dim.D_ACCOUNT_NUMBER)) = TRIM(TO_VARCHAR(OR_D365_ACCOUNT_NUMBER))
            INNER JOIN EDI_BU_EDI_LB_GAMING_DB.INGESTED_INSIGHTS.DIM_ACCOUNT_DETAIL parent_dim
                ON TRIM(dim.D_PARENT_CORP_ACCOUNT_NUMBER) = TRIM(parent_dim.D_ACCOUNT_NUMBER)
                AND parent_dim.D_ACCOUNT_NAME = %s
        """
        dim_params_stage = [parent_account]
        dim_params_insights = [parent_account]

    sql = f"""
        WITH stage_counts AS (
            SELECT
                OR_REPORTING_DATE,
                TRIM(TO_VARCHAR(OR_D365_ACCOUNT_NUMBER)) AS OR_D365_ACCOUNT_NUMBER,
                COUNT(*) AS STAGE_ROW_COUNT
            FROM {STAGE_TABLE}
            {dim_join}
            WHERE {stage_where} {stage_program_filter}
            GROUP BY
                OR_REPORTING_DATE,
                TRIM(TO_VARCHAR(OR_D365_ACCOUNT_NUMBER))
        ),

        insights_counts AS (
            SELECT
                OR_REPORTING_DATE,
                TRIM(TO_VARCHAR(OR_D365_ACCOUNT_NUMBER)) AS OR_D365_ACCOUNT_NUMBER,
                COUNT(*) AS INSIGHTS_ROW_COUNT
            FROM {insights_source} insights_src
            {dim_join}
            WHERE {insights_acct_filter}
            GROUP BY
                OR_REPORTING_DATE,
                TRIM(TO_VARCHAR(OR_D365_ACCOUNT_NUMBER))
        ),

        combined AS (
            SELECT
                COALESCE(s.OR_REPORTING_DATE, i.OR_REPORTING_DATE) AS OR_REPORTING_DATE,
                COALESCE(s.OR_D365_ACCOUNT_NUMBER, i.OR_D365_ACCOUNT_NUMBER) AS OR_D365_ACCOUNT_NUMBER,
                COALESCE(s.STAGE_ROW_COUNT, 0) AS STAGE_ROW_COUNT,
                COALESCE(i.INSIGHTS_ROW_COUNT, 0) AS INSIGHTS_ROW_COUNT,
                COALESCE(i.INSIGHTS_ROW_COUNT, 0) - COALESCE(s.STAGE_ROW_COUNT, 0) AS ROW_COUNT_DIFFERENCE
            FROM stage_counts s
            FULL OUTER JOIN insights_counts i
                ON s.OR_REPORTING_DATE = i.OR_REPORTING_DATE
                AND s.OR_D365_ACCOUNT_NUMBER = i.OR_D365_ACCOUNT_NUMBER
        )

        SELECT
            c.OR_REPORTING_DATE,
            c.OR_D365_ACCOUNT_NUMBER,
            d.D_ACCOUNT_NAME,
            c.STAGE_ROW_COUNT,
            c.INSIGHTS_ROW_COUNT,
            c.ROW_COUNT_DIFFERENCE
        FROM combined c
        LEFT JOIN EDI_BU_EDI_LB_GAMING_DB.INGESTED_INSIGHTS.DIM_ACCOUNT_DETAIL d
            ON TRIM(TO_VARCHAR(d.D_ACCOUNT_NUMBER)) = c.OR_D365_ACCOUNT_NUMBER
        ORDER BY
            c.OR_REPORTING_DATE DESC,
            d.D_ACCOUNT_NAME,
            c.OR_D365_ACCOUNT_NUMBER
        LIMIT 50
    """

    params = tuple(dim_params_stage + stage_params + stage_program_params + dim_params_insights + insights_params)
    return query_to_df(sql, params=params)


@st.cache_data(ttl=300)
def load_mismatch_counts_by_account_date(start_date, account="All", customer="All", exclusion_reason="All"):
    where_clause, params = build_gp_filter_where(start_date, account, customer, exclusion_reason, single_month=True)

    sql = f"""
        SELECT
            OR_REPORTING_DATE,
            TRIM(TO_VARCHAR(OR_D365_ACCOUNT_NUMBER)) AS OR_D365_ACCOUNT_NUMBER,
            COUNT(*) AS MISMATCH_COUNT
        FROM {COMPARE_TABLE}
        WHERE {where_clause}
        GROUP BY OR_REPORTING_DATE, TRIM(TO_VARCHAR(OR_D365_ACCOUNT_NUMBER))
        ORDER BY OR_REPORTING_DATE DESC
        LIMIT 50
    """
    return query_to_df(sql, params=tuple(params))


@st.cache_data(ttl=300)
def load_mismatch_details_for_row(reporting_date, account_number):
    sql = f"""
        SELECT
            COALESCE(COMPARISON_TYPE, 'UNKNOWN') AS COMPARISON_TYPE,
            COUNT(*) AS TYPE_COUNT
        FROM {COMPARE_TABLE}
        WHERE OR_REPORTING_DATE = %s
          AND TRIM(TO_VARCHAR(OR_D365_ACCOUNT_NUMBER)) = %s
        GROUP BY COALESCE(COMPARISON_TYPE, 'UNKNOWN')
        ORDER BY TYPE_COUNT DESC
    """
    summary_df = query_to_df(sql, params=(reporting_date, account_number))

    detail_sql = f"""
        SELECT {', '.join(COMPARE_SELECT_COLUMNS)}
        FROM {COMPARE_TABLE}
        WHERE OR_REPORTING_DATE = %s
          AND TRIM(TO_VARCHAR(OR_D365_ACCOUNT_NUMBER)) = %s
        ORDER BY COMPARISON_TYPE, ID
    """
    detail_df = query_to_df(detail_sql, params=(reporting_date, account_number))

    return summary_df, detail_df


REVIEW_DISPLAY_COLUMNS = [
    "ID", "OR_REPORTING_DATE", "OR_D365_ACCOUNT_NUMBER", "OR_SERIAL_NUMBER",
    "OR_CUSTOMER_NAME", "OR_GAME_TITLE", "OR_COIN_IN_AMOUNT",
    "OR_ACTUAL_WIN_AMOUNT", "OR_REPORTING_DAYS", "REVIEW_STATUS",
    "REVIEW_REASON", "FILE_NAME",
]

REVIEW_EDITABLE_COLUMNS = [
    "OR_D365_ACCOUNT_NUMBER", "OR_SERIAL_NUMBER", "OR_CUSTOMER_NAME",
    "OR_GAME_TITLE", "OR_REPORTING_DAYS", "OR_CABINET", "OR_DENOMINATION",
    "OR_COIN_IN_AMOUNT", "OR_ACTUAL_WIN_AMOUNT", "OR_THEO_WIN_AMOUNT",
    "OR_MANUFACTURER", "OR_ASSET_NUMBER",
]


@st.cache_data(ttl=300)
def load_review_records(start_date, account="All", customer="All", status="All"):
    clauses = []
    params = []

    if start_date != "All":
        clauses.append("OR_REPORTING_DATE >= %s")
        params.append(start_date)
    if account != "All":
        clauses.append("OR_D365_ACCOUNT_NUMBER = %s")
        params.append(account)
    if customer != "All":
        clauses.append("OR_CUSTOMER_NAME = %s")
        params.append(customer)
    if status != "All":
        clauses.append("REVIEW_STATUS = %s")
        params.append(status)

    if not clauses:
        clauses.append("1=1")

    where_clause = " AND ".join(clauses)

    sql = f"""
        SELECT ID, OR_REPORTING_DATE, OR_D365_ACCOUNT_NUMBER, OR_SERIAL_NUMBER,
               OR_DATE_RECEIVED, OR_CUSTOMER_NAME, OR_MANUFACTURER, OR_GAME_TITLE,
               OR_REPORTING_DAYS, OR_ASSET_NUMBER, OR_CABINET, OR_DENOMINATION,
               OR_COIN_IN_AMOUNT, OR_ACTUAL_WIN_AMOUNT, OR_THEO_WIN_AMOUNT,
               REVIEW_STATUS, REVIEW_REASON, REVIEW_NOTES, REVIEWED_BY, REVIEWED_AT,
               FILE_NAME
        FROM {REVIEW_TABLE}
        WHERE {where_clause}
        ORDER BY OR_REPORTING_DATE DESC, OR_D365_ACCOUNT_NUMBER
    """
    return query_to_df(sql, params=tuple(params))


@st.cache_data(ttl=300)
def load_review_filter_options():
    sql = f"""
        SELECT DISTINCT OR_D365_ACCOUNT_NUMBER, OR_CUSTOMER_NAME, REVIEW_STATUS
        FROM {REVIEW_TABLE}
        ORDER BY OR_CUSTOMER_NAME
    """
    return query_to_df(sql)


def update_review_record(record_id, field_updates):
    set_clauses = []
    params = []
    for col, val in field_updates.items():
        set_clauses.append(f"{col} = %s")
        params.append(val)
    sql = f"UPDATE {REVIEW_TABLE} SET {', '.join(set_clauses)} WHERE ID = %s"
    params.append(int(record_id))
    run_query(sql, params=tuple(params))


@st.cache_data(ttl=300)
def load_file_status_records(status="All", pipeline_step="All"):
    clauses = []
    params = []

    if status != "All":
        clauses.append("STATUS = %s")
        params.append(status)
    if pipeline_step != "All":
        clauses.append("PIPELINE_STEP = %s")
        params.append(pipeline_step)

    where_clause = "WHERE " + " AND ".join(clauses) if clauses else ""

    sql = f"""
        SELECT ID, FILE_NAME, STATUS, PIPELINE_STEP, ERROR_MESSAGE,
               ATTEMPT_NUMBER, CREATED_AT, UPDATED_AT
        FROM {FILE_STATUS_TABLE}
        {where_clause}
        ORDER BY CREATED_AT DESC
    """
    return query_to_df(sql, params=tuple(params) if params else None)


@st.cache_data(ttl=300)
def load_compare_type_counts(start_date, account="All", customer="All"):
    where_clause, params = build_gp_filter_where(start_date, account, customer, single_month=True)

    sql = f"""
        SELECT
            COALESCE(COMPARISON_TYPE, 'UNKNOWN') AS COMPARISON_TYPE,
            COUNT(*) AS ROW_COUNT
        FROM {COMPARE_TABLE}
        WHERE {where_clause}
        GROUP BY COALESCE(COMPARISON_TYPE, 'UNKNOWN')
        ORDER BY ROW_COUNT DESC, COMPARISON_TYPE
    """
    return query_to_df(sql, params=tuple(params))


@st.cache_data(ttl=300)
def load_ingestion_file_summary(program_type="All"):
    extra_filters = []
    params_list = []
    if program_type != "All":
        extra_filters.append("AND OR_PROGRAM_TYPE = %s")
        params_list.append(program_type)
    filter_str = " ".join(extra_filters)
    params = tuple(params_list) if params_list else None

    sql = f"""
        SELECT
            FILE_NAME,
            TRY_TO_TIMESTAMP(REGEXP_SUBSTR(FILE_NAME, '\\\\d{{8}}_\\\\d{{6}}'), 'YYYYMMDD_HH24MISS') AS EMAIL_RECEIVED_AT,
            MIN(AUDITROWCREATEDATE) AS INGESTED_AT,
            COUNT(*) AS ROW_COUNT,
            DATEDIFF('minute',
                TRY_TO_TIMESTAMP(REGEXP_SUBSTR(FILE_NAME, '\\\\d{{8}}_\\\\d{{6}}'), 'YYYYMMDD_HH24MISS'),
                MIN(AUDITROWCREATEDATE)
            ) AS PROCESSING_MINUTES
        FROM {STAGE_TABLE}
        WHERE REGEXP_SUBSTR(FILE_NAME, '\\\\d{{8}}_\\\\d{{6}}') IS NOT NULL
        {filter_str}
        GROUP BY FILE_NAME
        ORDER BY INGESTED_AT DESC
    """
    return query_to_df(sql, params=params)


@st.cache_data(ttl=300)
def load_ingestion_parity_stats(program_type="All"):
    stage_filters = []
    stage_params_list = []
    if program_type != "All":
        stage_filters.append("OR_PROGRAM_TYPE = %s")
        stage_params_list.append(program_type)

    stage_where = "WHERE " + " AND ".join(stage_filters) if stage_filters else ""

    insights_source, _ = get_insights_query_source(program_type)

    sql = f"""
        SELECT
            (SELECT COUNT(DISTINCT FILE_NAME) FROM {STAGE_TABLE} {stage_where}) AS STAGE_FILE_COUNT,
            (SELECT COUNT(DISTINCT FILE_NAME) FROM {insights_source} insights_src) AS INSIGHTS_FILE_COUNT,
            (SELECT COUNT(*) FROM {STAGE_TABLE} {stage_where}) AS STAGE_ROW_COUNT,
            (SELECT COUNT(*) FROM {insights_source} insights_src) AS INSIGHTS_ROW_COUNT
    """
    params = tuple(stage_params_list + stage_params_list)
    return query_to_df(sql, params=params if params else None)


@st.cache_data(ttl=300)
def load_monthly_parity_breakdown(program_type="All"):
    stage_extra_filters = []
    stage_extra_params = []
    if program_type != "All":
        stage_extra_filters.append("AND OR_PROGRAM_TYPE = %s")
        stage_extra_params.append(program_type)
    stage_filter_str = " ".join(stage_extra_filters)

    insights_source, _ = get_insights_query_source(program_type)

    sql = f"""
        WITH stage_monthly AS (
            SELECT
                DATE_TRUNC('MONTH', OR_REPORTING_DATE) AS REPORT_MONTH,
                COUNT(DISTINCT FILE_NAME) AS STAGE_FILES,
                COUNT(*) AS STAGE_ROWS
            FROM {STAGE_TABLE}
            WHERE YEAR(OR_REPORTING_DATE) = YEAR(CURRENT_DATE())
            {stage_filter_str}
            GROUP BY DATE_TRUNC('MONTH', OR_REPORTING_DATE)
        ),
        insights_monthly AS (
            SELECT
                DATE_TRUNC('MONTH', OR_REPORTING_DATE) AS REPORT_MONTH,
                COUNT(DISTINCT FILE_NAME) AS INSIGHTS_FILES,
                COUNT(*) AS INSIGHTS_ROWS
            FROM {insights_source} insights_src
            WHERE YEAR(OR_REPORTING_DATE) = YEAR(CURRENT_DATE())
            GROUP BY DATE_TRUNC('MONTH', OR_REPORTING_DATE)
        )
        SELECT
            COALESCE(s.REPORT_MONTH, i.REPORT_MONTH) AS REPORT_MONTH,
            COALESCE(s.STAGE_FILES, 0) AS SNOW_FILES,
            COALESCE(i.INSIGHTS_FILES, 0) AS INSIGHTS_FILES,
            COALESCE(s.STAGE_ROWS, 0) AS SNOW_ROWS,
            COALESCE(i.INSIGHTS_ROWS, 0) AS INSIGHTS_ROWS
        FROM stage_monthly s
        FULL OUTER JOIN insights_monthly i ON s.REPORT_MONTH = i.REPORT_MONTH
        ORDER BY COALESCE(s.REPORT_MONTH, i.REPORT_MONTH)
    """
    params = tuple(stage_extra_params)
    return query_to_df(sql, params=params if params else None)


@st.cache_data(ttl=300)
def load_ingestion_rate_history(program_type="All"):
    filters = []
    params_list = []
    if program_type != "All":
        filters.append("OR_PROGRAM_TYPE = %s")
        params_list.append(program_type)

    where_clause = "WHERE " + " AND ".join(filters) if filters else ""
    params = tuple(params_list) if params_list else None

    sql = f"""
        WITH daily_ingestion AS (
            SELECT
                AUDITROWCREATEDATE::DATE AS INGESTION_DATE,
                COUNT(DISTINCT FILE_NAME) AS FILES_INGESTED,
                COUNT(*) AS ROWS_INGESTED
            FROM {STAGE_TABLE}
            {where_clause}
            GROUP BY AUDITROWCREATEDATE::DATE
        )
        SELECT
            INGESTION_DATE,
            FILES_INGESTED,
            ROWS_INGESTED
        FROM daily_ingestion
        ORDER BY INGESTION_DATE DESC
        LIMIT 30
    """
    return query_to_df(sql, params=params)


@st.cache_data(ttl=300)
def load_ai_summary_data():
    all_insights_source, _ = get_insights_query_source("All")
    sql = f"""
        WITH monthly_coverage AS (
            SELECT
                DATE_TRUNC('MONTH', s.OR_REPORTING_DATE) AS REPORT_MONTH,
                COUNT(DISTINCT s.FILE_NAME) AS SNOW_FILES,
                COUNT(*) AS SNOW_ROWS
            FROM {STAGE_TABLE} s
            WHERE YEAR(s.OR_REPORTING_DATE) = YEAR(CURRENT_DATE())
            GROUP BY DATE_TRUNC('MONTH', s.OR_REPORTING_DATE)
        ),
        monthly_insights AS (
            SELECT
                DATE_TRUNC('MONTH', i.OR_REPORTING_DATE) AS REPORT_MONTH,
                COUNT(DISTINCT i.FILE_NAME) AS INSIGHTS_FILES,
                COUNT(*) AS INSIGHTS_ROWS
            FROM {all_insights_source} i
            WHERE YEAR(i.OR_REPORTING_DATE) = YEAR(CURRENT_DATE())
            GROUP BY DATE_TRUNC('MONTH', i.OR_REPORTING_DATE)
        ),
        coverage_summary AS (
            SELECT
                TO_CHAR(COALESCE(mc.REPORT_MONTH, mi.REPORT_MONTH), 'YYYY-MM') AS MONTH,
                COALESCE(mc.SNOW_FILES, 0) AS SNOW_FILES,
                COALESCE(mi.INSIGHTS_FILES, 0) AS INSIGHTS_FILES,
                CASE WHEN COALESCE(mi.INSIGHTS_FILES, 0) > 0
                    THEN ROUND(COALESCE(mc.SNOW_FILES, 0) / mi.INSIGHTS_FILES * 100, 1)
                    ELSE 0 END AS FILE_PCT,
                COALESCE(mc.SNOW_ROWS, 0) AS SNOW_ROWS,
                COALESCE(mi.INSIGHTS_ROWS, 0) AS INSIGHTS_ROWS,
                CASE WHEN COALESCE(mi.INSIGHTS_ROWS, 0) > 0
                    THEN ROUND(COALESCE(mc.SNOW_ROWS, 0) / mi.INSIGHTS_ROWS * 100, 1)
                    ELSE 0 END AS ROW_PCT
            FROM monthly_coverage mc
            FULL OUTER JOIN monthly_insights mi ON mc.REPORT_MONTH = mi.REPORT_MONTH
        ),
        exclusion_hotspots AS (
            SELECT
                OR_D365_ACCOUNT_NUMBER,
                OR_CUSTOMER_NAME,
                EXCLUSION_REASON,
                COUNT(*) AS EXCLUSION_COUNT
            FROM {EXCLUDED_TABLE}
            GROUP BY OR_D365_ACCOUNT_NUMBER, OR_CUSTOMER_NAME, EXCLUSION_REASON
            ORDER BY EXCLUSION_COUNT DESC
            LIMIT 5
        ),
        mismatch_hotspots AS (
            SELECT
                OR_D365_ACCOUNT_NUMBER,
                OR_CUSTOMER_NAME,
                COMPARISON_TYPE,
                COUNT(*) AS MISMATCH_COUNT
            FROM {COMPARE_TABLE}
            GROUP BY OR_D365_ACCOUNT_NUMBER, OR_CUSTOMER_NAME, COMPARISON_TYPE
            ORDER BY MISMATCH_COUNT DESC
            LIMIT 5
        ),
        ingestion_recent AS (
            SELECT
                AVG(CASE WHEN AUDITROWCREATEDATE::DATE >= DATEADD('day', -30, CURRENT_DATE()) THEN 1 END) IS NOT NULL AS HAS_RECENT,
                COUNT(CASE WHEN AUDITROWCREATEDATE::DATE >= DATEADD('day', -30, CURRENT_DATE()) THEN 1 END) AS RECENT_30D_ROWS,
                COUNT(CASE WHEN AUDITROWCREATEDATE::DATE >= DATEADD('day', -60, CURRENT_DATE())
                           AND AUDITROWCREATEDATE::DATE < DATEADD('day', -30, CURRENT_DATE()) THEN 1 END) AS PRIOR_30D_ROWS,
                COUNT(DISTINCT CASE WHEN AUDITROWCREATEDATE::DATE >= DATEADD('day', -30, CURRENT_DATE()) THEN FILE_NAME END) AS RECENT_30D_FILES,
                COUNT(DISTINCT CASE WHEN AUDITROWCREATEDATE::DATE >= DATEADD('day', -60, CURRENT_DATE())
                           AND AUDITROWCREATEDATE::DATE < DATEADD('day', -30, CURRENT_DATE()) THEN FILE_NAME END) AS PRIOR_30D_FILES
            FROM {STAGE_TABLE}
        ),
        processing_stats AS (
            SELECT
                MEDIAN(DATEDIFF('minute',
                    TRY_TO_TIMESTAMP(REGEXP_SUBSTR(FILE_NAME, '\\\\d{{8}}_\\\\d{{6}}'), 'YYYYMMDD_HH24MISS'),
                    MIN_AUDIT)) AS MEDIAN_PROCESSING_MIN
            FROM (
                SELECT FILE_NAME, MIN(AUDITROWCREATEDATE) AS MIN_AUDIT
                FROM {STAGE_TABLE}
                WHERE REGEXP_SUBSTR(FILE_NAME, '\\\\d{{8}}_\\\\d{{6}}') IS NOT NULL
                GROUP BY FILE_NAME
            )
        )
        SELECT
            (SELECT ARRAY_AGG(OBJECT_CONSTRUCT('month', MONTH, 'file_pct', FILE_PCT, 'row_pct', ROW_PCT,
                'snow_files', SNOW_FILES, 'insights_files', INSIGHTS_FILES))
             FROM coverage_summary ORDER BY MONTH)::STRING AS COVERAGE_JSON,
            (SELECT ARRAY_AGG(OBJECT_CONSTRUCT('account', OR_D365_ACCOUNT_NUMBER, 'customer', OR_CUSTOMER_NAME,
                'reason', EXCLUSION_REASON, 'count', EXCLUSION_COUNT))
             FROM exclusion_hotspots)::STRING AS EXCLUSIONS_JSON,
            (SELECT ARRAY_AGG(OBJECT_CONSTRUCT('account', OR_D365_ACCOUNT_NUMBER, 'customer', OR_CUSTOMER_NAME,
                'type', COMPARISON_TYPE, 'count', MISMATCH_COUNT))
             FROM mismatch_hotspots)::STRING AS MISMATCHES_JSON,
            (SELECT OBJECT_CONSTRUCT('recent_30d_rows', RECENT_30D_ROWS, 'prior_30d_rows', PRIOR_30D_ROWS,
                'recent_30d_files', RECENT_30D_FILES, 'prior_30d_files', PRIOR_30D_FILES)
             FROM ingestion_recent)::STRING AS INGESTION_JSON,
            (SELECT MEDIAN_PROCESSING_MIN FROM processing_stats) AS MEDIAN_PROCESSING_MIN
    """
    return query_to_df(sql)


def generate_ai_narrative(summary_data):
    row = summary_data.iloc[0]
    coverage = row.get("COVERAGE_JSON", "[]")
    exclusions = row.get("EXCLUSIONS_JSON", "[]")
    mismatches = row.get("MISMATCHES_JSON", "[]")
    ingestion = row.get("INGESTION_JSON", "{}")
    median_proc = row.get("MEDIAN_PROCESSING_MIN", "N/A")

    prompt = f"""You are a data analyst reviewing a game performance data pipeline that loads data from email files into Snowflake (called "Snow") and compares it against an existing system called "Insights".

Here is the current state of the pipeline. Analyze it and provide a concise summary highlighting:
1. Coverage anomalies - months with unusually low or high file/row coverage
2. Ingestion rate changes - is the recent 30-day period better or worse than the prior 30 days
3. Exclusion/mismatch hotspots - which accounts or customers have the most issues
4. Overall trends - is the pipeline improving or declining

DATA:

Monthly Coverage (this year): {coverage}

Top Exclusion Hotspots: {exclusions}

Top Mismatch Hotspots: {mismatches}

Ingestion Rate (30-day comparison): {ingestion}

Median file processing time (email to Snowflake): {median_proc} minutes

Provide your analysis in markdown format with clear section headers. Be specific about numbers. Flag anything that looks unusual. Keep it concise - no more than 400 words."""

    sql = "SELECT SNOWFLAKE.CORTEX.COMPLETE('llama3.1-8b', %s) AS NARRATIVE"
    cur = run_query(sql, params=(prompt,))
    columns = [desc[0] for desc in cur.description]
    rows = cur.fetchall()
    result = pd.DataFrame(rows, columns=columns)
    if result.empty:
        return "Unable to generate AI summary."
    return result.iloc[0]["NARRATIVE"]


def find_existing_duplicate(account, serial, reporting_date):
    sql = f"""
        SELECT ID, {', '.join(ALL_DATA_COLUMNS)}, TEST_BANK, FILE_NAME,
               AUDITROWCREATEDATE, AUDITROWCREATEUSERID
        FROM {STAGE_TABLE}
        WHERE OR_D365_ACCOUNT_NUMBER = %s
          AND OR_SERIAL_NUMBER = %s
          AND OR_REPORTING_DATE = %s
    """
    return query_to_df(sql, params=(account, serial, reporting_date))


def update_raw_record(record_id, record_dict):
    set_clauses = []
    params = []
    for c in EDITABLE_COLUMNS:
        set_clauses.append(f"{c} = %s")
        params.append(record_dict.get(c))
    sql = f"UPDATE {RAW_TABLE} SET {', '.join(set_clauses)} WHERE ID = %s"
    params.append(int(record_id))
    run_query(sql, params=tuple(params))


def run_promote_to_stage():
    sql = f"CALL {DB_SCHEMA}.GP_PROMOTE_TO_GAME_PERFORMANCE()"
    return run_query(sql)


st.title("CAFI - Game Performance Review")
image_path = Path(
        r"\\uslv-ctab-01\SSDT Projects\CAFI - Game Performance to Snowflake\CAFI Exclusions\img\buffalo.png"
    )

if image_path.exists():
    st.image(str(image_path), width=345)
st.caption(
    # "Review records excluded from CAFI Stage and compare GP_GAME_PERFORMANCE against "
    # "Raw data pulled from Insights (GP_RAW_GAME_PERFORMANCE_INSIGHTS)."
    "☕ CAFI Time"
)

if "action_log" not in st.session_state:
    st.session_state.action_log = []


with st.sidebar:


    st.header("App Controls")

    def clear_cache():
        load_excluded_records.clear()
        load_filter_options.clear()
        load_compare_filter_options.clear()
        load_compare_records.clear()
        load_raw_vs_insights_metric_counts.clear()
        load_raw_vs_insights_breakdown.clear()
        load_mismatch_counts_by_account_date.clear()
        load_mismatch_details_for_row.clear()
        load_compare_type_counts.clear()
        load_review_records.clear()
        load_review_filter_options.clear()
        load_ingestion_file_summary.clear()
        load_ingestion_parity_stats.clear()
        load_ingestion_rate_history.clear()
        load_monthly_parity_breakdown.clear()
        load_ai_summary_data.clear()
        load_file_status_records.clear()

    st.button("Refresh Data", on_click=clear_cache)

    st.divider()
    st.subheader("Session Log")

    if st.session_state.action_log:
        for entry in reversed(st.session_state.action_log[-10:]):
            st.caption(entry)
    else:
        st.caption("No actions taken yet.")


selected_tab = st.radio(
    "Navigation",
    ["CAFI - Excluded Records", "CAFI vs Insights Audit", "Game Performance Review", "Ingestion Tracking", "AI Summary", "File Status"],
    horizontal=True,
    label_visibility="collapsed",
)


if selected_tab == "CAFI - Excluded Records":
    st.header("Excluded Records Review")
    st.caption(
        "Review records excluded from GP_GAME_PERFORMANCE and decide whether "
        "to keep, fix, or dismiss them."
    )

    st.subheader("Filters")

    filter_col_1, filter_col_2, filter_col_3 = st.columns(3)

    filter_opts = load_filter_options()

    with filter_col_1:
        accounts = clean_select_options(filter_opts, "OR_D365_ACCOUNT_NUMBER")
        selected_account = st.selectbox(
            "Account Number",
            accounts,
            key="excluded_account_filter",
        )

    with filter_col_2:
        customers = clean_select_options(filter_opts, "OR_CUSTOMER_NAME")
        selected_customer = st.selectbox(
            "Customer Name",
            customers,
            key="excluded_customer_filter",
        )

    with filter_col_3:
        exclusion_reasons = clean_select_options(filter_opts, "EXCLUSION_REASON")
        selected_exclusion_reason = st.selectbox(
            "Exclusion Reason",
            exclusion_reasons,
            key="excluded_reason_filter",
        )

    df = load_excluded_records()

    if selected_account != "All":
        df = df[df["OR_D365_ACCOUNT_NUMBER"] == selected_account]

    if selected_customer != "All":
        df = df[df["OR_CUSTOMER_NAME"] == selected_customer]

    if selected_exclusion_reason != "All":
        df = df[df["EXCLUSION_REASON"] == selected_exclusion_reason]

    st.subheader(f"Excluded Records ({len(df):,} total)")

    display_cols = [
        "ID",
        "OR_REPORTING_DATE",
        "OR_D365_ACCOUNT_NUMBER",
        "OR_SERIAL_NUMBER",
        "OR_CUSTOMER_NAME",
        "OR_GAME_TITLE",
        "OR_COIN_IN_AMOUNT",
        "OR_REPORTING_DAYS",
        "EXCLUSION_REASON",
        "FILE_NAME",
    ]

    if df.empty:
        st.info("No excluded records match your filters.")
    else:
        st.dataframe(
            df[display_cols],
            use_container_width=True,
            hide_index=True,
            height=300,
        )

    st.divider()

    st.subheader("Record Detail & Comparison")

    if df.empty:
        st.info("No excluded records match your filters.")
    else:
        record_options = df.apply(
            lambda r: (
                f"ID {r['ID']} | {r['OR_SERIAL_NUMBER']} | "
                f"{r['OR_CUSTOMER_NAME']} | {r['OR_REPORTING_DATE']}"
            ),
            axis=1,
        ).tolist()

        selected_idx = st.selectbox(
            "Select a record to review",
            range(len(record_options)),
            format_func=lambda i: record_options[i],
            key="excluded_record_select",
        )

        selected_row = df.iloc[selected_idx]
        excluded_id = to_int(selected_row["ID"])

        existing_df = find_existing_duplicate(
            selected_row["OR_D365_ACCOUNT_NUMBER"],
            selected_row["OR_SERIAL_NUMBER"],
            selected_row["OR_REPORTING_DATE"],
        )

        col_left, col_right = st.columns(2)

        with col_left:
            st.markdown("**Excluded Record** (editable)")

            edited_values = {}

            for c in EDITABLE_COLUMNS:
                edited_values[c] = st.text_input(
                    c,
                    value=str(selected_row.get(c, "") or ""),
                    key=f"edit_{c}_{excluded_id}",
                )

            for c in ALL_DATA_COLUMNS:
                if c not in EDITABLE_COLUMNS:
                    edited_values[c] = selected_row.get(c)

            edited_values["FILE_NAME"] = selected_row.get("FILE_NAME")

        with col_right:
            st.markdown("**Existing Record in Snow (winner)**")

            if existing_df.empty:
                st.warning("No matching record found in GP_GAME_PERFORMANCE.")
                existing_id = None
            else:
                existing_row = existing_df.iloc[0]
                raw_id = existing_row["ID"]
                existing_id = int(raw_id) if raw_id is not None else None

                for c in EDITABLE_COLUMNS:
                    st.text_input(
                        c,
                        value=str(existing_row.get(c, "") or ""),
                        key=f"existing_{c}_{existing_id}",
                        disabled=True,
                    )

        st.divider()

        action_cols = st.columns(2)

        with action_cols[0]:
            if st.button(
                "Fix in RAW & Re-Promote",
                type="primary",
                key=f"fix_raw_{excluded_id}",
            ):
                update_raw_record(excluded_id, edited_values)
                run_promote_to_stage()

                st.session_state.action_log.append(
                    f"FIXED RAW ID {excluded_id} & re-promoted "
                    f"(serial: {selected_row['OR_SERIAL_NUMBER']})"
                )

                load_excluded_records.clear()
                st.success(
                    "Record updated in RAW and GP_PROMOTE_TO_GAME_PERFORMANCE re-run. "
                    "Check if it now appears in Snow."
                )
                st.rerun()

        with action_cols[1]:
            if st.button(
                "Acknowledge Exclusion (No Action)",
                key=f"ack_{excluded_id}",
            ):
                st.session_state.action_log.append(
                    f"ACKNOWLEDGED exclusion ID {excluded_id} "
                    f"(serial: {selected_row['OR_SERIAL_NUMBER']})"
                )
                st.info("No changes made. Exclusion remains as-is.")


if selected_tab == "CAFI vs Insights Audit":
    st.header("Snow vs Insights Compare")
    st.caption(
        f"Rows shown below come from {COMPARE_TABLE}. "
        "Counts compare GP_GAME_PERFORMANCE against "
        "RAW_GAME_PERFORMANCE using the same filters."
    )

    st.subheader("Filters")

    compare_filter_col_1, compare_filter_col_2, compare_filter_col_3, compare_filter_col_4, compare_filter_col_5 = st.columns(5)

    with compare_filter_col_1:
        today = date.today()
        month_options = ["All"]
        current = today.replace(day=1)
        start_limit = date(2026, 1, 1)
        while current >= start_limit:
            prev_month = (current - pd.DateOffset(months=1)).date()
            month_options.append(prev_month.strftime("%Y-%m-01"))
            current = prev_month.replace(day=1)
        compare_start_date = st.selectbox(
            "Reporting Month",
            month_options,
            key="compare_reporting_date_from",
        )

    with compare_filter_col_5:
        compare_selected_program_type = st.selectbox(
            "Program Type",
            PROGRAM_TYPE_OPTIONS,
            key="compare_program_type_filter",
        )

    compare_filter_opts = load_compare_filter_options(compare_start_date)

    with compare_filter_col_2:
        compare_accounts = clean_select_options(
            compare_filter_opts,
            "OR_D365_ACCOUNT_NUMBER",
        )

        compare_selected_account = st.selectbox(
            "Account Number",
            compare_accounts,
            key="compare_account_filter",
        )

    with compare_filter_col_3:
        compare_customers = clean_select_options(
            compare_filter_opts,
            "OR_CUSTOMER_NAME",
        )

        compare_selected_customer = st.selectbox(
            "Customer Name",
            compare_customers,
            key="compare_customer_filter",
        )

    with compare_filter_col_4:
        parent_account_options = load_parent_account_options()
        compare_selected_parent = st.selectbox(
            "Parent Account",
            parent_account_options,
            key="compare_parent_account_filter",
        )

    st.divider()

    count_summary_df = load_raw_vs_insights_metric_counts(
        compare_start_date,
        compare_selected_account,
        compare_selected_customer,
        parent_account=compare_selected_parent,
        program_type=compare_selected_program_type,
    )

    if count_summary_df.empty:
        st.warning("No count summary returned.")
    else:
        count_summary = count_summary_df.iloc[0]

        stage_count = to_int(count_summary["STAGE_ROW_COUNT"])
        insights_count = to_int(count_summary["INSIGHTS_ROW_COUNT"])
        diff_count = to_int(count_summary["ROW_COUNT_DIFFERENCE"])
        stage_file_count = to_int(count_summary["STAGE_FILE_COUNT"])
        insights_file_count = to_int(count_summary["INSIGHTS_FILE_COUNT"])

        metric_col_1, metric_col_2, metric_col_3, metric_col_4, metric_col_5 = st.columns(5)

        metric_col_1.metric(
            "Snow Stage Rows",
            f"{stage_count:,}",
        )

        metric_col_2.metric(
            "Insights Rows",
            f"{insights_count:,}",
        )

        metric_col_3.metric(
            "Insights - Snow",
            f"{diff_count:,}",
        )

        metric_col_4.metric(
            "Snow Files",
            f"{stage_file_count:,}",
        )

        metric_col_5.metric(
            "Insights Files",
            f"{insights_file_count:,}",
        )

    st.divider()

    breakdown_df = load_raw_vs_insights_breakdown(
        compare_start_date,
        compare_selected_account,
        compare_selected_customer,
        parent_account=compare_selected_parent,
        program_type=compare_selected_program_type,
    )

    st.subheader("Snow vs Insights Count Breakdown")

    if breakdown_df.empty:
        st.info("No raw or insights rows match your filters.")
    else:
        mismatch_counts_df = load_mismatch_counts_by_account_date(
            compare_start_date,
            compare_selected_account,
            compare_selected_customer,
        )

        mismatch_lookup = {}
        if not mismatch_counts_df.empty:
            for _, mrow in mismatch_counts_df.iterrows():
                key = (str(mrow["OR_REPORTING_DATE"]), str(mrow["OR_D365_ACCOUNT_NUMBER"]).strip())
                mismatch_lookup[key] = int(mrow["MISMATCH_COUNT"])

        match_filter = st.selectbox(
            "Show",
            ["All", "Unmatched Only", "Matched Only"],
            key="compare_match_filter",
        )

        for idx, row in breakdown_df.iterrows():
            reporting_date = row["OR_REPORTING_DATE"]
            account_number = str(row["OR_D365_ACCOUNT_NUMBER"]).strip()
            account_name = row.get("D_ACCOUNT_NAME", "")
            stage_count = to_int(row["STAGE_ROW_COUNT"])
            insights_count = to_int(row["INSIGHTS_ROW_COUNT"])
            row_diff = to_int(row["ROW_COUNT_DIFFERENCE"])

            lookup_key = (str(reporting_date), account_number)
            mismatch_count = mismatch_lookup.get(lookup_key, 0)

            is_match = (row_diff == 0 and mismatch_count == 0)

            if match_filter == "Unmatched Only" and is_match:
                continue
            if match_filter == "Matched Only" and not is_match:
                continue

            status_icon = "\U0001F7E2" if is_match else "\U0001F534"

            label = (
                f"{status_icon} {reporting_date} | {account_number} | "
                f"{account_name} | Snow: {stage_count:,} | "
                f"Insights: {insights_count:,} | Diff: {row_diff:,}"
            )

            with st.expander(label, expanded=False):
                if is_match:
                    st.success("All data matches. Row counts are equal and no mismatches detected.")
                else:
                    issues = []
                    if row_diff != 0:
                        issues.append(f"Row count difference: {row_diff:,}")
                    if mismatch_count > 0:
                        issues.append(f"Data mismatches: {mismatch_count:,}")
                    st.warning(" | ".join(issues))

                    if mismatch_count > 0:
                        summary_df, detail_df = load_mismatch_details_for_row(
                            reporting_date, account_number
                        )

                        if not summary_df.empty:
                            st.markdown("**Mismatch Summary by Type:**")
                            summary_text = ", ".join(
                                f"{srow['TYPE_COUNT']} {srow['COMPARISON_TYPE']}"
                                for _, srow in summary_df.iterrows()
                            )
                            st.write(summary_text)

                        if not detail_df.empty:
                            st.markdown("**Mismatch Detail Rows:**")
                            st.dataframe(
                                detail_df[COMPARE_DISPLAY_COLUMNS],
                                use_container_width=True,
                                hide_index=True,
                            )

    st.divider()

    compare_df = load_compare_records(
        compare_start_date,
        compare_selected_account,
        compare_selected_customer,
    )

    st.subheader(f"Raw to Insights Mismatch Rows ({len(compare_df):,} total)")

    if compare_df.empty:
        st.info("No compare rows match your filters.")
    else:
        st.dataframe(
            compare_df[COMPARE_DISPLAY_COLUMNS],
            use_container_width=True,
            hide_index=True,
            height=450,
        )

        with st.expander("Review mismatch details for a selected row"):
            compare_record_options = compare_df.apply(
                lambda r: (
                    f"ID {r['ID']} | {r['COMPARISON_TYPE']} | "
                    f"{r['OR_D365_ACCOUNT_NUMBER']} | "
                    f"{r['OR_CUSTOMER_NAME']} | "
                    f"{r['OR_REPORTING_DATE']}"
                ),
                axis=1,
            ).tolist()

            selected_compare_idx = st.selectbox(
                "Select compare row",
                range(len(compare_record_options)),
                format_func=lambda i: compare_record_options[i],
                key="compare_row_select",
            )

            selected_compare_row = compare_df.iloc[selected_compare_idx]

            detail_col_1, detail_col_2 = st.columns(2)

            with detail_col_1:
                st.markdown("**Raw / Insights IDs**")
                st.write(f"Raw ID: `{selected_compare_row.get('RAW_ID', '')}`")
                st.write(f"Insights ID: `{selected_compare_row.get('INSIGHTS_ID', '')}`")
                st.write(
                    f"Comparison Type: `{selected_compare_row.get('COMPARISON_TYPE', '')}`"
                )

            with detail_col_2:
                st.markdown("**Files**")
                st.write(f"Raw File: `{selected_compare_row.get('RAW_FILE_NAME', '')}`")
                st.write(
                    f"Insights File: `{selected_compare_row.get('INSIGHTS_FILE_NAME', '')}`"
                )

            st.markdown("**Mismatch Details**")
            st.code(str(selected_compare_row.get("MISMATCH_DETAILS", "")))


if selected_tab == "Game Performance Review":
    st.header("Game Performance Review")
    st.caption(
        f"Review records in {REVIEW_TABLE} that need manual attention. "
        "Edit fields, approve/reject records, and add notes."
    )

    st.subheader("Filters")

    review_filter_opts = load_review_filter_options()

    rev_filter_col_1, rev_filter_col_2, rev_filter_col_3, rev_filter_col_4 = st.columns(4)

    with rev_filter_col_1:
        today = date.today()
        rev_month_options = ["All"]
        rev_current = today.replace(day=1)
        rev_start_limit = date(2026, 1, 1)
        while rev_current >= rev_start_limit:
            prev_month = (rev_current - pd.DateOffset(months=1)).date()
            rev_month_options.append(prev_month.strftime("%Y-%m-01"))
            rev_current = prev_month.replace(day=1)
        review_start_date = st.selectbox(
            "Reporting Date From",
            rev_month_options,
            key="review_reporting_date_from",
        )

    with rev_filter_col_2:
        rev_accounts = clean_select_options(review_filter_opts, "OR_D365_ACCOUNT_NUMBER")
        review_selected_account = st.selectbox(
            "Account Number",
            rev_accounts,
            key="review_account_filter",
        )

    with rev_filter_col_3:
        rev_customers = clean_select_options(review_filter_opts, "OR_CUSTOMER_NAME")
        review_selected_customer = st.selectbox(
            "Customer Name",
            rev_customers,
            key="review_customer_filter",
        )

    with rev_filter_col_4:
        rev_statuses = clean_select_options(review_filter_opts, "REVIEW_STATUS")
        review_selected_status = st.selectbox(
            "Review Status",
            rev_statuses,
            key="review_status_filter",
        )

    review_df = load_review_records(
        review_start_date,
        review_selected_account,
        review_selected_customer,
        review_selected_status,
    )

    st.subheader(f"Review Records ({len(review_df):,} total)")

    if review_df.empty:
        st.info("No review records match your filters.")
    else:
        st.dataframe(
            review_df[REVIEW_DISPLAY_COLUMNS],
            use_container_width=True,
            hide_index=True,
            height=300,
        )

        st.divider()
        st.subheader("Record Detail & Actions")

        review_record_options = review_df.apply(
            lambda r: (
                f"ID {r['ID']} | {r['OR_SERIAL_NUMBER']} | "
                f"{r['OR_CUSTOMER_NAME']} | {r['OR_REPORTING_DATE']} | "
                f"Status: {r['REVIEW_STATUS']}"
            ),
            axis=1,
        ).tolist()

        selected_review_idx = st.selectbox(
            "Select a record to review",
            range(len(review_record_options)),
            format_func=lambda i: review_record_options[i],
            key="review_record_select",
        )

        selected_review_row = review_df.iloc[selected_review_idx]
        review_id = to_int(selected_review_row["ID"])

        col_detail, col_actions = st.columns([2, 1])

        with col_detail:
            st.markdown("**Record Fields** (editable)")

            review_edited_values = {}
            for c in REVIEW_EDITABLE_COLUMNS:
                review_edited_values[c] = st.text_input(
                    c,
                    value=str(selected_review_row.get(c, "") or ""),
                    key=f"review_edit_{c}_{review_id}",
                )

            st.markdown("**Review Info**")
            st.write(f"Review Reason: `{selected_review_row.get('REVIEW_REASON', '')}`")
            st.write(f"Current Status: `{selected_review_row.get('REVIEW_STATUS', '')}`")
            st.write(f"Reviewed By: `{selected_review_row.get('REVIEWED_BY', '') or 'N/A'}`")
            st.write(f"Reviewed At: `{selected_review_row.get('REVIEWED_AT', '') or 'N/A'}`")

            existing_notes = str(selected_review_row.get("REVIEW_NOTES", "") or "")
            st.markdown("**Existing Notes:**")
            if existing_notes:
                st.text(existing_notes)
            else:
                st.caption("No notes yet.")

        with col_actions:
            st.markdown("**Actions**")

            new_notes = st.text_area(
                "Add/Update Notes",
                value=existing_notes,
                key=f"review_notes_{review_id}",
                height=100,
            )

            reviewed_by = st.text_input(
                "Your Name",
                key=f"review_by_{review_id}",
            )

            st.divider()

            if st.button(
                "Approve Record",
                type="primary",
                key=f"review_approve_{review_id}",
            ):
                updates = dict(review_edited_values)
                updates["REVIEW_STATUS"] = "APPROVED"
                updates["REVIEW_NOTES"] = new_notes
                updates["REVIEWED_BY"] = reviewed_by
                updates["REVIEWED_AT"] = "CURRENT_TIMESTAMP()"
                field_updates = {k: v for k, v in updates.items() if k != "REVIEWED_AT"}
                update_review_record(review_id, field_updates)
                run_query(
                    f"UPDATE {REVIEW_TABLE} SET REVIEWED_AT = CURRENT_TIMESTAMP() WHERE ID = %s",
                    params=(int(review_id),),
                )
                st.session_state.action_log.append(
                    f"APPROVED review ID {review_id} (serial: {selected_review_row['OR_SERIAL_NUMBER']})"
                )
                load_review_records.clear()
                st.success("Record approved.")
                st.rerun()

            if st.button(
                "Reject Record",
                key=f"review_reject_{review_id}",
            ):
                updates = dict(review_edited_values)
                updates["REVIEW_STATUS"] = "REJECTED"
                updates["REVIEW_NOTES"] = new_notes
                updates["REVIEWED_BY"] = reviewed_by
                field_updates = {k: v for k, v in updates.items()}
                update_review_record(review_id, field_updates)
                run_query(
                    f"UPDATE {REVIEW_TABLE} SET REVIEWED_AT = CURRENT_TIMESTAMP() WHERE ID = %s",
                    params=(int(review_id),),
                )
                st.session_state.action_log.append(
                    f"REJECTED review ID {review_id} (serial: {selected_review_row['OR_SERIAL_NUMBER']})"
                )
                load_review_records.clear()
                st.warning("Record rejected.")
                st.rerun()

            if st.button(
                "Save Edits Only",
                key=f"review_save_{review_id}",
            ):
                updates = dict(review_edited_values)
                updates["REVIEW_NOTES"] = new_notes
                if reviewed_by:
                    updates["REVIEWED_BY"] = reviewed_by
                update_review_record(review_id, updates)
                st.session_state.action_log.append(
                    f"SAVED edits on review ID {review_id} (serial: {selected_review_row['OR_SERIAL_NUMBER']})"
                )
                load_review_records.clear()
                st.success("Changes saved.")
                st.rerun()


if selected_tab == "Ingestion Tracking":
    st.header("Ingestion Tracking")
    st.caption(
        "Track how quickly files are ingested into Snowflake after email receipt, "
        "and monitor progress toward parity with Insights."
    )

    selected_ingestion_program_type = st.selectbox(
        "Program Type",
        PROGRAM_TYPE_OPTIONS,
        key="ingestion_program_type_filter",
    )

    parity_df = load_ingestion_parity_stats(program_type=selected_ingestion_program_type)

    if not parity_df.empty:
        parity = parity_df.iloc[0]
        stage_files = to_int(parity["STAGE_FILE_COUNT"])
        insights_files = to_int(parity["INSIGHTS_FILE_COUNT"])
        stage_rows = to_int(parity["STAGE_ROW_COUNT"])
        insights_rows = to_int(parity["INSIGHTS_ROW_COUNT"])

        file_pct = (stage_files / insights_files * 100) if insights_files > 0 else 0
        row_pct = (stage_rows / insights_rows * 100) if insights_rows > 0 else 0

        st.subheader("File Parity: Snow vs Insights")

        parity_col_1, parity_col_2, parity_col_3, parity_col_4 = st.columns(4)
        parity_col_1.metric("Snow Files", f"{stage_files:,}")
        parity_col_2.metric("Insights Files", f"{insights_files:,}")
        parity_col_3.metric("Files Remaining", f"{insights_files - stage_files:,}")
        parity_col_4.metric("File Coverage", f"{file_pct:.1f}%")

        progress_val = min(file_pct, 100)
        st.markdown(
            f"""
            <div style="background-color: #e0e0e0; border-radius: 10px; height: 40px; width: 100%; overflow: hidden;">
                <div style="background-color: #4CAF50; height: 100%; width: {progress_val}%; border-radius: 10px; 
                            display: flex; align-items: center; justify-content: center; color: white; font-weight: bold; font-size: 16px;">
                    {progress_val:.1f}%
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        row_col_1, row_col_2, row_col_3 = st.columns(3)
        row_col_1.metric("Stage Rows", f"{stage_rows:,}")
        row_col_2.metric("Insights Rows", f"{insights_rows:,}")
        row_col_3.metric("Row Coverage", f"{row_pct:.1f}%")

    st.subheader("Monthly Breakdown (This Year)")

    monthly_df = load_monthly_parity_breakdown(program_type=selected_ingestion_program_type)

    if monthly_df.empty:
        st.info("No monthly data available for this year.")
    else:
        display_monthly = monthly_df.copy()
        display_monthly["REPORT_MONTH"] = pd.to_datetime(display_monthly["REPORT_MONTH"]).dt.strftime("%B %Y")
        display_monthly["FILE_COVERAGE_%"] = display_monthly.apply(
            lambda r: round(r["SNOW_FILES"] / r["INSIGHTS_FILES"] * 100, 1) if r["INSIGHTS_FILES"] > 0 else 0.0,
            axis=1,
        )
        display_monthly["ROW_COVERAGE_%"] = display_monthly.apply(
            lambda r: round(r["SNOW_ROWS"] / r["INSIGHTS_ROWS"] * 100, 1) if r["INSIGHTS_ROWS"] > 0 else 0.0,
            axis=1,
        )
        st.dataframe(
            display_monthly[["REPORT_MONTH", "SNOW_FILES", "INSIGHTS_FILES", "FILE_COVERAGE_%", "SNOW_ROWS", "INSIGHTS_ROWS", "ROW_COVERAGE_%"]],
            use_container_width=True,
            hide_index=True,
            column_config={
                "REPORT_MONTH": "Month",
                "SNOW_FILES": "Snow Files",
                "INSIGHTS_FILES": "Insights Files",
                "FILE_COVERAGE_%": st.column_config.ProgressColumn("File Loaded %", min_value=0, max_value=100, format="%.1f%%"),
                "SNOW_ROWS": "Snow Rows",
                "INSIGHTS_ROWS": "Insights Rows",
                "ROW_COVERAGE_%": st.column_config.ProgressColumn("Row Loaded %", min_value=0, max_value=100, format="%.1f%%"),
            },
        )

    st.divider()

    st.subheader("Ingestion Rate (Last 30 Days)")

    rate_df = load_ingestion_rate_history(program_type=selected_ingestion_program_type)

    if rate_df.empty:
        st.info("No ingestion history available.")
    else:
        st.dataframe(
            rate_df,
            use_container_width=True,
            hide_index=True,
        )

        avg_files_per_day = rate_df["FILES_INGESTED"].mean()
        st.caption(f"Average: {avg_files_per_day:.1f} files/day")

        if not parity_df.empty and avg_files_per_day > 0:
            files_remaining = insights_files - stage_files
            if files_remaining > 0:
                est_days = files_remaining / avg_files_per_day
                st.info(
                    f"At the current rate of ~{avg_files_per_day:.1f} files/day, "
                    f"estimated **{est_days:.0f} days** to reach file parity "
                    f"({files_remaining:,} files remaining)."
                )
            else:
                st.success("Stage file count has reached or exceeded Insights file count.")

    st.divider()

    st.subheader("Processing Time (Email to Snowflake)")

    file_df = load_ingestion_file_summary(program_type=selected_ingestion_program_type)

    if file_df.empty or "PROCESSING_MINUTES" not in file_df.columns:
        st.info("No file ingestion data available.")
    else:
        valid_processing = file_df[file_df["PROCESSING_MINUTES"].notna()]

        if not valid_processing.empty:
            avg_mins = valid_processing["PROCESSING_MINUTES"].mean()
            median_mins = valid_processing["PROCESSING_MINUTES"].median()
            max_mins = valid_processing["PROCESSING_MINUTES"].max()
            min_mins = valid_processing["PROCESSING_MINUTES"].min()

            def format_duration(minutes):
                if minutes < 60:
                    return f"{minutes:.0f} min"
                elif minutes < 1440:
                    return f"{minutes / 60:.1f} hrs"
                return f"{minutes / 1440:.1f} days"

            time_col_1, time_col_2, time_col_3, time_col_4 = st.columns(4)
            time_col_1.metric("Avg Processing", format_duration(avg_mins))
            time_col_2.metric("Median Processing", format_duration(median_mins))
            time_col_3.metric("Fastest", format_duration(min_mins))
            time_col_4.metric("Slowest", format_duration(max_mins))
        else:
            st.warning("Could not parse email timestamps from file names.")

        st.markdown("**All Ingested Files**")
        display_file_df = file_df[["FILE_NAME", "EMAIL_RECEIVED_AT", "INGESTED_AT", "ROW_COUNT", "PROCESSING_MINUTES"]].copy()
        display_file_df.columns = ["File", "Email Received", "Ingested At", "Rows", "Processing (min)"]
        st.dataframe(
            display_file_df,
            use_container_width=True,
            hide_index=True,
            height=400,
        )


if selected_tab == "AI Summary":
    st.header("AI Summary")
    st.caption(
        "AI-generated insights about your data pipeline. Click the button below to analyze "
        "current metrics and identify anomalies, trends, and hotspots."
    )

    if "ai_narrative" not in st.session_state:
        st.session_state.ai_narrative = None
    if "ai_generated_at" not in st.session_state:
        st.session_state.ai_generated_at = None

    if st.button("Generate AI Summary", type="primary"):
        with st.spinner("Gathering metrics and generating AI analysis..."):
            summary_data = load_ai_summary_data()
            if summary_data.empty:
                st.error("Could not load summary data.")
            else:
                narrative = generate_ai_narrative(summary_data)
                st.session_state.ai_narrative = narrative
                st.session_state.ai_generated_at = pd.Timestamp.now().strftime("%Y-%m-%d %H:%M:%S")
                st.session_state.ai_raw_data = summary_data

    if st.session_state.ai_narrative:
        st.caption(f"Last generated: {st.session_state.ai_generated_at}")
        st.divider()
        st.markdown(st.session_state.ai_narrative)

        st.divider()
        with st.expander("Raw Metrics (used to generate summary)", expanded=False):
            raw = st.session_state.ai_raw_data.iloc[0]
            st.markdown("**Monthly Coverage (this year):**")
            st.code(raw.get("COVERAGE_JSON", "N/A"), language="json")
            st.markdown("**Top Exclusion Hotspots:**")
            st.code(raw.get("EXCLUSIONS_JSON", "N/A"), language="json")
            st.markdown("**Top Mismatch Hotspots:**")
            st.code(raw.get("MISMATCHES_JSON", "N/A"), language="json")
            st.markdown("**Ingestion Rate (30-day comparison):**")
            st.code(raw.get("INGESTION_JSON", "N/A"), language="json")
            st.markdown(f"**Median Processing Time:** {raw.get('MEDIAN_PROCESSING_MIN', 'N/A')} minutes")
    else:
        st.info("Click 'Generate AI Summary' to analyze your pipeline data.")


if selected_tab == "File Status":
    st.header("File Status")
    st.caption(
        f"Displays file processing status from {FILE_STATUS_TABLE}."
    )

    st.subheader("Filters")

    fs_col_1, fs_col_2 = st.columns(2)

    with fs_col_1:
        fs_status_options = ["All", "LOADED", "PROCESSING", "FAILED", "DUPLICATE", "EXCLUDED"]
        fs_selected_status = st.selectbox(
            "Status",
            fs_status_options,
            key="file_status_filter",
        )

    with fs_col_2:
        fs_pipeline_options = [
            "All", "DATA_EXTRACTED", "DUPLICATE_SKIPPED", "EXCLUDED",
            "EXTRACT", "EXTRACTED", "LOADED", "SCHEMA_DISCOVERED",
        ]
        fs_selected_pipeline = st.selectbox(
            "Pipeline Step",
            fs_pipeline_options,
            key="file_status_pipeline_filter",
        )

    fs_df = load_file_status_records(fs_selected_status, fs_selected_pipeline)

    st.subheader(f"Files ({len(fs_df):,} total)")

    if fs_df.empty:
        st.info("No file status records match your filters.")
    else:
        st.dataframe(
            fs_df,
            use_container_width=True,
            hide_index=True,
            height=500,
        )
