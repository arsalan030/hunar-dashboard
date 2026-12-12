"""Query context shared by every dashboard endpoint: period + institute filter."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta


@dataclass(frozen=True)
class Q:
    df: date
    dt: date
    cids: tuple[int, ...] | None = None  # None = all companies (institutes + head office)

    def __post_init__(self):
        if self.df > self.dt:
            raise ValueError("date_from must be on or before date_to")

    @property
    def days(self) -> int:
        return (self.dt - self.df).days + 1

    @property
    def months(self) -> int:
        return max(1, (self.dt.year - self.df.year) * 12 + self.dt.month - self.df.month + 1)

    def previous(self) -> "Q":
        """The period of the same length that ends the day before this one starts.

        Whole calendar months map to the same number of whole months before."""
        first_of_month = self.df.day == 1 and (self.dt + timedelta(days=1)).day == 1
        if first_of_month:
            m = self.months
            y, mo = self.df.year, self.df.month - m
            while mo < 1:
                mo += 12
                y -= 1
            return Q(date(y, mo, 1), self.df - timedelta(days=1), self.cids)
        return Q(self.df - timedelta(days=self.days), self.df - timedelta(days=1), self.cids)

    def key(self) -> tuple:
        return (self.df.isoformat(), self.dt.isoformat(), self.cids)

    def as_dict(self) -> dict:
        return {"date_from": self.df.isoformat(), "date_to": self.dt.isoformat(),
                "company_ids": list(self.cids) if self.cids else None}
