from typing import List, Literal
from pydantic import BaseModel, Field, field_validator

MemoryType = Literal[
    "identity",
    "relationship",
    "employment",
    "preference",
    "plan",
    "goal",
    "event",
    "interest",
]


class ExtractedMemory(BaseModel):
    subject: str = Field(
        description="The canonical entity (e.g., 'user', 'user.sister.Neha', 'companion')",
        min_length=1,
        max_length=120,
    )
    predicate: str = Field(
        description="The relationship or property (e.g., 'employer', 'preference_weather')",
        min_length=1,
        max_length=80,
    )
    value: str = Field(
        description="The specific value of the fact",
        min_length=1,
        max_length=500,
    )
    memory_type: MemoryType = Field(
        description="Category: identity, relationship, employment, preference, plan, goal, event, interest"
    )
    importance: float = Field(
        description="Scale 0.0 to 1.0 on how important this fact is long-term",
        ge=0.0,
        le=1.0,
    )
    confidence: float = Field(
        description="Scale 0.0 to 1.0 on how confident you are this is a factual statement",
        ge=0.0,
        le=1.0,
    )

    @field_validator("subject", "predicate", "value")
    @classmethod
    def must_not_be_blank(cls, v: str) -> str:
        stripped = v.strip()
        if not stripped:
            raise ValueError("Field must not be blank or whitespace-only.")
        return stripped


class ExtractionResult(BaseModel):
    is_memory_worthy: bool = Field(
        description="True if the message contains durable facts worth remembering, False if it is just casual conversation"
    )
    memories: List[ExtractedMemory] = Field(
        description="List of extracted memories, empty if none"
    )
