from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from app.conversations import open_conversations


def select_chat(conversations):
    chats = conversations.recent()
    if not chats:
        return conversations.new()

    for number, chat in enumerate(chats, start=1):
        print(f"{number}. {chat.title}")
    while True:
        selection = input("Choose a chat number, or press Enter for a new chat: ").strip()
        if not selection:
            return conversations.new()
        if selection.isdecimal() and len(selection) <= len(str(len(chats))):
            number = int(selection)
            if 1 <= number <= len(chats):
                return chats[number - 1].thread_id
        print("Choose a number from the chat list.")


def show_history(conversations, thread_id):
    for message in conversations.state(thread_id).values.get("messages", []):
        if isinstance(message, HumanMessage):
            print(f"You: {message.text()}")
        elif isinstance(message, AIMessage) and not message.tool_calls:
            print(f"Atlas: {message.text()}")


def main():
    with open_conversations() as conversations:
        thread_id = select_chat(conversations)
        print("Atlas is ready. Use :new, :chats, or :quit.")
        show_history(conversations, thread_id)
        while True:
            question = input("You: ").strip()
            if question.lower() in {"quit", "exit", ":quit"}:
                print("Goodbye!")
                return
            if not question:
                continue
            if question == ":new":
                thread_id = conversations.new()
                print("New chat started.")
                continue
            if question == ":chats":
                thread_id = select_chat(conversations)
                show_history(conversations, thread_id)
                continue

            pending = conversations.state(thread_id).next
            if pending and question != ":retry":
                print("A response is unfinished. Use :retry to continue it.")
                continue
            if not pending and question == ":retry":
                print("There is no unfinished response.")
                continue

            for event in conversations.stream(thread_id, None if pending else question):
                for node_name, update in event.items():
                    print(f"\n[Node: {node_name}]")
                    for message in update.get("messages", []):
                        if isinstance(message, AIMessage):
                            if message.tool_calls:
                                for call in message.tool_calls:
                                    print(f"Tool requested: {call['name']}")
                                    print(f"Arguments: {call['args']}")
                            else:
                                print(f"Atlas: {message.text()}")
                        elif isinstance(message, ToolMessage):
                            print(f"Tool result: {message.content}")


if __name__ == "__main__":
    main()
