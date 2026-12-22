"""Configuración: el archivo .env nunca se sube al repositorio."""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    model: str = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    max_supervisor_decisions: int = int(os.getenv("MAX_SUPERVISOR_DECISIONS", "6"))
    max_specialist_attempts: int = int(os.getenv("MAX_SPECIALIST_ATTEMPTS", "2"))
    recursion_limit: int = int(os.getenv("RECURSION_LIMIT", "30"))

    def validate(self) -> None:
        if not os.getenv("OPENAI_API_KEY") or os.getenv("OPENAI_API_KEY", "").startswith("REEMPLAZAR"):
            raise ValueError("Falta OPENAI_API_KEY. Copiá .env.example a .env y agregá tu clave.")
        if self.max_supervisor_decisions < 3 or self.max_specialist_attempts < 1:
            raise ValueError("Revisá MAX_SUPERVISOR_DECISIONS y MAX_SPECIALIST_ATTEMPTS.")
        if self.recursion_limit < 12:
            raise ValueError("RECURSION_LIMIT debe ser al menos 12.")
