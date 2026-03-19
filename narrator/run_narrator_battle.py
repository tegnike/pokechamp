"""
Run a Pokemon battle with AI narrator commentary.
The AI character narrates its thinking process via VOICEVOX TTS.

Usage:
    uv run python narrator/run_narrator_battle.py
    uv run python narrator/run_narrator_battle.py --character zundamon --backend gpt-4o --opponent abyssal
"""
import asyncio
import argparse
import os
import sys

# Add project root to path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from common import *
from poke_env.player.team_util import get_llm_player, load_random_team
from poke_env.ps_client.account_configuration import AccountConfiguration
from narrator.narrator_player import NarratorPlayer
from narrator.voicevox_tts import VoicevoxTTS
from narrator.commentary import ZUNDAMON


async def main():
    parser = argparse.ArgumentParser(description="Pokemon Battle with AI Narrator")

    # Narrator settings
    parser.add_argument("--character", default="zundamon", choices=["zundamon"],
                        help="Narrator character")
    parser.add_argument("--voicevox_style", default="zundamon_normal",
                        help="VOICEVOX voice style")
    parser.add_argument("--voicevox_url", default="http://localhost:50021",
                        help="VOICEVOX engine URL")
    parser.add_argument("--save_audio", action="store_true", default=True,
                        help="Save narration audio files")

    # Battle settings
    parser.add_argument("--backend", default="gpt-4o",
                        help="LLM backend for the narrator agent")
    parser.add_argument("--opponent_name", default="abyssal",
                        choices=["pokellmon", "abyssal", "max_power", "random"])
    parser.add_argument("--opponent_backend", default="gpt-4o-mini",
                        help="LLM backend for opponent (if applicable)")
    parser.add_argument("--battle_format", default="gen9ou",
                        choices=["gen9ou", "gen9randombattle", "gen9vgc2025regi"])
    parser.add_argument("--temperature", type=float, default=0.3)
    parser.add_argument("--N", type=int, default=1, help="Number of battles")

    args = parser.parse_args()

    # Check VOICEVOX
    tts_check = VoicevoxTTS(character=args.voicevox_style, base_url=args.voicevox_url)
    if not await tts_check.is_available():
        print("=" * 50)
        print("ERROR: VOICEVOX engine is not running!")
        print(f"Expected at: {args.voicevox_url}")
        print("")
        print("Please start VOICEVOX first:")
        print("  1. Download from https://voicevox.hiroshiba.jp/")
        print("  2. Launch the VOICEVOX app")
        print("  3. The engine starts automatically on port 50021")
        print("=" * 50)
        return

    print("=" * 50)
    print("  Pokemon Battle Narrator")
    print(f"  Character: {ZUNDAMON.name}")
    print(f"  Backend: {args.backend}")
    print(f"  Opponent: {args.opponent_name}")
    print(f"  Format: {args.battle_format}")
    print("=" * 50)

    # Opening narration
    opening_tts = VoicevoxTTS(
        character=args.voicevox_style,
        base_url=args.voicevox_url,
        save_audio=args.save_audio,
    )
    await opening_tts.speak("ポケモンバトル、はじまるのだ！がんばるのだ！")

    # Create narrator player
    narrator = NarratorPlayer(
        character=ZUNDAMON,
        voicevox_character=args.voicevox_style,
        voicevox_url=args.voicevox_url,
        save_audio=args.save_audio,
        battle_format=args.battle_format,
        backend=args.backend,
        temperature=args.temperature,
        prompt_algo="io",
        log_dir="./battle_log/narrator",
        server_configuration=None,
        account_configuration=AccountConfiguration(f"narrator{PNUMBER1}", None),
    )

    # Create opponent
    opponent_args = argparse.Namespace(
        temperature=args.temperature,
        battle_format=args.battle_format,
        log_dir="./battle_log/narrator",
        device=0,
    )
    opponent = get_llm_player(
        opponent_args,
        args.opponent_backend,
        "io",
        args.opponent_name,
        PNUMBER1=PNUMBER1 + "2",
        battle_format=args.battle_format,
    )

    # Set teams
    if "random" not in args.battle_format:
        narrator.update_team(load_random_team())
        opponent.update_team(load_random_team(id=1))

    # Run battles
    for i in range(args.N):
        print(f"\n--- Battle {i+1}/{args.N} ---")
        await narrator.battle_against(opponent, n_battles=1)

        # Update teams for next battle
        if "random" not in args.battle_format:
            narrator.update_team(load_random_team())
            opponent.update_team(load_random_team(id=1))

    # Results
    print("\n" + "=" * 50)
    print(f"Results: {narrator.n_won_battles}W - "
          f"{narrator.n_lost_battles}L - "
          f"{narrator.n_tied_battles}T")

    # Closing narration
    if narrator.n_won_battles > narrator.n_lost_battles:
        await opening_tts.speak("やったのだ！勝ったのだ！ボクの勝利なのだ！")
    else:
        await opening_tts.speak("負けちゃったのだ…でも次はがんばるのだ！")


if __name__ == "__main__":
    asyncio.run(main())
