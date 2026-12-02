"""Verify the running REST API and optionally the web app."""

import argparse
import json
import os
import sys
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import UUID


def access_token() -> str | None:
    return os.environ.get("PASSAGE_ACCESS_TOKEN") or os.environ.get("PASSAGE_APP_SECRET")


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


class ApiClient:
    def __init__(self, base_url: str, origin: str | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.origin = origin.rstrip("/") if origin else None

    def request(
        self,
        path: str,
        body: bytes | None = None,
        *,
        mime: str = "application/json",
        expected: int | tuple[int, ...] = 200,
    ) -> bytes:
        request = Request(
            self.base_url + path,
            data=body,
            headers={"Accept": "*/*", "Content-Type": mime},
        )
        if token := access_token():
            request.add_unredirected_header("Authorization", f"Bearer {token}")
        if self.origin:
            request.add_header("Origin", self.origin)
        allowed = (expected,) if isinstance(expected, int) else expected
        try:
            response = urlopen(request, timeout=15)
        except HTTPError as error:
            response = error
        with response:
            require(
                response.status in allowed,
                f"{path} returned HTTP {response.status}, expected {allowed}.",
            )
            if self.origin:
                require(
                    response.headers.get("Access-Control-Allow-Origin") == self.origin,
                    "The API does not allow the expected browser origin.",
                )
            return response.read()

    def json(
        self,
        path: str,
        payload: dict | None = None,
        *,
        expected: int | tuple[int, ...] = 200,
    ) -> dict:
        body = json.dumps(payload).encode() if payload is not None else None
        return json.loads(self.request(path, body, expected=expected))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    parser.add_argument("--web")
    parser.add_argument("--project", type=UUID, help="Read an existing project.")
    parser.add_argument("--denied", action="store_true", help="Expect project access to be denied.")
    args = parser.parse_args()
    if args.denied and not args.project:
        parser.error("--denied requires --project")
    api = ApiClient(args.api, args.web)

    require(api.json("/healthz")["status"] == "ok", "Liveness check failed.")
    require(api.json("/readyz")["status"] == "ready", "Readiness check failed.")
    if args.denied:
        error = api.json(f"/api/v1/projects/{args.project}", expected=(403, 404))
        require("code" in error and "name" not in error, "Access error exposed project metadata.")
        return
    if args.project:
        project_id = str(args.project)
        project = api.json(f"/api/v1/projects/{project_id}")
        require(project["project_id"] == project_id, "The API returned a different project.")
    else:
        project = api.json("/api/v1/projects", {"name": "Smoke project"}, expected=201)
        project_id = project["project_id"]
        require(api.json(f"/api/v1/projects/{project_id}") == project, "Project read differs.")
    if args.web:
        with urlopen(args.web, timeout=15) as response:
            require(
                response.status == 200 and b"Project overview" in response.read(),
                "The frontend did not render the project overview.",
            )
    print(f"REST smoke passed for {project_id}.", file=sys.stderr)
    print(project_id)


if __name__ == "__main__":
    main()
