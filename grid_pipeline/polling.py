import time
import json
import os
import logging
from typing import Optional, List, Dict
from .datause import (
    discover_player_inventory_field, 
    build_series_state_query, 
    fetch_series_state, 
    build_rows_from_series_state
)
from .schemas import Snapshot, Player, Team, Position

logger = logging.getLogger(__name__)

class GRIDPoller:
    def __init__(self, api_key: str, series_id: str, poll_interval: int = 5):
        self.api_key = api_key
        self.series_id = series_id
        self.poll_interval = poll_interval
        self.running = False
        self.last_snapshot: Optional[Snapshot] = None
        self.snapshot_history: List[Snapshot] = []
        self.history_file = "DATA/history.json"
        
        # Discover fields once
        found = discover_player_inventory_field()
        if not found:
            logger.error("Could not discover GRID inventory fields.")
            self.player_type, self.inv_field = "GamePlayerStateValorant", "inventory"
        else:
            self.player_type, self.inv_field = found
            
        self.query = build_series_state_query(self.player_type, self.inv_field)
        self.differ = SnapshotDiffer()

        if not os.path.exists("DATA"):
            os.makedirs("DATA")

    def poll_snapshot(self) -> Optional[Snapshot]:
        """Fetches the latest state and converts it to a Snapshot object."""
        try:
            state = fetch_series_state(self.series_id, self.query)
            if not state:
                return None
            
            rows = build_rows_from_series_state(state, self.inv_field)
            if not rows:
                return None
            
            # Use the first row to get game_id
            game_id = rows[0]["game_id"]
            
            snapshot = Snapshot(series_id=self.series_id, game_id=game_id)
            
            teams_dict: Dict[str, Team] = {}
            
            for r in rows:
                pos = Position(
                    x=r["pos_x"], y=r["pos_y"],
                    region_rc=r["region_rc"], x_band=r["x_band"],
                    y_band=r["y_band"], quadrant=r["pos_quadrant"]
                )
                
                player = Player(
                    id=r["player_name"], # Using name as ID if ID not unique in rows
                    name=r["player_name"],
                    team_name=r["team_name"],
                    side=r["side"],
                    agent=r["agent_raw"],
                    alive=bool(r["alive"]),
                    hp_bucket=r["hp_bucket"],
                    armor_bucket=r["armor_bucket"],
                    weapon=r["weapon_current"],
                    position=pos
                )
                
                snapshot.players[player.id] = player
                
                if player.team_name not in teams_dict:
                    teams_dict[player.team_name] = Team(team_name=player.team_name, side=player.side)
                teams_dict[player.team_name].players.append(player)
            
            snapshot.teams = list(teams_dict.values())
            return snapshot
            
        except Exception as e:
            logger.error(f"Error polling GRID: {e}")
            return None

    def _save_history(self):
        """Saves history to DATA/history.json."""
        try:
            # Simple list of dicts for JSON
            history_data = []
            for snap in self.snapshot_history[-50:]: # Keep last 50
                snap_dict = {
                    "series_id": snap.series_id,
                    "game_id": snap.game_id,
                    "timestamp": snap.timestamp,
                    "players": {
                        pid: {
                            "alive": p.alive,
                            "hp_bucket": p.hp_bucket,
                            "weapon": p.weapon
                        } for pid, p in snap.players.items()
                    }
                }
                history_data.append(snap_dict)
                
            with open(self.history_file, "w") as f:
                json.dump(history_data, f, indent=2)
        except Exception as e:
            logger.error(f"Error saving history: {e}")

class SnapshotDiffer:
    def diff(self, old: Optional[Snapshot], new: Snapshot) -> List[Dict]:
        """Detects significant changes between two snapshots."""
        changes = []
        if not old:
            return changes
        
        for pid, new_p in new.players.items():
            if pid not in old.players:
                continue
            
            old_p = old.players[pid]
            
            # Death event
            if old_p.alive and not new_p.alive:
                changes.append({
                    "type": "PLAYER_DIED",
                    "player": new_p,
                    "team": new_p.team_name
                })
            
            # Weapon change
            if old_p.weapon != new_p.weapon and new_p.weapon:
                changes.append({
                    "type": "WEAPON_CHANGE",
                    "player": new_p,
                    "old_weapon": old_p.weapon,
                    "new_weapon": new_p.weapon
                })
        
        return changes
