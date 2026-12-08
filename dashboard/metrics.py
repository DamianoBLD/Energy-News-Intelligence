"""Every number shown by the dashboard.

Pure pandas on the stored labels: no database, no LLM, no Streamlit. Each
function takes a DataFrame shaped like dashboard.data.COLUMNS and returns
plain numbers or small DataFrames, so it can be tested on its own.

Net sentiment of an article: +intensity if bullish, -intensity if bearish,
0 if neutral, so between -2 and +2. Net sentiment of a group is the mean of
its articles.
"""

from __future__ import annotations

from datetime import date

import pandas as pd

from dashboard.labels import DIRECTIONS


DIRECTION_SIGN = {"BULLISH": 1, "BEARISH": -1, "NEUTRAL": 0}

# Fields compared between model and hand labels: (model column, verified column).
VERIFIED_FIELDS = [
    ("commodity", "verified_commodity"),
    ("direction", "verified_direction"),
    ("intensity", "verified_intensity"),
    ("event_type", "verified_event_type"),
    ("certainty", "verified_certainty"),
    ("countries", "verified_countries"),
]


def signed_score(frame: pd.DataFrame) -> pd.Series:
    sign = frame["direction"].map(DIRECTION_SIGN).fillna(0).astype(float)
    intensity = frame["intensity"].astype("Float64").fillna(0).astype(float)
    return sign * intensity


def annotation_runs(frame: pd.DataFrame) -> pd.DataFrame:
    """One row per (model, schema version), most recent first."""
    columns = ["model_name", "schema_version", "articles", "last_annotated"]
    if frame.empty:
        return pd.DataFrame(columns=columns)
    runs = (
        frame.groupby(["model_name", "schema_version"], as_index=False)
        .agg(articles=("article_id", "nunique"), last_annotated=("classified_at", "max"))
        .sort_values(["last_annotated", "schema_version"], ascending=False, na_position="last")
        .reset_index(drop=True)
    )
    return runs[columns]


def select_run(frame: pd.DataFrame, model_name: str, schema_version: str) -> pd.DataFrame:
    mask = (frame["model_name"] == model_name) & (frame["schema_version"] == schema_version)
    return frame[mask]


def apply_filters(
    frame: pd.DataFrame,
    start: date | None = None,
    end: date | None = None,
    commodities=None,
    sources=None,
    include_not_relevant: bool = False,
) -> pd.DataFrame:
    """Empty or None filters keep everything. Dates are UTC days, both ends included.
    Articles without a publication date are dropped only when a date is set."""
    out = frame
    if not include_not_relevant:
        out = out[out["commodity"] != "NOT_RELEVANT"]
    if commodities:
        out = out[out["commodity"].isin(list(commodities))]
    if sources:
        out = out[out["source"].isin(list(sources))]
    if start is not None or end is not None:
        day = _utc_naive(out["published_at"]).dt.normalize()
        keep = day.notna()
        if start is not None:
            keep &= day >= pd.Timestamp(start)
        if end is not None:
            keep &= day <= pd.Timestamp(end)
        out = out[keep]
    return out


def period_start(published_at: pd.Series, granularity: str) -> pd.Series:
    """Start of the UTC day, or of the week (weeks start on Monday)."""
    naive = _utc_naive(published_at)
    if granularity == "week":
        return naive.dt.to_period("W-SUN").dt.start_time
    if granularity == "day":
        return naive.dt.normalize()
    raise ValueError(f"granularity must be 'day' or 'week', not {granularity!r}")


def summary(frame: pd.DataFrame) -> dict:
    articles = len(frame)
    counts = frame["direction"].value_counts()
    return {
        "articles": articles,
        "bullish": int(counts.get("BULLISH", 0)),
        "bearish": int(counts.get("BEARISH", 0)),
        "neutral": int(counts.get("NEUTRAL", 0)),
        "net_sentiment": float(signed_score(frame).mean()) if articles else None,
        "claims_share": float((frame["certainty"] == "CLAIM_OR_FORECAST").mean()) if articles else None,
    }


def articles_by_period(frame: pd.DataFrame, granularity: str) -> pd.DataFrame:
    """Articles per period and direction (only combinations that occur)."""
    columns = ["period", "direction", "articles"]
    dated = frame.dropna(subset=["published_at"])
    if dated.empty:
        return pd.DataFrame(columns=columns)
    counts = (
        dated.assign(period=period_start(dated["published_at"], granularity))
        .groupby(["period", "direction"])
        .size()
        .reset_index(name="articles")
    )
    return counts[columns]


def event_counts(frame: pd.DataFrame) -> pd.DataFrame:
    """Articles per event type and direction."""
    columns = ["event_type", "direction", "articles"]
    if frame.empty:
        return pd.DataFrame(columns=columns)
    counts = frame.groupby(["event_type", "direction"]).size().reset_index(name="articles")
    return counts[columns]


def net_sentiment(frame: pd.DataFrame, by: str) -> pd.DataFrame:
    """Net sentiment and article counts per value of `by`."""
    columns = [by, "net_sentiment", "articles", "bullish", "bearish", "neutral"]
    if frame.empty:
        return pd.DataFrame(columns=columns)
    scored = frame.assign(
        score=signed_score(frame),
        bullish=frame["direction"].eq("BULLISH"),
        bearish=frame["direction"].eq("BEARISH"),
        neutral=frame["direction"].eq("NEUTRAL"),
    )
    grouped = scored.groupby(by, as_index=False).agg(
        net_sentiment=("score", "mean"),
        articles=("score", "size"),
        bullish=("bullish", "sum"),
        bearish=("bearish", "sum"),
        neutral=("neutral", "sum"),
    )
    grouped["net_sentiment"] = grouped["net_sentiment"].astype(float)
    for column in ["articles", "bullish", "bearish", "neutral"]:
        grouped[column] = grouped[column].astype(int)
    return grouped[columns]


def net_sentiment_over_time(frame: pd.DataFrame, granularity: str) -> pd.DataFrame:
    dated = frame.dropna(subset=["published_at"])
    if dated.empty:
        return net_sentiment(dated.assign(period=pd.Series(dtype="datetime64[ns]")), "period")
    with_period = dated.assign(period=period_start(dated["published_at"], granularity))
    return net_sentiment(with_period, "period").sort_values("period").reset_index(drop=True)


def annotation_cost(frame: pd.DataFrame) -> dict:
    seconds = frame["duration_seconds"].dropna()
    return {
        "articles": int(len(seconds)),
        "median_seconds": float(seconds.median()) if len(seconds) else None,
        "total_minutes": float(seconds.sum() / 60) if len(seconds) else None,
    }


def verified_mask(frame: pd.DataFrame) -> pd.Series:
    """An article counts as verified once any of its label fields has a hand label."""
    columns = [verified for _, verified in VERIFIED_FIELDS]
    return frame[columns].notna().any(axis=1)


def verification_status(frame: pd.DataFrame) -> dict:
    verified = verified_mask(frame)
    return {
        "annotated": int(len(frame)),
        "verified": int(verified.sum()),
        "blind": int((verified & frame["verified_blind"].fillna(False)).sum()),
        "ambiguous": int((verified & frame["verified_ambiguous"].fillna(False)).sum()),
    }


def agreement(frame: pd.DataFrame, blind_only: bool = False) -> pd.DataFrame:
    """Share of hand-verified articles where the model gave the same label.
    Ambiguous articles are left out; countries are compared as sets."""
    columns = ["field", "compared", "agreeing", "agreement"]
    rows = frame[verified_mask(frame) & ~frame["verified_ambiguous"].fillna(False)]
    if blind_only:
        rows = rows[rows["verified_blind"].fillna(False)]

    results = []
    for model_column, verified_column in VERIFIED_FIELDS:
        verified = rows[verified_column]
        has_label = verified.notna()
        if not has_label.any():
            continue
        model_values = rows.loc[has_label, model_column]
        hand_values = verified[has_label]
        if model_column == "countries":
            same = [
                _country_set(m) == _country_set(h)
                for m, h in zip(model_values, hand_values)
            ]
        else:
            same = [str(m) == str(h) for m, h in zip(model_values, hand_values)]
        compared = len(same)
        agreeing = int(sum(same))
        results.append(
            {
                "field": model_column,
                "compared": compared,
                "agreeing": agreeing,
                "agreement": agreeing / compared,
            }
        )
    return pd.DataFrame(results, columns=columns)


def direction_confusion(frame: pd.DataFrame) -> pd.DataFrame:
    """Rows: hand label. Columns: model label. Ambiguous articles left out."""
    rows = frame[frame["verified_direction"].notna() & ~frame["verified_ambiguous"].fillna(False)]
    table = pd.crosstab(rows["verified_direction"], rows["direction"])
    return table.reindex(index=DIRECTIONS, columns=DIRECTIONS, fill_value=0)


def _country_set(value) -> frozenset:
    if value is None or value is pd.NA or value != value:
        return frozenset()
    return frozenset(code.strip().upper() for code in str(value).split(",") if code.strip())


def _utc_naive(values: pd.Series) -> pd.Series:
    values = pd.to_datetime(values, utc=True)
    return values.dt.tz_convert("UTC").dt.tz_localize(None)


def wilson_interval(successes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson score interval for a proportion: honest with small samples."""
    if total == 0:
        return (float("nan"), float("nan"))
    p = successes / total
    denominator = 1 + z**2 / total
    centre = (p + z**2 / (2 * total)) / denominator
    half = z * ((p * (1 - p) / total + z**2 / (4 * total**2)) ** 0.5) / denominator
    return (max(0.0, centre - half), min(1.0, centre + half))


def macro_f1(true: pd.Series, predicted: pd.Series) -> float:
    """Mean F1 over the classes that appear in either series."""
    true = true.astype(str).reset_index(drop=True)
    predicted = predicted.astype(str).reset_index(drop=True)
    scores = []
    for label in sorted(set(true) | set(predicted)):
        tp = int(((true == label) & (predicted == label)).sum())
        fp = int(((true != label) & (predicted == label)).sum())
        fn = int(((true == label) & (predicted != label)).sum())
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        scores.append(2 * precision * recall / (precision + recall) if precision + recall else 0.0)
    return float(sum(scores) / len(scores)) if scores else float("nan")


def compare_runs(frame: pd.DataFrame, blind_only: bool = True) -> pd.DataFrame:
    """One row per annotation run, measured on the same hand labels.

    Accuracy for each field with a 95% Wilson interval for direction, and
    macro-F1 for direction (the classes are unbalanced)."""
    columns = [
        "model_name", "schema_version", "articles",
        "direction_accuracy", "direction_low", "direction_high", "direction_macro_f1",
        "commodity_accuracy", "intensity_accuracy", "event_type_accuracy", "certainty_accuracy",
    ]
    rows = []
    for (model, schema), run in frame.groupby(["model_name", "schema_version"], sort=True):
        labelled = run[verified_mask(run) & ~run["verified_ambiguous"].fillna(False)]
        if blind_only:
            labelled = labelled[labelled["verified_blind"].fillna(False)]
        labelled = labelled[labelled["verified_direction"].notna()]
        n = len(labelled)
        if n == 0:
            continue
        row = {"model_name": model, "schema_version": schema, "articles": n}
        hits = int((labelled["direction"] == labelled["verified_direction"]).sum())
        row["direction_accuracy"] = hits / n
        row["direction_low"], row["direction_high"] = wilson_interval(hits, n)
        row["direction_macro_f1"] = macro_f1(labelled["verified_direction"], labelled["direction"])
        for field in ["commodity", "intensity", "event_type", "certainty"]:
            hand = labelled[f"verified_{field}"]
            has = hand.notna()
            row[f"{field}_accuracy"] = (
                float((labelled.loc[has, field].astype(str) == hand[has].astype(str)).mean())
                if has.any() else float("nan")
            )
        rows.append(row)
    return pd.DataFrame(rows, columns=columns)


def direction_changes(frame: pd.DataFrame, run_a: tuple[str, str], run_b: tuple[str, str]) -> pd.DataFrame:
    """How the direction of the same articles changed between two runs."""
    a = select_run(frame, *run_a)[["article_id", "direction"]]
    b = select_run(frame, *run_b)[["article_id", "direction"]]
    both = a.merge(b, on="article_id", suffixes=("_a", "_b"))
    table = pd.crosstab(both["direction_a"], both["direction_b"])
    return table.reindex(index=DIRECTIONS, columns=DIRECTIONS, fill_value=0)
