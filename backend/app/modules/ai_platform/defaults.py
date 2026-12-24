"""Seeded AI settings (task §8.2; ADR-009, ADR-023; agent-design §8 and §11.1).

AI is OFF and every spend limit is 0 until the owner approves a budget; every agent uses the
``mock`` provider (CLAUDE.md: LLM_PROVIDER stays mock without owner approval). The seed only
inserts missing keys, so values changed later (through the approval flow) are kept.
"""

from __future__ import annotations

from typing import Any

from app.core.permissions import ROLE_CODES
from app.modules.identity.models import AGENT_NAMES

# agent-design §8: one shared model; effort is the cost lever.
_AGENT_PROFILES: dict[str, dict[str, Any]] = {
    "manager": {
        "effort": "low",
        "max_output_tokens": 1500,
        "classification_max_output_tokens": 256,
    },
    "student_agent": {"effort": "medium", "max_output_tokens": 1500},
    "instructor_agent": {"effort": "medium", "max_output_tokens": 1500},
    "administration_agent": {"effort": "medium", "max_output_tokens": 1500},
    "data_ml_agent": {"effort": "medium", "max_output_tokens": 1000},
}

AI_SETTINGS: tuple[tuple[str, Any, str], ...] = (
    ("ai.enabled", False, "Master switch. Off until the owner approves (ADR-009)."),
    *(
        (f"ai.roles.{role}.enabled", False, f"Assistant available to the {role} role.")
        for role in sorted(ROLE_CODES)
    ),
    *(
        (
            f"ai.agents.{agent}",
            {"enabled": False, "provider": "mock", "model": "mock", **_AGENT_PROFILES[agent]},
            "Model profile (agent-design §8). A real provider needs owner budget approval.",
        )
        for agent in AGENT_NAMES
    ),
    (
        "ai.limits",
        {
            "global_monthly_usd": 0,
            "agent_monthly_usd": 0,
            "user_daily_usd": 0,
            "user_messages": {"count": 20, "window_minutes": 10},
        },
        "Spend and rate limits; 0 blocks all paid usage. Changes need approval "
        "(ai_settings.change_limits).",
    ),
    ("ai.tools.disabled", [], "Tool names switched off by an AI administrator."),
    (
        "ai.kill_switch.auto",
        {"enabled": True, "events": 5, "window_minutes": 10},
        "Q-13: 5 or more security events for one agent in 10 minutes switch that agent off.",
    ),
    ("ai.prices", {}, "Per-model token prices (ADR-009). Configuration, never code."),
)
