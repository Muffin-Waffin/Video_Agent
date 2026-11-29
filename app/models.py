from typing import Annotated , Required
from pydantic import Field, BaseModel

class ChatInput(BaseModel):
    topic : str = Field(min_length=3)

class ChatOutput(BaseModel):
    url : str