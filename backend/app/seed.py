"""Load sample regions, a public baseline dataset and demo organizations.

The indicator values are SYNTHETIC sample data generated for demonstration. City names and
coordinates are real; the numbers are not official statistics. Replace them by uploading
real datasets through the Data page or the /api/datasets endpoints.

Usage:  python -m app.seed
"""
import math
import random

from sqlalchemy import create_engine, text

from app.core.config import settings
from app.core.security import hash_password

CITIES = [
    # name, country, lat, lng, population
    ("Bengaluru", "India", 12.9716, 77.5946, 13_600_000),
    ("Delhi", "India", 28.6139, 77.2090, 32_900_000),
    ("Mumbai", "India", 19.0760, 72.8777, 21_300_000),
    ("Chennai", "India", 13.0827, 80.2707, 11_700_000),
    ("Hyderabad", "India", 17.3850, 78.4867, 10_800_000),
    ("Pune", "India", 18.5204, 73.8567, 7_200_000),
    ("Kolkata", "India", 22.5726, 88.3639, 15_300_000),
    ("Ahmedabad", "India", 23.0225, 72.5714, 8_700_000),
    ("Copenhagen", "Denmark", 55.6761, 12.5683, 1_400_000),
    ("Berlin", "Germany", 52.5200, 13.4050, 3_800_000),
    ("London", "United Kingdom", 51.5072, -0.1276, 9_600_000),
    ("New York", "United States", 40.7128, -74.0060, 18_900_000),
    ("San Francisco", "United States", 37.7749, -122.4194, 3_300_000),
    ("Singapore", "Singapore", 1.3521, 103.8198, 5_900_000),
    ("Tokyo", "Japan", 35.6762, 139.6503, 37_100_000),
    ("Sao Paulo", "Brazil", -23.5505, -46.6333, 22_600_000),
]

# metric, category, unit, generator(population_millions, rng, t) where t = years since 2018
METRICS = [
    ("electricity_consumption", "energy", "GWh", lambda p, r, t: p * 1650 * (1 + 0.025 * t) * r.uniform(0.7, 1.3)),
    ("renewable_share", "energy", "%", lambda p, r, t: min(95, r.uniform(8, 45) + 2.4 * t)),
    ("public_ev_chargers", "infrastructure", "count", lambda p, r, t: p * 120 * math.exp(0.32 * t) * r.uniform(0.5, 1.6)),
    ("road_network_km", "infrastructure", "km", lambda p, r, t: p * 850 * (1 + 0.01 * t) * r.uniform(0.8, 1.2)),
    ("broadband_coverage", "infrastructure", "%", lambda p, r, t: min(99, r.uniform(55, 85) + 2.1 * t)),
    ("transit_ridership", "transport", "million trips", lambda p, r, t: p * 95 * (0.55 if t in (2, 3) else 1) * (1 + 0.02 * t) * r.uniform(0.6, 1.4)),
    ("ev_share_new_sales", "transport", "%", lambda p, r, t: min(90, r.uniform(0.5, 6) * (1.45 ** t))),
    ("co2_emissions", "emissions", "kt CO2e", lambda p, r, t: p * 4200 * (1 - 0.018 * t) * r.uniform(0.6, 1.5)),
    ("emissions_per_capita", "emissions", "t CO2e", lambda p, r, t: r.uniform(1.6, 9) * (1 - 0.02 * t)),
    ("pm25", "environment", "ug/m3", lambda p, r, t: r.uniform(8, 95) * (1 - 0.025 * t)),
    ("green_space_share", "environment", "%", lambda p, r, t: r.uniform(6, 40) + 0.15 * t),
]

YEARS = list(range(2018, 2026))
DEMO_PASSWORD = "Password123!"


def seed(admin_url: str | None = None) -> None:
    engine = create_engine(admin_url or settings.admin_database_url, future=True)
    rng = random.Random(42)
    with engine.begin() as conn:
        if conn.execute(text("SELECT count(*) FROM regions")).scalar_one():
            print("Seed data already present; skipping.")
            return

        region_ids = {}
        for name, country, lat, lng, pop in CITIES:
            region_ids[name] = conn.execute(
                text("""INSERT INTO regions (name, region_type, country, lat, lng, population)
                        VALUES (:n, 'city', :c, :lat, :lng, :p) RETURNING id"""),
                {"n": name, "c": country, "lat": lat, "lng": lng, "p": pop},
            ).scalar_one()

        dataset_id = conn.execute(
            text("""INSERT INTO datasets (org_id, name, source, row_count)
                    VALUES (NULL, 'Baseline city indicators (synthetic sample)', 'baseline', 0) RETURNING id""")
        ).scalar_one()

        rows = []
        for name, _country, _lat, _lng, pop in CITIES:
            p = pop / 1_000_000
            city_rng = random.Random(f"{name}")
            base = {m: city_rng.random() for m, *_ in METRICS}
            for metric, category, unit, gen in METRICS:
                for year in YEARS:
                    r = random.Random(f"{name}-{metric}-{base[metric]}")
                    value = gen(p, r, year - 2018) * rng.uniform(0.97, 1.03)
                    rows.append({"d": dataset_id, "r": region_ids[name], "y": year, "c": category,
                                 "m": metric, "v": round(value, 2), "u": unit})
        conn.execute(
            text("""INSERT INTO indicators (dataset_id, org_id, region_id, year, category, metric, value, unit)
                    VALUES (:d, NULL, :r, :y, :c, :m, :v, :u)"""),
            rows,
        )
        conn.execute(text("UPDATE datasets SET row_count = :n WHERE id = :d"), {"n": len(rows), "d": dataset_id})

        pw = hash_password(DEMO_PASSWORD)
        orgs = {
            "Demo City Planning Office": [("owner@terragrid.dev", "Priya Raman", "owner"),
                                          ("analyst@terragrid.dev", "Arjun Mehta", "analyst"),
                                          ("viewer@terragrid.dev", "Lena Fischer", "viewer")],
            "Northside Research Lab": [("research@terragrid.dev", "Sam Okafor", "owner")],
        }
        for org_name, members in orgs.items():
            org_id = conn.execute(text("INSERT INTO organizations (name) VALUES (:n) RETURNING id"),
                                  {"n": org_name}).scalar_one()
            for email, full_name, role in members:
                uid = conn.execute(
                    text("INSERT INTO users (email, password_hash, full_name) VALUES (:e, :p, :f) RETURNING id"),
                    {"e": email, "p": pw, "f": full_name},
                ).scalar_one()
                conn.execute(text("INSERT INTO memberships (org_id, user_id, role) VALUES (:o, :u, :r)"),
                             {"o": org_id, "u": uid, "r": role})
    engine.dispose()
    print(f"Seeded {len(CITIES)} regions, {len(rows)} indicator rows and demo users (password: {DEMO_PASSWORD}).")


if __name__ == "__main__":
    seed()
