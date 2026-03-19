"""
NarratorPlayer: AI battle agent with TTS narration.
Plays Pokemon battles while narrating thoughts and reactions in character.
"""
import asyncio
import json
import os
from pathlib import Path
from typing import Optional

from poke_env.environment.abstract_battle import AbstractBattle
from poke_env.player.battle_order import BattleOrder
from poke_env.player.local_simulation import LocalSim
from pokechamp.llm_player import LLMPlayer

from narrator.voicevox_tts import VoicevoxTTS, CHARACTERS
from narrator.commentary import (
    CharacterProfile,
    ZUNDAMON,
    EMOTION_TO_STYLE,
    build_reaction_prompt,
    build_decision_prompt,
)


def _load_ja_mapping() -> dict[str, str]:
    """Load English->Japanese name mapping and build multiple lookup dicts."""
    mapping_path = Path(__file__).parent.parent / "showdown-ja-patch" / "ja_mapping.json"
    if not mapping_path.exists():
        print("[Narrator] Warning: ja_mapping.json not found. Names will stay in English.")
        return {}, {}

    data = json.loads(mapping_path.read_text(encoding="utf-8"))

    # Primary: exact English display name -> Japanese
    exact = {}
    for category in data.values():
        exact.update(category)

    # Secondary: lowercase no-space ID -> Japanese (for move.id, species etc.)
    id_map = {}
    for en_name, ja_name in exact.items():
        lowered = en_name.lower().replace(" ", "").replace("-", "")
        id_map[lowered] = ja_name

    return exact, id_map


# Load once at module level
_JA_NAMES, _JA_ID_MAP = _load_ja_mapping()
# Sort by length descending to replace longer names first (e.g. "Iron Crown" before "Iron")
_JA_SORTED_KEYS = sorted(_JA_NAMES.keys(), key=len, reverse=True)


def ja_name(english: str) -> str:
    """Look up Japanese name from English name or ID. Returns original if not found."""
    if english in _JA_NAMES:
        return _JA_NAMES[english]
    lowered = english.lower().replace(" ", "").replace("-", "")
    if lowered in _JA_ID_MAP:
        return _JA_ID_MAP[lowered]
    return english


def translate_to_japanese(text: str) -> str:
    """Replace English Pokemon/move/ability/item names with Japanese in text."""
    if not _JA_NAMES:
        return text

    # First pass: exact display names (longer first)
    for en_name in _JA_SORTED_KEYS:
        if en_name in text:
            text = text.replace(en_name, _JA_NAMES[en_name])

    # Second pass: replace "p1a: Name" and "p2a: Name" patterns
    import re
    def replace_player_pokemon(match):
        prefix = match.group(1)  # "p1a" or "p2a"
        name = match.group(2)
        ja = ja_name(name)
        return f"{prefix}: {ja}"

    text = re.sub(r'(p[12][a-z]?):\s*([A-Z][a-zA-Z\-\s]+?)(?=[\s\.\,\'\!]|$)', replace_player_pokemon, text)
    return text


class NarratorPlayer(LLMPlayer):
    """
    Pokemon battle agent that narrates its thinking via TTS.

    The battle flow with narration:
    1. React to previous turn's events (TTS) -> wait for audio
    2. Analyze current state & decide action (TTS) -> wait for audio
    3. Return BattleOrder (action is sent to server)
    """

    def __init__(self,
                 character: CharacterProfile = ZUNDAMON,
                 voicevox_character: str = "zundamon_normal",
                 voicevox_url: str = "http://localhost:50021",
                 save_audio: bool = True,
                 audio_dir: str = "./narrator_audio",
                 narration_enabled: bool = True,
                 **kwargs):
        super().__init__(**kwargs)

        self.character = character
        self.tts = VoicevoxTTS(
            character=voicevox_character,
            base_url=voicevox_url,
            save_audio=save_audio,
            audio_dir=audio_dir,
        )
        self.narration_enabled = narration_enabled
        self._last_turn = 0
        self._last_battle_history = ""

    async def _speak_with_emotion(self, text: str, emotion: str = "normal") -> float:
        """Speak text with emotion-appropriate voice style."""
        if not self.narration_enabled or not text:
            return 0.0

        style = EMOTION_TO_STYLE.get(emotion, "zundamon_normal")
        self.tts.set_character(style)
        return await self.tts.speak(text)

    def _get_new_battle_history(self, battle: AbstractBattle) -> str:
        """Get battle history that occurred since last check."""
        current_history = getattr(battle, 'battle_msg_history', '')
        if not current_history:
            return ""

        # Find new content since last time
        if self._last_battle_history and current_history.startswith(self._last_battle_history):
            new_part = current_history[len(self._last_battle_history):]
        else:
            new_part = current_history

        self._last_battle_history = current_history
        return new_part.strip()

    async def _narrate_reaction(self, battle: AbstractBattle) -> None:
        """Generate and speak reaction to previous turn's events."""
        new_history = self._get_new_battle_history(battle)
        if not new_history or battle.turn <= 1:
            return

        # Translate battle history to Japanese
        new_history = translate_to_japanese(new_history)

        # Ask LLM for in-character reaction
        system_prompt = self.character.to_system_prompt()
        user_prompt = build_reaction_prompt(new_history)

        try:
            llm_output = self.get_LLM_action(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                model=self.backend,
                temperature=0.7,
                max_tokens=200,
                json_format=True,
            )
            result = json.loads(llm_output)
            reaction = result.get("reaction", "")
            emotion = result.get("emotion", "normal")

            if reaction:
                await self._speak_with_emotion(reaction, emotion)

        except Exception as e:
            print(f"[Narrator] Reaction generation failed: {e}")

    async def _narrate_decision(self, battle: AbstractBattle,
                                 state_prompt: str,
                                 action_prompt: str) -> Optional[dict]:
        """Generate and speak the decision narration. Returns the action dict."""
        system_prompt = self.character.to_system_prompt()

        # Translate state prompts to Japanese
        state_prompt = translate_to_japanese(state_prompt)
        action_prompt = translate_to_japanese(action_prompt)

        # Add constraint for valid actions (keep English IDs for action parsing)
        moves = [move.id for move in battle.available_moves]
        switches = [pokemon.species for pokemon in battle.available_switches]

        # Show Japanese names in the prompt, but keep English IDs for action JSON
        moves_display = [f"{ja_name(m.id)}({m.id})" for m in battle.available_moves]
        switches_display = [f"{ja_name(p.species)}({p.species})" for p in battle.available_switches]

        constraint = "\n\n【利用可能な行動】\n"
        if moves_display:
            constraint += f"技: {', '.join(moves_display)}\n"
        if switches_display:
            constraint += f"交代: {', '.join(switches_display)}\n"
        constraint += "\n※ actionのJSONにはカッコ内の英語IDを使ってください。\n"

        user_prompt = build_decision_prompt(state_prompt, action_prompt) + constraint

        try:
            llm_output = self.get_LLM_action(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                model=self.backend,
                temperature=0.5,
                max_tokens=400,
                json_format=True,
                actions=[moves, switches],
            )
            result = json.loads(llm_output)

            analysis = result.get("analysis", "")
            decision_comment = result.get("decision_comment", "")
            emotion = result.get("emotion", "normal")
            action = result.get("action", {})

            # Speak analysis first, then decision
            lines = []
            if analysis:
                lines.append(analysis)
            if decision_comment:
                lines.append(decision_comment)

            if lines:
                for line in lines:
                    await self._speak_with_emotion(line, emotion)

            return action

        except Exception as e:
            print(f"[Narrator] Decision generation failed: {e}")
            return None

    def _action_to_order(self, action: dict, battle: AbstractBattle) -> Optional[BattleOrder]:
        """Convert action dict to BattleOrder."""
        if not action:
            return None

        if "move" in action:
            move_name = action["move"].strip().lower().replace(" ", "")
            for move in battle.available_moves:
                if move.id.lower().replace(" ", "") == move_name:
                    return self.create_order(move)

        elif "switch" in action:
            switch_name = action["switch"].strip().lower().replace(" ", "")
            for pokemon in battle.available_switches:
                if pokemon.species.lower().replace(" ", "") == switch_name:
                    return self.create_order(pokemon)

        return None

    async def choose_move(self, battle: AbstractBattle) -> BattleOrder:
        """
        Main battle decision method with narration.
        Overrides LLMPlayer.choose_move().
        Returns Awaitable[BattleOrder] - poke_env will await this automatically.
        """
        # Handle trivial cases without narration
        if battle.active_pokemon and battle.active_pokemon.fainted:
            if len(battle.available_switches) == 1:
                return BattleOrder(battle.available_switches[0])

        if (battle.active_pokemon and not battle.active_pokemon.fainted
                and len(battle.available_moves) == 1
                and len(battle.available_switches) == 0):
            return self.choose_max_damage_move(battle)

        # Step 1: React to previous turn
        await self._narrate_reaction(battle)

        # Step 2: Analyze state and decide with narration
        sim = LocalSim(
            battle,
            self.move_effect,
            self.pokemon_move_dict,
            self.ability_effect,
            self.pokemon_ability_dict,
            self.item_effect,
            self.pokemon_item_dict,
            self.gen,
            self._dynamax_disable,
            format=self.format,
            prompt_translate=self.prompt_translate,
        )

        _, state_prompt, action_prompt = sim.state_translate(battle)

        action = await self._narrate_decision(battle, state_prompt, action_prompt)
        order = self._action_to_order(action, battle)

        if order:
            return order

        # Fallback: use max damage move
        print("[Narrator] Falling back to max damage move")
        return self.choose_max_damage_move(battle)
