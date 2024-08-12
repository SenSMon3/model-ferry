"""Try a structured response on a model with JSON mode enabled."""

import json

import httpx


def main() -> None:
    ticket = {"title": "Duplicate charge", "body": "Our invoice was charged twice this morning."}
    prompt = (
        "Return a JSON object with keys category, priority, reason and evidence. "
        "Pick category BILLING, ACCESS, BUG or OTHER. Pick priority LOW, NORMAL, HIGH or URGENT. "
        "Give a short reason and copy a literal phrase from the ticket body as evidence."
    )
    payload = {
        "model": "local-chat",
        "messages": [
            {"role": "system", "content": prompt},
            {"role": "user", "content": json.dumps(ticket)},
        ],
        "response_format": {"type": "json_object"},
        "stream": False,
    }
    with httpx.Client(base_url="http://127.0.0.1:8311/v1/", timeout=250, trust_env=False) as client:
        reply = client.post("chat/completions", json=payload)
        reply.raise_for_status()
        content = reply.json()["choices"][0]["message"]["content"]
        result = json.loads(content)
        if not result.get("evidence") or result["evidence"] not in ticket["body"]:
            raise ValueError("The evidence must quote the ticket body")
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
