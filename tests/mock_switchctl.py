"""Respond to switchctl API calls using the current test's script."""

import json
import os
from pathlib import Path
import sys


def main():
    argv = sys.argv[1:]
    raw_request = sys.stdin.read()
    directory = Path(__file__).parent
    password = (directory / "password.txt").read_text(encoding="utf-8")
    assert os.environ.get("SWITCHCTL_PASSWORD") == password
    assert json.dumps(password) not in raw_request
    assert password not in argv
    assert argv[0] == "api"
    operation = argv[1]
    assert ("--apply" in argv[2:]) == (operation == "apply")
    assert ("--input" in argv[2:]) == (operation in ("plan", "apply"))

    log = directory / "calls.jsonl"
    index = len(log.read_text(encoding="utf-8").splitlines()) if log.exists() else 0
    with log.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({"argv": argv, "request": json.loads(raw_request) if raw_request else None}) + "\n")

    responses = json.loads((directory / "responses.json").read_text(encoding="utf-8"))
    response = responses[index]
    assert operation == response["operation"]
    if "stderr" in response:
        print(response["stderr"], file=sys.stderr)
    print(json.dumps(response["envelope"]))
    return response["rc"]


if __name__ == "__main__":
    sys.exit(main())
