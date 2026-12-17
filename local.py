from pathlib import Path
import os, tempfile
import pgserver
import psycopg
import uvicorn

if __name__ == "__main__":
    server = pgserver.get_server(tempfile.mkdtemp(), cleanup_mode="delete")
    os.environ["DATABASE_URL"] = server.get_uri()
    with psycopg.connect(server.get_uri()) as conn:
        conn.execute(Path("seed.sql").read_text())
    uvicorn.run("app:app", host="127.0.0.1", port=8000)

