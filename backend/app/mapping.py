"""Loads config/mapping.yaml and classifies accounts into dashboard buckets."""
from __future__ import annotations

from pathlib import Path

import yaml


class Mapping:
    def __init__(self, data: dict):
        self.data = data

    @classmethod
    def load(cls, path: Path) -> "Mapping":
        return cls(yaml.safe_load(path.read_text()) or {})

    @staticmethod
    def _match(buckets: list[dict], code: str, account_type: str | None) -> dict | None:
        code = code or ""
        best, best_len = None, -1
        for b in buckets:
            for p in b.get("prefixes") or []:
                if code.startswith(str(p)) and len(str(p)) > best_len:
                    best, best_len = b, len(str(p))
        if best:
            return best
        for b in buckets:
            if account_type and account_type in (b.get("account_types") or []):
                return b
        return None

    def income_bucket(self, code: str) -> str | None:
        b = self._match(self.data["income_sources"], code, None)
        return b["name"] if b else None

    def expense_bucket(self, code: str) -> str | None:
        b = self._match(self.data["expense_categories"], code, None)
        return b["name"] if b else None

    def balance_line(self, side: str, code: str, account_type: str) -> dict | None:
        return self._match(self.data["balance_sheet"][side], code, account_type)

    @property
    def income_names(self) -> list[str]:
        return [b["name"] for b in self.data["income_sources"]]

    @property
    def expense_names(self) -> list[str]:
        return [b["name"] for b in self.data["expense_categories"]]

    @property
    def salary_categories(self) -> set[str]:
        return {b["name"] for b in self.data["expense_categories"] if b.get("salary")}

    def donor_category(self, tags: list[str], is_company: bool) -> str:
        d = self.data["donors"]
        low = {t.lower() for t in tags}
        for c in d["categories"]:
            if low & {t.lower() for t in c.get("tags", [])}:
                return c["name"]
        return d["untagged_company"] if is_company else d["untagged_individual"]

    @property
    def donor_category_names(self) -> list[str]:
        return [c["name"] for c in self.data["donors"]["categories"]]
