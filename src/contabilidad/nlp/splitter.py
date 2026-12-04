"""Segmentador de enunciados contables en operaciones numeradas (①…ⓝ) y exclusiones."""

from __future__ import annotations

import re
from typing import Iterable

from contabilidad.domain.exceptions import ConteoOperacionesError, ReglaContableError
from contabilidad.domain.models import Operacion
from contabilidad.domain.referencias import circulo_a_numero, es_referencia_circulo

# Rango Unicode de números en círculo ①..⑳, ㉑..㉟, ㊱..㊿
_PATRON_CIRCULOS = re.compile(r"([\u2460-\u2473\u3251-\u325f\u32b1-\u32bf])")

# Listas numeradas al inicio de línea: "1.", "1)", "(1)", "Operación 1:", "Op. 1:"
_PATRON_LINEA_NUMERADA = re.compile(
    r"^\s*(?:(?:Operaci[oó]n|Op\.?)\s*(\d+)\s*[:.)-]|(?:\((\d+)\)|(\d+)[.)]))\s+",
    re.IGNORECASE | re.MULTILINE,
)


def _token_a_entero(token: str) -> int:
    """Convierte un dígito o símbolo en círculo a entero positivo."""
    limpio = token.strip()
    if es_referencia_circulo(limpio):
        return circulo_a_numero(limpio)
    if limpio.isascii() and limpio.isdigit():
        valor = int(limpio)
        if valor < 1:
            raise ReglaContableError(f"El número excluido debe ser >= 1, se recibió: {token!r}")
        return valor
    raise ReglaContableError(f"Identificador de operación excluida inválido: {token!r}")


def parsear_excluidas(texto_excluidas: str) -> list[int]:
    """Parsea una lista o rango de operaciones excluidas (ej. '⑧, ⑨, ⑩' o '8-10')."""
    if not texto_excluidas or not texto_excluidas.strip():
        return []

    normalizado = texto_excluidas.replace("–", "-").replace("—", "-")
    tokens = [t.strip() for t in re.split(r"[,;\n]+", normalizado) if t.strip()]
    if len(tokens) == 1 and " " in tokens[0] and "-" not in tokens[0]:
        tokens = [t.strip() for t in tokens[0].split() if t.strip()]

    numeros: set[int] = set()
    for token in tokens:
        if "-" in token:
            partes = [p.strip() for p in token.split("-") if p.strip()]
            if len(partes) != 2:
                raise ReglaContableError(f"Rango de exclusión inválido: {token!r}")
            inicio = _token_a_entero(partes[0])
            fin = _token_a_entero(partes[1])
            if inicio > fin:
                raise ReglaContableError(
                    f"Rango de exclusión invertido ({inicio} > {fin}): {token!r}"
                )
            numeros.update(range(inicio, fin + 1))
        else:
            numeros.add(_token_a_entero(token))

    return sorted(numeros)


def _limpiar_bloque(texto: str) -> str:
    """Normaliza espacios internos y saltos de línea dentro de una operación."""
    return re.sub(r"\s+", " ", texto).strip()


def _extraer_por_circulos(texto: str) -> list[tuple[int, str]]:
    """Extrae pares (numero, texto) cuando el enunciado usa símbolos en círculo."""
    coincidencias = list(_PATRON_CIRCULOS.finditer(texto))
    if not coincidencias:
        return []

    pares: list[tuple[int, str]] = []
    for idx, match in enumerate(coincidencias):
        inicio_cuerpo = match.end()
        fin_cuerpo = (
            coincidencias[idx + 1].start() if idx + 1 < len(coincidencias) else len(texto)
        )
        numero = circulo_a_numero(match.group(1))
        cuerpo = _limpiar_bloque(texto[inicio_cuerpo:fin_cuerpo])
        if not cuerpo:
            raise ReglaContableError(
                f"La operación {match.group(1)} no contiene descripción."
            )
        pares.append((numero, cuerpo))
    return pares


def _extraer_por_lista_numerada(texto: str) -> list[tuple[int, str]]:
    """Extrae pares (numero, texto) para formatos '1.', '1)', '(1)', 'Operación 1:'."""
    coincidencias = list(_PATRON_LINEA_NUMERADA.finditer(texto))
    if not coincidencias:
        return []

    pares: list[tuple[int, str]] = []
    for idx, match in enumerate(coincidencias):
        numero_str = next(g for g in match.groups() if g is not None)
        numero = int(numero_str)
        inicio_cuerpo = match.end()
        fin_cuerpo = (
            coincidencias[idx + 1].start() if idx + 1 < len(coincidencias) else len(texto)
        )
        cuerpo = _limpiar_bloque(texto[inicio_cuerpo:fin_cuerpo])
        if not cuerpo:
            raise ReglaContableError(f"La operación {numero} no contiene descripción.")
        pares.append((numero, cuerpo))
    return pares


def separar_enunciado(
    texto: str,
    excluidas: Iterable[int] | None = None,
) -> list[Operacion]:
    """Separa un enunciado en operaciones numeradas preservando su numeración original."""
    if not isinstance(texto, str) or not texto.strip():
        raise ReglaContableError("El enunciado no puede estar vacío.")

    pares = _extraer_por_circulos(texto)
    if not pares:
        pares = _extraer_por_lista_numerada(texto)
    if not pares:
        lineas = [
            _limpiar_bloque(re.sub(r"^\s*(?:[•\-\*–—▪◦]+)\s*", "", ln))
            for ln in texto.splitlines()
            if ln.strip()
        ]
        lineas = [ln for ln in lineas if ln]
        if len(lineas) >= 2:
            pares = [(idx, ln) for idx, ln in enumerate(lineas, start=1)]
        else:
            pares = [(1, _limpiar_bloque(texto))]

    numeros = [num for num, _ in pares]
    if len(numeros) != len(set(numeros)):
        raise ConteoOperacionesError(
            "El enunciado contiene números de operación repetidos."
        )

    excluidas_set = set(excluidas or [])
    inexistentes = sorted(excluidas_set - set(numeros))
    if inexistentes:
        raise ReglaContableError(
            f"Las operaciones excluidas {inexistentes} no existen en el enunciado."
        )

    return [
        Operacion(
            numero_original=num,
            texto=cuerpo,
            excluida=(num in excluidas_set),
        )
        for num, cuerpo in pares
    ]
