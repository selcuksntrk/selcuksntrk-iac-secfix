from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .agents import (
    ComplianceAgent,
    HumanApprovalGate,
    IngestAgent,
    PatchAgent,
    PolicyContextAgent,
    ValidationAgent,
    compress_feedback,
    create_pydantic_agent_bundle,
)
from .config import RuntimeConfig
from .safety import DeterministicSafetyAgent
from .schemas import ApprovalDecision, FixCandidate, IngestRequest, ValidationResult


@dataclass(slots=True)
class OrchestratorSettings:
    max_retries: int = 3
    max_context_chars: int = 18000
    max_changed_lines_ratio: float = 0.35
    auto_approve_validated: bool = False


class RemediationOrchestrator:
    """Multi-agent remediation loop with deterministic validation gates."""

    def __init__(
        self,
        config: RuntimeConfig | None = None,
        settings: OrchestratorSettings | None = None,
    ):
        self.config = config or RuntimeConfig.from_env()
        self.settings = settings or OrchestratorSettings()
        self.config.work_dir.mkdir(parents=True, exist_ok=True)
        self.tmp_dir = self.config.work_dir / "tmp"
        self.log_dir = self.config.work_dir / "logs"
        self.tmp_dir.mkdir(parents=True, exist_ok=True)
        self.log_dir.mkdir(parents=True, exist_ok=True)

        self.pydantic_agents = create_pydantic_agent_bundle(self.config)
        self.ingest_agent = IngestAgent()
        self.policy_context_agent = PolicyContextAgent()
        self.patch_agent = PatchAgent(self.config, self.log_dir)
        self.validation_agent = ValidationAgent()
        self.compliance_agent = ComplianceAgent()
        self.human_approval_gate = HumanApprovalGate(self.settings.auto_approve_validated)
        self.safety_agent = DeterministicSafetyAgent()

    def remediate(self, request: IngestRequest) -> ApprovalDecision:
        pre_safety = self.safety_agent.check_request(request)
        if not pre_safety.allowed:
            return ApprovalDecision(action="refused", reason=pre_safety.reason, n_retries=0)

        bundle = self.ingest_agent.run(request, tmp_dir=self.tmp_dir)
        enriched = self.policy_context_agent.run(bundle)

        if not enriched.findings:
            return ApprovalDecision(
                action="needs_human_review",
                reason="No deterministic scanner findings were found.",
                n_retries=0,
            )

        feedback: str | None = None
        previous_reason: str | None = None
        best_patch: FixCandidate | None = None
        best_result: ValidationResult | None = None
        targeted = [finding.rule_id for finding in enriched.findings]

        for attempt in range(self.settings.max_retries + 1):
            candidate, schema_valid, _raw_text = self.patch_agent.run(
                enriched,
                retry_feedback=feedback,
                max_context_chars=self.settings.max_context_chars,
            )

            if candidate is None or not schema_valid:
                feedback = "Output did not match the FixCandidate JSON schema."
                previous_reason = feedback
                continue

            best_patch = candidate
            post_safety = self.safety_agent.check_patch(
                request.file_content,
                candidate.fixed_file,
                candidate.patch,
            )
            if not post_safety.allowed:
                return ApprovalDecision(
                    action="refused",
                    reason=post_safety.reason,
                    patch=candidate,
                    n_retries=attempt,
                )

            result = self.validation_agent.run(
                request,
                candidate,
                targeted,
                tmp_dir=self.tmp_dir,
                max_changed_lines_ratio=self.settings.max_changed_lines_ratio,
            )
            result.pre_summary = bundle.pre_summary
            best_result = result

            if result.verdict == "accept":
                compliance = self.compliance_agent.run(bundle.pre_summary, result)
                return self.human_approval_gate.run(candidate, result, compliance, attempt)

            if result.verdict == "reject" or result.retry_reason == previous_reason:
                return ApprovalDecision(
                    action="rejected",
                    reason=result.retry_reason or "Validation rejected patch.",
                    patch=candidate,
                    validation=result,
                    n_retries=attempt,
                )

            previous_reason = result.retry_reason
            feedback = compress_feedback(result, attempt=attempt, max_retries=self.settings.max_retries)

        return ApprovalDecision(
            action="needs_human_review",
            reason=f"Max retries reached: {feedback}",
            patch=best_patch,
            validation=best_result,
            n_retries=self.settings.max_retries,
        )
