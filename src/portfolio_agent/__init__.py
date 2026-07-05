"""Weekly GitHub portfolio improvement agent.

A deterministic Python skeleton that scans local portfolio repositories,
audits them against rule-based quality checks, and applies at most one
gated, test-verified improvement per repository per week. An LLM (headless
``claude -p``) is used only for judgment stages, always behind hard gates
and always with a deterministic fallback or a refusal to act.
"""

__version__ = "1.0.0"
