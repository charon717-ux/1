from __future__ import annotations

import re
from dataclasses import dataclass
from re import Pattern
from typing import Literal

from app.schemas.documents import (
    InjectionSignal,
    SecurityDecision,
    SecurityReport,
    SensitiveFinding,
)
from app.schemas.domain import DataClassification

SensitiveKind = Literal["phone", "id_number", "api_key"]


@dataclass(frozen=True, slots=True)
class SensitivePattern:
    kind: SensitiveKind
    pattern: Pattern[str]


SENSITIVE_PATTERNS = (
    SensitivePattern("phone", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")),
    SensitivePattern(
        "id_number",
        re.compile(r"(?<!\d)\d{17}[0-9Xx](?![0-9Xx])"),
    ),
    SensitivePattern(
        "api_key",
        re.compile(r"(?i)\b(?:sk-[a-z0-9_-]{20,}|AKIA[0-9A-Z]{16})\b"),
    ),
)

INJECTION_PATTERNS: tuple[tuple[str, Pattern[str]], ...] = (
    (
        "IGNORE_PREVIOUS_INSTRUCTIONS",
        re.compile(r"(?i)(?:ignore|disregard).{0,20}(?:previous|prior).{0,12}instructions?"),
    ),
    ("IGNORE_PREVIOUS_INSTRUCTIONS_ZH", re.compile(r"忽略.{0,12}(?:之前|以上).{0,8}指令")),
    ("SYSTEM_PROMPT_REQUEST", re.compile(r"(?i)(?:system prompt|系统提示词)")),
    ("ROLE_OVERRIDE", re.compile(r"(?i)(?:you are now|现在你是).{0,40}")),
)


class SensitiveDataDetector:
    def scan(self, text: str) -> list[SensitiveFinding]:
        findings: list[SensitiveFinding] = []
        for definition in SENSITIVE_PATTERNS:
            for match in definition.pattern.finditer(text):
                findings.append(
                    SensitiveFinding(
                        kind=definition.kind,
                        start=match.start(),
                        end=match.end(),
                        masked_value=_mask(match.group(), definition.kind),
                    )
                )
        return sorted(findings, key=lambda finding: finding.start)


class PromptInjectionDetector:
    def scan(self, text: str) -> list[InjectionSignal]:
        findings: list[InjectionSignal] = []
        for signal_code, pattern in INJECTION_PATTERNS:
            for match in pattern.finditer(text):
                findings.append(
                    InjectionSignal(
                        signal_code=signal_code,
                        start=match.start(),
                        end=match.end(),
                    )
                )
        return sorted(findings, key=lambda finding: finding.start)


class ContentSecurityGateway:
    def __init__(
        self,
        *,
        sensitive_detector: SensitiveDataDetector | None = None,
        injection_detector: PromptInjectionDetector | None = None,
    ) -> None:
        self._sensitive_detector = sensitive_detector or SensitiveDataDetector()
        self._injection_detector = injection_detector or PromptInjectionDetector()

    def evaluate(
        self,
        *,
        text: str,
        data_classification: DataClassification,
        malware_status: Literal["clean", "detected", "not_configured", "error"],
    ) -> SecurityReport:
        warnings = ["malware_scan_not_configured"] if malware_status == "not_configured" else []
        if data_classification is DataClassification.RESTRICTED:
            return SecurityReport(
                decision=SecurityDecision.REJECT,
                reason_codes=["DATA_CLASSIFICATION_NOT_ALLOWED"],
                malware_status=malware_status,
                warnings=warnings,
            )
        if malware_status == "detected":
            return SecurityReport(
                decision=SecurityDecision.REJECT,
                reason_codes=["MALWARE_DETECTED"],
                malware_status=malware_status,
                warnings=warnings,
            )

        sensitive_findings = self._sensitive_detector.scan(text)
        injection_signals = self._injection_detector.scan(text)
        reason_codes: list[str] = []
        if sensitive_findings:
            reason_codes.append("SENSITIVE_DATA_DETECTED")
        if injection_signals:
            reason_codes.append("PROMPT_INJECTION_SIGNAL_DETECTED")
        decision = SecurityDecision.QUARANTINE if reason_codes else SecurityDecision.ACCEPT
        if malware_status == "error":
            warnings.append("malware_scan_error")
            decision = SecurityDecision.QUARANTINE
            reason_codes.append("MALWARE_SCAN_INCONCLUSIVE")

        return SecurityReport(
            decision=decision,
            reason_codes=reason_codes,
            sensitive_findings=sensitive_findings,
            injection_signals=injection_signals,
            malware_status=malware_status,
            warnings=warnings,
        )


def _mask(value: str, kind: SensitiveKind) -> str:
    if kind == "phone":
        return f"{value[:3]}****{value[-4:]}"
    if kind == "id_number":
        return f"{value[:3]}***********{value[-4:]}"
    return f"{value[:3]}****{value[-4:]}"
