"""The AI providers a conversion may ask, and their default models (#138).

Kept in the base layer, apart from the passes that call the providers (reflow.analyze.enrich,
reflow.analyze.label_assist and the assists that share its model), so that reflow.run can
validate its options without importing the analysis.
"""

ALT_TEXT_PROVIDERS = ("none", "local", "ollama", "anthropic")   # --alt-text

ASSIST_PROVIDERS = ("ollama", "anthropic")   # --assist-provider: the form assists share one
DEFAULT_ASSIST_PROVIDER = "ollama"
ANTHROPIC_MODEL = "claude-haiku-5-5"
OLLAMA_MODEL = "gemma4:e4b"
DEFAULT_MODELS = {"ollama": OLLAMA_MODEL, "anthropic": ANTHROPIC_MODEL}


def resolve_model(provider: str, model: str | None) -> str:
    """The model id for `provider`: the one asked for, else that provider's default."""
    return (model or "").strip() or DEFAULT_MODELS[provider]
