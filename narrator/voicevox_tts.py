"""
VOICEVOX TTS client for Pokemon battle narration.
Handles text-to-speech synthesis and synchronized audio playback.
"""
import asyncio
import io
import struct
import tempfile
import wave
from dataclasses import dataclass
from pathlib import Path

import aiohttp


@dataclass
class VoicevoxCharacter:
    """VOICEVOX character configuration."""
    name: str
    speaker_id: int
    speed_scale: float = 1.0
    pitch_scale: float = 0.0
    intonation_scale: float = 1.0
    volume_scale: float = 2.0


# Pre-defined characters (speaker IDs from VOICEVOX)
CHARACTERS = {
    "zundamon_normal": VoicevoxCharacter("ずんだもん（ノーマル）", speaker_id=3),
    "zundamon_joy": VoicevoxCharacter("ずんだもん（あまあま）", speaker_id=1),
    "zundamon_angry": VoicevoxCharacter("ずんだもん（ツンツン）", speaker_id=7),
    "zundamon_sad": VoicevoxCharacter("ずんだもん（セクシー）", speaker_id=5),
    "metan_normal": VoicevoxCharacter("四国めたん（ノーマル）", speaker_id=2),
    "tsumugi": VoicevoxCharacter("春日部つむぎ", speaker_id=8),
    "ritsu": VoicevoxCharacter("波音リツ", speaker_id=9),
}


class VoicevoxTTS:
    """Async VOICEVOX TTS client with playback synchronization."""

    def __init__(self,
                 character: str = "zundamon_normal",
                 base_url: str = "http://localhost:50021",
                 save_audio: bool = False,
                 audio_dir: str = "./narrator_audio"):
        if character in CHARACTERS:
            self.character = CHARACTERS[character]
        else:
            raise ValueError(f"Unknown character: {character}. Available: {list(CHARACTERS.keys())}")

        self.base_url = base_url
        self.save_audio = save_audio
        self.audio_dir = Path(audio_dir)
        self._audio_count = 0

        if save_audio:
            self.audio_dir.mkdir(parents=True, exist_ok=True)

    async def _audio_query(self, session: aiohttp.ClientSession, text: str) -> dict:
        """Generate audio query from text."""
        params = {"text": text, "speaker": self.character.speaker_id}
        async with session.post(f"{self.base_url}/audio_query", params=params) as resp:
            if resp.status != 200:
                raise RuntimeError(f"VOICEVOX audio_query failed: {resp.status}")
            query = await resp.json()

        # Apply character voice settings
        query["speedScale"] = self.character.speed_scale
        query["pitchScale"] = self.character.pitch_scale
        query["intonationScale"] = self.character.intonation_scale
        query["volumeScale"] = self.character.volume_scale
        return query

    async def _synthesis(self, session: aiohttp.ClientSession, query: dict) -> bytes:
        """Synthesize audio from query."""
        params = {"speaker": self.character.speaker_id}
        async with session.post(
            f"{self.base_url}/synthesis",
            params=params,
            json=query
        ) as resp:
            if resp.status != 200:
                raise RuntimeError(f"VOICEVOX synthesis failed: {resp.status}")
            return await resp.read()

    def _get_wav_duration(self, wav_data: bytes) -> float:
        """Get duration of WAV audio in seconds."""
        with io.BytesIO(wav_data) as buf:
            with wave.open(buf, 'rb') as wf:
                frames = wf.getnframes()
                rate = wf.getframerate()
                return frames / rate

    async def _play_audio(self, wav_data: bytes) -> None:
        """Play WAV audio using afplay (macOS) and wait for completion."""
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            f.write(wav_data)
            tmp_path = f.name

        try:
            proc = await asyncio.create_subprocess_exec(
                "afplay", tmp_path,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await proc.wait()
        finally:
            Path(tmp_path).unlink(missing_ok=True)

    async def speak(self, text: str) -> float:
        """
        Synthesize and play speech. Blocks until playback is complete.

        Args:
            text: Text to speak.

        Returns:
            Duration of the audio in seconds.
        """
        if not text or not text.strip():
            return 0.0

        async with aiohttp.ClientSession() as session:
            query = await self._audio_query(session, text)
            wav_data = await self._synthesis(session, query)

        duration = self._get_wav_duration(wav_data)

        # Save audio if enabled (for video editing later)
        if self.save_audio:
            self._audio_count += 1
            save_path = self.audio_dir / f"narration_{self._audio_count:04d}.wav"
            save_path.write_bytes(wav_data)

        await self._play_audio(wav_data)
        return duration

    async def speak_lines(self, lines: list[str], pause_between: float = 0.3) -> float:
        """
        Speak multiple lines sequentially with pauses.

        Args:
            lines: List of text lines to speak.
            pause_between: Pause duration between lines in seconds.

        Returns:
            Total duration in seconds.
        """
        total = 0.0
        for i, line in enumerate(lines):
            if not line.strip():
                continue
            dur = await self.speak(line)
            total += dur
            if i < len(lines) - 1:
                await asyncio.sleep(pause_between)
                total += pause_between
        return total

    def set_character(self, character: str) -> None:
        """Switch to a different character."""
        if character in CHARACTERS:
            self.character = CHARACTERS[character]
        else:
            raise ValueError(f"Unknown character: {character}. Available: {list(CHARACTERS.keys())}")

    async def is_available(self) -> bool:
        """Check if VOICEVOX engine is running."""
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(f"{self.base_url}/speakers", timeout=aiohttp.ClientTimeout(total=3)) as resp:
                    return resp.status == 200
        except (aiohttp.ClientError, asyncio.TimeoutError):
            return False
