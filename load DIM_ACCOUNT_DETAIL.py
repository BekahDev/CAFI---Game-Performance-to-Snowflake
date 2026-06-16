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


def sql_server_to_snowflake_sqlalchemy(sql_server_connection_string,sql_query,snowflake_warehouse,snowflake_database,snowflake_schema,snowflake_table_name,column_mapping=None):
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

        ### Rename columns to match Snowflake table if mapping provided
        if column_mapping:
            df.rename(columns=column_mapping, inplace=True)

        ### Drop ACCOUNT_ID if present — Snowflake auto-generates it via IDENTITY
        if "ACCOUNT_ID" in df.columns:
            df.drop(columns=["ACCOUNT_ID"], inplace=True)
        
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
sql_server_connection_string = "mssql+pyodbc:///?odbc_connect=DRIVER={ODBC Driver 17 for SQL Server};Server=USLV-CTAB-01\\INSIGHTS;DATABASE=Warehouse;Trusted_Connection=yes" # SQLAlchemy connection string

table_sql_mapping = {

    "DIM_ACCOUNT_DETAIL": """SELECT [AccountID]
      ,[sfAccountID]
      ,[dAccountNumber]
      ,[dAccountName]
      ,[sfAccountName]
      ,[dInvoiceAccountNumber]
      ,[dM2KAccount]
      ,[dDeliveryAddressStreet]
      ,[dDeliveryAddressCity]
      ,[dDeliveryAddressStateCode]
      ,[dDeliveryAddressZip]
      ,[dDeliveryAddressCountry]
      ,[sfBillingCity]
      ,[sfBillingState]
      ,[sfBillingStateCode]
      ,[sfBillingZip]
      ,[sfBillingCountry]
      ,[sfSalesRegion]
      ,[dSalesDistrict]
      ,[sfJurisdictionID]
      ,[dCompany]
      ,[sfAccountType]
      ,[sfAccountStatus]
      ,[SoftwareShipping]
      ,[SoftwareType]
      ,[HardwareShipping]
      ,[HardwareType]
      ,[dSFIDMapping]
      ,[dParentCorp]
      ,[dParentCorpAccountNumber]
      ,[sfParentAccountID]
      ,[dCustomerGroup]
      ,[ActiveFlag]
      ,[sfBillingStreet]
      ,[sfClass2]
      ,[sfClass3]
      ,[sfVLT]
      ,[sfWashington]
      ,[ExpirationDate]
      ,[AuditRowCreateDate]
      ,[AuditRowCreateUserid]
      ,[AuditRowUpdateDate]
      ,[AuditRowUpdateUserID]
      ,[sfTribal]
      ,[sfTribalAccountName]
      ,[sfCustomerSegmentation]
  FROM [Warehouse].[dbo].[dimAccountDetail]"""
}

### Column rename mapping: SQL Server camelCase -> Snowflake snake_case
column_rename_mapping = {
    "ACCOUNTID": "ACCOUNT_ID",
    "SFACCOUNTID": "SF_ACCOUNT_ID",
    "DACCOUNTNUMBER": "D_ACCOUNT_NUMBER",
    "DACCOUNTNAME": "D_ACCOUNT_NAME",
    "SFACCOUNTNAME": "SF_ACCOUNT_NAME",
    "DINVOICEACCOUNTNUMBER": "D_INVOICE_ACCOUNT_NUMBER",
    "DM2KACCOUNT": "D_M2K_ACCOUNT",
    "DDELIVERYADDRESSSTREET": "D_DELIVERY_ADDRESS_STREET",
    "DDELIVERYADDRESSCITY": "D_DELIVERY_ADDRESS_CITY",
    "DDELIVERYADDRESSSTATECODE": "D_DELIVERY_ADDRESS_STATE_CODE",
    "DDELIVERYADDRESSZIP": "D_DELIVERY_ADDRESS_ZIP",
    "DDELIVERYADDRESSCOUNTRY": "D_DELIVERY_ADDRESS_COUNTRY",
    "SFBILLINGCITY": "SF_BILLING_CITY",
    "SFBILLINGSTATE": "SF_BILLING_STATE",
    "SFBILLINGSTATECODE": "SF_BILLING_STATE_CODE",
    "SFBILLINGZIP": "SF_BILLING_ZIP",
    "SFBILLINGCOUNTRY": "SF_BILLING_COUNTRY",
    "SFSALESREGION": "SF_SALES_REGION",
    "DSALESDISTRICT": "D_SALES_DISTRICT",
    "SFJURISDICTIONID": "SF_JURISDICTION_ID",
    "DCOMPANY": "D_COMPANY",
    "SFACCOUNTTYPE": "SF_ACCOUNT_TYPE",
    "SFACCOUNTSTATUS": "SF_ACCOUNT_STATUS",
    "SOFTWARESHIPPING": "SOFTWARE_SHIPPING",
    "SOFTWARETYPE": "SOFTWARE_TYPE",
    "HARDWARESHIPPING": "HARDWARE_SHIPPING",
    "HARDWARETYPE": "HARDWARE_TYPE",
    "DSFIDMAPPING": "D_SFID_MAPPING",
    "DPARENTCORP": "D_PARENT_CORP",
    "DPARENTCORPACCOUNTNUMBER": "D_PARENT_CORP_ACCOUNT_NUMBER",
    "SFPARENTACCOUNTID": "SF_PARENT_ACCOUNT_ID",
    "DCUSTOMERGROUP": "D_CUSTOMER_GROUP",
    "ACTIVEFLAG": "ACTIVE_FLAG",
    "SFBILLINGSTREET": "SF_BILLING_STREET",
    "SFCLASS2": "SF_CLASS2",
    "SFCLASS3": "SF_CLASS3",
    "SFVLT": "SF_VLT",
    "SFWASHINGTON": "SF_WASHINGTON",
    "EXPIRATIONDATE": "EXPIRATION_DATE",
    "AUDITROWCREATEDATE": "AUDIT_ROW_CREATE_DATE",
    "AUDITROWCREATEUSERID": "AUDIT_ROW_CREATE_USER_ID",
    "AUDITROWUPDATEDATE": "AUDIT_ROW_UPDATE_DATE",
    "AUDITROWUPDATEUSERID": "AUDIT_ROW_UPDATE_USER_ID",
    "SFTRIBAL": "SF_TRIBAL",
    "SFTRIBALACCOUNTNAME": "SF_TRIBAL_ACCOUNT_NAME",
    "SFCUSTOMERSEGMENTATION": "SF_CUSTOMER_SEGMENTATION",
}

snowflake_warehouse = "EDI_BU_EDI_LB_GAMING_DB_WH"
snowflake_database = "EDI_BU_EDI_LB_GAMING_DB"
snowflake_schema = "INGESTED_INSIGHTS"

for snowflake_table_name,sql_query in table_sql_mapping.items():
    print(f"Loading data for table: {snowflake_database}.{snowflake_schema}.{snowflake_table_name}")

    sql_server_to_snowflake_sqlalchemy(sql_server_connection_string, sql_query, snowflake_warehouse, snowflake_database, snowflake_schema, snowflake_table_name, column_mapping=column_rename_mapping)
