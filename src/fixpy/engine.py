"""Shared traceback analysis pipeline and machine-readable result format."""

from __future__ import annotations

from .analyzers import analyze
from .models import Analysis, ParsedTraceback
from .parser import TracebackParser

_parser = TracebackParser()


def analyze_traceback(text: str) -> tuple[ParsedTraceback, Analysis] | None:
    """Parse and analyze traceback text, returning None when it is unrecognized."""
    parsed = _parser.parse(text)
    if parsed is None:
        return None
    return parsed, analyze(parsed)


def analysis_to_dict(
    parsed: ParsedTraceback, analysis: Analysis
) -> dict[str, object]:
    """Serialize analysis using the established CLI JSON response contract."""
    frame = parsed.frames[-1] if parsed.frames else None
    return {
        "exception_type": analysis.exception_type,
        "cause": analysis.cause,
        "explanation": analysis.explanation,
        "fix": analysis.fix,
        "code_example": analysis.code_example,
        "confidence": analysis.confidence,
        "pip_install_hint": analysis.pip_install_hint,
        "is_beginner_mistake": analysis.is_beginner_mistake,
        "nearby_names": analysis.nearby_names,
        "smart_suggestions": analysis.smart_suggestions,
        "location": (
            {
                "file": frame.file,
                "line": frame.line_number,
                "function": frame.function_name,
                "source_snippet": frame.source_snippet,
            }
            if frame
            else None
        ),
    }
