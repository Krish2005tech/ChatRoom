from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from typing import Dict, Optional
import json
import os
import unicodedata

MAX_NAME_LENGTH = 30
MAX_MESSAGE_LENGTH = 2000
RESERVED_NAMES = {"system"}

app = FastAPI()

# Websites allowed to connect. CORSMiddleware does not cover WebSockets.
ALLOWED_ORIGINS = {
    origin.strip()
    for origin in os.environ.get("ALLOWED_ORIGINS", "https://chat.krish.codes").split(",")
}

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

    def connect(self, room_code, username, websocket) -> Optional[str]:
        """Add the user. Returns an error message, or None on success."""
        room = self.active_connections.get(room_code, {})
        if username.casefold() in {u.casefold() for u in room}:
            return "A person with the same name already exists in this room"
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

    async def broadcast_to_room(self, room_code: str, message: dict, exclude: str = None):
        # list() takes a snapshot, so joins and leaves can't break the loop
        for username, connection in list(self.active_connections.get(room_code, {}).items()):
            if username != exclude:
                try:
                    await connection.send_json(message)
                except:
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
    return True

async def run_session(websocket, room_code, raw_name):
    username = clean_name(raw_name)
    if username is None:
        await reject(websocket, "Please choose a different name")
        return
    error = manager.connect(room_code, username, websocket)
    if error:
        await reject(websocket, error)
        return

    try:
        await manager.broadcast_to_room(
            room_code,
            {"type": "system", "message": f"{username} joined the room"},
            exclude=username,
        )
        while True:
            data = await websocket.receive_text()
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
async def websocket_endpoint(websocket: WebSocket, room_code: str, username: str):
    if await admit(websocket):
        await run_session(websocket, room_code, username)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)