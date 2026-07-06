from __future__ import annotations

import re
from dataclasses import dataclass


SENSITIVE_PATTERNS = [
    re.compile(pattern, re.IGNORECASE)
    for pattern in [
        r"\b(?:otp|2fa|password|passcode|verification code)\b",
        r"\b\d{4,8}\b.*(?:کد|رمز|otp|تایید|ورود)",
        r"(?:رمز|پسورد|کلمه عبور|کد تایید|کد ورود|اطلاعات کارت)",
        r"(?:تهدید|خودکشی|اورژانس|فوری|شکایت|دادگاه|وکیل|پزشک|بیماری)",
        r"(?:شماره کارت|cvv|حساب بانکی|انتقال وجه|پرداخت)",
    ]
]


@dataclass(frozen=True)
class PolicyResult:
    allowed: bool
    status: str
    reason: str | None = None


def evaluate_message(text: str) -> PolicyResult:
    normalized = text.strip()
    if not normalized:
        return PolicyResult(False, "ignored", "empty_message")
    for pattern in SENSITIVE_PATTERNS:
        if pattern.search(normalized):
            return PolicyResult(False, "need_human", "NEED_HUMAN")
    return PolicyResult(True, "accepted")
