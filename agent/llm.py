import os

from dotenv import load_dotenv
from langchain_groq import ChatGroq

load_dotenv()

MODEL = os.getenv("GROQ_MODEL") or "openai/gpt-oss-120b"

# These models think before they answer. Thinking less makes answers faster and
# uses less of the per-minute limit of a free Groq account.
OPTIONS = (
    {"reasoning_effort": os.getenv("GROQ_REASONING") or "low"}
    if MODEL.startswith("openai/gpt-oss")
    else {}
)

llm = ChatGroq(
    model=MODEL,
    temperature=0,
    # The app must start without a key, so that it can explain what is missing
    api_key=os.getenv("GROQ_API_KEY") or "missing",
    timeout=60,
    max_retries=2,
    **OPTIONS,
)
