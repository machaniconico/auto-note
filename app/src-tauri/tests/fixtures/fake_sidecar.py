"""Small NDJSON peer for the Rust IPC tests."""

import json
import os
from pathlib import Path
import sys


def send(**fields):
    print(json.dumps({"jsonrpc": "2.0", **fields}, ensure_ascii=False), flush=True)


def main():
    mode = sys.argv[1]
    audit = Path(sys.argv[2]) if len(sys.argv) > 2 else None

    def record(entry):
        if audit:
            with audit.open("a", encoding="utf-8") as stream:
                stream.write(f"{entry}\n")

    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    record("start")
    if mode == "die":
        return 1

    first = None
    for line in sys.stdin:
        request = json.loads(line)
        if request.get("id") is None:
            if request.get("error"):
                record(f"error:{request['error']['code']}")
            continue

        method = request["method"]
        request_id = request["id"]
        record(method)
        if method == "system.hello":
            send(
                id=request_id,
                result={
                    "protocolVersion": 2 if mode == "incompatible" else 1,
                    "appVersion": "test",
                    "pid": os.getpid(),
                    "projectDir": str(Path.cwd()),
                },
            )
        elif method == "system.ping":
            if mode != "ping-silent":
                send(id=request_id, result={"ok": True})
        elif method == "system.shutdown":
            send(id=request_id, result={"ok": True})
            if mode != "hang-on-shutdown":
                return 0
        elif method == "test.echo":
            if mode == "reorder" and first is None:
                first = request
            else:
                send(id=request_id, result=request["params"])
                if first is not None:
                    send(id=first["id"], result=first["params"])
                    first = None
        elif method == "test.invalidResponse":
            fields = [rf'"id":{request_id}', r'"result":{"id":0,"text":"\ud800"}']
            if request["params"].get("idLast"):
                fields.reverse()
            print('{"jsonrpc":"2.0",' + ",".join(fields) + "}", flush=True)
        elif method == "test.pythonEnvironment":
            send(id=request_id, result={key: os.environ.get(key)
                                        for key in ("PYTHONUTF8", "PYTHONIOENCODING")})
        elif method == "test.job":
            job_id = request["params"]["jobId"]
            send(id=request_id, result={"jobId": job_id})
            if request["params"].get("finish"):
                send(method="job.done", params={
                    "jobId": job_id, "state": "done", "result": 42, "error": None,
                })
        elif method == "test.exit":
            return 1
        elif method == "test.notify":
            send(method="job.progress", params={"jobId": "demo", "step": 1, "message": "開始"})
            send(id=request_id, result=None)
        elif method == "test.parse":
            print("{malformed", flush=True)
            send(id=request_id, result=None)
    return 0


if __name__ == "__main__":
    sys.exit(main())
