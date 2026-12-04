from typing import Any
from pymongo import MongoClient
from pymongo.errors import PyMongoError
from config import AppConfig
from utils.helpers import utc_now_iso


class MongoStore:
    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self._client: MongoClient | None = None
        self._connected = False
        self._memory_trips: dict[str, dict[str, Any]] = {}
        self._memory_prefs: dict[str, Any] = {}

        if config.has_mongodb:
            try:
                client = MongoClient(config.mongodb_uri, serverSelectionTimeoutMS=2500)
                client.admin.command("ping")
                self._client = client
                self._connected = True
            except PyMongoError:
                self._client = None
                self._connected = False

    @property
    def is_connected(self) -> bool:
        return self._connected

    def _db(self):
        if not self._client:
            return None
        return self._client[self.config.mongodb_db_name]

    def save_trip(self, trip_doc: dict[str, Any]) -> tuple[bool, str]:
        trip_doc["updated_at"] = utc_now_iso()
        trip_id = trip_doc.get("trip_id")
        if not trip_id:
            return False, "Missing trip_id."

        db = self._db()
        if db is not None and self._connected:
            try:
                db["trips"].replace_one({"trip_id": trip_id}, trip_doc, upsert=True)
                return True, "Saved to MongoDB."
            except PyMongoError as exc:
                self._connected = False
                self._memory_trips[trip_id] = dict(trip_doc)
                return True, f"MongoDB write failed ({exc}); saved in session memory."

        self._memory_trips[trip_id] = dict(trip_doc)
        return True, "Saved in session memory (MongoDB not configured or offline)."

    def list_trips(self) -> list[dict[str, Any]]:
        db = self._db()
        if db is not None and self._connected:
            try:
                docs = list(db["trips"].find({}, {"_id": 0}).sort("updated_at", -1))
                return docs
            except PyMongoError:
                self._connected = False

        return sorted(
            self._memory_trips.values(),
            key=lambda d: d.get("updated_at", ""),
            reverse=True,
        )

    def delete_trip(self, trip_id: str) -> bool:
        db = self._db()
        if db is not None and self._connected:
            try:
                db["trips"].delete_one({"trip_id": trip_id})
                return True
            except PyMongoError:
                self._connected = False
        return self._memory_trips.pop(trip_id, None) is not None

    def save_preferences(self, prefs: dict[str, Any]) -> tuple[bool, str]:
        payload = {**prefs, "updated_at": utc_now_iso()}
        db = self._db()
        if db is not None and self._connected:
            try:
                db["preferences"].replace_one({"_key": "default_user"}, {"_key": "default_user", **payload}, upsert=True)
                return True, "Preferences saved to MongoDB."
            except PyMongoError as exc:
                self._connected = False
                self._memory_prefs = payload
                return True, f"MongoDB error ({exc}); saved in session memory."

        self._memory_prefs = payload
        return True, "Preferences saved in session memory."

    def load_preferences(self) -> dict[str, Any]:
        db = self._db()
        if db is not None and self._connected:
            try:
                doc = db["preferences"].find_one({"_key": "default_user"}, {"_id": 0, "_key": 0})
                if doc:
                    return doc
            except PyMongoError:
                self._connected = False
        return dict(self._memory_prefs)