"""Dataset analysis: profile a CSV / Excel / JSON / Parquet file, push it to the DATA screen,
and return a short text summary Hexed can speak.

Everything the screen draws is precomputed here (histograms, category counts, trends,
correlations, insights) so the UI never touches pandas.
"""
from __future__ import annotations

import math
from pathlib import Path

from ._util import fmt_size, log

_TABULAR = {".csv", ".tsv", ".txt", ".xlsx", ".xlsm", ".xls", ".ods", ".json", ".parquet"}


def is_tabular(path: str) -> bool:
    return Path(path).suffix.lower() in _TABULAR


def _clean(v):
    """JSON/Qt-safe scalar."""
    try:
        if v is None:
            return None
        if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
            return None
        if hasattr(v, "item"):
            v = v.item()
        return v
    except Exception:
        return None


def _load(path: Path, sheet=None):
    import pandas as pd
    ext = path.suffix.lower()
    if ext in (".xlsx", ".xlsm", ".xls", ".ods"):
        return pd.read_excel(path, sheet_name=sheet or 0)
    if ext == ".json":
        try:
            return pd.read_json(path)
        except Exception:
            import json
            with open(path, "r", encoding="utf-8") as f:
                return pd.json_normalize(json.load(f))
    if ext == ".parquet":
        return pd.read_parquet(path)
    last = None
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return pd.read_csv(path, sep=None, engine="python", encoding=enc)
        except UnicodeDecodeError as e:
            last = e
        except Exception as e:
            last = e
            break
    raise RuntimeError(f"could not read the file: {last}")


def _short(v, n=18) -> str:
    s = "" if v is None else str(v)
    return s if len(s) <= n else s[: n - 1] + "…"


def _fmt(v) -> str:
    if v is None:
        return "-"
    if isinstance(v, (int,)) or (isinstance(v, float) and v == int(v) and abs(v) < 1e15):
        v = int(v)
        a = abs(v)
    else:
        a = abs(v)
    if a >= 1e9:
        return f"{v / 1e9:.2f}B"
    if a >= 1e6:
        return f"{v / 1e6:.2f}M"
    if a >= 1e4:
        return f"{v / 1e3:.1f}K"
    if isinstance(v, int):
        return str(v)
    return f"{v:.3g}" if a < 1 else f"{v:.2f}"


def _downsample(series, n=80):
    """Mean-bucket a numeric series into at most n points -> (labels, values)."""
    import numpy as np
    vals = series.dropna().to_numpy(dtype=float)
    if len(vals) == 0:
        return [], []
    if len(vals) <= n:
        return [str(i + 1) for i in range(len(vals))], [float(x) for x in vals]
    idx = np.array_split(np.arange(len(vals)), n)
    return [str(int(i[0]) + 1) for i in idx], [float(vals[i].mean()) for i in idx]


def _profile_column(df, name):
    import numpy as np
    import pandas as pd
    s = df[name]
    n = len(s)
    nulls = int(s.isna().sum())
    info = {"name": str(name), "nulls": nulls, "unique": int(s.nunique(dropna=True)), "charts": {}}

    if pd.api.types.is_bool_dtype(s):
        info["kind"] = "cat"
        s = s.astype(str)
    if pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(df[name]):
        v = s.dropna().astype(float)
        info["kind"] = "num"
        if len(v):
            q1, q3 = float(v.quantile(0.25)), float(v.quantile(0.75))
            iqr = q3 - q1
            outl = int(((v < q1 - 1.5 * iqr) | (v > q3 + 1.5 * iqr)).sum()) if iqr > 0 else 0
            info["stats"] = {k: _clean(x) for k, x in {
                "min": v.min(), "max": v.max(), "mean": v.mean(), "median": v.median(),
                "std": v.std() if len(v) > 1 else 0.0, "sum": v.sum(), "outliers": outl}.items()}
            info["summary"] = f"{_fmt(v.min())} … {_fmt(v.max())}  μ {_fmt(v.mean())}"
            bins = min(20, max(5, int(math.sqrt(len(v)))))
            counts, edges = np.histogram(v, bins=bins)
            info["charts"]["hist"] = ([f"{_fmt(float(edges[i]))}" for i in range(bins)], [int(c) for c in counts])
            lab, val = _downsample(s)
            info["charts"]["line"] = (lab, val)
        else:
            info["summary"] = "empty"
        return info

    # dates (real dtype, or object columns that parse cleanly)
    is_date = pd.api.types.is_datetime64_any_dtype(s)
    if not is_date and (s.dtype == object or pd.api.types.is_string_dtype(s)) and n:
        sample = s.dropna().astype(str).head(200)
        if len(sample) and sample.str.contains(r"\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}", regex=True).mean() > 0.8:
            parsed = pd.to_datetime(s, errors="coerce")
            if parsed.notna().mean() > 0.8:
                s, is_date = parsed, True
    if is_date:
        d = s.dropna()
        info["kind"] = "date"
        if len(d):
            span = (d.max() - d.min()).days
            freq = "D" if span <= 60 else "W" if span <= 400 else "MS" if span <= 365 * 6 else "YS"
            per = d.dt.to_period({"D": "D", "W": "W", "MS": "M", "YS": "Y"}[freq]).value_counts().sort_index()
            info["charts"]["line"] = ([str(p) for p in per.index][-60:], [int(c) for c in per.values][-60:])
            info["summary"] = f"{d.min().date()} → {d.max().date()}"
            info["span_days"] = int(span)
        else:
            info["summary"] = "empty"
        return info

    # categorical / text
    vc = s.dropna().astype(str).value_counts()
    uniq = int(len(vc))
    info["kind"] = "cat" if (uniq <= max(30, n * 0.2) or uniq <= 50) else "text"
    if len(vc):
        top = vc.head(8)
        info["charts"]["bar"] = ([_short(k, 12) for k in top.index], [int(c) for c in top.values])
        if info["kind"] == "cat":
            rest = int(vc.iloc[8:].sum())
            labs = [_short(k, 12) for k in top.index] + (["other"] if rest else [])
            vals = [int(c) for c in top.values] + ([rest] if rest else [])
            info["charts"]["donut"] = (labs, vals)
        info["summary"] = f"{uniq} distinct · top: {_short(vc.index[0], 16)} ({vc.iloc[0]})"
        info["top"] = [str(vc.index[0]), int(vc.iloc[0])]
    else:
        info["summary"] = "empty"
    return info


def profile(df, path: Path, focus: str | None = None) -> dict:
    import numpy as np
    import pandas as pd

    rows, cols = df.shape
    cells = max(1, rows * cols)
    missing = int(df.isna().sum().sum())
    dupes = int(df.duplicated().sum()) if rows <= 2_000_000 else 0
    columns = [_profile_column(df, c) for c in list(df.columns)[:60]]

    # correlations among numeric columns
    num_cols = [c["name"] for c in columns if c["kind"] == "num" and c.get("stats")]
    corr = None
    pairs = []
    if 2 <= len(num_cols) <= 60 and rows > 2:
        use = num_cols[:10]
        cm = df[use].apply(pd.to_numeric, errors="coerce").corr()
        corr = {"cols": use, "matrix": [[_clean(float(x)) if not pd.isna(x) else 0.0 for x in r] for r in cm.values]}
        allcm = df[num_cols[:30]].apply(pd.to_numeric, errors="coerce").corr()
        for i, a in enumerate(allcm.columns):
            for j, b in enumerate(allcm.columns):
                if j > i and not pd.isna(allcm.iloc[i, j]):
                    pairs.append((abs(float(allcm.iloc[i, j])), float(allcm.iloc[i, j]), a, b))
        pairs.sort(reverse=True)

    # insights
    ins = []
    if missing:
        worst = max(columns, key=lambda c: c["nulls"])
        if worst["nulls"]:
            ins.append(f"{missing / cells * 100:.1f}% of cells are empty; worst column is "
                       f"“{worst['name']}” ({worst['nulls'] / max(1, rows) * 100:.0f}% missing).")
    else:
        ins.append("No missing values anywhere. Clean data.")
    if dupes:
        ins.append(f"{dupes:,} duplicate rows ({dupes / max(1, rows) * 100:.1f}%).")
    for a, r, x, y in pairs[:3]:
        if a >= 0.5:
            ins.append(f"“{x}” and “{y}” move {'together' if r > 0 else 'in opposite directions'} (r = {r:+.2f}).")
    for c in columns:
        st = c.get("stats")
        if st and st["outliers"]:
            ins.append(f"“{c['name']}” has {st['outliers']} outlier{'s' if st['outliers'] != 1 else ''} "
                       f"(range {_fmt(st['min'])} to {_fmt(st['max'])}).")
            break
    for c in columns:
        if c["kind"] == "cat" and c.get("top") and rows:
            share = c["top"][1] / max(1, rows - c["nulls"])
            if share >= 0.5 and c["unique"] > 1:
                ins.append(f"“{c['name']}” is dominated by “{_short(c['top'][0], 20)}” ({share * 100:.0f}% of rows).")
                break
    for c in columns:
        if c["kind"] == "date" and c.get("span_days") is not None:
            ins.append(f"“{c['name']}” spans {c['span_days']} days ({c['summary']}).")
            break
    const = [c["name"] for c in columns if c["unique"] <= 1 and rows > 1]
    if const:
        ins.append("Constant columns (no information): " + ", ".join(const[:4]) + ".")

    # which column opens first
    names = [c["name"] for c in columns]
    first = focus if focus in names else None
    if not first:
        pref = [c for c in columns if c["kind"] == "num" and c.get("stats")] or \
               [c for c in columns if c["kind"] in ("cat", "date")] or columns
        first = pref[0]["name"] if pref else (names[0] if names else "")

    shown = list(df.columns)[:10]
    preview = [[_short(_clean(v) if not isinstance(_clean(v), float) else round(_clean(v), 4), 22) for v in r]
               for r in df[shown].head(12).itertuples(index=False, name=None)]

    return {
        "file": path.name, "path": str(path), "size": fmt_size(path.stat().st_size),
        "rows": int(rows), "cols": int(cols), "missing_pct": round(missing / cells * 100, 2),
        "dupes": dupes, "columns": columns, "focus": first, "corr": corr,
        "insights": ins[:7], "preview_cols": [str(c) for c in shown], "preview": preview,
    }


def summarize(p: dict) -> str:
    lines = [f"{p['file']}: {p['rows']:,} rows, {p['cols']} columns, {p['missing_pct']}% missing"
             + (f", {p['dupes']:,} duplicate rows" if p["dupes"] else "") + "."]
    nums = [c for c in p["columns"] if c["kind"] == "num" and c.get("stats")][:4]
    for c in nums:
        st = c["stats"]
        lines.append(f"{c['name']}: mean {_fmt(st['mean'])}, median {_fmt(st['median'])}, "
                     f"range {_fmt(st['min'])} to {_fmt(st['max'])}.")
    cats = [c for c in p["columns"] if c["kind"] == "cat" and c.get("top")][:2]
    for c in cats:
        lines.append(f"{c['name']}: {c['unique']} values, most common {c['top'][0]} ({c['top'][1]}).")
    lines += p["insights"][:4]
    return " ".join(lines) + " The DATA screen is open with charts, column stats and a preview."


def data_analysis(parameters=None, player=None, speak=None, **_) -> str:
    p = dict(parameters or {})
    raw = (p.get("file_path") or getattr(player, "current_file", None) or "").strip().strip('"')
    if not raw:
        return "No dataset is loaded. Ask the user to drop a CSV or Excel file onto the upload panel."
    path = Path(raw).expanduser()
    if not path.is_file():
        return f"I can't find {raw}."
    if path.suffix.lower() not in _TABULAR:
        return f"{path.name} isn't a tabular file. Use file_processor for it."
    try:
        df = _load(path, p.get("sheet"))
    except Exception as e:
        return f"Couldn't open {path.name}: {e}"
    if df.empty:
        return f"{path.name} has no rows."
    payload = profile(df, path, p.get("column"))
    if player is not None and hasattr(player, "show_data"):
        player.show_data(payload)
    log(player, f"SYS: dataset {path.name} — {payload['rows']:,} rows × {payload['cols']} cols")
    return summarize(payload)


def show_screen(parameters=None, player=None, **_) -> str:
    name = str((parameters or {}).get("screen", "hud")).lower().strip()
    if name not in ("hud", "data", "system"):
        return "Unknown screen. Choose hud, data or system."
    if player is not None and hasattr(player, "show_screen"):
        player.show_screen(name)
        return f"{name.upper()} screen is up."
    return "No display available."
