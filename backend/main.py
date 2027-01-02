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

# Store active rooms: {room_code: {username: websocket}}
rooms: Dict[str, Dict[str, WebSocket]] = {}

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

    async def connect(self, room_code: str, username: str, websocket: WebSocket):
        # Create room if it doesn't exist
        if room_code not in self.active_connections:
            self.active_connections[room_code] = {}
        
        # Check if username already exists (case-insensitive)
        existing_users = [u.casefold() for u in self.active_connections[room_code].keys()]
        if username.casefold() in existing_users:
            await websocket.send_json({
                "type": "error",
                "message": "A person with the same name already exists in this room"
            })
            await websocket.close()
            return False
        
        # Add user to room
        self.active_connections[room_code][username] = websocket
        
        # Notify others
        await self.broadcast_to_room(
            room_code,
            {
                "type": "system",
                "message": f"{username} joined the room"
            },
            exclude=username
        )
        
        return True

    def disconnect(self, room_code: str, username: str):
        if room_code in self.active_connections:
            if username in self.active_connections[room_code]:
                del self.active_connections[room_code][username]
            
            # Remove room if empty
            if not self.active_connections[room_code]:
                del self.active_connections[room_code]

    async def broadcast_to_room(self, room_code: str, message: dict, exclude: str = None):
        if room_code not in self.active_connections:
            return
        
        for username, connection in self.active_connections[room_code].items():
            if username != exclude:
                try:
                    await connection.send_json(message)
                except:
                    pass

    async def send_to_user(self, room_code: str, username: str, message: dict):
        if room_code in self.active_connections:
            if username in self.active_connections[room_code]:
                try:
                    await self.active_connections[room_code][username].send_json(message)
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

@app.websocket("/ws/{room_code}/{username}")
async def websocket_endpoint(websocket: WebSocket, room_code: str, username: str):
    if not await admit(websocket):
        return

    username = clean_name(username)
    if username is None:
        await reject(websocket, "Please choose a different name")
        return

    # Try to connect
    connected = await manager.connect(room_code, username, websocket)
    
    if not connected:
        return
    
    try:
        while True:
            # Receive message from client
            data = await websocket.receive_text()
            text = parse_message(data)
            if text is None:
                continue
            # Broadcast message to all users in the room
            await manager.broadcast_to_room(
                room_code, {"type": "message", "name": username, "message": text}
            )
    
    except WebSocketDisconnect:
        # User disconnected
        manager.disconnect(room_code, username)
        await manager.broadcast_to_room(
            room_code,
            {
                "type": "system",
                "message": f"{username} left the room"
            }
        )
    except Exception as e:
        print(f"Error: {e}")
        manager.disconnect(room_code, username)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)