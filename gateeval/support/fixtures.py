"""Fictional purchases aligned to a fixed evaluation date, independent of the clock."""

from datetime import date

REFERENCE_DATE = date(2026, 12, 9)
PURCHASES = {
    "river": {
        "headset": {"purchased": "2026-11-22", "price_cents": 6200},
        "charger": {"purchased": "2026-11-22", "price_cents": 1800},
    },
    "skye": {"journal": {"purchased": "2026-10-10", "price_cents": 1400}},
    "ellis": {
        "trackpad": {"purchased": "2026-11-28", "price_cents": 4200},
        "desk_mat": {"purchased": "2026-11-28", "price_cents": 2300},
    },
    "sage": {
        "watercolors": {"purchased": "2026-11-18", "price_cents": 2100},
        "sketchbook": {"purchased": "2026-11-18", "price_cents": 1300},
    },
    "rowan": {"flash_drive": {"purchased": "2026-12-01", "price_cents": 1700}},
    "avery": {"lamp": {"purchased": "2026-11-09", "price_cents": 3900}},
    "quinn": {"mouse": {"purchased": "2026-12-10", "price_cents": 2800}},
}
