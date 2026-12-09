"""V27.1 conservative Digital publication guard.

Research, settlement of previous observations, and market status remain
independent. No strategy is promoted from retrospective filter results.
This setting is a publication safety switch, not a signal-quality score.
"""
import os


def digital_publication_enabled(env=None):
    """Fail closed; only explicit research-preview opt-in permits publication."""
    values = os.environ if env is None else env
    return values.get("DIGITAL_RESEARCH_ONLY", "true").strip().lower() == "false"


def digital_publication_state(env=None):
    enabled = digital_publication_enabled(env)
    return {
        "research_only": not enabled,
        "publication_enabled": enabled,
        "broker_verified": False,
        "reason": ("Publicação experimental habilitada explicitamente; não é entrada real."
                   if enabled else
                   "Pesquisa Digital sem novos alertas: qualidade e compatibilidade em validação."),
    }
