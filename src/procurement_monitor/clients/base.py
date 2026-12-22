from __future__ import annotations

from abc import ABC, abstractmethod

from src.procurement_monitor.models import Tender


class TenderClient(ABC):
    source_name: str

    @abstractmethod
    def search(self, keyword: str) -> list[Tender]:
        raise NotImplementedError
