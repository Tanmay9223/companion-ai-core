import sqlite3
import uuid
import datetime
from .init_db import DB_PATH
from .schema import ExtractedMemory

_PROTECTED_COMPANION_SUBJECTS = frozenset({"companion", "syra"})
_PROTECTED_COMPANION_PREDICATES = frozenset({
    "name", "backstory", "physical_body", "identity", "traits", "invariants", "personality",
})
MULTI_VALUED = frozenset({"hobby", "preference", "plan", "goal", "opinion", "interest", "event"})
MAX_SOURCE_TEXT_LENGTH = 2000


class MemoryStore:
    def __init__(self, db_path=DB_PATH, min_confidence: float = 0.5):
        self.db_path = db_path
        self.min_confidence = min_confidence
        
    def _insert_memory_record(self, cursor, memory_id: str, memory: ExtractedMemory, source_text: str, now: str, supersedes_id: str = None):
        subj_lower = memory.subject.strip().lower()
        namespace = "user" if (subj_lower == "user" or subj_lower.startswith("user.")) else "companion"
        bounded_source_text = (
            source_text[:MAX_SOURCE_TEXT_LENGTH]
            if source_text is not None
            else None
        )
        cursor.execute("""
            INSERT INTO memories (
                id, namespace, subject, predicate, value, memory_type,
                source_text, importance, created_at, updated_at, last_accessed_at, status, supersedes_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            memory_id,
            namespace,
            memory.subject, memory.predicate, memory.value, memory.memory_type,
            bounded_source_text, memory.importance, now, now, now, "active", supersedes_id
        ))

    def _is_blocked_memory(self, memory: ExtractedMemory) -> str | None:
        """Enforce confidence floor and protect canonical companion persona invariants."""
        if memory.confidence < self.min_confidence:
            return "blocked_low_confidence"
        subj_lower = memory.subject.strip().lower()
        pred_lower = memory.predicate.strip().lower()
        if not (subj_lower == "user" or subj_lower.startswith("user.")) and (
            subj_lower in _PROTECTED_COMPANION_SUBJECTS
            or subj_lower.startswith("companion.")
            or subj_lower.startswith("syra.")
            or pred_lower in _PROTECTED_COMPANION_PREDICATES
        ):
            return "blocked_persona_invariant"
        return None

    def _insert_single_memory(self, cursor, memory: ExtractedMemory, source_text: str, now: str):
        blocked_reason = self._is_blocked_memory(memory)
        if blocked_reason is not None:
            return None, blocked_reason

        memory_id = str(uuid.uuid4())
        
        # Phase 4: Contradiction & Duplicate Resolution
        cursor.execute(
            "SELECT id, value FROM memories WHERE subject = ? AND predicate = ? AND status = 'active'", 
            (memory.subject, memory.predicate)
        )
        existing = cursor.fetchall()
        
        if existing:
            new_val = memory.value.strip().lower()
            for old_mem in existing:
                if old_mem["value"].strip().lower() == new_val:
                    cursor.execute(
                        "UPDATE memories SET last_accessed_at = ? WHERE id = ?",
                        (now, old_mem["id"]),
                    )
                    return old_mem["id"], "duplicate"

            if memory.predicate.strip().lower() in MULTI_VALUED:
                self._insert_memory_record(cursor, memory_id, memory, source_text, now)
                return memory_id, "new"

            # Single-valued contradiction: supersede all active matches
            for old_mem in existing:
                cursor.execute(
                    "UPDATE memories SET status = 'superseded', updated_at = ? WHERE id = ?",
                    (now, old_mem["id"]),
                )
            self._insert_memory_record(
                cursor, memory_id, memory, source_text, now, supersedes_id=existing[0]["id"]
            )
            return memory_id, "superseded"
        else:
            # New memory
            self._insert_memory_record(cursor, memory_id, memory, source_text, now)
            return memory_id, "new"

    def insert_memory(self, memory: ExtractedMemory, source_text: str):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        now = datetime.datetime.now(datetime.UTC).isoformat()
        
        mem_id, status = self._insert_single_memory(cursor, memory, source_text, now)

        conn.commit()
        conn.close()
        return mem_id, status

    def insert_memories(self, memories: list[ExtractedMemory], source_text: str):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        now = datetime.datetime.now(datetime.UTC).isoformat()
        results = []
        for memory in memories:
            mem_id, status = self._insert_single_memory(cursor, memory, source_text, now)
            results.append((memory, mem_id, status))

        conn.commit()
        conn.close()
        return results

    def get_all_active_memories(self, subject: str = None, predicate: str = None):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        query = "SELECT * FROM memories WHERE status = 'active'"
        params = []

        if subject is not None:
            query += " AND subject = ?"
            params.append(subject)

        if predicate is not None:
            query += " AND predicate = ?"
            params.append(predicate)

        cursor.execute(query, params)
        rows = cursor.fetchall()
        conn.close()
        return [dict(row) for row in rows]

    def get_all_memories_with_status(self, include_superseded: bool = True):
        """Return all memories including superseded ones, for debug inspection."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        if include_superseded:
            cursor.execute("SELECT * FROM memories ORDER BY created_at DESC")
        else:
            cursor.execute("SELECT * FROM memories WHERE status != 'superseded' ORDER BY created_at DESC")
        rows = cursor.fetchall()
        conn.close()
        return [dict(row) for row in rows]

    def get_superseded_chain(self, memory_id: str):
        """Walk the supersession chain backwards from a given memory."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute("""
            WITH RECURSIVE chain AS (
                SELECT *
                FROM memories
                WHERE id = ?
                UNION ALL
                SELECT m.*
                FROM memories m
                INNER JOIN chain c ON c.supersedes_id = m.id
            )
            SELECT * FROM chain;
        """, (memory_id,))
        rows = cursor.fetchall()
        chain = [dict(row) for row in rows]
        conn.close()
        return chain

    def decay_stale_memories(self, max_age_days: int = 30):
        """Mark stale plan/event memories as 'expired' if they are older than max_age_days.

        This implements the 'decay' requirement — plans and events that have
        passed their useful window are retired from active retrieval while
        remaining in the database for historical reference.
        """
        if max_age_days < 0:
            raise ValueError("max_age_days must be non-negative.")

        now = datetime.datetime.now(datetime.UTC)
        cutoff = (now - datetime.timedelta(days=max_age_days)).isoformat()

        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute(
            """UPDATE memories
               SET status = 'expired', updated_at = ?
               WHERE status = 'active'
                 AND memory_type IN ('plan', 'event')
                 AND created_at < ?""",
            (now.isoformat(), cutoff),
        )
        expired_count = cursor.rowcount
        conn.commit()
        conn.close()
        return expired_count

