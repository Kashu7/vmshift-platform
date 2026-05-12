# Clone repo
git clone https://github.com/YOUR_USERNAME/vmshift-platform.git
Set-Location vmshift-platform

# Create virtual environment
python -m venv venv
.\venv\Scripts\Activate

# Install dependencies
pip install --upgrade pip
pip install anthropic langchain langgraph rich typer pyyaml pydantic streamlit

# Set API key (persistent)
setx ANTHROPIC_API_KEY "sk-ant-your-key-here"

# Run demo
Set-Location runner
python run_agent.py demo-all