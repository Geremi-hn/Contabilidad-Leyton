"""Hash y verificación de contraseñas con PBKDF2-HMAC-SHA256 (solo biblioteca estándar)."""

from __future__ import annotations

import base64
import functools
import hashlib
import hmac
import secrets

from contabilidad.domain.exceptions import AutenticacionError

ALGORITMO = "pbkdf2_sha256"
ITERACIONES = 600_000
LONGITUD_SAL = 16
LONGITUD_HASH = 32
LARGO_MINIMO = 10
LARGO_MAXIMO = 128


def _derivar(password: str, sal: bytes, iteraciones: int) -> bytes:
    return hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), sal, iteraciones, dklen=LONGITUD_HASH
    )


def hashear_password(password: str, *, iteraciones: int | None = None) -> str:
    """Devuelve 'pbkdf2_sha256$<iter>$<sal_b64>$<hash_b64>' con sal aleatoria de 16 bytes."""
    n = ITERACIONES if iteraciones is None else int(iteraciones)
    sal = secrets.token_bytes(LONGITUD_SAL)
    digest = _derivar(password, sal, n)
    return (
        f"{ALGORITMO}${n}${base64.b64encode(sal).decode('ascii')}"
        f"${base64.b64encode(digest).decode('ascii')}"
    )


def _parsear(almacenado: str) -> tuple[int, bytes, bytes] | None:
    try:
        algoritmo, iteraciones, sal_b64, hash_b64 = almacenado.split("$")
        if algoritmo != ALGORITMO:
            return None
        n = int(iteraciones)
        if n <= 0:
            return None
        return n, base64.b64decode(sal_b64, validate=True), base64.b64decode(hash_b64, validate=True)
    except (ValueError, AttributeError):
        return None


def verificar_password(password: str, almacenado: str) -> bool:
    """Compara en tiempo constante; un formato inválido devuelve False."""
    datos = _parsear(almacenado)
    if datos is None:
        return False
    n, sal, esperado = datos
    return hmac.compare_digest(_derivar(password, sal, n), esperado)


def necesita_rehash(almacenado: str) -> bool:
    """True si las iteraciones almacenadas son menores que las actuales (o formato desconocido)."""
    datos = _parsear(almacenado)
    return datos is None or datos[0] < ITERACIONES


@functools.cache
def hash_ficticio() -> str:
    """Hash válido de una contraseña aleatoria, para igualar tiempos con usuarios inexistentes."""
    return hashear_password(secrets.token_urlsafe(16))


def validar_politica(password: str, usuario: str = "") -> None:
    """Mínimo 10, máximo 128 caracteres y distinta del nombre de usuario (sin reglas de composición)."""
    if len(password) < LARGO_MINIMO:
        raise AutenticacionError(f"La contraseña debe tener al menos {LARGO_MINIMO} caracteres.")
    if len(password) > LARGO_MAXIMO:
        raise AutenticacionError(f"La contraseña no puede superar los {LARGO_MAXIMO} caracteres.")
    if usuario and password.strip().casefold() == usuario.strip().casefold():
        raise AutenticacionError("La contraseña no puede ser igual al nombre de usuario.")
