import streamlit as st
import os

st.set_page_config(page_title="CloudMorph VMShift Portal", layout="wide")

st.title("🚀 CloudMorph – VMShift AI Migration Portal")

provider = st.radio("Select LLM Provider", ["OpenAI", "Ollama (Local)"])

if provider == "OpenAI":
    api_key = st.text_input("Enter OpenAI API Key", type="password")
    if api_key:
        os.environ["OPENAI_API_KEY"] = api_key

if provider == "Ollama (Local)":
    os.environ["LLM_PROVIDER"] = "local"
    st.info("Ensure Ollama is running: ollama run llama3")

agent = st.selectbox(
    "Select Agent",
    ["DAA", "MRA", "MEA", "PMA"]
)

if st.button("Run Agent"):
    st.info(f"Running {agent}...")

    os.system(f"python runner/run_agent.py run --agent {agent} --demo")

    st.success(f"{agent} completed ✅")