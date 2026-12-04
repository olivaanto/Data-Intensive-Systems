"""Create a program that uses a NoSQL and an SQL database.
Add the attached CSV file as data to your databases so that
1/3 exists in the NoSQL database, 
1/3 exists in the SQL database and 
1/3 exists in both. 
Implement a front where 
a user can search for all data that exists in the databases and individually each database. 
Allow the user to modify the data and implement a replication protocol in your system."""

import pymongo
import psycopg
from psycopg import sql
import json

import threading
from datetime import datetime, date, time

from initialization import initialize_dbs, dictionary
from replication import replication_worker


#Database connections
postgres_db = psycopg.connect(
    host="localhost",
    port="5432",
    dbname="assignment_4",
    user="postgres",
    password="admin")
    
pg_cursor = postgres_db.cursor()

#mongodb
mongo_connection = pymongo.MongoClient("mongodb://localhost:27017")
mongo_db = mongo_connection["assignment_4"]
mongo_collection = mongo_db["transactions"]


def find_transaction(transaction_id):

    pg_cursor.execute("""
        SELECT 1 FROM transactions
        WHERE transaction_id = %s
    """, (transaction_id,))

    exists_pg = pg_cursor.fetchone() is not None

    exists_mongo = mongo_collection.find_one(
        {'Transaction_ID': transaction_id}
    ) is not None

    return exists_pg, exists_mongo


def replication_status():

    pg_cursor.execute("""
        SELECT status, COUNT(*)
        FROM replication_log
        GROUP BY status
    """)

    result = pg_cursor.fetchall()

    print("\nREPLICATION STATUS")

    if not result:
        print("No replication events.")
        return

    for status, count in result:
        print(f"{status}: {count}")


def convert_var(column, value):
    data_types = {
        row['Column_Name']: row['Data_Type']
        for row in dictionary
    }

    data_type = data_types[column]

    if data_type == 'Integer':
        number = float(value)
        return int(number) if number.is_integer() else number

    elif data_type == 'Decimal':
        return float(value)

    elif data_type == 'Date':
        return datetime.strptime(value, '%Y-%m-%d').date()

    elif data_type == 'Time':
        return datetime.strptime(value, '%H:%M:%S').time()

    return value



def main_menu():
    print("")
    print("DATABASE MANAGEMENT SYSTEM")
    print("1) Search transactions")
    print("2) Modify transaction")
    print("3) Replication status")
    print("0) Quit")
    return


def sub_menus(option):
    # SEARCH option
    if option == "1":
        print("\nSEARCH IN")
        print("1) PostgreSQL")
        print("2) MongoDB")
        print("3) Both")

        choice = input()

        transaction_id = input("Insert the transaction ID: ")

        if choice == "1": print_pg(transaction_id)
        elif choice == "2": print_mongodb(transaction_id)
        elif choice == "3": print_both(transaction_id)
        else: print("Invalid choice")

    # MODIFY option
    if option == "2":
        transaction_id = input("Insert the transaction ID: ")
        print_both(transaction_id)

        exists_pg, exists_mongo = find_transaction(transaction_id)

        print("\nTransaction location:")
        print("PostgreSQL:", exists_pg)
        print("MongoDB:", exists_mongo)

        if not exists_pg and not exists_mongo:
            print("Transaction not found.")
            return

        column = input("\nSelect column to modify: ")

        valid_columns = [row['Column_Name'] for row in dictionary]

        if column not in valid_columns:
            print("Invalid column. Data will not be modified.")
            return

        new = input("Insert new value: ")

        if new == '':
            print("Empty value. Data will not be modified.")
            return

        try:
            value = convert_var(column, new)

        except ValueError:
            print("Invalid value for this column.")
            return

        modify_transaction(transaction_id, column, value)

    if option == "3":
        replication_status()
        


def print_transactions(result, db):
    print(f"\n\n\t\t{db}")

    if not result:
        print("\nNo transactions found.")
        return

    for row in result:
        print("\n" + "=" * 50)

        for column, value in row.items():
            print(f"{column:<25}: {value}")

        print("=" * 50)


def print_mongodb(transaction_id):
    result = list(mongo_collection.find({'Transaction_ID': transaction_id}, {'_id': 0}))
    print_transactions(result, "MONGO-DB TRANSACTION")


def print_pg(transaction_id):
    query = """SELECT * FROM transactions WHERE transaction_id = %s;"""
    pg_cursor.execute(query, (transaction_id,))

    columns = [description.name for description in pg_cursor.description]
    result = [
        dict(zip(columns, row))
        for row in pg_cursor.fetchall()
    ]

    print_transactions(result, "POSTGRE-SQL TRANSACTION")


def print_both(transaction_id):
    print_pg(transaction_id)
    print_mongodb(transaction_id)



def update_pg(transaction_id, column, value, replicate=False):

    try:
        query = sql.SQL("""
            UPDATE transactions
            SET {} = %s
            WHERE transaction_id = %s
        """).format(sql.Identifier(column.lower()))

        pg_cursor.execute(query, (value, transaction_id))

        if pg_cursor.rowcount == 0:
            postgres_db.rollback()
            print("Transaction not found in PostgreSQL.")
            return

        # If the record is shared, register the change
        if replicate:
            if isinstance(value, (datetime, date, time)):
                mongo_value = value.isoformat()
            else:
                mongo_value = value

            pg_cursor.execute("""
                INSERT INTO replication_log
                    (transaction_id, column_name, new_value)
                VALUES (%s, %s, %s)
            """, (transaction_id, column, json.dumps(mongo_value)))

        postgres_db.commit()

        print("PostgreSQL updated successfully.")

    except Exception as error:
        postgres_db.rollback()
        print("PostgreSQL update failed:", error)


def update_mongo(transaction_id, column, value):

    try:
        if isinstance(value, (datetime, date, time)):
            value = value.isoformat()

        result = mongo_collection.update_one(
            {'Transaction_ID': transaction_id},
            {'$set': {column: value}}
        )

        if result.matched_count == 0:
            print("Transaction not found in MongoDB.")
            return

        print("MongoDB updated successfully.")

    except Exception as error:
        print("MongoDB update failed:", error)


def modify_transaction(transaction_id, column, value):
    exists_pg, exists_mongo = find_transaction(transaction_id)

    if exists_pg and exists_mongo:
        update_pg(transaction_id, column, value, replicate=True)

    elif exists_pg:
        update_pg(transaction_id, column, value)

    elif exists_mongo:
        update_mongo(transaction_id, column, value)

    else:
        print("Transaction not found.")


def main():
    initialize_dbs(postgres_db, pg_cursor, mongo_collection)

    stop_event = threading.Event()

    worker = threading.Thread(
        target=replication_worker,
        args=(mongo_collection, stop_event),
        daemon=True
    )

    worker.start()

    try:
        while True:
            main_menu()

            menu_select = input("\nWhat would you like to do?\n")

            if menu_select == "0":
                break

            elif menu_select in ("1", "2", "3"):
                sub_menus(menu_select)

            else:
                print("Not a valid option.")

    finally:
        stop_event.set()
        worker.join()

        pg_cursor.close()
        postgres_db.close()
        mongo_connection.close()

    print("\nProgram terminated.\n")



if __name__ == "__main__":
    main()