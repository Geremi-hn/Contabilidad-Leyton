"""Utilidades para referencias numeradas en círculo (①…ⓝ) y letras de saldos iniciales."""

from contabilidad.domain.exceptions import ReglaContableError


def numero_a_circulo(n: int) -> str:
    """Convierte un entero positivo (1..n) en su símbolo numerado en círculo."""
    if isinstance(n, bool) or not isinstance(n, int) or n < 1:
        raise ReglaContableError(
            f"El número de operación debe ser un entero positivo, se recibió: {n!r}"
        )
    if 1 <= n <= 20:
        return chr(0x2460 + (n - 1))  # ①..⑳
    if 21 <= n <= 35:
        return chr(0x3251 + (n - 21))  # ㉑..㉟
    if 36 <= n <= 50:
        return chr(0x32B1 + (n - 36))  # ㊱..㊿
    return f"({n})"


def circulo_a_numero(simbolo: str) -> int:
    """Convierte una referencia en círculo (①…㊿ o '(n)') a su entero positivo."""
    if not isinstance(simbolo, str) or not simbolo.strip():
        raise ReglaContableError("La referencia en círculo no puede estar vacía.")
    limpio = simbolo.strip()
    if len(limpio) == 1:
        codigo = ord(limpio)
        if 0x2460 <= codigo <= 0x2473:
            return codigo - 0x2460 + 1
        if 0x3251 <= codigo <= 0x325F:
            return codigo - 0x3251 + 21
        if 0x32B1 <= codigo <= 0x32BF:
            return codigo - 0x32B1 + 36
    if limpio.startswith("(") and limpio.endswith(")") and limpio[1:-1].isdigit():
        valor = int(limpio[1:-1])
        if valor >= 51:
            return valor
    raise ReglaContableError(f"Referencia en círculo inválida: {simbolo!r}")


def es_referencia_circulo(ref: str) -> bool:
    """Indica si una cadena corresponde a una referencia numerada válida."""
    try:
        circulo_a_numero(ref)
        return True
    except ReglaContableError:
        return False


def letra_saldo_inicial(indice: int) -> str:
    """Convierte un índice base 0 en letra de saldo inicial (0->A, 25->Z, 26->AA)."""
    if isinstance(indice, bool) or not isinstance(indice, int) or indice < 0:
        raise ReglaContableError(
            f"El índice para letra de saldo inicial debe ser >= 0, se recibió: {indice!r}"
        )
    resultado = ""
    actual = indice
    while True:
        actual, resto = divmod(actual, 26)
        resultado = chr(ord("A") + resto) + resultado
        if actual == 0:
            break
        actual -= 1
    return resultado
