"""Turns failures of the AI service into messages a user can act on."""

import groq
from langgraph.errors import GraphRecursionError


class AIProblem(Exception):
    def __init__(self, message: str, status: int = 503):
        super().__init__(message)
        self.status = status


def explain(error: Exception) -> AIProblem:
    if isinstance(error, AIProblem):
        return error
    if isinstance(error, GraphRecursionError):
        return AIProblem(
            "This question needed too many steps. Split it into smaller questions.", 422
        )
    if isinstance(error, groq.AuthenticationError):
        return AIProblem("The AI service rejected the API key. Check GROQ_API_KEY in .env.")
    if isinstance(error, groq.RateLimitError):
        return AIProblem("The AI service is busy. Wait a minute, then ask again.")
    if isinstance(error, groq.APIStatusError) and error.status_code == 413:
        return AIProblem("This was too much data for the AI service. Ask for fewer rows.")
    if isinstance(error, groq.NotFoundError):
        return AIProblem("The AI model was not found. Check GROQ_MODEL in .env.")
    if isinstance(error, groq.APIConnectionError):
        return AIProblem("The AI service could not be reached. Check the internet connection.")
    return AIProblem("The question could not be answered. Try asking it in another way.", 502)


def can_retry(error: Exception) -> bool:
    """Groq sometimes returns a badly formed tool call. A second try usually works."""
    return isinstance(error, groq.BadRequestError) and "failed_generation" in str(error)
