# Local LLM Setup

## Router Defaults

```yaml
local_default_model: gemma4
coding_model: qwen2.5-coder
fallback_model: hosted-openai-disabled
```

## Ollama

Point the prototype at a local Ollama server with:

```bash
export AGENT_FACTORY_OLLAMA_BASE_URL=http://localhost:11434
```

The current prototype does not make live model calls. It exposes routing metadata and safe stub summaries so the UI and workflow remain local-first while model integration stays optional.
