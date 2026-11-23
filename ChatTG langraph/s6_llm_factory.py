"""Fábrica compartida de modelos de chat para los nodos de ChatTG."""

import os

from dotenv import load_dotenv

load_dotenv()


def crear_llm(temperature=None, max_tokens=None, modelo=None):
    """Construye el proveedor elegido; ``modelo`` permite un override por nodo."""
    proveedor = os.getenv("LLM_PROVIDER", "nvidia").strip().lower()
    temperature = (
        temperature
        if temperature is not None
        else float(os.getenv("TEMPERATURE", "0.8"))
    )
    max_tokens = (
        max_tokens if max_tokens is not None else int(os.getenv("MAX_TOKENS", "1024"))
    )

    if proveedor == "nvidia":
        from langchain_nvidia_ai_endpoints import ChatNVIDIA

        api_key = os.getenv("NVIDIA_API_KEY", "").strip()
        if not api_key:
            raise RuntimeError(
                "Configura NVIDIA_API_KEY para usar el proveedor NVIDIA."
            )
        return ChatNVIDIA(
            api_key=api_key,
            model=modelo
            or os.getenv(
                "NVIDIA_MODEL",
                "nvidia/nemotron-3.5-lightning-30b-a3b",
            ),
            temperature=temperature,
            max_completion_tokens=max_tokens,
            usage_telemetry_enabled=False,
        )

    if proveedor == "groq":
        from langchain_groq import ChatGroq

        return ChatGroq(
            api_key=os.getenv("GROQ_API_KEY"),
            model=modelo or os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"),
            temperature=temperature,
            max_tokens=max_tokens,
        )

    if proveedor == "ollama":
        from langchain_ollama import ChatOllama

        return ChatOllama(
            model=modelo or os.getenv("OLLAMA_MODEL", "llama3.2"),
            base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
            temperature=temperature,
        )

    raise ValueError(f"LLM_PROVIDER no soportado: {proveedor}")
