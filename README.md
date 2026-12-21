# HEXED

HEXED (HEX) is a local-first personal AI assistant foundation. The current
application provides a browser-based command center, optional model-provider
connectors, persistent tasks and memories, an activity log, and read-only system
monitoring. It deliberately does not execute shell commands, modify files, or
send external communications.

## Run

Requires Python 3.10 or later. No third-party packages are required.

```powershell
py main.py
```

Then open http://127.0.0.1:8765. The server binds to loopback only. Data is
stored in `~/.hexed/hexed.sqlite3` (the current user's home directory).

System metrics use `psutil` when it is already installed. Metrics that cannot
be read are reported as unavailable; they are never estimated or fabricated.

## AI providers

Provider credentials are read from environment variables and are never sent
to the browser:

| Provider | Selection | Credentials |
| --- | --- | --- |
| OpenAI | `openai` | `OPENAI_API_KEY` |
| Anthropic | `anthropic` | `ANTHROPIC_API_KEY` |
| Google Gemini | `gemini` | `GEMINI_API_KEY` |
| Groq | `groq` | `GROQ_API_KEY` |
| OpenRouter | `openrouter` | `OPENROUTER_API_KEY` |
| Ollama | `ollama` | None (local service) |

Select the provider from the conversation panel or set `HEXED_PROVIDER` to
choose its initial value. `HEXED_MODEL` overrides the provider's default model;
`HEXED_REASONING_MODEL` may select a separate model for longer requests.
`HEXED_FALLBACK_PROVIDERS` accepts a comma-separated fallback list. Without
provider configuration, task tracking and local features remain available and
chat reports that no model is configured.

## Safety and scope

The web server only listens on `127.0.0.1`, enforces local host/origin checks,
and does not expose a general-purpose command execution endpoint. Credentials
stay server-side. External messages, destructive file actions, command
execution, OAuth integrations, and autonomous background monitoring are not
implemented in this foundation.

`HEXED_DATA_DIR` can set a different database directory. Keep it private and
back it up according to your needs.

## Tests

```powershell
py -m unittest discover -s tests -v
```
