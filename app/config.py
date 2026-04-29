from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )

    env: str = Field(default="local", alias="AGENT_FACTORY_ENV")
    db_url: str = Field(default="sqlite:///data/agent_factory.db", alias="AGENT_FACTORY_DB_URL")
    local_default_model: str = Field(default="gemma4", alias="AGENT_FACTORY_LOCAL_DEFAULT_MODEL")
    coding_model: str = Field(default="qwen2.5-coder", alias="AGENT_FACTORY_CODING_MODEL")
    fallback_model: str = Field(default="hosted-openai-disabled", alias="AGENT_FACTORY_FALLBACK_MODEL")
    hosted_llm_enabled: bool = Field(default=False, alias="AGENT_FACTORY_HOSTED_LLM_ENABLED")
    ollama_base_url: str = Field(default="http://alderaan.home:11434", alias="AGENT_FACTORY_OLLAMA_BASE_URL")
    ollama_generation_timeout_seconds: float = Field(default=90.0, alias="AGENT_FACTORY_OLLAMA_GENERATION_TIMEOUT_SECONDS")
    templates_dir: Path = Path("data/agent_templates")
    generated_docs_dir: Path = Path("devdocs/generated-agent-templates")
    router_config_path: Path = Path("data/llm_router_config.json")


settings = Settings()
