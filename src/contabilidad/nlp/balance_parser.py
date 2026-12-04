"""Parser tolerante de Balance Inicial / Balance de Comprobación copiado desde Word o PDF."""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Any

from contabilidad.domain.exceptions import ReglaContableError
from contabilidad.domain.pcge import obtener_catalogo
from contabilidad.nlp.extractor import normalizar_texto, parsear_numero_monetario

_LINEAS_IGNORADAS = re.compile(
    r"^(?:balance(?:\s+general|\s+de\s+comprobacion)?|activo|pasivo|patrimonio|cuenta|debe|haber|"
    r"total\b|s/\.?|moneda|expresado).*$"
)

# Patrón que detecta código PCGE (2 dígitos) + descripción + monto (con o sin paréntesis)
_PATRON_CON_CODIGO = re.compile(
    r"(?:^|\s)(\d{2})\s+([A-Za-zÁÉÍÓÚÑáéíóúñ.,/\-\s()]+?)\s+(\(?\s*(?:[sS]/\.?\s*)?\d[\d., ]*\)?)(?=\s+\d{2}\s|\s+total\b|\s*$)"
)

# Mapa por palabras clave cuando el balance viene sin códigos PCGE (ej. María Bonita)
_MAPA_DESCRIPCION_PCGE: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("10", ("efectivo", "caja y bancos", "caja", "banco")),
    ("11", ("inversiones financieras", "inversiones financ")),
    ("12", ("cuentas por cobrar comerciales terceros", "c x c comerciales", "cxc comerciales", "cuentas por cobrar comerciales")),
    ("13", ("cuentas por cobrar comerciales relacionadas", "relacionadas")),
    ("14", ("accionistas", "personal", "directores")),
    ("16", ("cuentas por cobrar diversas", "c x c diversas", "cxc diversas")),
    ("18", ("seguro pagado por adelantado", "pagado por adelantado", "servicios y otros contratados por anticipado")),
    ("19", ("cobranza dudosa", "estimacion de cuentas de cobranza dudosa")),
    ("20", ("mercaderia", "mercaderias")),
    ("24", ("materias primas", "materia prima")),
    ("25", ("suministros", "materiales auxiliares")),
    ("29", ("desval", "desvalorizacion de existencias")),
    ("33", ("inmueble", "inm.", "maquinaria", "edificio", "mobiliario", "vehiculo", "equipo")),
    ("34", ("intangible", "intangibles", "software")),
    ("37", ("activos diferidos", "activo diferido")),
    ("39", ("depreciacion", "amortizacion acumulada")),
    ("40", ("tributos por pagar", "tributos a cobrar", "igv")),
    ("41", ("remuneraciones", "participaciones por pagar")),
    ("42", ("cuentas por pagar comerciales", "c x p comerciales", "cxp comerciales")),
    ("45", ("obligaciones financ", "obligaciones financieras", "prestamo")),
    ("46", ("cuentas por pagar diversas", "c x p diversas", "cxp diversas")),
    ("48", ("provisiones",)),
    ("49", ("pasivos diferidos", "pasivo diferido")),
    ("50", ("capital social", "capital")),
    ("58", ("reservas", "reserva")),
    ("59", ("resultados acumulados", "res. acum", "result. acum", "utilidades retenidas")),
)


def _inferir_codigo_por_nombre(descripcion: str) -> str | None:
    norm = normalizar_texto(descripcion)
    # Depreciación acumulada debe evaluarse antes que Edificio/Mobiliario
    if "depreciacion" in norm or "amortizacion" in norm:
        return "39"
    if "cobranza dudosa" in norm:
        return "19"
    if "desval" in norm:
        return "29"
    for codigo, claves in _MAPA_DESCRIPCION_PCGE:
        for clave in claves:
            if clave in norm:
                return codigo
    return None


def _parsear_monto_celda(raw: str) -> Decimal:
    limpio = raw.strip().lstrip("(").rstrip(")").strip()
    return parsear_numero_monetario(limpio)


def parsear_balance_inicial_texto(texto: str) -> list[dict[str, Any]]:
    """Convierte un balance inicial pegado desde Word/PDF en filas válidas del catálogo PCGE."""
    if not texto or not texto.strip():
        raise ReglaContableError("Pega primero las líneas del Balance Inicial para importarlas.")

    catalogo = obtener_catalogo()
    acumulado: dict[str, dict[str, Any]] = {}
    orden_codigos: list[str] = []

    def _agregar(codigo: str, descripcion: str, monto: Decimal) -> None:
        if monto <= Decimal("0.00"):
            return
        cuenta = catalogo.validar_para_saldo_inicial(codigo)
        if codigo not in acumulado:
            acumulado[codigo] = {
                "descripcion": descripcion.strip() or cuenta.nombre,
                "cuenta_codigo": codigo,
                "monto": float(monto),
                "explicacion": "Importado del balance inicial",
            }
            orden_codigos.append(codigo)
        else:
            acumulado[codigo]["monto"] = round(acumulado[codigo]["monto"] + float(monto), 2)
            acumulado[codigo]["descripcion"] = f"{acumulado[codigo]['descripcion']} + {descripcion.strip()}"

    for linea_raw in texto.splitlines():
        linea = re.sub(r"\s+", " ", linea_raw).strip()
        if not linea:
            continue
        norm_linea = normalizar_texto(linea)
        if _LINEAS_IGNORADAS.match(norm_linea) and not re.match(r"^\d{2}\s", norm_linea):
            continue

        # 1. Intentar extraer pares con código PCGE de 2 dígitos (soporta 1 o 2 columnas)
        matches = list(_PATRON_CON_CODIGO.finditer(linea))
        if matches:
            for m in matches:
                cod = m.group(1).strip()
                desc = m.group(2).strip(" -.:/")
                monto = _parsear_monto_celda(m.group(3))
                try:
                    catalogo.validar_para_saldo_inicial(cod)
                except ReglaContableError:
                    continue
                _agregar(cod, desc, monto)
            continue

        # 2. Línea sin código explícito: buscar descripción + monto al final
        m_sin_cod = re.match(
            r"^([A-Za-zÁÉÍÓÚÑáéíóúñ.,/\-\s]+?)\s+(\(?\s*(?:[sS]/\.?\s*)?\d[\d., ]*\)?)$",
            linea,
        )
        if m_sin_cod:
            desc = m_sin_cod.group(1).strip(" -.:/")
            monto = _parsear_monto_celda(m_sin_cod.group(2))
            cod_inf = _inferir_codigo_por_nombre(desc)
            if cod_inf is not None:
                _agregar(cod_inf, desc, monto)

    if not orden_codigos:
        raise ReglaContableError(
            "No se reconocieron cuentas y montos válidos en el texto del Balance Inicial."
        )

    return [acumulado[c] for c in orden_codigos]
