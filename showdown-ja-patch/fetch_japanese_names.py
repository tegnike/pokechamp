"""
Fetch Japanese names for Pokemon, moves, abilities, and items from PokeAPI.
Generates a JSON mapping file for the Tampermonkey script.
"""
import asyncio
import aiohttp
import json
import re
import sys
import time
from pathlib import Path

POKEAPI_BASE = "https://pokeapi.co/api/v2"
SHOWDOWN_DATA = Path("/Users/user/WorkSpace/pokemon-showdown/data")
MAX_CONCURRENT = 30
OUTPUT_FILE = Path(__file__).parent / "ja_mapping.json"


def parse_showdown_ts(filepath: Path) -> dict[str, str]:
    """Parse a Showdown .ts data file and extract id -> English name mappings."""
    content = filepath.read_text(encoding="utf-8")
    entries = {}
    current_id = None
    for line in content.split("\n"):
        # Match top-level entry: "\tsomeid: {"
        id_match = re.match(r'^\t(\w+):\s*\{', line)
        if id_match:
            current_id = id_match.group(1)
        # Match name field: "\t\tname: "Some Name","
        name_match = re.match(r'^\t\tname:\s*"([^"]+)"', line)
        if name_match and current_id:
            entries[current_id] = name_match.group(1)
            current_id = None
    return entries


def parse_pokedex_nums(filepath: Path) -> dict[str, int]:
    """Parse pokedex.ts to get id -> national dex number."""
    content = filepath.read_text(encoding="utf-8")
    nums = {}
    current_id = None
    for line in content.split("\n"):
        id_match = re.match(r'^\t(\w+):\s*\{', line)
        if id_match:
            current_id = id_match.group(1)
        num_match = re.match(r'^\t\tnum:\s*(\d+)', line)
        if num_match and current_id:
            nums[current_id] = int(num_match.group(1))
    return nums


async def fetch_json(session: aiohttp.ClientSession, url: str, sem: asyncio.Semaphore) -> dict | None:
    async with sem:
        for attempt in range(3):
            try:
                async with session.get(url, timeout=aiohttp.ClientTimeout(total=15)) as resp:
                    if resp.status == 200:
                        return await resp.json()
                    elif resp.status == 404:
                        return None
                    elif resp.status == 429:
                        await asyncio.sleep(2 ** attempt)
                    else:
                        return None
            except (aiohttp.ClientError, asyncio.TimeoutError):
                await asyncio.sleep(1)
    return None


def extract_ja_name(data: dict) -> str | None:
    """Extract Japanese name from PokeAPI response."""
    if not data or "names" not in data:
        return None
    for name_entry in data["names"]:
        lang = name_entry.get("language", {}).get("name", "")
        if lang == "ja-Hrkt":
            return name_entry["name"]
    for name_entry in data["names"]:
        lang = name_entry.get("language", {}).get("name", "")
        if lang == "ja":
            return name_entry["name"]
    return None


async def fetch_pokemon_names(session: aiohttp.ClientSession, sem: asyncio.Semaphore,
                               pokedex: dict[str, str], nums: dict[str, int]) -> dict[str, str]:
    """Fetch Japanese Pokemon names."""
    mapping = {}
    seen_nums = set()
    tasks = []

    for pid, name in pokedex.items():
        num = nums.get(pid)
        if not num or num <= 0 or num in seen_nums:
            continue
        seen_nums.add(num)
        url = f"{POKEAPI_BASE}/pokemon-species/{num}"
        tasks.append((name, url))

    print(f"  Fetching {len(tasks)} Pokemon species...")
    results = await asyncio.gather(*[fetch_json(session, url, sem) for _, url in tasks])

    for (name, _), data in zip(tasks, results):
        ja_name = extract_ja_name(data)
        if ja_name:
            mapping[name] = ja_name

    return mapping


def to_api_id(english_name: str) -> str:
    """Convert English display name to PokeAPI ID format.
    e.g. 'Thunder Bolt' -> 'thunder-bolt', 'King's Rock' -> 'kings-rock'
    """
    s = english_name.lower()
    s = s.replace("'", "").replace("'", "")
    s = re.sub(r'[^a-z0-9]+', '-', s)
    s = s.strip('-')
    return s


async def fetch_move_names(session: aiohttp.ClientSession, sem: asyncio.Semaphore,
                           moves: dict[str, str]) -> dict[str, str]:
    """Fetch Japanese move names."""
    mapping = {}
    tasks = []

    for mid, name in moves.items():
        api_id = to_api_id(name)
        url = f"{POKEAPI_BASE}/move/{api_id}"
        tasks.append((name, url, mid))

    print(f"  Fetching {len(tasks)} moves...")
    results = await asyncio.gather(*[fetch_json(session, url, sem) for _, url, _ in tasks])

    for (name, _, mid), data in zip(tasks, results):
        ja_name = extract_ja_name(data)
        if ja_name:
            mapping[name] = ja_name

    return mapping


async def fetch_ability_names(session: aiohttp.ClientSession, sem: asyncio.Semaphore,
                              abilities: dict[str, str]) -> dict[str, str]:
    """Fetch Japanese ability names."""
    mapping = {}
    tasks = []

    for aid, name in abilities.items():
        api_id = to_api_id(name)
        url = f"{POKEAPI_BASE}/ability/{api_id}"
        tasks.append((name, url))

    print(f"  Fetching {len(tasks)} abilities...")
    results = await asyncio.gather(*[fetch_json(session, url, sem) for _, url in tasks])

    for (name, _), data in zip(tasks, results):
        ja_name = extract_ja_name(data)
        if ja_name:
            mapping[name] = ja_name

    return mapping


async def fetch_item_names(session: aiohttp.ClientSession, sem: asyncio.Semaphore,
                           items: dict[str, str]) -> dict[str, str]:
    """Fetch Japanese item names."""
    mapping = {}
    tasks = []

    for iid, name in items.items():
        api_id = to_api_id(name)
        url = f"{POKEAPI_BASE}/item/{api_id}"
        tasks.append((name, url))

    print(f"  Fetching {len(tasks)} items...")
    results = await asyncio.gather(*[fetch_json(session, url, sem) for _, url in tasks])

    for (name, _), data in zip(tasks, results):
        ja_name = extract_ja_name(data)
        if ja_name:
            mapping[name] = ja_name

    return mapping


async def main():
    print("=== Pokemon Showdown Japanese Name Fetcher ===\n")

    # Parse Showdown data files
    print("Parsing Showdown data files...")
    pokedex = parse_showdown_ts(SHOWDOWN_DATA / "pokedex.ts")
    nums = parse_pokedex_nums(SHOWDOWN_DATA / "pokedex.ts")
    moves = parse_showdown_ts(SHOWDOWN_DATA / "moves.ts")
    abilities = parse_showdown_ts(SHOWDOWN_DATA / "abilities.ts")
    items = parse_showdown_ts(SHOWDOWN_DATA / "items.ts")

    print(f"  Pokemon: {len(pokedex)}, Moves: {len(moves)}, Abilities: {len(abilities)}, Items: {len(items)}")

    sem = asyncio.Semaphore(MAX_CONCURRENT)
    connector = aiohttp.TCPConnector(limit=MAX_CONCURRENT)

    async with aiohttp.ClientSession(connector=connector) as session:
        start = time.time()

        print("\nFetching Japanese names from PokeAPI...")
        pokemon_ja = await fetch_pokemon_names(session, sem, pokedex, nums)
        print(f"  -> Got {len(pokemon_ja)} Pokemon names")

        move_ja = await fetch_move_names(session, sem, moves)
        print(f"  -> Got {len(move_ja)} move names")

        ability_ja = await fetch_ability_names(session, sem, abilities)
        print(f"  -> Got {len(ability_ja)} ability names")

        item_ja = await fetch_item_names(session, sem, items)
        print(f"  -> Got {len(item_ja)} item names")

        elapsed = time.time() - start
        print(f"\nDone in {elapsed:.1f}s")

    # Build final mapping
    result = {
        "pokemon": pokemon_ja,
        "moves": move_ja,
        "abilities": ability_ja,
        "items": item_ja,
    }

    OUTPUT_FILE.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    total = sum(len(v) for v in result.values())
    print(f"\nSaved {total} translations to {OUTPUT_FILE}")


if __name__ == "__main__":
    asyncio.run(main())
