import re
import sqlite3
from .init_db import DB_PATH

STOP_WORDS = frozenset({
    "user",
    "a", "an", "the", "and", "or", "but", "if", "in", "on", "at", "to", "for",
    "of", "with", "by", "from", "as", "is", "am", "are", "was", "were", "be",
    "been", "being", "do", "does", "did", "have", "has", "had", "my", "me",
    "your", "you", "our", "us", "his", "her", "its", "their", "them", "this",
    "that", "these", "those", "it", "he", "she", "we", "they", "who", "whom",
    "what", "which", "where", "when", "why", "how", "can", "could", "will",
    "would", "shall", "should", "may", "might", "must", "about", "into",
    "over", "after", "before", "between", "so", "no", "not", "very", "just",
    "now", "still", "tell", "something", "thing", "things", "all", "any",
    "some", "there", "here",
})


def _extract_field_tokens(text: str) -> tuple[set[str], set[str]]:
    raw_tokens = set(re.findall(r"\b\w+\b", text.lower()))
    split_tokens = set()
    for token in raw_tokens:
        if "_" in token:
            split_tokens.update(part for part in token.split("_") if part)
    return raw_tokens, split_tokens


class MemoryRetriever:
    def __init__(self, db_path=DB_PATH):
        self.db_path = db_path
        
    def retrieve_relevant_memories(self, query: str, top_k: int = 3):
        # MVP Retrieval Strategy: Whole-word keyword matching + importance + recency
        keywords = {
            word for word in re.findall(r"\b\w+\b", query.lower())
            if len(word) >= 2 and word not in STOP_WORDS
        }
        
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        
        sql_query = "SELECT *, CAST(julianday('now') - julianday(last_accessed_at) AS INTEGER) as days_old FROM memories WHERE status = 'active'"
        params = []

        if keywords:
            keyword_conditions = []
            for kw in keywords:
                escaped = kw.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                like_pattern = f"%{escaped}%"
                keyword_conditions.append(
                    "(subject LIKE ? ESCAPE '\\' OR predicate LIKE ? ESCAPE '\\' "
                    "OR value LIKE ? ESCAPE '\\' OR IFNULL(source_text, '') LIKE ? ESCAPE '\\' "
                    "OR memory_type LIKE ? ESCAPE '\\')"
                )
                params.extend([like_pattern] * 5)

            combined_keyword_conds = " OR ".join(keyword_conditions)
            sql_query += f" AND (importance > 0.8 OR {combined_keyword_conds})"
        else:
            sql_query += " AND importance > 0.8"

        cursor.execute(sql_query, params)
        rows = cursor.fetchall()
        conn.close()
        
        scored_memories = []
        
        for row in rows:
            memory = dict(row)
            # Whole-word keyword score across textual fields (split on '_' for non-underscore queries)
            text_to_search = (
                f"{memory['subject']} {memory['predicate']} {memory['value']} "
                f"{memory.get('source_text') or ''} {memory.get('memory_type') or ''}"
            )
            raw_tokens, split_tokens = _extract_field_tokens(text_to_search)
            keyword_score = sum(
                1 for kw in keywords
                if (kw in raw_tokens if "_" in kw else (kw in raw_tokens or kw in split_tokens))
            ) * 1.5
            
            # Recency penalty
            days_old = memory.get('days_old')
            if days_old is not None:
                # use max(0, days_old) just in case
                days_old = max(0, days_old)
                recency_penalty = min(days_old * 0.05, 0.5)
            else:
                recency_penalty = 0.0
                
            # Importance weight
            importance = memory.get('importance', 0.5)
            
            final_score = keyword_score + importance - recency_penalty
            
            # Require at least some keyword overlap unless it's a critical identity fact
            if keyword_score > 0 or importance > 0.8:
                scored_memories.append((final_score, memory))
                
        # Sort descending by score
        scored_memories.sort(key=lambda x: x[0], reverse=True)
        return [m[1] for m in scored_memories[:top_k]]
