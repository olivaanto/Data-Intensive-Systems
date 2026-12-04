import pymongo
import psycopg
from psycopg import sql
import csv
import json

from datetime import datetime
from decimal import Decimal

from replication import *


with open('Sales_transactions_2022_2025.csv', mode='r', newline='', encoding='utf-8') as csvfile:
    data = list(csv.DictReader(csvfile))

with open('sales_data_dictionary.csv', mode='r', newline='', encoding='utf-8') as csvfile:
    dictionary = list(csv.DictReader(csvfile))


def initialize_replication(pg_cursor):
    # If table does not exist, create it
    pg_cursor.execute("""
        CREATE TABLE IF NOT EXISTS replication_log (
            id SERIAL PRIMARY KEY,
            transaction_id VARCHAR(50),
            column_name VARCHAR(100),
            new_value TEXT,
            status VARCHAR(20) DEFAULT 'PENDING',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
    """)

    # If table exist, empty it
    pg_cursor.execute("TRUNCATE TABLE replication_log RESTART IDENTITY;")


def initialize_transactions_table(pg_cursor):
    postgres_types = {
        'Text': 'TEXT',
        'Integer': 'DOUBLE PRECISION',
        'Decimal': 'DOUBLE PRECISION',
        'Date': 'DATE',
        'Time': 'TIME',
    }

    columns = [
        sql.SQL("{} {}").format(
            sql.Identifier(row['Column_Name'].lower()),
            sql.SQL(postgres_types[row['Data_Type']]),
        )
        for row in dictionary
    ]

    pg_cursor.execute(
        sql.SQL("CREATE TABLE IF NOT EXISTS transactions ({})").format(
            sql.SQL(", ").join(columns)
        )
    )


def initialize_dbs(postgres_db, pg_cursor, mongo_collection):
    unique_data = {}

    for row in data:
        unique_data[row['Transaction_ID']] = row

    unique_data = list(unique_data.values())
    print("Records after removing duplicates:", len(unique_data))

    data_types = {
        row['Column_Name']: row['Data_Type']
        for row in dictionary
    }

    # Export cleaned data to JSON
    with open('output.json', mode='w', encoding='utf-8') as jsonfile:
        json.dump(unique_data, jsonfile, indent=4)

    initialize_transactions_table(pg_cursor)

    # Clear previous data
    pg_cursor.execute("DELETE FROM transactions")
    mongo_collection.delete_many({})
    postgres_db.commit()

    # Divide and insert records
    for i, row in enumerate(unique_data):

        pg_values = []
        mongo_row = {}

        for column, value in row.items():

            if value == '':
                pg_values.append(None)
                mongo_row[column] = None
                continue

            data_type = data_types[column]

            # Convert values according to the data dictionary
            if data_type == 'Integer':
                number = float(value)
                converted_value = (
                    int(number) if number.is_integer() else number
                )

            elif data_type == 'Decimal':
                converted_value = float(value)

            elif data_type == 'Date':
                converted_value = datetime.strptime(
                    value, '%Y-%m-%d'
                ).date()

            elif data_type == 'Time':
                converted_value = datetime.strptime(
                    value, '%H:%M:%S'
                ).time()

            else:
                converted_value = value

            pg_values.append(converted_value)

            # MongoDB supports numeric types directly.
            # Dates and times are kept as ISO strings.
            if data_type in ('Date', 'Time'):
                mongo_row[column] = value
            else:
                mongo_row[column] = converted_value

        # PostgreSQL: records 1/3 and 2/3
        if i % 3 != 0:
            pg_cursor.execute("""
                INSERT INTO transactions VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s, %s, %s, %s, %s
                )
            """, tuple(pg_values))

        # MongoDB: records 1/3 and 3/3
        if i % 3 != 1:
            mongo_collection.insert_one(mongo_row)

    initialize_replication(pg_cursor)
    postgres_db.commit()

    print("Initialization completed!")
    print("PostgreSQL:", pg_cursor.execute(
        "SELECT COUNT(*) FROM transactions"
    ).fetchone()[0])
    print("MongoDB:", mongo_collection.count_documents({}))