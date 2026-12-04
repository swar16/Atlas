import logging
import os

import streamlit as st
from langchain_core.messages import AIMessage, HumanMessage
from psycopg import Error as DatabaseError

from app.conversations import open_conversations


def request_new_chat():
    st.session_state.new_chat_requested = True


def select_chat(thread_id):
    st.session_state.active_chat = thread_id


def show_sidebar(conversations):
    chats = conversations.recent()
    active = st.session_state.setdefault("active_chat", chats[0].thread_id if chats else None)

    with st.sidebar:
        st.title("Atlas")
        st.button("＋ New chat", on_click=request_new_chat, use_container_width=True)

        st.subheader("Recent chats")
        if not chats:
            st.caption("Your saved chats will appear here.")
        for chat in chats:
            st.button(
                chat.title,
                key=f"chat-{chat.thread_id}",
                type="primary" if chat.thread_id == active else "secondary",
                use_container_width=True,
                on_click=select_chat,
                args=(chat.thread_id,),
            )

    return active


def show_chat(conversations):
    new_chat = st.session_state.pop("new_chat_requested", False)
    if new_chat:
        st.session_state.active_chat = conversations.new()

    thread_id = show_sidebar(conversations)
    state = conversations.state(thread_id) if thread_id and not new_chat else None
    messages = state.values.get("messages", []) if state else []
    pending = bool(state and state.next)

    if not messages:
        st.title("What can Atlas help with?")

    for message in messages:
        if isinstance(message, HumanMessage):
            st.chat_message("user").text(message.text())
        elif isinstance(message, AIMessage) and not message.tool_calls and message.text():
            st.chat_message("assistant").markdown(message.text())

    failure = st.session_state.pop("turn_failure", None)
    if failure == thread_id and failure is not None:
        st.error("Atlas couldn’t finish the response.")

    retry = False
    if pending:
        st.info("This chat has an unfinished response.")
        retry = st.button("Continue response")

    prompt = st.chat_input("Message Atlas", disabled=pending)
    if prompt:
        prompt = prompt.strip()
    if not prompt and not retry:
        return

    if thread_id is None:
        thread_id = conversations.new()
        st.session_state.active_chat = thread_id
    if prompt:
        st.chat_message("user").text(prompt)

    with st.spinner("Atlas is responding…"):
        try:
            for _ in conversations.stream(thread_id, prompt if not retry else None):
                pass
        except Exception:
            logging.exception("Atlas could not finish a chat turn")
            st.session_state.turn_failure = thread_id
    st.rerun()


st.set_page_config(page_title="Atlas", layout="centered", initial_sidebar_state="expanded")

if not os.getenv("DATABASE_URL"):
    st.title("Atlas")
    st.info("Set DATABASE_URL in the project .env and restart Atlas to open your chats.")
    st.stop()
if not os.getenv("COHERE_API_KEY"):
    st.title("Atlas")
    st.info("Set COHERE_API_KEY in the project .env and restart Atlas to chat.")
    st.stop()

try:
    with open_conversations() as conversations:
        show_chat(conversations)
except DatabaseError:
    st.error("Atlas couldn’t open the chat database. Check DATABASE_URL and the database permissions.")
