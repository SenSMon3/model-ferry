"""Send either a JSON request or a streamed request to a local Model Ferry instance."""

import argparse
import json

import httpx


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("prompt", nargs="?", default="Give one reason to use streaming.")
    parser.add_argument("--stream", action="store_true")
    args = parser.parse_args()
    body = {
        "model": "local-chat",
        "messages": [{"role": "user", "content": args.prompt}],
        "stream": args.stream,
    }
    with httpx.Client(base_url="http://127.0.0.1:8311/v1/", timeout=300, trust_env=False) as client:
        with client.stream("POST", "chat/completions", json=body) as response:
            print("Request ID", response.headers["x-request-id"])
            if not response.is_success:
                raise SystemExit(response.read().decode())
            if not args.stream:
                response.read()
                print(response.json()["choices"][0]["message"]["content"])
                return
            for line in response.iter_lines():
                if not line.startswith("data: "):
                    continue
                data = line[6:]
                if data == "[DONE]":
                    print()
                    return
                frame = json.loads(data)
                if "error" in frame:
                    raise SystemExit("\nInterrupted: " + frame["error"]["code"])
                for choice in frame["choices"]:
                    print(choice["delta"].get("content") or "", end="", flush=True)
            raise SystemExit("\nStream ended without [DONE]")


if __name__ == "__main__":
    main()
