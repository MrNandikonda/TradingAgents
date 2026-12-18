"""The bundled sample companies. All three are fictional."""

from __future__ import annotations

from typing import Dict

from counterthesis.engine.demo_data import halden, northwind, orrery
from counterthesis.engine.demo_data.model import BEARISH, BULLISH, NEUTRAL, Company, Stance

COMPANIES: Dict[str, Company] = {
    company.ticker: company for company in (northwind.COMPANY, halden.COMPANY, orrery.COMPANY)
}

__all__ = ["BEARISH", "BULLISH", "COMPANIES", "NEUTRAL", "Company", "Stance"]
