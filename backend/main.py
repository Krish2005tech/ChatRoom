from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from collections import deque
from typing import Dict, Optional
import asyncio
import json
import os
import time
import unicodedata

MAX_NAME_LENGTH = 30
MAX_MESSAGE_LENGTH = 2000
MAX_ROOM_SIZE = 50
MAX_ROOMS = 1000
SEND_TIMEOUT = 5  # seconds
ROOM_CODE_LENGTH = 10
ROOM_CODE_ALPHABET = set("0123456789ABCDEFGHJKMNPQRSTVWXYZ")
RESERVED_NAMES = {"system"}

app = FastAPI()

# Websites allowed to connect. CORSMiddleware does not cover WebSockets.
ALLOWED_ORIGINS = {
    origin.strip()
    for origin in os.environ.get("ALLOWED_ORIGINS", "https://chat.krish.codes").split(",")
}

class RateLimiter:
    def __init__(self, limit: int, window: float):
        self.limit = limit
        self.window = window
        self.hits: Dict[str, deque] = {}

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        if len(self.hits) > 10_000:  # forget idle keys so memory can't grow forever
            self.hits = {k: h for k, h in self.hits.items() if h[-1] > now - self.window}
        hits = self.hits.setdefault(key, deque())
        while hits and hits[0] <= now - self.window:
            hits.popleft()
        if len(hits) >= self.limit:
            return False
        hits.append(now)
        return True


connection_limiter = RateLimiter(limit=20, window=60)

def clean_name(raw: str) -> Optional[str]:
    name = " ".join(unicodedata.normalize("NFKC", raw).split())
    if not 1 <= len(name) <= MAX_NAME_LENGTH:
        return None
    # Letters, combining marks (needed for Hindi etc.) and digits, plus " .'-_"
    if not all(unicodedata.category(c)[0] in "LMN" or c in " .'-_" for c in name):
        return None
    if name.casefold() in RESERVED_NAMES:
        return None
    return name

def valid_room_code(code: str) -> bool:
    return len(code) == ROOM_CODE_LENGTH and set(code) <= ROOM_CODE_ALPHABET

def parse_message(data: str) -> Optional[str]:
    """Return the message text, or None if the payload is not valid."""
    try:
        payload = json.loads(data)
    except (ValueError, RecursionError):
        return None
    if not isinstance(payload, dict) or payload.get("type") != "message":
        return None
    text = payload.get("message")
    if not isinstance(text, str):
        return None
    text = text.strip()
    if not 1 <= len(text) <= MAX_MESSAGE_LENGTH:
        return None
    return text

class ConnectionManager:
    def __init__(self):
        self.active_connections: Dict[str, Dict[str, WebSocket]] = {}

    def connect(self, room_code, username, websocket, action) -> Optional[str]:
        """Add the user. Returns an error message, or None on success."""
        room = self.active_connections.get(room_code)
        if action == "create":
            if room is not None:
                return "That room already exists, please try again"
            if len(self.active_connections) >= MAX_ROOMS:
                return "The server is full, please try again later"
            room = {}
        elif room is None:
            return "Room not found"
        if username.casefold() in {u.casefold() for u in room}:
            return "A person with the same name already exists in this room"
        if len(room) >= MAX_ROOM_SIZE:
            return "This room is full"
        room[username] = websocket
        self.active_connections[room_code] = room
        return None

    def disconnect(self, room_code, username, websocket):
        room = self.active_connections.get(room_code)
        if room is None or room.get(username) is not websocket:
            return
        del room[username]
        if not room:
            del self.active_connections[room_code]

    async def broadcast_to_room(self, room_code, message, exclude=None):
        # list() takes a snapshot, so joins and leaves can't break the loop
        members = list(self.active_connections.get(room_code, {}).items())
        await asyncio.gather(*(
            self._send(room_code, username, connection, message)
            for username, connection in members
            if username != exclude
        ))

    async def _send(self, room_code, username, connection, message):
        try:
            await asyncio.wait_for(connection.send_json(message), SEND_TIMEOUT)
        except Exception:
            # Broken or too slow: drop this client, not the whole room
            self.disconnect(room_code, username, connection)
            try:
                await asyncio.wait_for(connection.close(code=1011), 1)
            except Exception:
                pass

manager = ConnectionManager()

@app.get("/")
async def root():
    return {"message": "Chatroom API is running"}

async def reject(websocket: WebSocket, message: str):
    await websocket.send_json({"type": "error", "message": message})
    await websocket.close(code=1008)

async def admit(websocket: WebSocket) -> bool:
    if websocket.headers.get("origin") not in ALLOWED_ORIGINS:
        await websocket.close(code=1008)  # before accept(): refused with HTTP 403
        return False
    await websocket.accept()
    ip = websocket.client.host if websocket.client else "unknown"
    if not connection_limiter.allow(ip):
        await reject(websocket, "Too many attempts, please wait a minute")
        return False
    return True

async def run_session(websocket, room_code, raw_name, action):
    username = clean_name(raw_name)
    if username is None:
        await reject(websocket, "Please choose a different name")
        return
    if not valid_room_code(room_code):
        await reject(websocket, "Invalid room code")
        return
    error = manager.connect(room_code, username, websocket, action)
    if error:
        await reject(websocket, error)
        return

    message_limiter = RateLimiter(limit=10, window=5)
    try:
        await manager.broadcast_to_room(
            room_code,
            {"type": "system", "message": f"{username} joined the room"},
            exclude=username,
        )
        while True:
            data = await websocket.receive_text()
            if not message_limiter.allow("messages"):
                await websocket.send_json(
                    {"type": "system", "message": "You are sending messages too fast"}
                )
                continue
            text = parse_message(data)
            if text is None:
                continue
            await manager.broadcast_to_room(
                room_code, {"type": "message", "name": username, "message": text}
            )
    except WebSocketDisconnect:
        pass
    except Exception as e:
        print(f"Error: {type(e).__name__}")
    finally:
        manager.disconnect(room_code, username, websocket)
        await manager.broadcast_to_room(
            room_code, {"type": "system", "message": f"{username} left the room"}
        )

@app.websocket("/ws/{room_code}/{username}")
async def websocket_endpoint(websocket: WebSocket, room_code: str, username: str, action: str = "join"):
    if await admit(websocket):
        await run_session(websocket, room_code, username, action)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000, ws_max_size=16384)
