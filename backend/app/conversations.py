import atexit
import os
from contextlib import contextmanager
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from threading import Lock
from uuid import uuid4

from dotenv import load_dotenv
from langchain_core.messages import HumanMessage
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

load_dotenv(Path(__file__).resolve().parents[2] / ".env")
_pool_lock = Lock()


@dataclass(frozen=True)
class Conversation:
    thread_id: str
    title: str


def thread_config(thread_id):
    return {"configurable": {"thread_id": thread_id}}


def _title(text):
    title = " ".join(text.split())
    return title if len(title) <= 60 else title[:59].rstrip() + "…"


@contextmanager
def _advisory_lock(connection, key, *, wait=False):
    query = (
        "SELECT pg_advisory_lock(hashtextextended(%s, 0))"
        if wait else "SELECT pg_try_advisory_lock(hashtextextended(%s, 0))"
    )
    try:
        result = connection.execute(query, (key,)).fetchone()
    except BaseException:
        # The server may have acquired the lock before the client was interrupted.
        connection.close()
        raise
    if not wait and not result["pg_try_advisory_lock"]:
        raise RuntimeError("This chat already has a response in progress.")

    try:
        yield
    finally:
        try:
            connection.execute("SELECT pg_advisory_unlock(hashtextextended(%s, 0))", (key,))
        except BaseException:
            # Discard the session rather than returning a possible held lock to the pool.
            connection.close()
            raise


class Conversations:
    def __init__(self, checkpointer):
        from app.agent.graph import build_graph

        self.connection = checkpointer.conn
        self.graph = build_graph(checkpointer=checkpointer)

    def recent(self):
        # Read only the catalog fields from the pinned PostgresSaver schema.
        # The graph reads and writes all conversation state through LangGraph.
        rows = self.connection.execute("""
            SELECT thread_id, title
            FROM (
                SELECT DISTINCT ON (thread_id) thread_id, checkpoint_id,
                       (checkpoint ->> 'ts')::timestamptz AS updated_at,
                       metadata ->> 'atlas_title' AS title
                FROM checkpoints
                WHERE checkpoint_ns = ''
                ORDER BY thread_id, checkpoint_id DESC
            ) AS latest
            ORDER BY updated_at DESC, checkpoint_id DESC
        """).fetchall()
        return [
            Conversation(row["thread_id"], row["title"] or "Saved conversation")
            for row in rows
        ]

    def new(self):
        thread_id = str(uuid4())
        config = thread_config(thread_id)
        config["metadata"] = {"atlas_title": "New chat"}
        # Save an empty thread immediately, without running the model.
        self.graph.update_state(config, None, as_node=END)
        return thread_id

    def state(self, thread_id):
        return self.graph.get_state(thread_config(thread_id))

    def stream(self, thread_id, question=None):
        config = thread_config(thread_id)
        # Serialize turns for the same thread across tabs and CLI processes.
        with _advisory_lock(self.connection, thread_id):
            state = self.state(thread_id)
            if bool(state.next) != (question is None):
                raise RuntimeError("The chat changed. Reopen it to continue.")

            first_prompt = next(
                (message.text() for message in state.values.get("messages", [])
                 if isinstance(message, HumanMessage)),
                None,
            )
            config["metadata"] = {"atlas_title": _title(first_prompt or question or "New chat")}
            new_input = None
            if question is not None:
                new_input = {"messages": [HumanMessage(content=question)], "agent_steps": 0}

            yield from self.graph.stream(
                new_input, config, stream_mode="updates", durability="sync"
            )


@lru_cache(maxsize=None)
def _connection_pool(database_url):
    pool = ConnectionPool(
        database_url,
        kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
        min_size=1,
        max_size=4,
        name="atlas-checkpoints",
        open=False,
    )
    try:
        pool.open(wait=True)
        with pool.connection() as connection:
            with _advisory_lock(connection, "atlas:migrations", wait=True):
                PostgresSaver(connection).setup()
    except BaseException:
        pool.close()
        raise
    atexit.register(pool.close)
    return pool


@contextmanager
def open_conversations():
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise RuntimeError("Set DATABASE_URL in the project .env to open saved chats.")

    # Serialize initial setup. The pool stays open across Streamlit reruns.
    with _pool_lock:
        pool = _connection_pool(database_url)
    with pool.connection() as connection:
        yield Conversations(PostgresSaver(connection))
