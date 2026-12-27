import json
import sqlite3
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator


class Expense(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount_paise: StrictInt = Field(gt=0, le=100_000_000)
    category: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9 &-]{0,29}$")
    date: date

    @field_validator("date", mode="before")
    @classmethod
    def iso_date(cls, value):
        if isinstance(value, str) and len(value) == 10 and date.fromisoformat(value).isoformat() == value:
            return value
        raise ValueError("Use an ISO calendar date")


def create_app(folder: Path, config_folder: Path, mutation=False):
    contract = json.loads((config_folder / "expense-contract.v1.json").read_text(encoding="utf-8"))
    dashboard = json.loads((config_folder / "dashboard.v1.json").read_text(encoding="utf-8"))
    app = FastAPI(title=dashboard["title"])
    database = folder / "expenses.db"

    @contextmanager
    def connect():
        database.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(database)
        connection.row_factory = sqlite3.Row
        try:
            with connection:
                connection.execute("CREATE TABLE IF NOT EXISTS expenses "
                                   "(id TEXT PRIMARY KEY, amount_paise INTEGER, category TEXT, date TEXT)")
                yield connection
        finally:
            connection.close()

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(Path(__file__).with_name("index.html"))

    @app.get("/config")
    def configuration():
        return dashboard

    @app.post("/expenses", status_code=201)
    def add(body: Expense):
        item = dict(id=str(uuid4()), **body.model_dump(mode="json"))
        with connect() as db:
            db.execute("INSERT INTO expenses VALUES (:id,:amount_paise,:category,:date)", item)
        return item

    @app.get("/expenses")
    def expenses(month: str = Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")):
        with connect() as db:
            rows = db.execute("SELECT * FROM expenses WHERE substr(date,1,7) = ? ORDER BY date DESC, id",
                              (month,)).fetchall()
        return [dict(row) for row in rows]

    @app.delete("/expenses/{expense_id}", status_code=204)
    def remove(expense_id: str):
        with connect() as db:
            result = db.execute("DELETE FROM expenses WHERE id = ?", (expense_id,))
            if not result.rowcount:
                raise HTTPException(404, "Expense not found")

    @app.get("/totals")
    def totals(month: str = Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")):
        monthly = contract["group_by"] == "month" and not mutation
        clause, values = ("WHERE substr(date,1,7) = ?", (month,)) if monthly else ("", ())
        with connect() as db:
            rows = db.execute(f"SELECT category, SUM(amount_paise) AS total FROM expenses {clause} GROUP BY category",
                              values).fetchall()
        return {row["category"]: row["total"] for row in rows}

    return app


def launch():
    import uvicorn
    root = Path(__file__).resolve().parent
    uvicorn.run(create_app(root / ".local", root / "config"), host="127.0.0.1", port=8080)


if __name__ == "__main__":
    launch()
