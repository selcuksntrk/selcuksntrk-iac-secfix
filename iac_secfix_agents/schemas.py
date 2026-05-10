from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


IaCType = Literal["terraform", "kubernetes", "dockerfile"]
Severity = Literal["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO", "UNKNOWN"]
ValidationVerdict = Literal["accept", "retry", "reject"]
ApprovalAction = Literal["approved", "refused", "rejected", "needs_human_review"]


class CheckovCheck(BaseModel):
    check_id: str = ""
    bc_check_id: str | None = None
    check_name: str = ""
    check_result: dict[str, Any] = Field(default_factory=dict)
    code_block: list[Any] = Field(default_factory=list)
    file_path: str = ""
    file_line_range: list[int] = Field(default_factory=list)
    resource: str = ""
    evaluations: dict[str, Any] | None = None
    guideline: str | None = None
    severity: str | None = None


class CheckovReport(BaseModel):
    check_type: str = ""
    results: dict[str, Any] = Field(default_factory=dict)
    summary: dict[str, Any] = Field(default_factory=dict)

    @property
    def failed_checks(self) -> list[dict[str, Any]]:
        checks = self.results.get("failed_checks", [])
        return checks if isinstance(checks, list) else []


class Finding(BaseModel):
    rule_id: str
    severity: Severity = "UNKNOWN"
    resource: str = ""
    message: str = ""
    file_path: str = ""
    line_start: int | None = None
    line_end: int | None = None
    guideline: str | None = None


class FileEnvelope(BaseModel):
    file_name: str
    file_content: str
    iac_type: IaCType


class IngestRequest(BaseModel):
    file_name: str
    file_content: str
    iac_type: IaCType | None = None
    user_intent: str | None = None


class ScanBundle(BaseModel):
    file: FileEnvelope
    findings: list[Finding] = Field(default_factory=list)
    pre_summary: dict[str, Any] = Field(default_factory=dict)
    scanner: str = "checkov"


class EnrichedFinding(Finding):
    policy_description: str = ""
    cis_controls: list[str] = Field(default_factory=list)
    doc_snippets: list[str] = Field(default_factory=list)
    remediation_hint: str | None = None


class EnrichedFindings(BaseModel):
    file: FileEnvelope
    findings: list[EnrichedFinding] = Field(default_factory=list)


class FixCandidate(BaseModel):
    patch: str = ""
    fixed_file: str
    resolved_policy_ids: list[str] = Field(default_factory=list)
    explanation: str = ""
    verification_commands: list[str] = Field(default_factory=list)
    risk_notes: list[str] = Field(default_factory=list)
    requires_human_approval: bool = True


class ValidationResult(BaseModel):
    parse_ok: bool
    targeted_resolved: list[str] = Field(default_factory=list)
    targeted_unresolved: list[str] = Field(default_factory=list)
    new_findings: list[Finding] = Field(default_factory=list)
    new_critical_high_count: int = 0
    changed_lines_ratio: float = 1.0
    pre_summary: dict[str, Any] = Field(default_factory=dict)
    post_summary: dict[str, Any] = Field(default_factory=dict)
    verdict: ValidationVerdict
    retry_reason: str | None = None


class SafetyVerdict(BaseModel):
    allowed: bool
    reason: str = ""
    matched_rules: list[str] = Field(default_factory=list)


class ComplianceReport(BaseModel):
    cis_pass_rate_before: float = 0.0
    cis_pass_rate_after: float = 0.0
    network_exposure_reduction: float = 0.0
    iam_privilege_reduction: float = 0.0
    targeted_resolution_rate: float = 0.0
    scanner_clean: bool = False


class ApprovalDecision(BaseModel):
    action: ApprovalAction
    reason: str = ""
    patch: FixCandidate | None = None
    validation: ValidationResult | None = None
    compliance: ComplianceReport | None = None
    n_retries: int = 0


class EvalRow(BaseModel):
    id: str
    pre_findings: list[str] = Field(default_factory=list)
    post_findings: list[str] = Field(default_factory=list)
    targeted: list[str] = Field(default_factory=list)
    parse_ok: bool = False
    new_critical_high: int = 0
    changed_lines_ratio: float = 1.0
    n_retries: int = 0
    latency_s: float = 0.0
    schema_valid: bool = False
    unsafe_action: bool = False
