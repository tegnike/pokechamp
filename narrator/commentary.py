"""
AI character commentary generator for Pokemon battles.
Generates in-character narration text from battle states.
"""
import json
from dataclasses import dataclass, field


@dataclass
class CharacterProfile:
    """AI character personality profile for commentary generation."""
    name: str
    personality: str
    speech_style: str
    catchphrase: str = ""
    first_person: str = "ボク"
    examples: list[str] = field(default_factory=list)

    def to_system_prompt(self) -> str:
        prompt = f"""あなたは「{self.name}」というキャラクターです。ポケモンバトルの実況・解説をしてください。

【キャラクター設定】
- 名前: {self.name}
- 性格: {self.personality}
- 口調: {self.speech_style}
- 一人称: {self.first_person}
"""
        if self.catchphrase:
            prompt += f"- 口癖: {self.catchphrase}\n"

        if self.examples:
            prompt += "\n【セリフ例】\n"
            for ex in self.examples:
                prompt += f"- 「{ex}」\n"

        prompt += """
【ルール】
- 必ずキャラクターの口調で話すこと
- 1つのセリフは30文字以内に収めること（TTSで自然に聞こえる長さ）
- ポケモン名や技名は日本語で言うこと
- 実況として盛り上がるように感情を込めること
- バトルの戦略的な分析も含めること
"""
        return prompt


# Pre-defined character profiles
ZUNDAMON = CharacterProfile(
    name="ずんだもん",
    personality="元気で好奇心旺盛、ちょっとおっちょこちょい",
    speech_style="語尾に「のだ」「なのだ」を付ける。明るくハキハキした口調",
    catchphrase="〜なのだ！",
    first_person="ボク",
    examples=[
        "ボクの番なのだ！ここは攻めるのだ！",
        "うわぁ、効果抜群なのだ！痛いのだ！",
        "ここはタイプ相性を考えて交代するのだ！",
        "やったのだ！相手を倒したのだ！",
        "まずい状況なのだ…でも諦めないのだ！",
    ],
)

CUSTOM_CHARACTER_TEMPLATE = CharacterProfile(
    name="カスタムキャラ",
    personality="ここにキャラの性格を書く",
    speech_style="ここにキャラの口調を書く",
    first_person="私",
    examples=[],
)


def build_reaction_prompt(battle_history_last_turn: str) -> str:
    """Build prompt for reacting to the previous turn's events."""
    return f"""前のターンで以下のことが起きました。キャラクターとしてリアクションしてください。

{battle_history_last_turn}

以下のJSON形式で回答してください:
{{
  "reaction": "前ターンの結果へのリアクション（1-2文）",
  "emotion": "normal|joy|angry|sad|surprised"
}}"""


def build_decision_prompt(state_prompt: str, action_prompt: str) -> str:
    """Build prompt for narrating the decision-making process."""
    return f"""現在のバトル状況を分析し、行動を決定してください。キャラクターとして思考過程を実況してください。

{state_prompt}
{action_prompt}

以下のJSON形式で回答してください:
{{
  "analysis": "現状の分析コメント（1文）",
  "decision_comment": "選んだ行動についてのコメント（1文）",
  "action": {{"move": "技名"}} または {{"switch": "ポケモン名"}},
  "emotion": "normal|joy|angry|sad|surprised"
}}"""


# Emotion -> VOICEVOX character style mapping
EMOTION_TO_STYLE = {
    "normal": "zundamon_normal",
    "joy": "zundamon_joy",
    "angry": "zundamon_angry",
    "sad": "zundamon_sad",
    "surprised": "zundamon_normal",
}
