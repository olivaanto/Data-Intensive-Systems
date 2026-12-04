
import pymongo
import psycopg
import json


def synchronize_dbs(postgres_db, pg_cursor, mongo_collection):

    pg_cursor.execute("""
        SELECT id, transaction_id, column_name, new_value
        FROM replication_log
        WHERE status = 'PENDING'
        ORDER BY id
    """)

    pending = pg_cursor.fetchall()

    for log_id, transaction_id, column, value in pending:

        try:
            result = mongo_collection.update_one(
                {'Transaction_ID': transaction_id},
                {'$set': {column: json.loads(value)}}
            )

            if result.matched_count == 0:
                print(f"Transaction {transaction_id} not found in MongoDB.")
                continue

            pg_cursor.execute("""
                UPDATE replication_log
                SET status = 'SYNCED'
                WHERE id = %s
            """, (log_id,))

            postgres_db.commit()

        except Exception as error:
            postgres_db.rollback()
            print("Replication failed:", error)


def replication_worker(mongo_collection, stop_event):

    postgres_db = psycopg.connect(
        host="localhost",
        port="5432",
        dbname="assignment_4",
        user="postgres",
        password="admin"
    )

    pg_cursor = postgres_db.cursor()

    try:
        while not stop_event.is_set():

            try:
                synchronize_dbs(
                    postgres_db,
                    pg_cursor,
                    mongo_collection
                )

            except Exception as error:
                postgres_db.rollback()
                print("Replication error:", error)

            stop_event.wait(5)

    finally:
        pg_cursor.close()
        postgres_db.close()
