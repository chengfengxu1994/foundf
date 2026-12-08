"""Exercise the running demo API and dashboard through real HTTP requests."""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request


def get(url: str) -> tuple[int, bytes]:
    try:
        with urllib.request.urlopen(url, timeout=3) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()
    except urllib.error.URLError as exc:
        return 0, str(exc.reason).encode("utf-8", errors="replace")
    except (ConnectionError, TimeoutError) as exc:
        return 0, str(exc).encode("utf-8", errors="replace")


def main() -> int:
    base = os.getenv("FOUNDF_SMOKE_URL", "http://127.0.0.1:18000")
    for attempt in range(60):
        code, _ = get(f"{base}/api/status")
        if code == 200:
            break
        if attempt == 59:
            raise RuntimeError("API did not become ready")
        time.sleep(0.5)
    status_code, status_body = get(f"{base}/api/status")
    demo_code, demo_body = get(f"{base}/api/demo")
    page_code, page_body = get(f"{base}/demo")
    status = json.loads(status_body)
    demo = json.loads(demo_body)
    page = page_body.decode("utf-8")
    checks = {
        "status_http_200": status_code == 200,
        "demo_http_200": demo_code == 200,
        "dashboard_http_200": page_code == 200,
        "synthetic_dataset": demo.get("dataset", {}).get("synthetic") is True,
        "walk_forward_has_windows": bool(demo.get("walk_forward", {}).get("windows")),
        "research_only": demo.get("research_only") is True,
        "automatic_trade_disabled": demo.get("automatic_trade_allowed") is False,
        "dashboard_rendered": "Synthetic research demo" in page,
    }
    print(json.dumps({
        "status": "PASS" if all(checks.values()) else "FAIL",
        "version": status.get("version"),
        "windows": len(demo.get("walk_forward", {}).get("windows", [])),
        "checks": checks,
    }, indent=2))
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
