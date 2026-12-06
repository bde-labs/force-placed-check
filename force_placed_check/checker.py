from typing import Any

from .models import Finding
from .rules import evaluate


def check(inputs: list[tuple[str, list[dict[str, Any]]]]) -> tuple[list[Finding], dict[str, int]]:
    findings = []
    for label, loans in inputs:
        for loan in loans:
            findings.extend(evaluate(label, loan))
    summary = {'files': len(inputs), 'loans': sum(len(loans) for _, loans in inputs),
               'errors': sum(f.severity == 'error' for f in findings),
               'info': sum(f.severity == 'info' for f in findings)}
    return findings, summary
