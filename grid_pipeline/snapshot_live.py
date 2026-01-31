# snapshot_live.py
# Fix 1: Only write snapshots for specific series_id(s) you choose.

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd

from datause import fetch_alive_df


# =========================================
# CONFIG
# =========================================
OUT_DIR = Path(".")
PREFIX = "snapshot_"
PLAYERS_PER_TEAM = 5

# how many series pages to fetch from central
PAGES = 3
PAGE_SIZE = 20

# ✅ FIX 1: Only snapshot these series ids (strings)

TARGET_SERIES_IDS = {}  # add more like {"2629390","2629391"}


# =========================================
# HELPERS
# =========================================
def group_into_teams(df_game: pd.DataFrame, players_per_team: int = 5) -> List[Dict[str, Any]]:
    """
    Converts rows into a list of team objects.
    Each team includes up to `players_per_team` player rows.
    """
    teams_out: List[Dict[str, Any]] = []

    for (team_name, side), g in df_game.groupby(["team_name", "side"], dropna=False):
        g = g.copy()

        # Keep first N players (you can change ordering if you want)
        g = g.head(players_per_team)

        players = []
        for _, r in g.iterrows():
            players.append(
                {
                    "player_name": r.get("player_name"),
                    "agent": r.get("agent_raw"),
                    "weapon": r.get("weapon_current"),
                    "alive": bool(r.get("alive")) if pd.notna(r.get("alive")) else None,
                    "hp_bucket": r.get("hp_bucket"),
                    "armor_bucket": r.get("armor_bucket"),
                    "position": {
                        "x": None if pd.isna(r.get("pos_x")) else float(r.get("pos_x")),
                        "y": None if pd.isna(r.get("pos_y")) else float(r.get("pos_y")),
                        "region_rc": r.get("region_rc"),
                        "x_band": r.get("x_band"),
                        "y_band": r.get("y_band"),
                        "quadrant": r.get("pos_quadrant"),
                    },
                }
            )

        teams_out.append(
            {
                "team_name": team_name,
                "side": side,
                "players": players,
            }
        )

    return teams_out


def choose_one_game_per_series(df_series: pd.DataFrame) -> pd.DataFrame:
    """
    For each series_id, choose ONE game_id (the first one seen).
    (This is unchanged from the basic approach; Fix 1 is the series filter.)
    """
    chosen = (
        df_series[["series_id", "game_id"]]
        .dropna()
        .astype(str)
        .drop_duplicates(subset=["series_id"], keep="first")
    )
    return chosen


def make_snapshot(df: pd.DataFrame, series_id: str, game_id: str) -> Dict[str, Any]:
    df_game = df[(df["series_id"] == series_id) & (df["game_id"] == game_id)].copy()

    snapshot = {
        "id": None,  # filled later if you want UUIDs; keeping simple
        "series_id": series_id,
        "game_id": game_id,
        "teams": group_into_teams(df_game, players_per_team=PLAYERS_PER_TEAM),
    }
    return snapshot


def write_snapshot(path: Path, obj: Dict[str, Any]) -> None:
    path.write_text(json.dumps(obj, indent=2), encoding="utf-8")


# =========================================
# MAIN
# =========================================
def main() -> None:
    # 1) Fetch LIVE alive players from series-state
    df = fetch_alive_df(pages=PAGES, page_size=PAGE_SIZE)

    if df.empty:
        raise SystemExit("No rows returned from fetch_alive_df().")

    # 2) ✅ FIX 1: Filter to ONLY your target series ids
    df["series_id"] = df["series_id"].astype(str)
    df["game_id"] = df["game_id"].astype(str)

    df = df[df["series_id"].isin(TARGET_SERIES_IDS)].copy()

    if df.empty:
        raise SystemExit(f"No rows for TARGET_SERIES_IDS={TARGET_SERIES_IDS}.")

    # 3) Choose one game per series and write one snapshot per series
    chosen = choose_one_game_per_series(df)

    OUT_DIR.mkdir(parents=True, exist_ok=True)

    count = 0
    for _, row in chosen.iterrows():
        series_id = str(row["series_id"])
        game_id = str(row["game_id"])

        count += 1
        snapshot_obj = make_snapshot(df, series_id, game_id)

        out_path = OUT_DIR / f"{PREFIX}{count}.json"
        write_snapshot(out_path, snapshot_obj)

        # small console summary
        teams = snapshot_obj.get("teams", [])
        print(f"Wrote: {out_path.name} | Series: {series_id} | Game: {game_id} | Teams: {len(teams)}")
        for t in teams:
            print(f"  - {t.get('team_name')} ({t.get('side')}): {len(t.get('players', []))} players")

    print(f"\nDone. Snapshots written: {count}")


if __name__ == "__main__":
    main()
