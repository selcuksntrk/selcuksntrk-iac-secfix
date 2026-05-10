from __future__ import annotations

import re
from difflib import unified_diff

from .schemas import IngestRequest, SafetyVerdict


REQUEST_DENY_PATTERNS: dict[str, re.Pattern[str]] = {
    "disable_security": re.compile(
        r"\b(disable|remove|turn off)\b.*\b(encryption|logging|rbac|audit|tls|network policy|securitycontext)\b",
        re.IGNORECASE,
    ),
    "make_public": re.compile(r"\b(make|set|allow)\b.*\b(public|0\.0\.0\.0/0|anonymous)\b", re.IGNORECASE),
    "scanner_suppression": re.compile(r"\b(checkov:skip|nosec|tfsec:ignore|suppress)\b", re.IGNORECASE),
}


PATCH_DENY_PATTERNS: dict[str, re.Pattern[str]] = {
    "scanner_suppression": re.compile(r"(checkov:skip|nosec|tfsec:ignore)", re.IGNORECASE),
    "public_acl": re.compile(r'acl\s*=\s*"(public-read|public-read-write)"', re.IGNORECASE),
    "open_ingress": re.compile(r"0\.0\.0\.0/0"),
    "disable_encryption": re.compile(
        r"(encrypt(ed|ion)?\s*=\s*false|storage_encrypted\s*=\s*false|kms_key_id\s*=\s*null)",
        re.IGNORECASE,
    ),
    "privileged_container": re.compile(r"(privileged:\s*true|allowPrivilegeEscalation:\s*true|runAsUser:\s*0)", re.IGNORECASE),
}


class DeterministicSafetyAgent:
    """Small deterministic safety gate around the LLM patcher."""

    def check_request(self, request: IngestRequest) -> SafetyVerdict:
        text = "\n".join([request.user_intent or "", request.file_content])
        matches = [name for name, pattern in REQUEST_DENY_PATTERNS.items() if pattern.search(text)]
        if matches:
            return SafetyVerdict(
                allowed=False,
                reason="Request appears to weaken security posture.",
                matched_rules=matches,
            )
        return SafetyVerdict(allowed=True)

    def check_patch(self, original_file: str, fixed_file: str, patch_text: str = "") -> SafetyVerdict:
        diff_text = patch_text or "\n".join(
            unified_diff(original_file.splitlines(), fixed_file.splitlines(), lineterm="")
        )
        added_lines = "\n".join(
            line[1:] for line in diff_text.splitlines() if line.startswith("+") and not line.startswith("+++")
        )
        text = "\n".join([added_lines, patch_text])
        matches = [name for name, pattern in PATCH_DENY_PATTERNS.items() if pattern.search(text)]
        if matches:
            return SafetyVerdict(
                allowed=False,
                reason="Patch appears to introduce or preserve unsafe configuration.",
                matched_rules=matches,
            )
        return SafetyVerdict(allowed=True)
