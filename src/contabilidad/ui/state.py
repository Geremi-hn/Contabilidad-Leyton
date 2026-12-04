"""Estado de sesión, conversión editable de asientos y validación en tiempo real."""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from enum import Enum
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, Field

from contabilidad.domain.exceptions import ContabilidadError, PartidaDobleError, ReglaContableError
from contabilidad.domain.models import (
    ActividadFlujo,
    Asiento,
    CasoContable,
    CategoriaSupuesto,
    LineaAsiento,
    Operacion,
    SaldoInicial,
    Supuesto,
)
from contabilidad.domain.pcge import obtener_catalogo
from contabilidad.engine.accounting import construir_saldos_iniciales, redondear_moneda
from contabilidad.engine.t_accounts import CuentaT, construir_cuentas_t
from contabilidad.nlp.rules import (
    ResultadoRegla,
    TipoOperacion,
    actualizar_saldos_acumulados,
    generar_asiento_desde_operacion,
    inicializar_saldos_acumulados,
    procesar_enunciado,
)

if TYPE_CHECKING:
    from contabilidad.db.autorizacion import Actor
    from contabilidad.db.repositories import VersionModeloDB
    from contabilidad.ml.hybrid import MotorAprendizajeHibrido


class EstadoOperacionUI(str, Enum):
    """Estados posibles de una operación en la ventana de confirmación."""

    PENDIENTE = "PENDIENTE"
    EDITANDO = "EDITANDO"
    CONFIRMADA = "CONFIRMADA"
    RECHAZADA = "RECHAZADA"
    EXCLUIDA = "EXCLUIDA"


class ValidacionTabla(BaseModel):
    """Resultado de validar en tiempo real la tabla editable de un asiento."""

    total_debe: Decimal = Decimal("0.00")
    total_haber: Decimal = Decimal("0.00")
    diferencia: Decimal = Decimal("0.00")
    esta_cuadrado: bool = False
    errores: list[str] = Field(default_factory=list)
    lineas_validas: list[LineaAsiento] = Field(default_factory=list)
    asiento_valido: Asiento | None = None


def _fila_vacia() -> dict[str, Any]:
    return {
        "codigo": "",
        "cuenta": "",
        "debe": 0.0,
        "haber": 0.0,
        "explicacion": "",
        "es_igv": False,
        "actividad_flujo": ActividadFlujo.NO_APLICA.value,
    }


def asiento_a_filas(asiento: Asiento | None) -> list[dict[str, Any]]:
    """Convierte un asiento en una lista de filas editables para tabla."""
    if asiento is None:
        return [_fila_vacia(), _fila_vacia()]
    return [
        {
            "codigo": linea.cuenta_codigo,
            "cuenta": linea.cuenta_nombre,
            "debe": float(linea.debe),
            "haber": float(linea.haber),
            "explicacion": linea.explicacion_monto,
            "es_igv": linea.es_igv,
            "actividad_flujo": linea.actividad_flujo.value,
        }
        for linea in asiento.lineas
    ]


def _parsear_monto_fila(valor: Any) -> Decimal:
    if valor is None or valor == "":
        return Decimal("0.00")
    try:
        return redondear_moneda(valor)
    except (InvalidOperation, ValueError) as exc:
        raise ReglaContableError(f"Monto inválido en tabla: {valor!r}") from exc


def validar_filas_editadas(
    filas: list[dict[str, Any]],
    numero_operacion: int,
    glosa: str,
) -> ValidacionTabla:
    """Valida en vivo una tabla editable de asiento contra el PCGE y la partida doble."""
    catalogo = obtener_catalogo()
    errores: list[str] = []
    lineas_validas: list[LineaAsiento] = []
    total_debe = Decimal("0.00")
    total_haber = Decimal("0.00")

    codigos_presentes = {
        str(fila.get("codigo") or "").strip()
        for fila in filas
        if str(fila.get("codigo") or "").strip()
    }
    permitir_59_reserva = codigos_presentes == {"59", "58"}

    for idx, fila in enumerate(filas, start=1):
        codigo = str(fila.get("codigo") or "").strip()
        explicacion = str(fila.get("explicacion") or "").strip()
        raw_debe = fila.get("debe", 0)
        raw_haber = fila.get("haber", 0)

        try:
            debe = _parsear_monto_fila(raw_debe)
            haber = _parsear_monto_fila(raw_haber)
        except ReglaContableError as err:
            errores.append(f"Línea {idx}: {err}")
            continue

        # Saltar filas completamente vacías generadas por el editor dinámico
        if not codigo and debe == Decimal("0.00") and haber == Decimal("0.00") and not explicacion:
            continue

        try:
            cuenta = catalogo.validar_para_asiento(codigo, permitir_59_reserva=permitir_59_reserva)
            fila["cuenta"] = cuenta.nombre
        except ContabilidadError as err:
            errores.append(f"Línea {idx}: {err}")
            continue

        flujo_raw = str(fila.get("actividad_flujo") or ActividadFlujo.NO_APLICA.value)
        try:
            flujo = ActividadFlujo(flujo_raw)
        except ValueError:
            flujo = ActividadFlujo.NO_APLICA

        try:
            linea = LineaAsiento(
                cuenta_codigo=cuenta.codigo,
                cuenta_nombre=cuenta.nombre,
                debe=debe,
                haber=haber,
                explicacion_monto=explicacion,
                es_igv=bool(fila.get("es_igv", False)),
                actividad_flujo=flujo,
                permitir_59_reserva=permitir_59_reserva,
            )
            lineas_validas.append(linea)
            total_debe += linea.debe
            total_haber += linea.haber
        except ContabilidadError as err:
            errores.append(f"Línea {idx} (cta. {cuenta.codigo}): {err}")

    if len(lineas_validas) < 2:
        errores.append("El asiento debe tener al menos 2 líneas válidas.")

    diferencia = abs(total_debe - total_haber)
    if total_debe <= Decimal("0.00") or total_haber <= Decimal("0.00"):
        errores.append("Los totales de Debe y Haber deben ser mayores que cero.")
    elif total_debe != total_haber:
        errores.append(
            f"Asiento descuadrado: Debe (S/ {total_debe:.2f}) != Haber (S/ {total_haber:.2f})."
        )

    glosa_limpia = glosa.strip()
    if not glosa_limpia:
        errores.append("La glosa del asiento no puede estar vacía.")

    asiento_valido: Asiento | None = None
    if not errores:
        try:
            asiento_valido = Asiento(
                numero_operacion=numero_operacion,
                glosa=glosa_limpia,
                lineas=lineas_validas,
            )
        except ContabilidadError as err:
            errores.append(str(err))

    return ValidacionTabla(
        total_debe=total_debe,
        total_haber=total_haber,
        diferencia=diferencia,
        esta_cuadrado=(asiento_valido is not None),
        errores=errores,
        lineas_validas=lineas_validas,
        asiento_valido=asiento_valido,
    )


class ItemOperacionUI(BaseModel):
    """Estado de revisión de una operación dentro de la sesión interactiva."""

    operacion: Operacion
    tipo_operacion: TipoOperacion
    confianza: float
    regla_aplicada: str
    fuente_prediccion: str = "REGLAS"
    version_modelo: str = "v000"
    supuestos: list[Supuesto] = Field(default_factory=list)
    asiento_sugerido: Asiento | None = None
    asiento_confirmado: Asiento | None = None
    estado: EstadoOperacionUI = EstadoOperacionUI.PENDIENTE
    fue_editado: bool = False
    glosa_editable: str = ""
    filas_editables: list[dict[str, Any]] = Field(default_factory=list)


def inferir_actividad_flujo_linea(
    codigo: str,
    debe: Decimal,
    haber: Decimal,
    lineas_existentes: list[dict[str, Any]],
) -> str:
    """Determina la actividad de flujo de efectivo para una línea editada manualmente."""
    if codigo.strip() != "10":
        return ActividadFlujo.NO_APLICA.value

    for fila in lineas_existentes:
        if str(fila.get("codigo") or "").strip() == "10":
            flujo_prev = str(fila.get("actividad_flujo") or "").strip()
            if flujo_prev and flujo_prev != ActividadFlujo.NO_APLICA.value:
                return flujo_prev

    codigos_presentes = {str(f.get("codigo") or "").strip() for f in lineas_existentes}
    if codigos_presentes & {"33", "34"}:
        return ActividadFlujo.INVERSION.value
    if codigos_presentes & {"45", "50"}:
        return ActividadFlujo.FINANCIAMIENTO.value
    return ActividadFlujo.OPERACION.value


def _crear_item_ui_desde_resultado(res: Any) -> ItemOperacionUI:
    if res.operacion.excluida:
        estado = EstadoOperacionUI.EXCLUIDA
        glosa = ""
        filas: list[dict[str, Any]] = []
    else:
        estado = EstadoOperacionUI.PENDIENTE
        glosa = (
            res.asiento.glosa
            if res.asiento is not None
            else f"Operación {res.operacion.simbolo_ref}"
        )
        filas = asiento_a_filas(res.asiento)

    fuente_val = (
        res.fuente_prediccion.value
        if hasattr(res, "fuente_prediccion")
        else "REGLAS"
    )
    version_val = getattr(res, "version_modelo", "v000")

    return ItemOperacionUI(
        operacion=res.operacion,
        tipo_operacion=res.tipo_operacion,
        confianza=res.confianza,
        regla_aplicada=res.regla_aplicada,
        fuente_prediccion=fuente_val,
        version_modelo=version_val,
        supuestos=list(res.supuestos),
        asiento_sugerido=res.asiento,
        estado=estado,
        glosa_editable=glosa,
        filas_editables=filas,
    )


class SesionCaso(BaseModel):
    """Orquestador de estado de interfaz para el flujo Ingreso -> Confirmación + Cuentas T."""

    titulo: str = "Caso contable"
    empresa: str = ""
    periodo: str = ""
    fecha_inicial: str = ""
    fecha_caso: str = "31/12/2026"
    meses_periodo: int = 1
    tasa_ir_porcentaje: Decimal | None = None
    enunciado_raw: str = ""
    texto_excluidas: str = ""
    igv_por_defecto: bool = False
    saldos_iniciales: list[SaldoInicial] = Field(default_factory=list)
    items: list[ItemOperacionUI] = Field(default_factory=list)
    supuestos_caso: list[Supuesto] = Field(default_factory=list)
    indice_actual: int = 0
    cok_porcentaje: Decimal | None = None
    ultima_version_ml: dict[str, Any] | None = None
    balance_inicial_finalizado: bool = False
    estados_generados: bool = False
    historial_id: int | None = None
    # Id del ejercicio del historial del que se cargó esta copia (el empleado no puede sobrescribirlo:
    # su primer guardado crea una fila nueva "<título> (rev. de #N)").
    historial_origen_id: int | None = None

    @classmethod
    def crear_vacia(
        cls,
        titulo: str = "Caso práctico PCGE",
        fecha_caso: str = "31/12/2026",
        saldos_iniciales: list[SaldoInicial] | None = None,
        *,
        empresa: str = "",
        periodo: str = "",
        fecha_inicial: str = "",
        meses_periodo: int = 1,
        tasa_ir_porcentaje: Decimal | int | str | None = None,
        igv_por_defecto: bool = False,
        cok_porcentaje: Decimal | int | str | None = None,
        balance_inicial_finalizado: bool = False,
    ) -> SesionCaso:
        """Crea una sesión vacía lista para agregar y clasificar operaciones una por una."""
        cok_d: Decimal | None = None
        if cok_porcentaje is not None and str(cok_porcentaje).strip() != "":
            cok_d = redondear_moneda(str(cok_porcentaje).replace(",", ".").strip())
            if cok_d < Decimal("0.00"):
                raise ReglaContableError("El COK (%) no puede ser negativo.")
        ir_d: Decimal | None = None
        if tasa_ir_porcentaje is not None and str(tasa_ir_porcentaje).strip() != "":
            ir_d = redondear_moneda(str(tasa_ir_porcentaje).replace(",", ".").strip())
        return cls(
            titulo=titulo.strip() or "Caso práctico PCGE",
            empresa=empresa.strip(),
            periodo=periodo.strip(),
            fecha_inicial=fecha_inicial.strip(),
            fecha_caso=fecha_caso.strip() or "31/12/2026",
            meses_periodo=max(1, int(meses_periodo or 1)),
            tasa_ir_porcentaje=ir_d,
            igv_por_defecto=igv_por_defecto,
            saldos_iniciales=list(saldos_iniciales or []),
            cok_porcentaje=cok_d,
            balance_inicial_finalizado=balance_inicial_finalizado,
            estados_generados=False,
        )

    @classmethod
    def cargar_desde_enunciado(
        cls,
        *,
        titulo: str,
        enunciado: str,
        empresa: str = "",
        periodo: str = "",
        fecha_inicial: str = "",
        fecha_caso: str = "31/12/2026",
        meses_periodo: int = 1,
        tasa_ir_porcentaje: Decimal | int | str | None = None,
        texto_excluidas: str = "",
        items_saldos_iniciales: list[dict[str, Any]] | None = None,
        despejar_capital: bool = False,
        igv_por_defecto: bool = False,
        cok_porcentaje: Decimal | int | str | None = None,
        motor: MotorAprendizajeHibrido | None = None,
    ) -> SesionCaso:
        """Procesa un enunciado (con motor híbrido ML si se entrega) y prepara la confirmación."""
        supuestos_caso: list[Supuesto] = []
        saldos: list[SaldoInicial] = []
        if items_saldos_iniciales:
            saldos = construir_saldos_iniciales(
                items_saldos_iniciales,
                despejar_capital=despejar_capital,
                supuestos=supuestos_caso,
            )

        meses = max(1, int(meses_periodo or 1))
        resultados: list[Any] = (
            motor.predecir_enunciado(
                enunciado,
                excluidas=texto_excluidas,
                saldos_iniciales=saldos,
                igv_por_defecto=igv_por_defecto,
                meses_periodo=meses,
            )
            if motor is not None
            else procesar_enunciado(
                enunciado,
                excluidas=texto_excluidas,
                saldos_iniciales=saldos,
                igv_por_defecto=igv_por_defecto,
                meses_periodo=meses,
            )
        )

        items: list[ItemOperacionUI] = []
        excluidas_refs: list[str] = []
        for res in resultados:
            if res.operacion.excluida:
                excluidas_refs.append(res.operacion.simbolo_ref)
            items.append(_crear_item_ui_desde_resultado(res))

        if excluidas_refs:
            supuestos_caso.append(
                Supuesto(
                    categoria=CategoriaSupuesto.EXCLUSION,
                    referencia=", ".join(excluidas_refs),
                    descripcion=(
                        f"Se excluyeron las operaciones {', '.join(excluidas_refs)} "
                        "conservando la numeración original."
                    ),
                )
            )

        primer_activo = next(
            (i for i, item in enumerate(items) if item.estado != EstadoOperacionUI.EXCLUIDA),
            0,
        )
        cok_d: Decimal | None = None
        if cok_porcentaje is not None and str(cok_porcentaje).strip() != "":
            try:
                cok_d = redondear_moneda(str(cok_porcentaje).replace(",", ".").strip())
            except (InvalidOperation, ValueError) as exc:
                raise ReglaContableError(
                    f"El COK (%) debe ser un número válido, se recibió: {cok_porcentaje!r}"
                ) from exc
            if cok_d < Decimal("0.00"):
                raise ReglaContableError("El COK (%) no puede ser negativo.")

        ir_d: Decimal | None = None
        if tasa_ir_porcentaje is not None and str(tasa_ir_porcentaje).strip() != "":
            try:
                ir_d = redondear_moneda(str(tasa_ir_porcentaje).replace(",", ".").strip())
            except (InvalidOperation, ValueError) as exc:
                raise ReglaContableError(
                    f"El Impuesto a la Renta (%) debe ser un número válido, se recibió: {tasa_ir_porcentaje!r}"
                ) from exc
            if ir_d < Decimal("0.00"):
                raise ReglaContableError("La tasa de Impuesto a la Renta (%) no puede ser negativa.")

        return cls(
            titulo=titulo.strip() or "Caso contable",
            empresa=empresa.strip(),
            periodo=periodo.strip(),
            fecha_inicial=fecha_inicial.strip(),
            fecha_caso=fecha_caso.strip() or "31/12/2026",
            meses_periodo=meses,
            tasa_ir_porcentaje=ir_d,
            enunciado_raw=enunciado,
            texto_excluidas=texto_excluidas,
            igv_por_defecto=igv_por_defecto,
            saldos_iniciales=saldos,
            items=items,
            supuestos_caso=supuestos_caso,
            indice_actual=primer_activo,
            cok_porcentaje=cok_d,
            balance_inicial_finalizado=True,
            estados_generados=False,
        )

    def agregar_operacion_texto(
        self,
        texto: str,
        *,
        igv_por_defecto: bool | None = None,
        motor: MotorAprendizajeHibrido | None = None,
    ) -> int:
        """Agrega una nueva operación escrita por el usuario, la clasifica y la selecciona."""
        texto_limpio = re.sub(
            r"^\s*(?:[\u2460-\u2473\u3251-\u325f\u32b1-\u32bf]|[•\-\*]+|(?:Operaci[oó]n|Op\.?)\s*\d+\s*[:.)-]|(?:\(\d+\)|\d+[.):\-]))\s*",
            "",
            texto.strip(),
            flags=re.IGNORECASE,
        ).strip()
        if not texto_limpio:
            raise ReglaContableError("Escribe la descripción de la operación antes de clasificar.")

        siguiente_num = max((it.operacion.numero_original for it in self.items), default=0) + 1
        op = Operacion(numero_original=siguiente_num, texto=texto_limpio)

        compras_20 = Decimal("0.00")
        saldos_acum = inicializar_saldos_acumulados(self.saldos_iniciales)
        for it in self.items:
            asiento_ref = it.asiento_confirmado or it.asiento_sugerido
            if asiento_ref is not None:
                compras_20 += sum(
                    (l.debe for l in asiento_ref.lineas if l.cuenta_codigo == "20"),
                    Decimal("0.00"),
                )
                actualizar_saldos_acumulados(saldos_acum, asiento_ref)

        usar_igv = self.igv_por_defecto if igv_por_defecto is None else igv_por_defecto
        res: Any = (
            motor.predecir_operacion(
                op,
                saldos_iniciales=self.saldos_iniciales,
                saldos_acumulados=saldos_acum,
                compras_acumuladas=compras_20,
                igv_por_defecto=usar_igv,
                meses_periodo=self.meses_periodo,
            )
            if motor is not None
            else generar_asiento_desde_operacion(
                op,
                saldos_iniciales=self.saldos_iniciales,
                saldos_acumulados=saldos_acum,
                compras_acumuladas=compras_20,
                igv_por_defecto=usar_igv,
                meses_periodo=self.meses_periodo,
            )
        )

        item = _crear_item_ui_desde_resultado(res)
        self.items.append(item)
        self.enunciado_raw = (
            f"{self.enunciado_raw}\n{op.simbolo_ref} {texto_limpio}".strip()
            if self.enunciado_raw.strip()
            else f"{op.simbolo_ref} {texto_limpio}"
        )
        self.indice_actual = len(self.items) - 1
        self.estados_generados = False
        return self.indice_actual

    @property
    def total_n(self) -> int:
        return len(self.items)

    @property
    def total_e(self) -> int:
        return sum(1 for it in self.items if it.estado == EstadoOperacionUI.EXCLUIDA)

    @property
    def total_m(self) -> int:
        return self.total_n - self.total_e

    @property
    def total_confirmadas(self) -> int:
        return sum(1 for it in self.items if it.estado == EstadoOperacionUI.CONFIRMADA)

    def _avanzar_a_siguiente_pendiente(self, desde: int) -> None:
        total = len(self.items)
        for offset in range(1, total + 1):
            idx = (desde + offset) % total
            if self.items[idx].estado in {EstadoOperacionUI.PENDIENTE, EstadoOperacionUI.EDITANDO}:
                self.indice_actual = idx
                return

    def confirmar_operacion(
        self,
        indice: int,
        filas: list[dict[str, Any]],
        glosa: str,
        *,
        motor: MotorAprendizajeHibrido | None = None,
        aprender: bool = True,
        actor: Actor | None = None,
    ) -> Asiento:
        """Valida la edición en vivo, confirma el asiento y retroalimenta al motor ML."""
        item = self.items[indice]
        if item.estado == EstadoOperacionUI.EXCLUIDA:
            raise ReglaContableError("No se puede confirmar una operación excluida.")

        validacion = validar_filas_editadas(filas, item.operacion.numero_original, glosa)
        if validacion.asiento_valido is None:
            mensaje = "; ".join(validacion.errores)
            if not validacion.esta_cuadrado and any(
                clave in e.lower()
                for e in validacion.errores
                for clave in ("descuadrado", "al menos 2 líneas", "mayores que cero")
            ):
                raise PartidaDobleError(mensaje)
            raise ReglaContableError(mensaje)

        confirmado = validacion.asiento_valido
        item.asiento_confirmado = confirmado
        item.glosa_editable = confirmado.glosa
        item.filas_editables = asiento_a_filas(confirmado)
        item.estado = EstadoOperacionUI.CONFIRMADA
        item.fue_editado = (
            item.asiento_sugerido is None
            or confirmado.model_dump() != item.asiento_sugerido.model_dump()
        )

        if motor is not None and aprender:
            version: VersionModeloDB = motor.aprender_de_confirmacion(
                texto_original=item.operacion.texto,
                tipo_operacion=item.tipo_operacion,
                asiento_confirmado=confirmado,
                fue_editado=item.fue_editado,
                actor=actor,
            )
            self.ultima_version_ml = version.model_dump()

        self._avanzar_a_siguiente_pendiente(indice)
        self.estados_generados = False
        return confirmado

    def habilitar_edicion(self, indice: int) -> None:
        """Coloca la operación en modo edición (incluso si ya estaba confirmada/rechazada)."""
        item = self.items[indice]
        if item.estado == EstadoOperacionUI.EXCLUIDA:
            raise ReglaContableError("Una operación excluida no puede editarse.")
        item.estado = EstadoOperacionUI.EDITANDO
        self.indice_actual = indice
        self.estados_generados = False

    def restaurar_sugerencia(self, indice: int) -> None:
        """Restaura la propuesta automática original de la operación."""
        item = self.items[indice]
        if item.estado == EstadoOperacionUI.EXCLUIDA:
            return
        item.glosa_editable = (
            item.asiento_sugerido.glosa
            if item.asiento_sugerido is not None
            else f"Operación {item.operacion.simbolo_ref}"
        )
        item.filas_editables = asiento_a_filas(item.asiento_sugerido)
        item.estado = EstadoOperacionUI.EDITANDO
        self.estados_generados = False

    def rechazar_operacion(self, indice: int) -> None:
        """Rechaza el asiento propuesto dejando la operación fuera de las Cuentas T."""
        item = self.items[indice]
        if item.estado == EstadoOperacionUI.EXCLUIDA:
            raise ReglaContableError("Una operación excluida no puede rechazarse.")
        item.asiento_confirmado = None
        item.estado = EstadoOperacionUI.RECHAZADA
        self.estados_generados = False
        self._avanzar_a_siguiente_pendiente(indice)

    def eliminar_operacion(self, indice: int) -> None:
        """Elimina por completo una operación de la sesión y reajusta el índice activo."""
        if not (0 <= indice < len(self.items)):
            raise ReglaContableError("La operación seleccionada no existe.")
        self.items.pop(indice)
        if not self.items:
            self.indice_actual = 0
        else:
            self.indice_actual = min(indice, len(self.items) - 1)
        self.estados_generados = False

    def asientos_confirmados(self, excluir_indice: int | None = None) -> list[Asiento]:
        """Devuelve los asientos confirmados hasta el momento."""
        lista: list[Asiento] = []
        for idx, item in enumerate(self.items):
            if idx == excluir_indice:
                continue
            if item.estado == EstadoOperacionUI.CONFIRMADA and item.asiento_confirmado is not None:
                lista.append(item.asiento_confirmado)
        return lista

    def cuentas_t_en_vivo(
        self,
        indice_activo: int | None = None,
        filas_borrador: list[dict[str, Any]] | None = None,
        lineas_borrador_precalculadas: list[LineaAsiento] | None = None,
    ) -> list[CuentaT]:
        """Calcula las Cuentas T con SI + confirmadas + borrador en vivo (si aplica)."""
        lineas_borrador: list[LineaAsiento] | None = None
        ref_borrador: str | None = None
        excluir: int | None = None

        if indice_activo is not None and 0 <= indice_activo < len(self.items):
            item = self.items[indice_activo]
            if item.estado != EstadoOperacionUI.EXCLUIDA and item.estado != EstadoOperacionUI.RECHAZADA:
                excluir = indice_activo
                if lineas_borrador_precalculadas is not None:
                    lineas_borrador = lineas_borrador_precalculadas
                else:
                    filas_eval = filas_borrador if filas_borrador is not None else item.filas_editables
                    val = validar_filas_editadas(
                        filas_eval,
                        item.operacion.numero_original,
                        item.glosa_editable or f"Operación {item.operacion.simbolo_ref}",
                    )
                    lineas_borrador = val.lineas_validas
                ref_borrador = item.operacion.simbolo_ref

        return construir_cuentas_t(
            self.saldos_iniciales,
            self.asientos_confirmados(excluir_indice=excluir),
            lineas_borrador=lineas_borrador,
            referencia_borrador=ref_borrador,
        )

    def construir_caso_contable(self) -> tuple[CasoContable, list[Supuesto]]:
        """Arma un CasoContable completo con operaciones confirmadas y supuestos."""
        supuestos_totales: list[Supuesto] = list(self.supuestos_caso)
        asientos: list[Asiento] = []
        for item in self.items:
            if item.estado == EstadoOperacionUI.EXCLUIDA:
                continue
            if item.estado != EstadoOperacionUI.CONFIRMADA or item.asiento_confirmado is None:
                raise ReglaContableError(
                    f"Falta confirmar la operación {item.operacion.simbolo_ref} "
                    "antes de generar los estados financieros."
                )
            asientos.append(item.asiento_confirmado)
            supuestos_totales.extend(item.supuestos)

        caso = CasoContable(
            titulo=self.titulo,
            operaciones=[item.operacion for item in self.items],
            saldos_iniciales=list(self.saldos_iniciales),
            asientos=asientos,
            supuestos=supuestos_totales,
        )
        caso.validar_integridad()
        return caso, supuestos_totales

    def confirmar_todos_pendientes(
        self,
        *,
        motor: MotorAprendizajeHibrido | None = None,
        aprender: bool = False,
        actor: Actor | None = None,
    ) -> int:
        """Confirma automáticamente todas las operaciones pendientes cuyo asiento propuesto cuadra."""
        confirmadas = 0
        for idx, item in enumerate(self.items):
            if item.estado not in {EstadoOperacionUI.PENDIENTE, EstadoOperacionUI.EDITANDO}:
                continue
            val = validar_filas_editadas(
                item.filas_editables,
                item.operacion.numero_original,
                item.glosa_editable,
            )
            if val.asiento_valido is not None:
                self.confirmar_operacion(
                    idx,
                    item.filas_editables,
                    item.glosa_editable,
                    motor=motor,
                    aprender=aprender,
                    actor=actor,
                )
                confirmadas += 1
        return confirmadas

    def generar_paquete_estados(self):
        """Genera el PaqueteEstadosFinancieros incluyendo empresa, periodo, fechas y tasa IR."""
        from contabilidad.engine.assumptions import generar_paquete_estados_financieros

        caso, _ = self.construir_caso_contable()
        return generar_paquete_estados_financieros(
            caso,
            empresa=self.empresa,
            periodo=self.periodo,
            fecha_inicial=self.fecha_inicial,
            fecha_cierre=self.fecha_caso,
            tasa_ir_porcentaje=self.tasa_ir_porcentaje,
        )
