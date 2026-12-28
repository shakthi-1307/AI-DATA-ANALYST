"""Checks that the Groq key works. Run: python -m scripts.test_llm"""

from agent.llm import llm

if __name__ == "__main__":
    response = llm.invoke("You are an AI data analyst. Explain what revenue means in e-commerce.")
    print("\nLLM Response:")
    print(response.content)
