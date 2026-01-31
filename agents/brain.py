from langchain_community.llms import Ollama
from langchain_core.prompts import PromptTemplate
from langchain_core.output_parsers import StrOutputParser, JsonOutputParser
import json
from agents.mid_game import MidGameAgent
from agents.post_game import PostGameAgent
from agents.data_agent import DataAgent

class Brain:
    """
    The central coordinator (Router) that interprets user intent and routes queries 
    to the appropriate specialized agent (Mid-Round or Post-Game).
    """
    def __init__(self, model="llama3.2:1b", temperature=0, vlm=None):
        """
        Initializes the Brain with routing logic and specialized agents.

        :param model: The name of the Ollama model to use.
        :param temperature: The temperature for LLM generation.
        :param vlm: Optional VLM instance to pass to the DataAgent.
        """
        self.llm = Ollama(model=model, temperature=temperature)
        self.mid_game_agent = MidGameAgent(model=model, temperature=temperature)
        self.post_game_agent = PostGameAgent(model=model, temperature=temperature)
        self.data_agent = DataAgent(vlm=vlm)

        self.router_prompt = PromptTemplate(
            input_variables=["input"],
            template="""
Task: Classify the VALORANT question.

"agent": 
- "mid_game" if it's about what to do RIGHT NOW in a round.
- "post_game" if it's about what happened in the PAST or a general claim.

"needs_data":
- true if it needs live round data.
- false otherwise.

Input: {input}

Return ONLY JSON: {{"agent": "...", "needs_data": ...}}
"""
        )
        # Chain (LCEL) with improved parsing
        self.router_chain = self.router_prompt | self.llm | JsonOutputParser()

    def route(self, user_input):
        """
        Classifies the user input to determine the appropriate agent and data needs.

        :param user_input: The text input from the user.
        :return: A dictionary containing 'agent' and 'needs_data' keys.
        """
        try:
            return self.router_chain.invoke({"input": user_input})
        except Exception:
            # Fallback logic if JSON parsing fails
            return {"agent": "mid_game", "needs_data": True}

    def ask(self, user_input, vlm_phase=None):
        """
        Processes a user question by routing it and invoking the appropriate agent.

        :param user_input: The text input from the user.
        :param vlm_phase: Optional game phase information from the VLM.
        :return: The response from the selected agent.
        """
        route_info = self.route(user_input)
        
        data = None
        if route_info.get('needs_data', False):
            # If data is needed, we go to the data agent and come back with the data
            data = self.data_agent.fetch_data(user_input)
            
        if route_info.get('agent') == 'mid_game':
            # For mid-game, we use the fetched data as round_data
            round_data = data if data else "No live data available."
            return self.mid_game_agent.ask(round_data=round_data, question=user_input)
        else:
            # For post-game, we fetch snapshot history from the JSON file
            history = self.data_agent.get_snapshot_history_from_file()
            history_str = ""
            if history:
                for i, snap_dict in enumerate(history):
                    history_str += f"Snapshot {i} ({snap_dict.get('timestamp', 'N/A')}):\n"
                    players = snap_dict.get('players', {})
                    for pid, pstate in players.items():
                        history_str += f"  - {pid}: HP={pstate.get('hp_bucket', 'N/A')}, Weapon={pstate.get('weapon', 'N/A')}, Alive={pstate.get('alive', 'N/A')}\n"
            else:
                history_str = "No GRID data history available."
                
            return self.post_game_agent.ask(claim=user_input, data_history=history_str)

    def handle_event(self, event_type, metadata=None):
        """
        Handles autonomous events detected by the VLM or GRID pipeline.

        :param event_type: The type of event detected.
        :param metadata: Optional metadata for the event.
        :return: A response string to be communicated to the user.
        """
        if event_type == "round_ended":
            # Feedback about the game
            return self.post_game_agent.ask("The round has ended. Provide a brief, constructive feedback about the game performance and suggest improvements for the next round.")
        
        elif event_type == "player_killed_enemy" or event_type == "PLAYER_KILLED":
            # Good job + snapshot of stats
            stats = self.data_agent.fetch_data("current performance snapshot")
            tactical = self.data_agent.fetch_data("tactical conclusion")
            return f"Good job on that kill! {tactical} Here is a quick snapshot: {stats}"
        
        elif event_type == "player_died" or event_type == "PLAYER_DIED":
            # Good game + round stats
            stats = self.data_agent.fetch_data("round end statistics")
            tactical = self.data_agent.fetch_data("tactical conclusion")
            return f"Tough break. {tactical} Here are your stats for the round: {stats}"

        elif event_type == "FIRST_DEATH":
            pos = metadata.get('position') if metadata else 'Unknown'
            return f"Warning: First death of the round. Current position context: {pos}. IGL should consider rotation."
        
        elif event_type == "WEAPON_DISADVANTAGE_ENGAGEMENT":
            return "Tactical Alert: Engagement initiated with weapon disadvantage. Play for trades."

        return None







