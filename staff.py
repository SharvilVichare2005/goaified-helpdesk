import os
import re

import psycopg
from mcp.server.fastmcp import FastMCP

server = FastMCP("Staff")


@server.tool()
def lookup(employee: str, field: str) -> str:
    """Return one permitted field for a synthetic employee."""
    if not re.fullmatch("E[0-9]{3}", employee) or field not in ("days", "department"):
        return "Invalid request."
    with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=4) as db:
        row = db.execute("SELECT days, department FROM employees WHERE id=%s", (employee,)).fetchone()
    if not row:
        return "Employee not found."
    return f"{row[0]} leave days remaining." if field == "days" else row[1]


if __name__ == "__main__":
    server.run()
