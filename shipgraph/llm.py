"""Ask a local model, through Ollama, for one repair per case.

Every reply is kept as it came in build/llm_replies.jsonl. A reply that does not follow the format, or
names a repair that is not on the list, counts as "invalid_format"; it is never repaired or asked again.
A run that was cut off goes on where it stopped: a kept reply is used again only if the model, the
settings and the whole prompt are the same.
"""

import argparse
import hashlib
import json
import os
import re
import time
import urllib.request
from pathlib import Path

from shipgraph.cases import write_choices

URL = "http://localhost:11434"
MODEL = "qwen2.5:7b"
# Two threads, so that a PC with four cores stays cool and usable
SETTINGS = {"temperature": 0, "seed": 1, "num_ctx": 2048, "num_thread": 2}
SYSTEM = (
    "You repair a graph of ship-tracking (AIS) data from Danish waters. You get one problem, the facts "
    "that are known, and a list of possible repairs. Choose the one repair that is most likely right. "
    'Answer with JSON only: {"choice": "<letter>", "reason": "<one short sentence>"}'
)
INVALID = "invalid_format"


def prompt(case):
    letters = [f"{chr(65 + i)}. {o['text']}" for i, o in enumerate(case["options"])]
    facts = [f"- {f}" for f in case["facts"]]
    return "\n".join(["Problem: " + case["question"], "", "Facts:", *facts, "", "Possible repairs:", *letters])


def parse(reply, case):
    """The id of the chosen repair, or INVALID."""
    match = re.search(r"\{.*\}", reply, re.DOTALL)
    try:
        letter = json.loads(match.group())["choice"].strip().rstrip(".").upper()
        index = ord(letter) - 65
        return case["options"][index]["id"] if index >= 0 else INVALID
    except (AttributeError, KeyError, TypeError, IndexError, ValueError):
        return INVALID


def call(url, path, body=None):
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url + path, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=900) as r:
        return json.load(r)


def kept_replies(path):
    """Replies of an earlier run, by the fingerprint of what was asked. A half-written last line is skipped."""
    kept = {}
    for line in path.read_text(encoding="utf-8").splitlines() if path.exists() else []:
        try:
            reply = json.loads(line)
            kept[reply["asked"]] = reply
        except (ValueError, KeyError):
            continue
    return kept


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--build", type=Path, default=Path("build"))
    ap.add_argument("--results", type=Path, default=Path("results"))
    ap.add_argument("--model", default=MODEL)
    ap.add_argument("--url", default=URL)
    args = ap.parse_args()
    cases = json.loads((args.build / "cases.json").read_text(encoding="utf-8"))
    installed = {m["name"]: m["digest"] for m in call(args.url, "/api/tags")["models"]}
    if args.model not in installed:
        raise SystemExit(f"{args.model} is not installed; run: ollama pull {args.model}")
    path = args.build / "llm_replies.jsonl"
    kept, rows = kept_replies(path), []
    with open(path, "a", encoding="utf-8") as f:
        f.write("\n")  # ends a half-written line
        for n, case in enumerate(cases, start=1):
            messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt(case)}]
            body = {"model": args.model, "messages": messages, "stream": False, "options": SETTINGS}
            asked = hashlib.sha256((installed[args.model] + json.dumps(body)).encode()).hexdigest()
            if asked not in kept:
                start = time.perf_counter()
                reply = call(args.url, "/api/chat", body)["message"]["content"]
                seconds = round(time.perf_counter() - start, 1)
                kept[asked] = {"case_id": case["case_id"], "asked": asked, "seconds": seconds, "reply": reply}
                f.write(json.dumps(kept[asked]) + "\n")
                f.flush()
                os.fsync(f.fileno())  # on the disk now, so a power cut cannot take it
                # The choice is not printed, so the person who still has to answer does not see it
                print(f"{n} of {len(cases)}: {seconds} s", flush=True)
            rows.append((case["case_id"], parse(kept[asked]["reply"], case), kept[asked]["seconds"]))
    write_choices(args.results / "choices_llm.csv", rows)
    about = {"model": args.model, "digest": installed[args.model], "ollama": call(args.url, "/api/version")["version"]}
    about |= {"settings": SETTINGS, "system_prompt": SYSTEM, "example_prompt": "see prompt() in shipgraph/llm.py"}
    (args.results / "llm_model.json").write_text(json.dumps(about, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
