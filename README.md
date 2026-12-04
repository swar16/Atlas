# Atlas

Atlas is an AI agent built with LangGraph. It can answer questions, call tools, search the live web, and resume conversations after the application restarts. Use its chat interface or the terminal. The project also includes small labs that show how the agent evolved from a basic loop into a graph-based tool-using agent.

## What it can do

- **Use tools across multiple steps.** The agent can combine tool calls with model responses and stops after a budget of 10 model steps.
- **Search the live web.** The Tavily-backed search tool returns up to five results with titles, URLs, and excerpts. Set `TAVILY_API_KEY` to use an authenticated Tavily account; when it is unset, the tool uses Tavily's rate-limited keyless mode.
- **Perform calculations.** Addition, subtraction, multiplication, and division are available as tools. Division by zero is rejected.
- **Persist conversations.** The chat sidebar lists saved conversations by most recent activity. Open one to load its transcript and continue the same thread.
- **Retry transient model errors.** The graph retries model calls for connection errors, timeouts, and server errors, with a bounded exponential delay.

The project also has sample tools for a random number, age validation, and simulated unreliable services. These are useful for exploring tool calling, validation, and retry behavior.

## Requirements

- Python 3.10 or newer
- A PostgreSQL database reachable by the application
- A Cohere API key for the configured chat model
- Optional: a Tavily API key for authenticated web search

## Setup

From the project root, create a virtual environment and install the dependencies:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Create a `.env` file in the project root. You can start with `.env.example`, then set the values for your environment:

```dotenv
COHERE_API_KEY=your-cohere-api-key
DATABASE_URL=postgresql://USER:PASSWORD@HOST:5432/DATABASE?sslmode=require
# Optional. If omitted, Tavily's rate-limited keyless mode is used.
TAVILY_API_KEY=your-tavily-api-key
```

Use a direct managed PostgreSQL connection or a session pooler for `DATABASE_URL`. Atlas uses session locks while setting up checkpoint tables and while generating a response for a thread. The current model and Cohere-compatible endpoint are configured in `backend/app/llm/client.py`.

Atlas reuses database connections within each running process and checks checkpoint migrations when the pool first opens.

## Run Atlas

From the project root:

```bash
python -m streamlit run backend/streamlit_app.py --server.address 127.0.0.1
```

Click **New chat** to start a thread. Atlas creates its ID automatically and uses the first message as the sidebar title. Click a saved chat to load its latest transcript. The chat list is shared by anyone using this Atlas database, so run this version as a local single-user app.

To use the terminal interface, run `python -m app.main` from `backend/`. Pick a chat by number or use `:new`, `:chats`, and `:quit`.

## How chat history works

LangGraph's PostgreSQL checkpointer saves a thread's graph state, including its messages, as the agent runs. When you send a follow-up, Atlas sends just the new message and the selected thread ID. LangGraph restores the saved state and adds the new message. The sidebar uses titles and timestamps from the latest checkpoints and reads the full transcript when you open a chat.

A LangGraph store is a separate way to keep data available across threads, such as user preferences. Atlas currently uses checkpoints for conversation memory.

## Project layout

```text
backend/
  app/
    agent/       LangGraph state, nodes, routing, and retries
    llm/         Chat model configuration
    tools/       Calculator, sample tools, and web search
    conversations.py  Conversation catalog and PostgreSQL checkpoints
    main.py      Terminal interface
  streamlit_app.py    Browser chat interface
  tests/         Tests for agent limits, retries, and web search
labs/            Earlier agent and tool-calling experiments
```

## Tests

Run the backend test suite from the project root:

```bash
cd backend
python -m pytest
```

Some tests use mocked services; the suite does not require live model or Tavily calls.

## Notes

- Do not commit `.env` or put API keys in source control.
- Web search requires an internet connection. Keyless mode is subject to Tavily's rate limits.
- PostgreSQL must be reachable before starting the CLI.
- The graph retry policy applies to transient model API failures. Tool-specific behavior is implemented by each tool.
