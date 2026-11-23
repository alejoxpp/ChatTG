import re


def limpiar_respuesta(texto: str) -> str:
    """Quita bloques de pensamiento explícitos sin recortar la respuesta útil."""
    texto = re.sub(r"<think>.*?</think>\s*", "", texto or "", flags=re.IGNORECASE | re.DOTALL)
    return texto.strip()
