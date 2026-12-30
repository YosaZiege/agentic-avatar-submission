"""Drive the mentor WebSocket from the terminal (roadmap day 15 demo).

Start the backend first, ideally in mock mode:
    cd backend && LLM_PROVIDER=mock uv run uvicorn app.main:app --port 8000
Then:
    uv run --project backend python scripts/demo_ws.py
"""

from __future__ import annotations

import argparse
import asyncio
import json

import websockets

BUGGY = '''def append_item(value, items=[]):
    items.append(value)
    return items
'''


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="ws://localhost:8000/ws/demo")
    parser.add_argument("--code", default=BUGGY)
    args = parser.parse_args()

    async with websockets.connect(args.url) as socket:
        await socket.send(json.dumps({"type": "analyze", "code": args.code, "filename": "main.py"}))
        async for raw in socket:
            event = json.loads(raw)
            kind = event.get("kind")
            if kind == "status":
                print(f"[status] {event.get('status')}")
                if event.get("status") == "done":
                    break
            elif kind == "speech":
                print(f"[speech] {event.get('speech')}")
            elif kind == "panel":
                panel = event.get("panel") or {}
                print(f"[panel:{panel.get('kind')}] {panel.get('title')}")
            elif kind == "highlight":
                highlight = event.get("highlight") or {}
                print(f"[highlight] lines {highlight.get('lines')} ({highlight.get('kind')})")
            elif kind == "citations":
                print(f"[citations] {[c.get('chunk_id') for c in event.get('citations', [])]}")
            elif kind == "error":
                print(f"[error] {event.get('error')}")


if __name__ == "__main__":
    asyncio.run(main())
