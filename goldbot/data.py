"""Price bars and CSV loading/saving."""
import csv
from dataclasses import dataclass
from datetime import datetime, timezone


@dataclass
class Bar:
    time: datetime  # bar OPEN time, UTC
    open: float
    high: float
    low: float
    close: float


def parse_time(text: str) -> datetime:
    text = text.strip()
    if text.isdigit():
        return datetime.fromtimestamp(int(text), tz=timezone.utc)
    text = text.replace("Z", "+00:00")
    if len(text) >= 10 and text[4] == "." and text[7] == ".":  # MT5 style: 2026.01.05 08:00
        text = text[:10].replace(".", "-") + text[10:]
    t = datetime.fromisoformat(text)
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def load_csv(path: str) -> list[Bar]:
    """CSV with columns: time,open,high,low,close (extra columns are ignored)."""
    bars = []
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            row = {k.strip().lower(): v for k, v in row.items()}
            bars.append(Bar(parse_time(row["time"]), float(row["open"]), float(row["high"]),
                            float(row["low"]), float(row["close"])))
    bars.sort(key=lambda b: b.time)
    return bars


def save_csv(path: str, bars: list[Bar]) -> None:
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["time", "open", "high", "low", "close"])
        for b in bars:
            w.writerow([b.time.isoformat(), b.open, b.high, b.low, b.close])
