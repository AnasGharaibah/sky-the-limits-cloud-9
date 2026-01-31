import logging
import sys
import json
import time
import threading

from stt.stt_model import STT
from agents.brain import Brain
from tts.tts_model import TTS
from agents.VLM import VLM

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


def main():
    """
    Main entry point for the Sky Final application.
    Initializes STT, Brain (Router), VLM, and TTS, then enters a loop to
    listen for user input and monitor game events.
    """
    print("--- Sky Final: VALORANT Decision Support AI ---")

    try:
        stt = STT()
        vlm = VLM()
        brain = Brain(vlm=vlm)
        
        # Start VLM background capture thread
        vlm_thread = threading.Thread(target=vlm.producer_loop, daemon=True)
        vlm_thread.start()

        try:
            tts = TTS()
        except FileNotFoundError:
            logger.warning("TTS model files not found. Speech output will be disabled.")
            tts = None

    except Exception as e:
        logger.error(f"Failed to initialize system: {e}")
        sys.exit(1)

    print("\n✅ System ready. Sky is listening for your questions or watching for game events.")
    print("Press Ctrl+C to exit.")

    try:
        while True:
            user_text = stt.listen(timeout=0.5)

            if user_text:
                print(f"\n👤 User: {user_text}")
                print("🧠 Thinking...")

                # Capture screen and ask VLM (we will interpret output as phase)
                phase = {"mid": None}
                try:
                    vlm_json = vlm.detect_events()
                    vlm_out = json.loads(vlm_json)

                    # If your VLM already outputs {"mid": true/false} -> use it
                    if isinstance(vlm_out, dict):
                        if "mid" in vlm_out:
                            phase["mid"] = bool(vlm_out["mid"])
                        elif "mid_game" in vlm_out:
                            phase["mid"] = bool(vlm_out["mid_game"])
                        else:
                            # If your VLM does NOT provide mid/post, keep None (Brain defaults to mid_game)
                            phase["mid"] = None

                except Exception:
                    phase = {"mid": None}

                response = brain.ask(user_text, vlm_phase=phase)
                print(f"🤖 Sky: {response}")

                if tts:
                    try:
                        tts.speak(response)
                    except Exception:
                        pass

                continue

            # Watch for autonomous events
            try:
                # Use the non-blocking event detection which uses the producer thread's frames
                events_json = vlm.detect_events()
                events = json.loads(events_json)

                if isinstance(events, dict):
                    for event_type, occurred in events.items():
                        if occurred:
                            print(f"\n🔔 Event detected: {event_type}")

                            response = brain.handle_event(event_type)
                            if response:
                                print(f"🤖 Sky: {response}")
                                if tts:
                                    try:
                                        tts.speak(response)
                                    except Exception:
                                        pass

                            time.sleep(5)
                            break
                
                # ALSO check for GRID tactical events
                latest_grid_events = brain.data_agent.get_latest_events()
                if latest_grid_events:
                    for ge in latest_grid_events:
                        # Simple debouncing or checking if recently handled could be added here
                        # For now, let's assume brain handles appropriate responses
                        print(f"\n🔔 GRID Event detected: {ge.event_type}")
                        response = brain.handle_event(ge.event_type, metadata=ge.metadata)
                        if response:
                             print(f"🤖 Sky (GRID): {response}")
                             if tts:
                                 try:
                                     tts.speak(response)
                                 except Exception:
                                     pass
                    # Clear events after processing to avoid re-triggering in next loop
                    brain.data_agent.tactical_logger.event_log = brain.data_agent.tactical_logger.event_log[len(latest_grid_events):]
                
            except Exception:
                pass

    except KeyboardInterrupt:
        print("\n👋 Exiting Sky Final. Good luck in your games!")


if __name__ == "__main__":
    main()
