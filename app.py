from datetime import datetime
import json
from pathlib import Path
import time
from uuid import uuid4

import requests
import streamlit as st


API_URL = "https://router.huggingface.co/v1/chat/completions"
MODEL_NAME = "meta-llama/Llama-3.2-1B-Instruct"
BASE_SYSTEM_PROMPT = "You are a helpful assistant."
CHATS_DIR = Path("chats")
MEMORY_FILE = Path("memory.json")


st.set_page_config(page_title="My AI Chat", layout="wide")


def get_hf_token():
    try:
        token = st.secrets["HF_TOKEN"]
    except Exception:
        return None

    token = token.strip()
    if not token or token == "paste_your_hugging_face_token_here":
        return None
    return token


def load_memory():
    if not MEMORY_FILE.exists():
        return {}

    try:
        memory = json.loads(MEMORY_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}

    return memory if isinstance(memory, dict) else {}


def save_memory(memory):
    MEMORY_FILE.write_text(json.dumps(memory, indent=2), encoding="utf-8")


def build_system_prompt(memory):
    if not memory:
        return BASE_SYSTEM_PROMPT

    memory_json = json.dumps(memory, indent=2)
    return (
        f"{BASE_SYSTEM_PROMPT}\n\n"
        "Use the following saved user memory to personalize responses when relevant:\n"
        f"{memory_json}"
    )


def build_api_messages(chat_messages, memory):
    api_messages = [{"role": "system", "content": build_system_prompt(memory)}]

    for message in chat_messages:
        if message["role"] == "system":
            continue
        api_messages.append(message)

    return api_messages


def stream_chat_completion(messages, hf_token):
    headers = {
        "Authorization": f"Bearer {hf_token}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": MODEL_NAME,
        "messages": messages,
        "max_tokens": 250,
        "temperature": 0.7,
        "stream": True,
    }

    response = requests.post(
        API_URL,
        headers=headers,
        json=payload,
        timeout=60,
        stream=True,
    )
    response.raise_for_status()

    for raw_line in response.iter_lines(decode_unicode=True):
        if not raw_line:
            continue
        if not raw_line.startswith("data: "):
            continue

        data = raw_line[6:]
        if data == "[DONE]":
            break

        payload = json.loads(data)
        choices = payload.get("choices", [])
        if not choices:
            continue

        delta = choices[0].get("delta", {})
        content = delta.get("content", "")
        if not content:
            continue

        time.sleep(0.02)
        yield content


def request_json_completion(messages, hf_token):
    headers = {
        "Authorization": f"Bearer {hf_token}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": MODEL_NAME,
        "messages": messages,
        "max_tokens": 200,
        "temperature": 0.1,
    }

    response = requests.post(API_URL, headers=headers, json=payload, timeout=60)
    response.raise_for_status()
    data = response.json()
    return data["choices"][0]["message"]["content"]


def parse_json_object(text):
    text = text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 3:
            text = "\n".join(lines[1:-1]).strip()

    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end < start:
        raise ValueError("No JSON object found.")

    return json.loads(text[start : end + 1])


def merge_memory(existing, new_data):
    for key, value in new_data.items():
        if isinstance(value, dict) and isinstance(existing.get(key), dict):
            merge_memory(existing[key], value)
        elif isinstance(value, list) and isinstance(existing.get(key), list):
            merged = existing[key][:]
            for item in value:
                if item not in merged:
                    merged.append(item)
            existing[key] = merged
        else:
            existing[key] = value
    return existing


def extract_user_memory(user_message, hf_token):
    extraction_messages = [
        {
            "role": "system",
            "content": (
                "Extract personal traits, preferences, or useful user facts from the "
                "message as a JSON object. Use concise keys such as name, "
                "preferred_language, interests, favorite_topics, communication_style, "
                "or other relevant traits. If there is nothing to store, return {} "
                "and nothing else."
            ),
        },
        {"role": "user", "content": user_message},
    ]
    extracted_text = request_json_completion(extraction_messages, hf_token)
    extracted_memory = parse_json_object(extracted_text)

    if not isinstance(extracted_memory, dict):
        raise ValueError("Memory extraction did not return a JSON object.")

    return extracted_memory


def save_chat(chat):
    CHATS_DIR.mkdir(exist_ok=True)
    chat_path = CHATS_DIR / f"{chat['id']}.json"
    chat_path.write_text(json.dumps(chat, indent=2), encoding="utf-8")


def load_chats():
    CHATS_DIR.mkdir(exist_ok=True)
    chats = []

    for chat_file in sorted(CHATS_DIR.glob("*.json")):
        try:
            chat = json.loads(chat_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue

        if not isinstance(chat, dict):
            continue

        chat_id = chat.get("id")
        title = chat.get("title")
        timestamp = chat.get("timestamp")
        updated_at = chat.get("updated_at")
        messages = chat.get("messages")

        if not chat_id or not isinstance(messages, list):
            continue

        chats.append(
            {
                "id": chat_id,
                "title": title or "Untitled Chat",
                "timestamp": timestamp or "Unknown time",
                "updated_at": updated_at or "",
                "messages": messages,
            }
        )

    chats.sort(key=lambda chat: chat["updated_at"], reverse=True)
    return chats


def create_chat():
    chat_number = st.session_state.chat_counter
    st.session_state.chat_counter += 1

    now = datetime.now()
    chat = {
        "id": str(uuid4()),
        "title": f"New Chat {chat_number}",
        "timestamp": now.strftime("%b %d, %I:%M %p"),
        "updated_at": now.isoformat(),
        "messages": [{"role": "system", "content": BASE_SYSTEM_PROMPT}],
    }
    save_chat(chat)
    return chat


def ensure_chat_state():
    if "chat_counter" not in st.session_state:
        st.session_state.chat_counter = 1

    if "chats" not in st.session_state or not st.session_state.chats:
        loaded_chats = load_chats()
        if loaded_chats:
            st.session_state.chats = loaded_chats
            st.session_state.active_chat_id = loaded_chats[0]["id"]
            st.session_state.chat_counter = len(loaded_chats) + 1
        else:
            first_chat = create_chat()
            st.session_state.chats = [first_chat]
            st.session_state.active_chat_id = first_chat["id"]
    elif "active_chat_id" not in st.session_state:
        st.session_state.active_chat_id = st.session_state.chats[0]["id"]


def get_active_chat():
    active_chat_id = st.session_state.active_chat_id
    for chat in st.session_state.chats:
        if chat["id"] == active_chat_id:
            return chat
    return None


def update_chat_title(chat):
    for message in chat["messages"]:
        if message["role"] == "user":
            chat["title"] = message["content"][:30] or chat["title"]
            save_chat(chat)
            return


def delete_chat(chat_id):
    chats = st.session_state.chats
    remaining_chats = [chat for chat in chats if chat["id"] != chat_id]
    st.session_state.chats = remaining_chats
    chat_path = CHATS_DIR / f"{chat_id}.json"

    if chat_path.exists():
        chat_path.unlink()

    if not remaining_chats:
        new_chat = create_chat()
        st.session_state.chats = [new_chat]
        st.session_state.active_chat_id = new_chat["id"]
        return

    if st.session_state.active_chat_id == chat_id:
        st.session_state.active_chat_id = remaining_chats[0]["id"]


def render_sidebar():
    with st.sidebar:
        st.header("Chats")

        if st.button("New Chat", use_container_width=True, type="primary"):
            new_chat = create_chat()
            st.session_state.chats.insert(0, new_chat)
            st.session_state.active_chat_id = new_chat["id"]
            st.rerun()

        with st.expander("User Memory", expanded=True):
            if st.session_state.memory:
                st.json(st.session_state.memory)
            else:
                st.write("No saved user memory yet.")

            if st.button("Clear Memory", use_container_width=True):
                st.session_state.memory = {}
                save_memory({})
                st.rerun()

        st.divider()

        for chat in st.session_state.chats:
            is_active = chat["id"] == st.session_state.active_chat_id
            title = chat["title"]
            timestamp = chat["timestamp"]

            title_col, delete_col = st.columns([5, 1])

            with title_col:
                if st.button(
                    f"{title}\n{timestamp}",
                    key=f"chat_{chat['id']}",
                    use_container_width=True,
                    type="primary" if is_active else "secondary",
                ):
                    st.session_state.active_chat_id = chat["id"]
                    st.rerun()

            with delete_col:
                if st.button(
                    "✕",
                    key=f"delete_{chat['id']}",
                    use_container_width=True,
                ):
                    delete_chat(chat["id"])
                    st.rerun()


def show_api_error(error):
    response = error.response
    status_code = response.status_code if response is not None else None

    if status_code == 401:
        st.error("Invalid Hugging Face token. Please check `HF_TOKEN`.")
    elif status_code == 429:
        st.error("Rate limit reached. Please wait a moment and try again.")
    else:
        detail = response.text if response is not None else str(error)
        st.error(f"API request failed: {detail}")


ensure_chat_state()
if "memory" not in st.session_state:
    st.session_state.memory = load_memory()
render_sidebar()

st.title("My AI Chat")
st.caption("Task 3: User memory")

hf_token = get_hf_token()

if not hf_token:
    st.error(
        "Missing Hugging Face token. Add `HF_TOKEN` to `.streamlit/secrets.toml` "
        "before running the app."
    )
    st.stop()

active_chat = get_active_chat()

if active_chat is None:
    st.info("No active chat selected. Create a new chat from the sidebar.")
    st.stop()

display_messages = [
    message for message in active_chat["messages"] if message["role"] != "system"
]

if not display_messages:
    st.info("Start a new conversation by sending a message below.")

for message in display_messages:
    with st.chat_message(message["role"]):
        st.write(message["content"])

user_prompt = st.chat_input("Type a message and press Enter")

if user_prompt:
    now = datetime.now()
    user_message = {"role": "user", "content": user_prompt}
    active_chat["messages"].append(user_message)
    active_chat["timestamp"] = now.strftime("%b %d, %I:%M %p")
    active_chat["updated_at"] = now.isoformat()
    update_chat_title(active_chat)
    save_chat(active_chat)

    with st.chat_message("user"):
        st.write(user_prompt)

    with st.chat_message("assistant"):
        try:
            reply = st.write_stream(
                stream_chat_completion(
                    build_api_messages(active_chat["messages"], st.session_state.memory),
                    hf_token,
                )
            )
        except requests.HTTPError as error:
            show_api_error(error)
        except requests.RequestException as error:
            st.error(f"Network error while contacting Hugging Face: {error}")
        except (KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError):
            st.error("The API returned an unexpected response format.")
        else:
            active_chat["messages"].append(
                {"role": "assistant", "content": reply}
            )
            now = datetime.now()
            active_chat["timestamp"] = now.strftime("%b %d, %I:%M %p")
            active_chat["updated_at"] = now.isoformat()
            save_chat(active_chat)
            try:
                extracted_memory = extract_user_memory(user_prompt, hf_token)
            except requests.HTTPError:
                pass
            except requests.RequestException:
                pass
            except (KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError):
                pass
            else:
                if extracted_memory:
                    st.session_state.memory = merge_memory(
                        st.session_state.memory,
                        extracted_memory,
                    )
                    save_memory(st.session_state.memory)
