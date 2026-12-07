from typing import Literal
from pydantic import BaseModel, Field

Domain = Literal['legal', 'financial', 'security']

class SpecialistValidationError(ValueError):
    """A validation message authored by the server, safe for repair feedback."""

class Chunk(BaseModel):
    id: str
    text: str
    page: int | None = None
    start: int
    end: int

class Finding(BaseModel):
    id: str = ''
    domain: Domain
    policy_id: str
    severity: Literal['critical', 'high', 'medium', 'low']
    title: str = Field(max_length=200)
    rationale: str = Field(max_length=3000, description=(
        'Explain an actual policy gap supported by the cited contract text. '
        'Do not claim language is missing when the quote or surrounding clause supplies it.'))
    chunk_id: str
    quote: str = Field(min_length=1, max_length=3000)
    proposed_redline: str = Field(min_length=1, max_length=3000)
    evidence_start: int = 0
    evidence_end: int = 0

class SpecialistResult(BaseModel):
    domain: Domain
    findings: list[Finding] = Field(default_factory=list, description=(
        'Only evidenced policy deviations, not a checklist of assessed rules. '
        'Return an empty list when no deviation is supported.'))
    assessed_policy_ids: list[str] = Field(default_factory=list)
    unresolved: list[str] = Field(default_factory=list)
    execution_errors: list[str] = Field(default_factory=list)

class ReviewRequest(BaseModel):
    document_id: str
    supporting_document_ids: list[str] = Field(default_factory=list, max_length=10)

class ObjectRequest(BaseModel):
    object_name: str = Field(min_length=1, max_length=1024)

class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    kind: Literal['reference', 'policy', 'contract'] = 'reference'
