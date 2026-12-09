from pydantic import BaseModel, ConfigDict, Field


class ReturnItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, description="Exact catalogue item name")


class SupportReply(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    answer: str = Field(description="A concise customer-facing reply including any amount or denial reason")
    conversation: bool = Field(default=True, description="True when a clarifying user reply is needed")
