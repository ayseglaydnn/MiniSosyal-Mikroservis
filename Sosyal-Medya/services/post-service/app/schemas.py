from typing import List
from pydantic import BaseModel, Field


class CreatePostRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=280)


class CreateCommentRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=280)


class BatchPostsRequest(BaseModel):
    post_ids: List[str]