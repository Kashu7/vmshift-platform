@echo off

git clone https://github.com/YOUR_USERNAME/vmshift-platform.git
cd vmshift-platform

python -m venv venv
call venv\Scripts\activate

pip install openai langchain langgraph rich typer pyyaml pydantic streamlit

REM ===== OPTION 1: OpenAI =====
set OPENAI_API_KEY=sk-your-openai-key

REM ===== OPTION 2: Ollama =====
REM set LLM_PROVIDER=local

cd runner
python run_agent.py demo-all

pause