# Clone repo
git clone https://github.com/YOUR_USERNAME/vmshift-platform.git
Set-Location vmshift-platform

# Create virtual environment
python -m venv venv
.\venv\Scripts\Activate

# Install dependencies
pip install --upgrade pip
pip install openai langchain langgraph rich typer pyyaml pydantic streamlit

# ===== OPTION 1: Use OpenAI =====
setx OPENAI_API_KEY "sk-your-openai-key"

# ===== OPTION 2: Use Ollama (local LLM) =====
# Comment OpenAI above and uncomment below if using Ollama
# setx LLM_PROVIDER "local"
# ollama run llama3

# Run demo
Set-Location runner
python run_agent.py demo-all