@echo off
git clone https://github.com/YOUR_USERNAME/vmshift-platform.git
cd vmshift-platform

python -m venv venv
call venv\Scripts\activate

pip install anthropic langchain langgraph rich typer pyyaml pydantic streamlit

set ANTHROPIC_API_KEY=sk-ant-your-key-here

cd runner
python run_agent.py demo-all

pause