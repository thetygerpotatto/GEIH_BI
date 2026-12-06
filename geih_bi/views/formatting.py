"""Formato numérico en español (coma decimal, punto de miles)."""
from __future__ import annotations


def _es(number: str) -> str:
    return number.replace(",", "_").replace(".", ",").replace("_", ".")


def fmt_pct(value: float | None, decimals: int = 1) -> str:
    return "—" if value is None else f"{_es(f'{value:,.{decimals}f}')} %"


def fmt_pp(value: float | None) -> str | None:
    """Variación en puntos porcentuales con signo, o None si no aplica.

    El signo negativo es el guion ASCII: ``st.metric`` decide la flecha y el color de la variación
    según si el texto empieza por "-"; con el signo menos tipográfico (U+2212) una caída se mostraba
    como aumento (defecto D-05)."""
    return None if value is None else f"{'+' if value >= 0 else '-'}{_es(f'{abs(value):,.1f}')} p.p."


def fmt_thousands(people: float | None) -> str:
    """Personas expresadas en miles: 23456789 -> '23.456,8 mil'."""
    return "—" if people is None else f"{_es(f'{people / 1000:,.1f}')} mil"


def fmt_int(value: int) -> str:
    return _es(f"{value:,}")


def fmt_money(value: float | None) -> str:
    """Pesos colombianos sin decimales: 1234567.8 -> '$ 1.234.568'."""
    return "—" if value is None else f"$ {_es(f'{value:,.0f}')}"


def fmt_number(value: float | None, decimals: int = 1, suffix: str = "") -> str:
    """Número con coma decimal y un sufijo opcional: (44.25, 1, ' h') -> '44,3 h'."""
    return "—" if value is None else f"{_es(f'{value:,.{decimals}f}')}{suffix}"


def fmt_gap(value: float | None) -> str:
    """Brecha en puntos porcentuales con signo: 2.94 -> '+2,9 p.p.'."""
    return "—" if value is None else fmt_pp(value)
