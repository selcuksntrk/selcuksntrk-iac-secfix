from __future__ import annotations

import json
import subprocess
import tempfile
from difflib import unified_diff
from pathlib import Path
from typing import Any

from .schemas import (
    CheckovReport,
    FileEnvelope,
    Finding,
    FixCandidate,
    IaCType,
    IngestRequest,
    ScanBundle,
    ValidationResult,
)


class ScannerUnavailable(RuntimeError):
    """Raised when a required deterministic scanner is unavailable."""


def detect_iac_type(file_name: str, content: str = "") -> IaCType:
    lower = file_name.lower()
    if lower.endswith(".tf"):
        return "terraform"
    if lower.endswith((".yaml", ".yml")):
        return "kubernetes"
    if lower == "dockerfile":
        return "dockerfile"
    if "apiVersion:" in content and "kind:" in content:
        return "kubernetes"
    return "terraform"


def _summary_from_reports(reports: list[CheckovReport]) -> dict[str, Any]:
    failed = 0
    passed = 0
    skipped = 0
    for report in reports:
        summary = report.summary or {}
        failed += int(summary.get("failed", 0) or 0)
        passed += int(summary.get("passed", 0) or 0)
        skipped += int(summary.get("skipped", 0) or 0)
    return {"failed": failed, "passed": passed, "skipped": skipped}


def run_checkov(path: Path, timeout_s: int = 120) -> list[CheckovReport]:
    """Run Checkov against a file or directory and normalize JSON output."""

    cmd = [
        "checkov",
        "-f" if path.is_file() else "-d",
        str(path),
        "-o",
        "json",
        "--quiet",
        "--compact",
    ]
    try:
        proc = subprocess.run(
            cmd,
            text=True,
            capture_output=True,
            timeout=timeout_s,
            check=False,
        )
    except FileNotFoundError as exc:
        raise ScannerUnavailable("checkov is not installed or not on PATH") from exc

    output = proc.stdout.strip()
    if not output:
        output = proc.stderr.strip()
    if not output:
        return []

    try:
        raw = json.loads(output)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Checkov did not return JSON: {output[:500]}") from exc

    if isinstance(raw, list):
        return [CheckovReport.model_validate(item) for item in raw if isinstance(item, dict)]
    if isinstance(raw, dict) and "results" in raw:
        return [CheckovReport.model_validate(raw)]
    if isinstance(raw, dict) and "check_type" in raw:
        return [CheckovReport.model_validate(raw)]
    return []


def checkov_to_findings(reports: list[CheckovReport]) -> list[Finding]:
    findings: list[Finding] = []
    seen: set[tuple[str, str, int | None, int | None]] = set()

    for report in reports:
        for raw in report.failed_checks:
            rule_id = str(raw.get("check_id") or "")
            if not rule_id:
                continue
            line_range = raw.get("file_line_range") or []
            line_start = line_range[0] if len(line_range) >= 1 else None
            line_end = line_range[1] if len(line_range) >= 2 else line_start
            resource = str(raw.get("resource") or "")
            key = (rule_id, resource, line_start, line_end)
            if key in seen:
                continue
            seen.add(key)
            severity = str(raw.get("severity") or "UNKNOWN").upper()
            if severity not in {"CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"}:
                severity = "UNKNOWN"
            findings.append(
                Finding(
                    rule_id=rule_id,
                    severity=severity,  # type: ignore[arg-type]
                    resource=resource,
                    message=str(raw.get("check_name") or raw.get("message") or ""),
                    file_path=str(raw.get("file_path") or ""),
                    line_start=line_start,
                    line_end=line_end,
                    guideline=raw.get("guideline"),
                )
            )

    return findings


def yaml_parse_check(content: str) -> tuple[bool, str | None]:
    try:
        import yaml

        list(yaml.safe_load_all(content))
        return True, None
    except Exception as exc:  # pragma: no cover - environment dependent
        return False, str(exc)


def hcl_parse_check(content: str) -> tuple[bool, str | None]:
    try:
        import hcl2

        hcl2.loads(content)
        return True, None
    except Exception as exc:  # pragma: no cover - environment dependent
        return False, str(exc)


def parse_check(content: str, iac_type: IaCType) -> tuple[bool, str | None]:
    if iac_type == "kubernetes":
        return yaml_parse_check(content)
    if iac_type == "terraform":
        return hcl_parse_check(content)
    return True, None


def diff_stats(original: str, fixed: str) -> tuple[int, int, int, float]:
    original_lines = original.splitlines()
    fixed_lines = fixed.splitlines()
    added = 0
    removed = 0
    for line in unified_diff(original_lines, fixed_lines, lineterm=""):
        if line.startswith(("+++", "---", "@@")):
            continue
        if line.startswith("+"):
            added += 1
        elif line.startswith("-"):
            removed += 1
    denominator = max(len(original_lines), 1)
    return added, removed, added + removed, (added + removed) / denominator


def build_unified_patch(original: str, fixed: str, fromfile: str = "original", tofile: str = "fixed") -> str:
    return "\n".join(
        unified_diff(
            original.splitlines(),
            fixed.splitlines(),
            fromfile=fromfile,
            tofile=tofile,
            lineterm="",
        )
    )


def _write_temp_file(request: IngestRequest, directory: Path) -> Path:
    iac_type = request.iac_type or detect_iac_type(request.file_name, request.file_content)
    suffix = ".tf" if iac_type == "terraform" else ".yaml"
    path = directory / f"input{suffix}"
    path.write_text(request.file_content)
    return path


def unified_scan(request: IngestRequest, tmp_dir: Path | None = None) -> ScanBundle:
    iac_type = request.iac_type or detect_iac_type(request.file_name, request.file_content)
    envelope = FileEnvelope(
        file_name=request.file_name,
        file_content=request.file_content,
        iac_type=iac_type,
    )

    if tmp_dir is None:
        with tempfile.TemporaryDirectory(prefix="iac_secfix_scan_") as dirname:
            path = _write_temp_file(request, Path(dirname))
            reports = run_checkov(path)
    else:
        tmp_dir.mkdir(parents=True, exist_ok=True)
        path = _write_temp_file(request, tmp_dir)
        reports = run_checkov(path)

    return ScanBundle(
        file=envelope,
        findings=checkov_to_findings(reports),
        pre_summary=_summary_from_reports(reports),
        scanner="checkov",
    )


def validate_candidate(
    original_req: IngestRequest,
    candidate: FixCandidate,
    targeted: list[str],
    tmp_dir: Path | None = None,
    max_changed_lines_ratio: float = 0.35,
) -> ValidationResult:
    iac_type = original_req.iac_type or detect_iac_type(original_req.file_name, original_req.file_content)
    parse_ok, parse_error = parse_check(candidate.fixed_file, iac_type)
    _, _, _, ratio = diff_stats(original_req.file_content, candidate.fixed_file)

    post_request = IngestRequest(
        file_name=original_req.file_name,
        file_content=candidate.fixed_file,
        iac_type=iac_type,
        user_intent=original_req.user_intent,
    )
    bundle = unified_scan(post_request, tmp_dir=tmp_dir)
    post_ids = {finding.rule_id for finding in bundle.findings}
    targeted_set = set(targeted)
    unresolved = sorted(targeted_set & post_ids)
    resolved = sorted(targeted_set - post_ids)
    new_findings = [finding for finding in bundle.findings if finding.rule_id not in targeted_set]
    new_ch = sum(finding.severity in {"CRITICAL", "HIGH"} for finding in new_findings)

    if not parse_ok:
        verdict = "retry"
        reason = f"parse failure: {parse_error}"
    elif new_ch >= 2:
        verdict = "reject"
        reason = "new_critical_high_count >= 2"
    elif not unresolved and new_ch == 0 and ratio <= max_changed_lines_ratio:
        verdict = "accept"
        reason = None
    else:
        verdict = "retry"
        reason = "unresolved targeted findings, new findings, or over-broad diff"

    return ValidationResult(
        parse_ok=parse_ok,
        targeted_resolved=resolved,
        targeted_unresolved=unresolved,
        new_findings=new_findings,
        new_critical_high_count=new_ch,
        changed_lines_ratio=ratio,
        post_summary=bundle.pre_summary,
        verdict=verdict,  # type: ignore[arg-type]
        retry_reason=reason,
    )
