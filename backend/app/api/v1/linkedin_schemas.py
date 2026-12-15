"""Strict request schemas for competitor LinkedIn screenshot analysis."""
from pydantic import BaseModel, ConfigDict, Field


class StrictLinkedInSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ScreenshotInput(StrictLinkedInSchema):
    filename: str = Field(default="screenshot.png", max_length=240)
    content_type: str = Field(min_length=1, max_length=40)
    data_base64: str = Field(min_length=1, max_length=6_000_000)


class CreateLinkedInAnalysis(StrictLinkedInSchema):
    prompt: str = Field(min_length=20, max_length=12000)
    images: list[ScreenshotInput] = Field(min_length=1, max_length=5)
