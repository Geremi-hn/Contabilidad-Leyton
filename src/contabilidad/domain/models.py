"""Modelos de dominio Pydantic para operaciones, asientos, saldos iniciales y casos."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from enum import Enum
from typing import Iterable

from pydantic import BaseModel, Field, field_validator, model_validator

from contabilidad.config import PRECISION_MONEDA
from contabilidad.domain.exceptions import CuentaInvalidaError, ReglaContableError
from contabilidad.domain.pcge import LadoContable, obtener_catalogo
from contabilidad.domain.referencias import numero_a_circulo
from contabilidad.domain.validators import (
    validar_completitud_asientos,
    validar_equilibrio_saldos_iniciales,
    validar_partida_doble,
    validar_registro_asiento_en_caso,
    validar_tipo_asiento_permitido,
)


def _cuantizar(valor: Decimal | int | str) -> Decimal:
    """Convierte y redondea un monto a 2 decimales con ROUND_HALF_UP."""
    return Decimal(str(valor)).quantize(PRECISION_MONEDA, rounding=ROUND_HALF_UP)


class ActividadFlujo(str, Enum):
    """Clasificación del movimiento de efectivo según el profesor (regla 10)."""

    OPERACION = "OPERACION"
    INVERSION = "INVERSION"
    FINANCIAMIENTO = "FINANCIAMIENTO"
    NO_APLICA = "NO_APLICA"


class TipoAsiento(str, Enum):
    """Tipos de asiento (solo OPERACION y CV_INDEPENDIENTE están permitidos)."""

    OPERACION = "OPERACION"
    CV_INDEPENDIENTE = "CV_INDEPENDIENTE"
    APERTURA = "APERTURA"
    CIERRE = "CIERRE"
    AJUSTE = "AJUSTE"
    REGULARIZACION = "REGULARIZACION"
    RECLASIFICACION = "RECLASIFICACION"


class CategoriaSupuesto(str, Enum):
    """Categorías estandarizadas para la sección Supuestos y aclaraciones."""

    EXCLUSION = "EXCLUSION"
    EFECTIVO_DEFAULT = "EFECTIVO_DEFAULT"
    CUENTA_70 = "CUENTA_70"
    ELECCION_CUENTA = "ELECCION_CUENTA"
    COSTO_VENTAS = "COSTO_VENTAS"
    FLUJO_CLASIFICACION = "FLUJO_CLASIFICACION"
    DESPEJE_CAPITAL = "DESPEJE_CAPITAL"
    RATIOS_NOTA = "RATIOS_NOTA"
    OTRO = "OTRO"


class Supuesto(BaseModel):
    """Registro de un supuesto o aclaración aplicada en el caso."""

    categoria: CategoriaSupuesto
    descripcion: str
    referencia: str | None = None
    automatico: bool = True

    @field_validator("descripcion")
    @classmethod
    def _validar_descripcion(cls, valor: str) -> str:
        limpio = valor.strip()
        if not limpio:
            raise ReglaContableError("La descripción del supuesto no puede estar vacía.")
        return limpio


class LineaAsiento(BaseModel):
    """Línea individual de un asiento contable en partida doble."""

    cuenta_codigo: str
    cuenta_nombre: str = ""
    debe: Decimal = Decimal("0.00")
    haber: Decimal = Decimal("0.00")
    explicacion_monto: str
    es_igv: bool = False
    actividad_flujo: ActividadFlujo = ActividadFlujo.NO_APLICA
    permitir_59_reserva: bool = False

    @field_validator("debe", "haber", mode="before")
    @classmethod
    def _normalizar_monto(cls, valor: Decimal | int | str) -> Decimal:
        monto = _cuantizar(valor)
        if monto < Decimal("0.00"):
            raise ReglaContableError(f"Los montos no pueden ser negativos: {monto}")
        return monto

    @field_validator("explicacion_monto")
    @classmethod
    def _validar_explicacion(cls, valor: str) -> str:
        limpio = valor.strip()
        if not limpio:
            raise ReglaContableError(
                "Cada línea del asiento debe incluir una explicación del origen del monto."
            )
        return limpio

    @model_validator(mode="after")
    def _validar_linea(self) -> LineaAsiento:
        cuenta = obtener_catalogo().validar_para_asiento(
            self.cuenta_codigo,
            permitir_59_reserva=self.permitir_59_reserva,
        )
        self.cuenta_codigo = cuenta.codigo
        if not self.cuenta_nombre.strip():
            self.cuenta_nombre = cuenta.nombre

        tiene_debe = self.debe > Decimal("0.00")
        tiene_haber = self.haber > Decimal("0.00")
        if tiene_debe == tiene_haber:
            raise ReglaContableError(
                f"La línea de cuenta {self.cuenta_codigo} debe tener monto > 0 "
                "exclusivamente en Debe o en Haber."
            )
        return self


class Asiento(BaseModel):
    """Asiento contable único asociado a una operación (o CV independiente)."""

    referencia: str = ""
    numero_operacion: int | None = None
    glosa: str
    lineas: list[LineaAsiento]
    tipo_asiento: TipoAsiento = TipoAsiento.OPERACION
    es_cv_independiente: bool = False

    @property
    def total_debe(self) -> Decimal:
        """Suma total del Debe en el asiento."""
        return sum((linea.debe for linea in self.lineas), Decimal("0.00"))

    @property
    def total_haber(self) -> Decimal:
        """Suma total del Haber en el asiento."""
        return sum((linea.haber for linea in self.lineas), Decimal("0.00"))

    @property
    def esta_cuadrado(self) -> bool:
        """Indica si el asiento cumple Debe == Haber > 0."""
        return self.total_debe > Decimal("0.00") and self.total_debe == self.total_haber

    @field_validator("glosa")
    @classmethod
    def _validar_glosa(cls, valor: str) -> str:
        limpio = valor.strip()
        if not limpio:
            raise ReglaContableError("La glosa del asiento no puede estar vacía.")
        return limpio

    @model_validator(mode="after")
    def _validar_asiento(self) -> Asiento:
        validar_tipo_asiento_permitido(self.tipo_asiento)

        if self.tipo_asiento == TipoAsiento.CV_INDEPENDIENTE:
            self.es_cv_independiente = True

        if self.es_cv_independiente:
            self.tipo_asiento = TipoAsiento.CV_INDEPENDIENTE
            if self.numero_operacion is not None:
                raise ReglaContableError(
                    "Un asiento 'CV' independiente no debe asociarse a un número de operación."
                )
            if not self.referencia.strip():
                self.referencia = "CV"
            elif self.referencia.strip() != "CV":
                raise ReglaContableError(
                    f"La referencia de un costo de ventas independiente debe ser 'CV', "
                    f"no '{self.referencia}'."
                )
        else:
            if self.numero_operacion is None or self.numero_operacion < 1:
                raise ReglaContableError(
                    "Un asiento de operación requiere un numero_operacion entero >= 1."
                )
            esperada = numero_a_circulo(self.numero_operacion)
            if not self.referencia.strip():
                self.referencia = esperada
            elif self.referencia.strip() != esperada:
                raise ReglaContableError(
                    f"La referencia '{self.referencia}' no coincide con '{esperada}'."
                )

        codigos = {l.cuenta_codigo for l in self.lineas}
        if "59" in codigos and codigos != {"59", "58"}:
            raise CuentaInvalidaError(
                "La cuenta 59 solo puede usarse en asientos de reserva de utilidades junto con la cuenta 58."
            )

        validar_partida_doble(self.lineas)
        return self


class Operacion(BaseModel):
    """Operación numerada extraída del enunciado del caso."""

    numero_original: int = Field(ge=1)
    texto: str
    excluida: bool = False

    @property
    def simbolo_ref(self) -> str:
        """Símbolo en círculo correspondiente al número original."""
        return numero_a_circulo(self.numero_original)

    @field_validator("texto")
    @classmethod
    def _validar_texto(cls, valor: str) -> str:
        limpio = valor.strip()
        if not limpio:
            raise ReglaContableError("El texto de la operación no puede estar vacío.")
        return limpio


class SaldoInicial(BaseModel):
    """Punto inicial del patrimonio/balance inicial (va directo al mayor sin asiento)."""

    letra: str
    descripcion: str
    cuenta_codigo: str
    cuenta_nombre: str = ""
    monto: Decimal
    lado: LadoContable
    explicacion: str
    es_despejado: bool = False

    @field_validator("letra")
    @classmethod
    def _validar_letra(cls, valor: str) -> str:
        limpio = valor.strip().upper()
        if not limpio or not limpio.isalpha():
            raise ReglaContableError(
                f"La referencia del saldo inicial debe ser alfabética (A, B, C...): {valor!r}"
            )
        return limpio

    @field_validator("monto", mode="before")
    @classmethod
    def _validar_monto(cls, valor: Decimal | int | str) -> Decimal:
        monto = _cuantizar(valor)
        if monto <= Decimal("0.00"):
            raise ReglaContableError("El monto de un saldo inicial debe ser mayor que cero.")
        return monto

    @field_validator("explicacion", "descripcion")
    @classmethod
    def _validar_textos(cls, valor: str) -> str:
        limpio = valor.strip()
        if not limpio:
            raise ReglaContableError("Descripción y explicación del saldo inicial son obligatorias.")
        return limpio

    @model_validator(mode="after")
    def _validar_cuenta_y_lado(self) -> SaldoInicial:
        catalogo = obtener_catalogo()
        cuenta = catalogo.validar_para_saldo_inicial(self.cuenta_codigo)
        self.cuenta_codigo = cuenta.codigo
        if not self.cuenta_nombre.strip():
            self.cuenta_nombre = cuenta.nombre

        lado_esperado = catalogo.lado_esperado_saldo_inicial(cuenta.codigo)
        if self.lado != lado_esperado:
            raise ReglaContableError(
                f"El saldo inicial de la cuenta {cuenta.codigo} ({cuenta.nombre}) "
                f"debe registrarse en el {lado_esperado.value}, no en el {self.lado.value}."
            )
        return self


class CasoContable(BaseModel):
    """Contenedor integral de un caso contable con control de N, E y M = N - E."""

    titulo: str = "Caso contable"
    operaciones: list[Operacion] = Field(default_factory=list)
    saldos_iniciales: list[SaldoInicial] = Field(default_factory=list)
    asientos: list[Asiento] = Field(default_factory=list)
    supuestos: list[Supuesto] = Field(default_factory=list)

    @property
    def excluidas(self) -> list[Operacion]:
        """Operaciones marcadas como excluidas."""
        return [op for op in self.operaciones if op.excluida]

    @property
    def operaciones_activas(self) -> list[Operacion]:
        """Operaciones vigentes que deben generar exactamente M asientos."""
        return [op for op in self.operaciones if not op.excluida]

    @property
    def total_operaciones_n(self) -> int:
        """Total N de operaciones originales del enunciado."""
        return len(self.operaciones)

    @property
    def total_excluidas_e(self) -> int:
        """Cantidad E de operaciones excluidas."""
        return len(self.excluidas)

    @property
    def total_asientos_esperados_m(self) -> int:
        """Cantidad exacta M = N - E de asientos requeridos."""
        return self.total_operaciones_n - self.total_excluidas_e

    def obtener_operacion(self, numero_original: int) -> Operacion | None:
        """Busca una operación por su número original."""
        for op in self.operaciones:
            if op.numero_original == numero_original:
                return op
        return None

    def marcar_excluidas(self, numeros: Iterable[int]) -> None:
        """Marca como excluidas las operaciones indicadas conservando su numeración original."""
        objetivos = set(numeros)
        existentes = {op.numero_original for op in self.operaciones}
        inexistentes = sorted(objetivos - existentes)
        if inexistentes:
            raise ReglaContableError(
                f"No se pueden excluir operaciones inexistentes: {inexistentes}."
            )

        excluidas_nombres: list[str] = []
        for op in self.operaciones:
            if op.numero_original in objetivos:
                op.excluida = True
                excluidas_nombres.append(op.simbolo_ref)

        # Elimina cualquier asiento previo de operaciones recién excluidas si existiera
        if any(
            not a.es_cv_independiente and a.numero_operacion in objetivos
            for a in self.asientos
        ):
            raise ReglaContableError(
                "No se puede excluir una operación que ya tiene un asiento registrado."
            )

        if excluidas_nombres:
            self.supuestos.append(
                Supuesto(
                    categoria=CategoriaSupuesto.EXCLUSION,
                    referencia=", ".join(excluidas_nombres),
                    descripcion=(
                        f"Se excluyeron las operaciones {', '.join(excluidas_nombres)} "
                        "manteniendo la numeración original del enunciado."
                    ),
                )
            )

    def registrar_asiento(self, asiento: Asiento) -> None:
        """Valida las reglas duras del caso y registra el asiento."""
        validar_registro_asiento_en_caso(self, asiento)
        self.asientos.append(asiento)

    def validar_integridad(self) -> None:
        """Ejecuta la verificación completa de saldos iniciales y conteo M = N - E."""
        validar_equilibrio_saldos_iniciales(self.saldos_iniciales)
        validar_completitud_asientos(self)
