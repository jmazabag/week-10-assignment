import requests
import streamlit as st


API_URL = "https://router.huggingface.co/v1/chat/completions"
MODEL_NAME = "meta-llama/Llama-3.2-1B-Instruct"
TEST_MESSAGE = "Hello!"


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


def request_chat_completion(user_prompt, hf_token):
    headers = {
        "Authorization": f"Bearer {hf_token}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": MODEL_NAME,
        "messages": [
            {
                "role": "system",
                "content": "You are a helpful assistant.",
            },
            {
                "role": "user",
                "content": user_prompt,
            },
        ],
        "max_tokens": 250,
        "temperature": 0.7,
    }

    response = requests.post(API_URL, headers=headers, json=payload, timeout=60)
    response.raise_for_status()
    data = response.json()
    return data["choices"][0]["message"]["content"]


st.title("My AI Chat")
st.caption("Part A: Page setup and Hugging Face API connection")

hf_token = get_hf_token()

if not hf_token:
    st.error(
        "Missing Hugging Face token. Add `HF_TOKEN` to `.streamlit/secrets.toml` "
        "before running the app."
    )
    st.stop()

st.write(f"Sending hardcoded test message: `{TEST_MESSAGE}`")

with st.spinner("Contacting Hugging Face..."):
    try:
        reply = request_chat_completion(TEST_MESSAGE, hf_token)
    except requests.HTTPError as error:
        response = error.response
        status_code = response.status_code if response is not None else None

        if status_code == 401:
            st.error("Invalid Hugging Face token. Please check `HF_TOKEN`.")
        elif status_code == 429:
            st.error("Rate limit reached. Please wait a moment and try again.")
        else:
            detail = response.text if response is not None else str(error)
            st.error(f"API request failed: {detail}")
    except requests.RequestException as error:
        st.error(f"Network error while contacting Hugging Face: {error}")
    except (KeyError, IndexError, TypeError, ValueError):
        st.error("The API returned an unexpected response format.")
    else:
        st.subheader("Model Response")
        st.write(reply)
