# Run the chat assistant on Claude

The assistant uses Claude when `ANTHROPIC_API_KEY` is set in the terminal that starts the app.
If it is not set, the app falls back to the original Groq version (`apikey.txt` / `GROQ_API_KEY`).

    ~/sponsight_venv/bin/pip install -r agent_demo/requirements-claude.txt
    export ANTHROPIC_API_KEY=...        # type your own key here, in this terminal only
    export ANTHROPIC_MODEL=claude-haiku-5-5   # optional, this is the default
    ~/sponsight_venv/bin/python -m streamlit run agent_demo/chat_app.py --server.port 8502 --server.address 127.0.0.1

The footer under the chat shows which model is answering.
Never write the key into a file, and never commit it to the Sapphire repo.
Claude calls are billed per use; check usage in the Anthropic Console.
Disclose in the report: labeling and this assistant both use Claude; the Groq version was the earlier prototype.
