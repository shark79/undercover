"""Reset the queue and seed it afresh: uv run -m backend.seed (npm run seed).

On Supabase this drops the resumescreener schema, the agent's saved threads with it,
so stop `npm run dev` first.
"""

from backend import db, settings

if __name__ == "__main__":
    db.reseed()
    where = "Supabase" if settings.database_url() else settings.sqlite_path()
    print(f"Reseeded {where}: 25 applications waiting")
