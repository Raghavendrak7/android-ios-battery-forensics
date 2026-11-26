"""Apple Configuration Profile (.mobileconfig) generator for AI/ML background restrictions."""

from __future__ import annotations

import plistlib
import uuid
from pathlib import Path
from typing import Any


def build_ai_restriction_profile(
    identifier_prefix: str = "com.example.ios-battery-forensics",
    display_name: str = "Disable AI and Background ML Indexing",
    allow_assistant: bool = False,
    allow_genai: bool = False,
    allow_predictive_keyboard: bool = False,
    allow_diagnostic_submission: bool = False,
) -> dict[str, Any]:
    """Build a standard Apple Configuration Profile dictionary with fresh UUIDs."""
    return {
        "PayloadContent": [
            {
                "PayloadType": "com.apple.applicationaccess",
                "PayloadVersion": 1,
                "PayloadIdentifier": f"{identifier_prefix}.restrictions.aiml",
                "PayloadUUID": str(uuid.uuid4()).upper(),
                "PayloadDisplayName": "AI and Background ML Restrictions",
                "allowAssistant": allow_assistant,
                "allowGenAI": allow_genai,
                "allowPredictiveKeyboard": allow_predictive_keyboard,
                "allowDiagnosticSubmission": allow_diagnostic_submission,
            }
        ],
        "PayloadDisplayName": display_name,
        "PayloadIdentifier": f"{identifier_prefix}.disable-ai-ml",
        "PayloadRemovalDisallowed": False,
        "PayloadType": "Configuration",
        "PayloadUUID": str(uuid.uuid4()).upper(),
        "PayloadVersion": 1,
    }


def write_mobileconfig(profile: dict[str, Any], out_path: Path) -> Path:
    """Serialize a profile dictionary to XML .mobileconfig format."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("wb") as handle:
        plistlib.dump(profile, handle, fmt=plistlib.FMT_XML, sort_keys=False)
    return out_path
