import pandas as pd
from sqlalchemy import create_engine
import snowflake.connector
from snowflake.connector import pandas_tools
import datetime
##from gds_tools import get_snowflake_connection
from snowflake.connector import pandas_tools

import snowflake.connector as sc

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

def fix_date_cols(df, tz='UTC'):
    """
    Prepare Pandas datetimes for Snowflake by adding timezone information.

    This function takes a Pandas DataFrame and ensures that all datetime columns
    are timezone-aware, which is often necessary for proper interpretation
    by Snowflake.  It localizes the datetime columns to the specified timezone.

    Args:
        df (pd.DataFrame): The Pandas DataFrame to modify.
        tz (str, optional): The timezone to localize the datetime columns to.
            Defaults to 'UTC'.

    Returns:
        pd.DataFrame: The modified Pandas DataFrame with timezone-aware
        datetime columns.
    """

    cols = df.select_dtypes(include=['datetime64[ns]']).columns
    for col in cols:
        df[col] = df[col].dt.tz_localize(tz)
    return df


def sql_server_to_snowflake_sqlalchemy(sql_server_connection_string,sql_query,snowflake_warehouse,snowflake_database,snowflake_schema,snowflake_table_name):
    """
    Pulls data from SQL Server using SQLAlchemy and loads it into Snowflake.

    Args:
        sql_server_connection_string (str): The SQLAlchemy-compatible connection string for SQL Server.
        sql_query (str): The SQL query to execute on SQL Server.
        snowflake_warehouse (str): Snowflake warehouse name.
        snowflake_database (str): Snowflake database name.
        snowflake_schema (str): Snowflake schema name.
        snowflake_table_name (str): Snowflake table name.
    """

    try:
        ### Connect to SQL Server using SQLAlchemy and read data into a pandas DataFrame
        engine = create_engine(sql_server_connection_string)
        df = pd.read_sql(sql_query, engine)
    
        ### Adding in the auditrow as columns 
        #df = df.assign(AuditRowCreateDate=pd.Timestamp.now().strftime('%F %T.%f')[:-3], AuditRowCreateUserId=os.getlogin())
        #df.astype({"AuditRowCreateDate": 'datetime64[ns]'})
        
        # df = df.assign(ETL_LOAD_TS=pd.Timestamp.now().strftime('%F %T.%f')[:-3])
        # df.astype({"ETL_LOAD_TS": 'datetime64[ns]'})

        ### Convert column names to uppercase
        df.columns = [col.upper() for col in df.columns]
        
        ### Prepare Pandas datetimes columns for Snowflake by adding timezone information.
        fix_date_cols(df,tz=None)

        ### Connect to Snowflake
        ctx = get_snowflake_connection(snowflake_warehouse,snowflake_database,snowflake_schema,snowflake_table_name)
        cur = ctx.cursor()

        ### Truncate dest table before load
        cur.execute(f"TRUNCATE TABLE {snowflake_database}.{snowflake_schema}.{snowflake_table_name}")

        ### Create the table if it doesn't exist.
        try:
            cur.execute(f"SELECT 1 FROM {snowflake_database}.{snowflake_schema}.{snowflake_table_name} LIMIT 1")
        except snowflake.connector.errors.ProgrammingError as e:
            if 'does not exist or not authorized' in str(e):
                create_table_sql = f"CREATE TABLE {snowflake_database}.{snowflake_schema}.{snowflake_table_name} ("
                for col in df.columns:
                    create_table_sql += f"{col} VARCHAR, " # Adapt datatypes as needed
                create_table_sql = create_table_sql.rstrip(', ') + ")"
                cur.execute(create_table_sql)
            else:
                raise

        print('Start time:',datetime.datetime.now())

        ### Load the DataFrame into Snowflake
        success, nchunks, nrows, _ = pandas_tools.write_pandas(
            ctx,
            df,
            table_name=snowflake_table_name,
            database=snowflake_database,
            schema=snowflake_schema,
            use_logical_type=True
        )

        print(f"Successfully loaded {nrows} rows into Snowflake table {snowflake_database}.{snowflake_schema}.{snowflake_table_name}")
        print('End time',datetime.datetime.now())
    except Exception as e:
        print(f"An error occurred: {e}")
    finally:
        if 'ctx' in locals() and ctx:
            ctx.close()
        if 'engine' in locals(): #No explicit close needed for SQLAlchemy engine in this context.
            pass #engines are usually managed by the application.

### Usage:
sql_server_connection_string = "mssql+pyodbc:///?odbc_connect=DRIVER={ODBC Driver 17 for SQL Server};Server=USLV-CTAB-01\\INSIGHTS;DATABASE=Raw;Trusted_Connection=yes" # SQLAlchemy connection string

table_sql_mapping = {

    "RAW_GAME_PERFORMANCE": """SELECT  [ID]
      ,[Or_Reporting_Date]
      ,[Or_D365_Account_Number]
      ,[Or_Serial_Number]
      ,[Or_Date_Received]
      ,[Or_Customer_Name]
      ,[Or_Manufacturer]
      ,[Or_Game_Title]
      ,[Or_Reporting_Days]
      ,[Or_Asset_Number]
      ,[Or_Cabinet]
      ,[Or_Denomination]
      ,[Or_Zone_Bank_Location]
      ,[Or_Zone_Bank]
      ,[Or_Bank_Location]
      ,[Or_Zone]
      ,[Or_Bank]
      ,[Or_Location]
      ,[Or_Occupancy_Rate]
      ,[Or_Max_Bet]
      ,[Or_Average_Bet]
      ,[Or_Pay_Lines]
      ,[Or_Handle_Pulls]
      ,[Or_Serial_Multi_Denom]
      ,[Or_Leased_Or_Owned]
      ,[Or_Game_Type]
      ,[Or_Class]
      ,[Or_Coin_In_Amount]
      ,[Or_Theo_Win_Amount]
      ,[Or_Actual_Win_Amount]
      ,[Or_Coin_In_House_Average]
      ,[Or_Theo_Win_House_Average]
      ,[Or_Actual_Win_House_Average]
      ,[Or_Coin_In_Zone_Average]
      ,[Or_Theo_Win_Zone_Average]
      ,[Or_Actual_Win_Zone_Average]
      ,[Or_Coin_In_Per_Day]
      ,[Or_Theo_Hold_Percentage]
      ,[Or_Theo_Win_Per_Day]
      ,[Or_Actual_Hold_Percent]
      ,[Or_Actual_Win_Per_Day]
      ,[Or_Coin_In_House_Index]
      ,[Or_Theo_Win_House_Index]
      ,[Or_Actual_Win_House_Index]
      ,[Or_Unknown_House_Index]
      ,[Or_Coin_In_Zone_Index]
      ,[Or_Theo_Win_Zone_Index]
      ,[Or_Actual_Win_Zone_Index]
      ,[Or_Unknown_Zone_Index]
      ,[Or_Act_Win_BA]
      ,[Or_Act_Win_Bank_Index]
      ,[Or_Coin_In_BA]
      ,[Or_Coin_In_Bank_Index]
      ,[Or_Denom_Actual_Win_HA]
      ,[Or_Denom_Actual_Win_Index]
      ,[Or_Denom_Coin_In_HA]
      ,[Or_Denom_Coin_In_Index]
      ,[Or_Denom_Theo_Win_HA]
      ,[Or_Denom_Theo_Win_Index]
      ,[Or_Smoking]
      ,[Or_Theo_Win_BA]
      ,[Or_Theo_Win_Bank_Index]
      ,[Or_Total_Coin_Out]
      ,[Or_Total_Jackpots]
      ,[Or_Variation]
      ,[Test_Bank]
      ,[File_Name]
      ,[AuditRowCreateDate]
      ,[AuditRowCreateUserID]
      ,[Or_Handle_Pulls_Per_Day]
      ,[Or_EmailAddress]
      ,[Or_Code]
      ,[Or_SharePoint_Link]
  FROM [RAW].[dbo].[rawGamePerformance] where Or_Reporting_Date >= '2026-01-01'"""
}

snowflake_warehouse = "EDI_BU_EDI_LB_GAMING_DB_WH"
snowflake_database = "EDI_BU_EDI_LB_GAMING_DB"
snowflake_schema = "INGESTED_INSIGHTS"

for snowflake_table_name,sql_query in table_sql_mapping.items():
    print(f"Loading data for table: {snowflake_database}.{snowflake_schema}.{snowflake_table_name}")

    sql_server_to_snowflake_sqlalchemy(sql_server_connection_string, sql_query, snowflake_warehouse, snowflake_database, snowflake_schema, snowflake_table_name)
