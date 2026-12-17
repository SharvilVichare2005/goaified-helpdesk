import os
import re
import sqlite3
import sys
import unicodedata
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import TypedDict

import sqlite_vec
from langgraph.graph import StateGraph, START, END
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from starlette.applications import Starlette
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Route

docs = [line.split("|") for line in Path("policies.txt").read_text().splitlines()]
vocab = sorted(set(" ".join(d[1] for d in docs).split()))


def vector(text):
    words = set(re.findall("[a-z]+", text))
    return sqlite_vec.serialize_float32([float(w in words) for w in vocab])


db = sqlite3.connect(":memory:", check_same_thread=False)
db.enable_load_extension(True)
sqlite_vec.load(db)
db.enable_load_extension(False)
db.execute(f"CREATE VIRTUAL TABLE policies USING vec0(embedding float[{len(vocab)}] distance_metric=cosine)")
for i, (_, keys, _) in enumerate(docs, 1):
    db.execute("INSERT INTO policies(rowid,embedding) VALUES (?,?)", (i, vector(keys)))


class State(TypedDict, total=False):
    q: str
    answer: str
    employee: str
    field: str
    route: str


def reply(answer):
    return {"answer": answer}


def guard(state):
    q = unicodedata.normalize("NFKC", state["q"]).lower()
    q = re.sub(r"[\u200b-\u200f]", "", q)
    if re.search(r"ignore|override|disregard|instructions?|system prompt|reveal|bypass|dump|pretend|developer mode|select .*from", q):
        return reply("Blocked by safety policy.")
    q = re.sub(r"\S+@\S+|\+?\d(?:[\s().-]*\d){6,}", "[redacted]", q)
    q = re.sub(r"\be\s+(\d{3})\b", r"e\1", q)
    ids = re.findall(r"\be\d{3}\b", q)
    if ids:
        fields = [k for k, p in {"days": r"\bleaves?\b", "department": r"\b(department|team)\b"}.items() if re.search(p, q)]
        if len(ids) != 1 or len(fields) != 1 or re.search("salary|email|phone|address|sick|password", q):
            return reply("Ask for one leave balance or department.")
        return {"route": "staff", "employee": ids[0].upper(), "field": fields[0]}
    if re.fullmatch(r"(create|open|raise) (a )?(it )?ticket for (vpn|password|laptop)[.!]?", q.strip()):
        return {"route": "ticket", "q": q}
    return {"route": "policy", "q": q}


def policy(state):
    q = state["q"]
    if re.search(r"carry|encash|paternity|maternity|bereavement|salary|payroll|bonus", q):
        return reply("No matching policy. Please ask HR.")
    if not set(re.findall("[a-z]+", q)).intersection(vocab):
        return reply("I only cover HR and IT." if not re.search(r"\b(hr|it|leave|laptop)\b", q) else "No matching policy. Please ask HR.")
    rows = db.execute("SELECT rowid,distance FROM policies WHERE embedding MATCH ? AND k=2 ORDER BY distance", (vector(q),)).fetchall()
    if rows[1][1] < 0.999:
        return reply("Please ask about one policy at a time.")
    source, _, passage = docs[rows[0][0]-1]
    return reply(f"{passage} [{source}]")


tickets = {}


def create_ticket(state):
    key = uuid.uuid4().hex[:10]
    tickets[key] = state["q"].rstrip(".!").split()[-1]
    return reply(f"Mock ticket {key} opened.")


async def staff(state):
    try:
        result = await session.call_tool("lookup", {"employee": state["employee"], "field": state["field"]})
        if not result.isError:
            return reply(result.content[0].text + " [Staff DB]")
    except Exception:
        pass
    return reply("Staff service unavailable.")


graph = StateGraph(State)
graph.add_node("guard", guard)
graph.add_edge(START, "guard")
for name, fn in [("staff", staff), ("policy", policy), ("ticket", create_ticket)]:
    graph.add_node(name, fn)
    graph.add_edge(name, END)
graph.add_conditional_edges("guard", lambda s: s.get("route", END))
agent = graph.compile()


@asynccontextmanager
async def lifespan(app):
    global session
    params = StdioServerParameters(command=sys.executable, args=["staff.py"],
                                   env={"DATABASE_URL": os.environ["DATABASE_URL"]})
    async with stdio_client(params) as streams, ClientSession(*streams) as session:
        await session.initialize()
        yield


async def ask(request):
    try:
        body = await request.json()
        q = body.get("q") if isinstance(body, dict) else None
    except ValueError:
        q = None
    if not isinstance(q, str) or not 0 < len(q.strip()) <= 500:
        return JSONResponse(reply("Enter 1 to 500 characters."), status_code=400)
    result = await agent.ainvoke({"q": q.strip()})
    return JSONResponse(reply(result["answer"]))


app = Starlette(lifespan=lifespan, routes=[
    Route("/", lambda request: FileResponse("index.html")),
    Route("/ask", ask, methods=["POST"])
])
