import psycopg
from config import settings

def get_connection():
    return psycopg.connect(
        host=settings.DB_HOST,
        port=settings.DB_PORT,
        dbname=settings.DB_NAME,
        user=settings.DB_USER,
        password=settings.DB_PASSWORD,
        autocommit=True,   # each statement saves on its own; conn.transaction() groups several
        options=f"-c timezone={settings.TIMEZONE}",   # show times in local time, not UTC

    )