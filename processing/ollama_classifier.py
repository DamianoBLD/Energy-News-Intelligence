
import json

import httpx


OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL_NAME = "qwen3:4b-instruct"

CATEGORIES = [
    "CRUDE_OIL",
    "NATURAL_GAS",
    "LNG",
    "ELECTRICITY",
    "COAL",
    "REFINED_PRODUCTS",
    "RENEWABLES",
    "MULTIPLE",
    "UNKNOWN",
]


def classify_article(title, summary=None):
    """Classify an energy news article using local Ollama inference."""

    prompt = f"""
You are an expert energy market news classifier.

Classify the article into exactly one category:
{", ".join(CATEGORIES)}

Rules:
- LNG refers specifically to liquefied natural gas.
- MULTIPLE means two or more commodity categories are equally central.
- UNKNOWN means there is insufficient information.
- Never invent information.

Article title:
{title}

Article summary:
{summary or "Not available"}
"""

    payload = {
        "model": MODEL_NAME,
        "messages": [
            {
                "role": "user",
                "content": prompt,
            }
        ],
        "format": {
            "type": "object",
            "properties": {
                "commodity": {
                    "type": "string",
                    "enum": CATEGORIES,
                },
                "reason": {
                    "type": "string",
                },
            },
            "required": ["commodity", "reason"],
        },
        "stream": False,
        "think": False,
        "options": {
            "temperature": 0,
        },
    }

    response = httpx.post(
        OLLAMA_URL,
        json=payload,
        timeout=120.0,
    )

    response.raise_for_status()

    result = response.json()
    content = result["message"]["content"]

    classification = json.loads(content)

    if classification["commodity"] not in CATEGORIES:
        raise ValueError("Invalid commodity category")

    return {
        "commodity": classification["commodity"],
        "reason": classification["reason"],
        "model": MODEL_NAME,
    }


if __name__ == "__main__":
    test_article = {
        "title": (
            "Russia Ramps Up Arctic LNG Shipments "
            "to Asia Ahead of EU Ban"
        ),
        "summary": (
            "Russia is increasing shipments of liquefied "
            "natural gas from Arctic projects to Asian markets."
        ),
    }

    result = classify_article(
        test_article["title"],
        test_article["summary"],
    )

    print(json.dumps(result, indent=4))
