"""Read-only Nvoids diagnostics; never constructs a pipeline or mail provider."""
from contextlib import closing
from pathlib import Path
import sqlite3


def delivery_reservations(root):
    path = Path(root) / 'data' / 'bot_state.db'
    if not path.is_file():
        return []
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        db.row_factory = sqlite3.Row
        return [dict(id=r['message_key'], status=r['status'], run_id=r['run_id'],
                     created=r['created_at'], updated=r['updated_at'])
                for r in db.execute("SELECT * FROM outbox_reservations WHERE status IN "
                                    "('reserved','unconfirmed','needs_review') ORDER BY updated_at DESC")]
