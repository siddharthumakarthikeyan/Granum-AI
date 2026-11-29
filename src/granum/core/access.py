"""Request-local project boundaries, also inherited by in-process background jobs.

Ordinary SDK calls have no policy. The authenticated service installs one for each
request so indirect object loads cannot escape a restricted account's projects.
This is an API boundary, not an operating-system sandbox for trusted Python code.
"""
from __future__ import annotations

import json
import os
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any

from granum.core.url import Url, real_local_path
from granum.errors import GranumError


class ProjectAccessError(GranumError):
    """An account requested data outside its project grants."""


@dataclass
class ProjectPolicy:
    root: Url
    projects: frozenset[str]
    touched: set[str] = field(default_factory=set)
    _verified_links: set[str] = field(default_factory=set, repr=False)

    def project(self, name: str, *, record: bool = True) -> None:
        if name not in self.projects:
            raise ProjectAccessError("This project is not available to this account.")
        if record:
            self.touched.add(name)

    def object(self, url: Url, payload: dict[str, Any] | None = None, *, record: bool = True) -> None:
        # Compare canonical paths, including symlink resolution, never name prefixes.
        def canonical(value: Url) -> str:
            return (real_local_path(value.path) if value.scheme == "file" else value.resolved).rstrip("/")

        resolved = canonical(url)
        allowed = False
        for project in self.projects:
            base = canonical(self.root / "projects" / project)
            # A symlink replacing a project directory must not authorize a different one.
            expected = canonical(self.root) + "/projects/" + project
            if os.name == "nt" and self.root.scheme == "file":
                expected = expected.casefold()
            if base == expected and (resolved == base or resolved.startswith(base + "/")):
                if record:
                    self.touched.add(project)
                allowed = True
                break
        if not allowed:
            raise ProjectAccessError("This dataset or run is not available to this account.")
        # Iterative traversal also handles long revision histories without a
        # Python recursion limit. Cache only fully checked, immutable data links.
        pending = [(resolved, payload, frozenset())] if payload else []
        while pending:
            current, body, ancestors = pending.pop()
            if body is None:
                self._verified_links.add(current)
                continue
            if current != resolved and current in self._verified_links:
                continue
            name = body.get("project_name")
            if name:
                self.project(name, record=record)
            # Reject foreign data links before an allowed object's metadata is served.
            links = list(body.get("parents", []))
            foreign = body.get("foreign_table_url")
            if foreign:
                links.append(foreign)
            ancestors = ancestors | {current}
            pending.append((current, None, ancestors))
            for reference in links:
                linked = Url(reference)
                self.object(linked, record=record)
                key = canonical(linked)
                if key in ancestors:
                    raise ProjectAccessError("This object has cyclic data links and cannot be authorized.")
                if key in self._verified_links:
                    continue
                target = linked / "object.granum.json"
                self.object(target, record=record)
                try:
                    linked_payload = json.loads(target.read_text())
                    if not isinstance(linked_payload, dict):
                        raise ValueError("Invalid linked metadata")
                except (OSError, ValueError) as exc:
                    raise ProjectAccessError("A linked dataset could not be authorized. Ask the workspace administrator to repair its lineage.") from exc
                pending.append((key, linked_payload, ancestors))


project_policy: ContextVar[ProjectPolicy | None] = ContextVar("granum_project_policy", default=None)


def check_project(name: str) -> None:
    policy = project_policy.get()
    if policy is not None:
        policy.project(name)


def check_object(url: Url, payload: dict[str, Any] | None = None) -> None:
    policy = project_policy.get()
    if policy is not None:
        policy.object(url, payload)
