"""AI data assistant.

Retrieves the indicator rows relevant to a question, then asks Claude to answer using only
those rows. Every answer returns the rows it was based on as references. Without an
ANTHROPIC_API_KEY it falls back to a deterministic statistical summary of the same rows.
"""
import json

import httpx

from app.core.config import settings

SYSTEM_PROMPT = (
    "You are TerraGrid's data assistant for city planners and researchers. Answer ONLY from the "
    "data rows provided. Cite rows by their [ref] number, e.g. [3]. If the data cannot answer the "
    "question, say so. Keep answers under 180 words. Note when values come from sample data."
)


def summarize(rows: list[dict]) -> str:
    """Deterministic fallback: latest values, change over time and leaders, with references."""
    if not rows:
        return "No data matched this question. Try choosing a metric or regions first."
    by_series: dict[tuple[str, str], list[dict]] = {}
    for r in rows:
        by_series.setdefault((r["region"], r["metric"]), []).append(r)
    lines = []
    latest = []
    for (region, metric), series in by_series.items():
        series.sort(key=lambda r: r["year"])
        first, last = series[0], series[-1]
        latest.append(last)
        if first["year"] != last["year"] and first["value"]:
            change = (last["value"] - first["value"]) / abs(first["value"]) * 100
            trend = "rose" if change > 0 else "fell"
            lines.append(
                f"{region} {metric.replace('_', ' ')} {trend} {abs(change):.1f}% from "
                f"{first['value']:,.1f} ({first['year']}) [{first['ref']}] to "
                f"{last['value']:,.1f} {last['unit']} ({last['year']}) [{last['ref']}]."
            )
    metrics = {r["metric"] for r in latest}
    for metric in sorted(metrics):
        ranked = sorted((r for r in latest if r["metric"] == metric), key=lambda r: r["value"], reverse=True)
        if len(ranked) > 1:
            top, bottom = ranked[0], ranked[-1]
            lines.append(
                f"Highest latest {metric.replace('_', ' ')}: {top['region']} ({top['value']:,.1f} {top['unit']}) "
                f"[{top['ref']}]; lowest: {bottom['region']} ({bottom['value']:,.1f}) [{bottom['ref']}]."
            )
    return " ".join(lines[:8]) or "The matched rows do not show a trend."


def ask_claude(question: str, rows: list[dict]) -> str:
    data = "\n".join(
        f"[{r['ref']}] region={r['region']} year={r['year']} metric={r['metric']} value={r['value']} {r['unit']}"
        for r in rows
    )
    resp = httpx.post(
        "https://api.anthropic.com/v1/messages",
        headers={"x-api-key": settings.anthropic_api_key, "anthropic-version": "2023-06-01",
                 "content-type": "application/json"},
        content=json.dumps({
            "model": settings.anthropic_model,
            "max_tokens": 500,
            "system": SYSTEM_PROMPT,
            "messages": [{"role": "user", "content": f"Data rows:\n{data}\n\nQuestion: {question}"}],
        }),
        timeout=30,
    )
    resp.raise_for_status()
    return "".join(block.get("text", "") for block in resp.json().get("content", []))


def answer(question: str, rows: list[dict]) -> tuple[str, str]:
    """Return (answer, engine)."""
    if settings.anthropic_api_key and rows:
        try:
            return ask_claude(question, rows), "claude"
        except httpx.HTTPError:
            pass  # fall back to the deterministic summary rather than failing the request
    return summarize(rows), "summary"
