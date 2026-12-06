from dataclasses import dataclass
from typing import Any


@dataclass
class Finding:
    file: str
    loan_id: str
    check_id: str
    severity: str
    citation: str
    message: str
    computed: Any = None
    stated: Any = None
    earliest_allowed: Any = None
