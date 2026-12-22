from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field, model_validator

from trace_bite.api import Input
from trace_bite.knowledge import get_retriever
from trace_bite.security import Principal, require_role

router = APIRouter(prefix="/api/v1/knowledge", tags=["Scientific knowledge"])
ReferenceUser = Annotated[Principal, Depends(require_role("investigator", "reviewer"))]
Term = Annotated[str, Field(min_length=1, max_length=100)]


class OnsetInterval(Input):
    lower_hours: float = Field(ge=0, le=8760)
    upper_hours: float = Field(ge=0, le=8760)

    @model_validator(mode="after")
    def ordered(self):
        if self.upper_hours < self.lower_hours:
            raise ValueError("The upper onset bound precedes the lower bound.")
        return self


class Search(Input):
    query: str = Field(default="", max_length=320)
    agent: str | None = Field(default=None, max_length=80)
    symptoms: list[Term] = Field(default_factory=list, max_length=20)
    foods: list[Term] = Field(default_factory=list, max_length=20)
    laboratory: list[Term] = Field(default_factory=list, max_length=10)
    mechanisms: list[Term] = Field(default_factory=list, max_length=10)
    onset: OnsetInterval | None = None
    keyword_only: bool = False
    limit: int = Field(default=10, ge=1, le=30)


def prepared(keyword_only=False):
    try:
        return get_retriever(keyword_only=keyword_only)
    except (ValueError, OSError) as error:
        raise HTTPException(503, "The local scientific corpus is unavailable.") from error


def search(data):
    retrieval = prepared(data.keyword_only)
    onset = (data.onset.lower_hours, data.onset.upper_hours) if data.onset else None
    try:
        return retrieval.search(query=data.query, agent=data.agent, symptoms=data.symptoms, foods=data.foods,
                                laboratory=data.laboratory, mechanisms=data.mechanisms, onset=onset, limit=data.limit)
    except ValueError as error:
        raise HTTPException(422, "Select a valid hazard profile.") from error


@router.get("/search")
def get_search(actor: ReferenceUser, q: Annotated[str, Query(max_length=320)] = "",
               agent: Annotated[str | None, Query(max_length=80)] = None,
               limit: Annotated[int, Query(ge=1, le=30)] = 10):
    return search(Search(query=q, agent=agent, limit=limit))


@router.post("/search")
def post_search(data: Search, actor: ReferenceUser):
    return search(data)


@router.get("/profiles")
def profile_list(actor: ReferenceUser):
    data = prepared().corpus
    return {"corpus_version": data.version,
            "items": [{key: profile[key] for key in ("id", "name", "group")} for profile in data.profiles.values()]}


@router.get("/profiles/{profile_id}")
def profile_detail(profile_id: str, actor: ReferenceUser):
    data = prepared().corpus
    if profile_id not in data.profiles:
        raise HTTPException(404, "Scientific profile was not found.")
    return data.profile_view(profile_id)
