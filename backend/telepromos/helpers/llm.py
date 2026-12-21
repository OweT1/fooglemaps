import json


def parse_json_object(text: str | None) -> dict:
    if not text or not text.strip():
        raise ValueError("Empty LLM response")

    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = stripped.strip("`")
        if stripped[:4].lower() == "json":
            stripped = stripped[4:].lstrip("\n")

    try:
        data = json.loads(stripped)
    except json.JSONDecodeError:
        start, end = stripped.find("{"), stripped.rfind("}")
        if start == -1 or end <= start:
            raise ValueError(f"Unparseable LLM response: {stripped[:150]!r}")
        try:
            data = json.loads(stripped[start : end + 1])
        except json.JSONDecodeError as e:
            raise ValueError(f"Unparseable LLM response: {stripped[:150]!r}") from e

    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object, got {type(data).__name__}")
    return data
