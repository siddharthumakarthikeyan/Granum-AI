"""A request-scoped view of one shared index; scans always retain the complete index."""
from __future__ import annotations

from dataclasses import replace

from granum.core.access import ProjectAccessError, project_policy
from granum.core.index import Index, IndexEntry, ScanStats
from granum.core.url import Url


class ScopedIndex(Index):
    def __init__(self, original: Index) -> None:
        self.original = original

    def _visible(self, entry: IndexEntry) -> bool:
        policy = project_policy.get()
        if policy is None:
            return True
        try:
            policy.object(entry.url, entry.payload, record=False)
            return True
        except ProjectAccessError:
            return False

    @property
    def roots(self) -> list[Url]:
        policy = project_policy.get()
        if policy is None:
            return self.original.roots
        return [policy.root / "projects" / name for name in sorted(policy.projects)]

    @property
    def stats(self) -> ScanStats:
        if project_policy.get() is None:
            return self.original.stats
        # No other project's counts, filesystem failures or scan activity in the summary.
        return replace(ScanStats(), objects_found=len(self.entries()))

    def entries(self) -> list[IndexEntry]:
        return [entry for entry in self.original.entries() if self._visible(entry)]

    def get(self, url: Url | str) -> IndexEntry | None:
        entry = self.original.get(url)
        return entry if entry is not None and self._visible(entry) else None

    def refresh(self, *, force: bool = False) -> ScanStats:
        # A restricted request may publish a new version, but must not prune other
        # projects out of the shared index when it asks for a refresh afterward.
        token = project_policy.set(None)
        try:
            self.original.refresh(force=force)
        finally:
            project_policy.reset(token)
        return self.stats

    def lineage_edges(self, project_name: str | None = None) -> list[dict[str, str]]:
        visible = {str(entry.url) for entry in self.entries()}
        return [edge for edge in super().lineage_edges(project_name) if edge["from"] in visible]
