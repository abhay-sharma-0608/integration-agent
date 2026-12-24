# Integration Agent

Keeps a shop, a stock app and an accounts app in sync. When one of them changes and starts refusing orders, the agent finds the cause and suggests a fix. Code tests the fix, a person approves it, and the failed orders are sent again without doing anything twice.

**Live demo:** https://integration-agent.vercel.app

The three apps, their customers and their orders are made up.

## What you can break

| Change | What happens |
|---|---|
| The shop renames a product code | The stock app refuses it. The fix maps the new code to the old one. |
| The accounts app renames a field | It refuses invoices. The fix sends the field under its new name. |
| The shop writes prices as text | The accounts app wants numbers. The fix converts them. |
| A reply gets lost | The order is sent again with the same receipt, so stock is reserved only once. |
| An item runs out | No setting can fix that, so it goes to a person. |

## How it stays safe

- **The AI can only suggest.** A fix is data, not code, and there are three kinds: map an item code, rename a field, read prices written as text.
- **Code tests every fix** on the stored orders, without sending anything. A fix that doesn't solve the problem, or breaks an order that works, is sent back to the AI with the reason. After three tries a person takes over.
- **A person approves each fix**, it is tested again at that moment, and it can be undone. Undoing affects new orders, not ones already sent.
- **Nothing is done twice.** Each order has one receipt per app, and the app's work and its receipt are saved together. If the server stops halfway through an order, it is finished the next time the page loads.
- **It works without AI.** With no key, or when the free limit is used up, fixed rules handle the plain cases, and the screen says so.
- **Visitors are separate.** Each browser gets its own demo, which is erased after a day.

## Run it

Needs Python 3.13 and Node 22.

```
cd backend
pip install -e ".[dev]"
uvicorn app.main:app --port 8020
```

```
cd frontend
npm install
npm run dev
```

Open http://localhost:3020. To use AI, copy `backend/.env.example` to `backend/.env` and add a free Groq key.

Tests: `pytest` in `backend`. Set `TEST_TURSO=1` to run them through the online database's code.

## Put it online

The repository deploys to Vercel as it is. Add `GROQ_API_KEY`, `TURSO_DATABASE_URL` and `TURSO_AUTH_TOKEN` to the project. Each internet connection, visitor and day has a limit on AI requests, so the free plan lasts.

## Limits of this version

- The apps are simulated inside one server, so there are no real network calls between them.
- Only the three kinds of fix above are possible.
- The real AI has been tried on only six problems, two of them with trick instructions hidden in the order. It got all six right, but that is too few to give an accuracy figure.
