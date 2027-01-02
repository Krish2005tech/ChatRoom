# ChatRoom

Real-time chat rooms with no sign-up. Enter a name, create a room and share its 10-character code.

**Demo:** https://chat.krish.codes

## Features

- Create a room, or join one with its code
- Messages arrive instantly over WebSockets
- Notices when someone joins or leaves
- Names are unique within a room, ignoring case
- Light and dark themes

## How it works

The React frontend opens a WebSocket to a FastAPI server at `/ws/{room_code}/{name}?action=create`, or `action=join` for an existing room. The server keeps the open connections for each room in memory and passes every message to everyone in that room. An empty room is removed. Messages are never stored.

## Run it locally

Needs Python 3.10+ and [Node.js](https://nodejs.org) 20.19+ or 22.12+.

```sh
git clone https://github.com/Krish2005tech/ChatRoom.git
cd ChatRoom
```

**Backend**, on http://localhost:8000:

```sh
cd backend
pip install -r requirements.txt
ALLOWED_ORIGINS=http://localhost:5173 python main.py
```

In PowerShell, replace the last line with:

```powershell
$env:ALLOWED_ORIGINS = "http://localhost:5173"
python main.py
```

`ALLOWED_ORIGINS` is a comma-separated list of the websites that may connect. It defaults to the demo site.

**Frontend**, in a second terminal:

```sh
cd frontend
cp .env.example .env
npm install
npm run dev
```

Open the address Vite prints in two tabs to chat with yourself.

The frontend finds the server through `VITE_WS_URL`. For local use, `.env.example` already has the right value. `frontend/.env` is not in Git, so when deploying, set `VITE_WS_URL` to your server's `wss://` address in your host's settings.

When you start the server with the `uvicorn` command instead of `python main.py`, add `--ws-max-size 16384` to keep the message size limit. Behind a proxy, also set `--forwarded-allow-ips` to the proxy's address. Otherwise all users share one connection limit.

## Messages

| Direction | JSON |
|---|---|
| Client to server | `{"type": "message", "message": "hi"}` |
| Server to client | `{"type": "message", "name": "Ann", "message": "hi"}` |
| Server to client | `{"type": "system", "message": "Bob joined the room"}` |
| Server to client | `{"type": "error", "message": "..."}` when you can't join, for example because the name is taken or the room doesn't exist |

## Known limits

- Each IP address can connect 20 times a minute, and each user can send 10 messages every 5 seconds.
- A room holds up to 50 people, and a message up to 2,000 characters.
- There is no history: you only see messages sent while you are connected.
- There are no accounts or passwords. Anyone with the code can join, so do not share anything private.
- Rooms live in one server process, so a restart closes them all.
