# ChatRoom frontend

The React client for [ChatRoom](../README.md). See the main README for what the project does and how to run the backend.

## Run it

Needs [Node.js](https://nodejs.org) 20.19+ or 22.12+, and the backend running.

```sh
npm install
npm run dev
```

| Command | What it does |
|---|---|
| `npm run dev` | Starts the development server |
| `npm run build` | Creates a production build in `dist/` |
| `npm run preview` | Serves the production build locally |
| `npm run lint` | Runs ESLint |

## Configuration

`VITE_WS_URL` in `.env` is the WebSocket address of the backend, without a trailing slash:

```sh
VITE_WS_URL=ws://localhost:8000/ws
```

If it is not set, the app uses the address above. Vite reads it at build time, so restart the development server or rebuild after changing it.

## Code

The whole interface is in `src/App.jsx`: the home, join and chat screens, and the WebSocket connection.

Built with React, Vite, Tailwind CSS and Lucide icons.
