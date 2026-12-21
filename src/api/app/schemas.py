"""Schémas d'entrée et de sortie de l'API (validés par Pydantic)."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class SMSIn(BaseModel):
    text: str = Field(..., min_length=1, max_length=1000,
                      examples=["Félicitations ! Vous avez gagné 500 000 FCFA, envoyez 5000 F de frais"])


class BatchIn(BaseModel):
    messages: list[SMSIn] = Field(..., min_length=1, max_length=100)


class PredictionOut(BaseModel):
    label: Literal["spam", "ham"]
    is_spam: bool
    spam_probability: float
    threshold: float
    model_name: str
    model_alias: str
    model_version: str
    track: str
    served_by: str
    latency_ms: float


class BatchOut(BaseModel):
    predictions: list[PredictionOut]
