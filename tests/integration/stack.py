"""Look inside the running stack: call internal services, publish messages, query databases.

Services, Kafka and Postgres are not reachable from the host, so everything goes through
`docker compose exec`.
"""

import json
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from uuid import uuid4

ROOT = Path(__file__).parents[2]
COMPOSE = ["docker", "compose", "--env-file", ".env", "-f", "infra/compose/docker-compose.yml"]

# These run inside the payments container, which has httpx, aiokafka and the right network.
REQUEST = """
import json, sys, httpx
answer = httpx.request(**json.loads(sys.argv[1]), timeout=10)
print(json.dumps({"status": answer.status_code, "text": answer.text}))
"""
PUBLISH = """
import asyncio, json, os, sys
from aiokafka import AIOKafkaProducer

async def main():
    topic, key, *messages = json.loads(sys.argv[1])
    producer = AIOKafkaProducer(bootstrap_servers=os.environ["KAFKA_BOOTSTRAP"])
    await producer.start()
    for message in messages:
        await producer.send_and_wait(topic, json.dumps(message).encode(), key=key.encode())
    await producer.stop()

asyncio.run(main())
"""


def compose(*arguments: str) -> str:
    result = subprocess.run(
        [*COMPOSE, *arguments],
        cwd=ROOT,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


def request(
    service: str, method: str, path: str, body: Any = None, headers: dict[str, str] | None = None
) -> Any:
    """Call a service directly, also its internal endpoints. Returns the JSON of the answer."""
    call = {
        "method": method,
        "url": f"http://{service}:8000{path}",
        "json": body,
        "headers": headers or {},
    }
    python = ["exec", "-T", "payments", "python", "-c"]
    answer = json.loads(compose(*python, REQUEST, json.dumps(call)))
    assert answer["status"] < 400, f"{method} {path}: {answer}"
    return json.loads(answer["text"]) if answer["text"] else None


def message(type: str, payload: dict[str, Any]) -> dict[str, Any]:
    return {"message_id": str(uuid4()), "type": type, "payload": payload}


def publish(topic: str, key: str, *messages: dict[str, Any]) -> None:
    arguments = json.dumps([topic, key, *messages])
    compose("exec", "-T", "payments", "python", "-c", PUBLISH, arguments)


def query(database: str, sql: str) -> list[str]:
    """Rows of a query, each as text."""
    psql = ["exec", "-T", "postgres", "psql", "-U", "postgres", "-d", database, "-Atc", sql]
    return compose(*psql).splitlines()


def wait_until(check: Callable[[], bool], what: str, seconds: float = 60) -> None:
    deadline = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < deadline, f"waited {seconds:.0f} s for: {what}"
        time.sleep(0.5)
