#!/usr/bin/env python3
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Final

TESTS_DIR: Final = Path(__file__).resolve().parent
COMPOSE_FILE: Final = "docker-compose.test.yml"
TEST_SERVICES: Final = ("auth-tests", "catalog-tests", "recommendation-tests")


def run(command: list[str], *, check: bool = True) -> int:
    result = subprocess.run(command, cwd=TESTS_DIR, check=False)
    if check and result.returncode != 0:
        raise subprocess.CalledProcessError(result.returncode, command)
    return result.returncode


def compose(*arguments: str, check: bool = True) -> int:
    return run(["docker", "compose", "-f", COMPOSE_FILE, *arguments], check=check)


def main() -> int:
    started = time.perf_counter()
    failed_services: list[str] = []
    return_code = 0

    try:
        compose("build", *TEST_SERVICES)
        compose("up", "-d", "--wait", "--wait-timeout", "90", "postgres-test", "rabbitmq-test")

        for service in TEST_SERVICES:
            if compose("run", "--rm", "--no-deps", service, check=False) != 0:
                failed_services.append(service)
    except (OSError, subprocess.CalledProcessError) as error:
        print(f"Test environment failed: {error}", file=sys.stderr)
        return_code = 1
    else:
        return_code = int(bool(failed_services))
        if failed_services:
            print(f"Failed test services: {', '.join(failed_services)}", file=sys.stderr)
    finally:
        if compose("down", "--remove-orphans", check=False) != 0:
            print("Failed to clean up the test environment", file=sys.stderr)
            return_code = 1
        elapsed = time.perf_counter() - started
        print(f"Backend test run completed in {elapsed:.2f}s")

    return return_code


if __name__ == "__main__":
    os.environ.setdefault("COMPOSE_PROGRESS", "plain")
    raise SystemExit(main())
