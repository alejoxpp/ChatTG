"""Excepciones explícitas del dominio y la infraestructura del Proyecto GN.

Centraliza los errores conocidos del servicio de tránsito para permitir un
manejo consistente en la API, mensajes seguros al ciudadano (sin filtrar
detalles internos) y pruebas unitarias limpias sin dependencias de BD.

Jerarquía:
    RuntimeError
        ├── ConfigurationError       # Proveedor LLM o embedding mal configurado
        └── DatabaseConnectionError  # Fallos de PostgreSQL/pgvector

    LookupError
        └── SessionNotFoundError     # Sesión inexistente, expirada o tenant incorrecto

    ValueError
        ├── DomainValidationError    # Reglas de negocio violadas (tenant, umbral, etc.)
        └── PIIDetectionError        # Fallo inesperado en el sanitizador PII

    PermissionError
        └── TenantIsolationError     # Acceso cruzado entre organismos de tránsito
"""


class ConfigurationError(RuntimeError):
    """Indica que falta una integración o configuración obligatoria del servicio.

    Se lanza cuando no es posible resolver la fábrica de modelos LLM o de
    embeddings, o cuando una dependencia requerida no cumple el contrato de
    puerto esperado (ej. fábrica que no retorna ``BaseChatModel``).

    Example:
        >>> raise ConfigurationError("LLM_FACTORY no apunta a un callable válido.")
    """


class DatabaseConnectionError(RuntimeError):
    """Representa fallos al consultar o persistir información en PostgreSQL.

    Encapsula errores de conexión, tiempo de espera agotado, ejecución SQL
    fallida o indisponibilidad temporal del servicio de base de datos.
    Los detalles técnicos se registran en el log pero no se exponen al cliente.

    Example:
        >>> raise DatabaseConnectionError("No fue posible consultar la base documental.")
    """


class SessionNotFoundError(LookupError):
    """Indica que una sesión no existe, expiró o no pertenece al tenant solicitado.

    Protege el aislamiento multi-tenant: si ``session_id`` fue creado por otro
    organismo de tránsito o ya superó su TTL (``expires_at``), se lanza esta
    excepción en lugar de retornar datos incorrectos.

    Example:
        >>> raise SessionNotFoundError("La sesión expiró o pertenece a otro tenant.")
    """


class DomainValidationError(ValueError):
    """Señala que una regla de negocio del dominio de tránsito fue violada.

    Se usa cuando los parámetros de entrada son válidos a nivel de tipo pero
    incumplen restricciones del dominio, como un ``tenant_id`` desconocido,
    un umbral de similitud fuera de rango o un trámite sin definir.

    Example:
        >>> raise DomainValidationError("El tenant 'xyz' no está registrado.")
    """


class PIIDetectionError(ValueError):
    """Indica un fallo inesperado en el proceso de sanitización de PII.

    Se lanza cuando el sanitizador recibe entrada en un formato inesperado
    que impide aplicar los patrones de enmascaramiento (Ley 1581 de 2012).
    En condiciones normales esta excepción no debería ocurrir.

    Example:
        >>> raise PIIDetectionError("El sanitizador recibió un tipo no esperado.")
    """


class TenantIsolationError(PermissionError):
    """Protege el acceso cruzado entre organismos de tránsito.

    Se lanza cuando una operación intenta acceder a datos de un tenant
    diferente al declarado en la solicitud original, garantizando el
    aislamiento multi-tenant definido en la arquitectura del Proyecto GN.

    Example:
        >>> raise TenantIsolationError(
        ...     "La sesión 'uuid' no pertenece al tenant 'giron'."
        ... )
    """
