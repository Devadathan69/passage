"""Verify the running Phase 0 REST API and, optionally, the web app."""

import argparse
import json
import os
import sys
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    parser.add_argument("--web")
    args = parser.parse_args()
    api = args.api.rstrip("/")
    origin = args.web.rstrip("/") if args.web else None
    token = os.environ.get("PASSAGE_APP_SECRET")
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if origin:
        headers["Origin"] = origin

    def request(path: str, payload: dict | None = None, expected: int = 200) -> dict:
        data = json.dumps(payload).encode() if payload is not None else None
        req = Request(api + path, data=data, headers=headers)
        try:
            response = urlopen(req, timeout=10)
        except HTTPError as error:
            response = error
        with response:
            if response.status != expected:
                raise RuntimeError(f"{path} returned HTTP {response.status}, expected {expected}")
            if origin and response.headers.get("Access-Control-Allow-Origin") != origin:
                raise RuntimeError("The API does not allow the expected browser origin.")
            return json.load(response)

    assert request("/healthz")["status"] == "ok"
    assert request("/readyz")["status"] == "ready"
    project = request("/api/v1/projects", {"name": "Phase 0 smoke project"}, expected=201)
    project_id = project["project_id"]
    path = f"/api/v1/projects/{project_id}"
    assert request(path) == project
    assert request(path + "/geometry", expected=501)["code"] == "NOT_IMPLEMENTED"
    if origin:
        with urlopen(origin, timeout=10) as response:
            assert response.status == 200 and b"Project overview" in response.read()
    print(f"REST smoke passed for {project_id}.", file=sys.stderr)
    print(project_id)


if __name__ == "__main__":
    main()
