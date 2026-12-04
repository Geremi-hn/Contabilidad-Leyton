"""Pruebas unitarias de la FASE 1: Catálogo PCGE y motor contable base."""

from decimal import Decimal
import pytest

from contabilidad.domain import (
    ActividadFlujo,
    Asiento,
    CasoContable,
    CategoriaSupuesto,
    ConteoOperacionesError,
    CuentaInvalidaError,
    LadoContable,
    LineaAsiento,
    Operacion,
    OperacionExcluidaError,
    PartidaDobleError,
    ReglaContableError,
    SaldoInicial,
    Supuesto,
    TipoAsiento,
    circulo_a_numero,
    es_referencia_circulo,
    letra_saldo_inicial,
    numero_a_circulo,
    obtener_catalogo,
)
from contabilidad.engine import (
    calcular_igv,
    construir_saldos_iniciales,
    crear_asiento_compra_mercaderias,
    crear_asiento_consumo_mercaderias,
    crear_asiento_manual,
    crear_asiento_venta,
    desglosar_con_igv,
)


# ---------------------------------------------------------------------------
# 1. Catálogo PCGE y validaciones de cuentas
# ---------------------------------------------------------------------------

def test_catalogo_pcge_carga_exacta_elementos_1_a_6_y_70():
    catalogo = obtener_catalogo()
    cuentas = catalogo.listar_cuentas()
    assert len(cuentas) == 57
    assert catalogo.obtener("10").nombre == "Efectivo y equivalentes de efectivo"
    assert catalogo.obtener("70").nombre == "Ventas"
    assert catalogo.obtener("59").permite_cuenta_t is False


@pytest.mark.parametrize("codigo", ["71", "72", "75", "79", "80", "89", "90", "01", "104", "99", "AB", "1"])
def test_catalogo_rechaza_cuentas_prohibidas_y_subcuentas(codigo: str):
    catalogo = obtener_catalogo()
    with pytest.raises(CuentaInvalidaError):
        catalogo.obtener(codigo)


def test_cuenta_59_prohibida_en_asientos_pero_permitida_en_saldos_iniciales():
    catalogo = obtener_catalogo()
    with pytest.raises(CuentaInvalidaError):
        catalogo.validar_para_asiento("59")
    assert catalogo.validar_para_saldo_inicial("59").codigo == "59"
    assert catalogo.lado_esperado_saldo_inicial("59") == LadoContable.HABER


@pytest.mark.parametrize("codigo", ["19", "29", "39"])
def test_cuentas_correctoras_van_al_haber_en_saldos_iniciales(codigo: str):
    catalogo = obtener_catalogo()
    assert catalogo.lado_esperado_saldo_inicial(codigo) == LadoContable.HABER


# ---------------------------------------------------------------------------
# 2. Referencias y letras
# ---------------------------------------------------------------------------

def test_conversion_referencias_circulo_y_letras():
    assert numero_a_circulo(1) == "①"
    assert numero_a_circulo(15) == "⑮"
    assert numero_a_circulo(21) == "㉑"
    assert numero_a_circulo(51) == "(51)"
    assert circulo_a_numero("①") == 1
    assert circulo_a_numero("㉟") == 35
    assert circulo_a_numero("(51)") == 51
    assert es_referencia_circulo("⑩") is True
    assert es_referencia_circulo("CV") is False

    assert letra_saldo_inicial(0) == "A"
    assert letra_saldo_inicial(25) == "Z"
    assert letra_saldo_inicial(26) == "AA"


# ---------------------------------------------------------------------------
# 3. Partida doble, reglas prohibidas y casos manuales cuadrados
# ---------------------------------------------------------------------------

def test_asientos_manuales_cuadrados_planillas_prestamo_depreciacion():
    # Planillas
    asiento_planilla = crear_asiento_manual(
        numero_operacion=1,
        glosa="Pago de planilla de sueldos",
        lineas=[
            LineaAsiento(cuenta_codigo="62", debe="5000", explicacion_monto="Dato directo planilla"),
            LineaAsiento(cuenta_codigo="41", haber="5000", explicacion_monto="Remuneración por pagar"),
        ],
    )
    assert asiento_planilla.esta_cuadrado
    assert asiento_planilla.total_debe == Decimal("5000.00")

    # Préstamo bancario recibido
    asiento_prestamo = crear_asiento_manual(
        numero_operacion=2,
        glosa="Obtención de préstamo bancario",
        lineas=[
            LineaAsiento(
                cuenta_codigo="10",
                debe="20000",
                explicacion_monto="Desembolso recibido",
                actividad_flujo=ActividadFlujo.FINANCIAMIENTO,
            ),
            LineaAsiento(cuenta_codigo="45", haber="20000", explicacion_monto="Obligación financiera"),
        ],
    )
    assert asiento_prestamo.esta_cuadrado

    # Depreciación del periodo (sin efectivo)
    asiento_dep = crear_asiento_manual(
        numero_operacion=3,
        glosa="Depreciación del activo fijo",
        lineas=[
            LineaAsiento(cuenta_codigo="68", debe="1200", explicacion_monto="10% anual ÷ 12 meses"),
            LineaAsiento(cuenta_codigo="39", haber="1200", explicacion_monto="Depreciación acumulada"),
        ],
    )
    assert asiento_dep.esta_cuadrado


def test_rechaza_asiento_descuadrado_explicacion_vacia_y_tipos_prohibidos():
    # Descuadrado
    with pytest.raises(PartidaDobleError):
        Asiento(
            numero_operacion=1,
            glosa="Asiento descuadrado",
            lineas=[
                LineaAsiento(cuenta_codigo="63", debe="100", explicacion_monto="Servicio"),
                LineaAsiento(cuenta_codigo="10", haber="90", explicacion_monto="Pago menor"),
            ],
        )

    # Sin explicación
    with pytest.raises(ReglaContableError):
        LineaAsiento(cuenta_codigo="10", debe="100", explicacion_monto="   ")

    # Debe y Haber simultáneos en una línea
    with pytest.raises(ReglaContableError):
        LineaAsiento(cuenta_codigo="10", debe="100", haber="100", explicacion_monto="Inválido")

    # Tipos prohibidos
    for tipo_prohibido in (
        TipoAsiento.APERTURA,
        TipoAsiento.CIERRE,
        TipoAsiento.AJUSTE,
        TipoAsiento.REGULARIZACION,
        TipoAsiento.RECLASIFICACION,
    ):
        with pytest.raises(ReglaContableError):
            Asiento(
                numero_operacion=1,
                glosa="Intento prohibido",
                tipo_asiento=tipo_prohibido,
                lineas=[
                    LineaAsiento(cuenta_codigo="10", debe="100", explicacion_monto="Prueba"),
                    LineaAsiento(cuenta_codigo="50", haber="100", explicacion_monto="Prueba"),
                ],
            )


# ---------------------------------------------------------------------------
# 4. IGV 18% y formato combinado de compras (20/40/60/61)
# ---------------------------------------------------------------------------

def test_calculo_y_desglose_igv_18_exacto():
    assert calcular_igv("1000") == Decimal("180.00")
    base, igv = desglosar_con_igv("1180")
    assert base == Decimal("1000.00")
    assert igv == Decimal("180.00")

    # Prueba de redondeo al céntimo garantizando suma exacta
    base2, igv2 = desglosar_con_igv("100")
    assert base2 + igv2 == Decimal("100.00")


def test_compra_mercaderias_formato_combinado_efectivo_por_defecto_y_credito_parcial():
    supuestos: list[Supuesto] = []
    asiento = crear_asiento_compra_mercaderias(
        numero_operacion=1,
        monto="1000",
        incluye_igv=False,
        supuestos=supuestos,
    )
    assert asiento.referencia == "①"
    assert asiento.esta_cuadrado
    assert asiento.total_debe == Decimal("3180.00")  # 1000(20) + 180(40) + 1000(60) + 1000(61)

    # Verificar saldo neto 0 en cuentas de tránsito 60 y 61
    neto_60 = sum((l.debe - l.haber for l in asiento.lineas if l.cuenta_codigo == "60"), Decimal("0.00"))
    neto_61 = sum((l.debe - l.haber for l in asiento.lineas if l.cuenta_codigo == "61"), Decimal("0.00"))
    assert neto_60 == Decimal("0.00")
    assert neto_61 == Decimal("0.00")
    assert any(l.cuenta_codigo == "10" and l.haber == Decimal("1180.00") for l in asiento.lineas)
    assert any(s.categoria == CategoriaSupuesto.EFECTIVO_DEFAULT for s in supuestos)

    # Compra de materias primas (24) 40% contado y 60% crédito (42)
    asiento_parcial = crear_asiento_compra_mercaderias(
        numero_operacion=2,
        monto="1180",
        incluye_igv=True,
        cuenta_existencia="24",
        porcentaje_efectivo="40",
    )
    assert asiento_parcial.esta_cuadrado
    assert any(l.cuenta_codigo == "24" and l.debe == Decimal("1000.00") for l in asiento_parcial.lineas)
    assert any(l.cuenta_codigo == "10" and l.haber == Decimal("472.00") for l in asiento_parcial.lineas)
    assert any(l.cuenta_codigo == "42" and l.haber == Decimal("708.00") for l in asiento_parcial.lineas)


# ---------------------------------------------------------------------------
# 5. Venta con costo de ventas integrado, regla 70 única y consumo periódico
# ---------------------------------------------------------------------------

def test_venta_con_costo_de_ventas_dentro_de_la_operacion_y_redireccion_70():
    supuestos: list[Supuesto] = []
    asiento = crear_asiento_venta(
        numero_operacion=3,
        monto="2000",
        incluye_igv=False,
        cuenta_ingreso="75",  # debe redirigirse a 70 y anotarse en supuestos
        costo_ventas="1200",
        supuestos=supuestos,
    )
    assert asiento.referencia == "③"
    assert asiento.esta_cuadrado
    assert asiento.total_debe == Decimal("3560.00")  # 2360(10) + 1200(69)
    assert any(l.cuenta_codigo == "70" and l.haber == Decimal("2000.00") for l in asiento.lineas)
    assert any(l.cuenta_codigo == "40" and l.haber == Decimal("360.00") and l.es_igv for l in asiento.lineas)
    assert any(l.cuenta_codigo == "69" and l.debe == Decimal("1200.00") for l in asiento.lineas)
    assert any(l.cuenta_codigo == "20" and l.haber == Decimal("1200.00") for l in asiento.lineas)
    assert any(s.categoria == CategoriaSupuesto.CUENTA_70 for s in supuestos)
    assert any(s.categoria == CategoriaSupuesto.EFECTIVO_DEFAULT for s in supuestos)


def test_consumo_mercaderias_formula_y_cv_independiente():
    supuestos: list[Supuesto] = []
    asiento_cv = crear_asiento_consumo_mercaderias(
        existencias_iniciales="3000",
        compras="5000",
        existencias_finales="2500",
        es_cv_independiente=True,
        supuestos=supuestos,
    )
    assert asiento_cv.referencia == "CV"
    assert asiento_cv.es_cv_independiente is True
    assert asiento_cv.total_debe == Decimal("5500.00")
    assert any(s.categoria == CategoriaSupuesto.COSTO_VENTAS for s in supuestos)


# ---------------------------------------------------------------------------
# 6. Exclusión de operaciones y regla M = N - E
# ---------------------------------------------------------------------------

def test_exclusion_operaciones_m_igual_n_menos_e_y_numeracion_original():
    caso = CasoContable(
        titulo="Caso de prueba",
        operaciones=[
            Operacion(numero_original=1, texto="Compra mercaderías S/ 500"),
            Operacion(numero_original=2, texto="Operación excluida"),
            Operacion(numero_original=3, texto="Venta mercaderías S/ 900"),
        ],
    )
    caso.marcar_excluidas([2])
    assert caso.total_operaciones_n == 3
    assert caso.total_excluidas_e == 1
    assert caso.total_asientos_esperados_m == 2

    # Intentar registrar asiento en operación excluida debe fallar
    asiento_2 = crear_asiento_venta(numero_operacion=2, monto="100", efectivo_explicito=True)
    with pytest.raises(OperacionExcluidaError):
        caso.registrar_asiento(asiento_2)

    # Registrar operaciones 1 y 3 (conservando ③ sin renumerar a ②)
    caso.registrar_asiento(
        crear_asiento_compra_mercaderias(numero_operacion=1, monto="500", efectivo_explicito=True)
    )
    # Falta la operación 3 -> integridad falla
    with pytest.raises(ConteoOperacionesError):
        caso.validar_integridad()

    caso.registrar_asiento(
        crear_asiento_venta(numero_operacion=3, monto="900", efectivo_explicito=True)
    )
    # No se puede duplicar asiento para la misma operación
    with pytest.raises(ConteoOperacionesError):
        caso.registrar_asiento(
            crear_asiento_venta(numero_operacion=3, monto="900", efectivo_explicito=True)
        )

    caso.validar_integridad()
    assert [a.referencia for a in caso.asientos] == ["①", "③"]


# ---------------------------------------------------------------------------
# 7. Saldos iniciales con letras y despeje de Capital
# ---------------------------------------------------------------------------

def test_saldos_iniciales_con_letras_correctoras_y_despeje_capital():
    supuestos: list[Supuesto] = []
    saldos = construir_saldos_iniciales(
        [
            {"descripcion": "Efectivo en caja", "cuenta_codigo": "10", "monto": "15000"},
            {"descripcion": "Mercaderías", "cuenta_codigo": "20", "monto": "10000"},
            {"descripcion": "Depreciación acumulada", "cuenta_codigo": "39", "monto": "2000"},
            {"descripcion": "Facturas por pagar", "cuenta_codigo": "42", "monto": "5000"},
        ],
        despejar_capital=True,
        supuestos=supuestos,
    )
    assert [s.letra for s in saldos] == ["A", "B", "C", "D", "E"]
    assert saldos[2].lado == LadoContable.HABER  # Correctora 39 al Haber
    capital = saldos[-1]
    assert capital.cuenta_codigo == "50"
    assert capital.es_despejado is True
    assert capital.monto == Decimal("18000.00")  # 25000 - (2000 + 5000)
    assert any(s.categoria == CategoriaSupuesto.DESPEJE_CAPITAL for s in supuestos)


def test_saldos_iniciales_rechaza_cuentas_de_resultados_y_lado_incorrecto():
    with pytest.raises(CuentaInvalidaError):
        SaldoInicial(
            letra="A",
            descripcion="Ventas iniciales",
            cuenta_codigo="70",
            monto="1000",
            lado=LadoContable.HABER,
            explicacion="Inválido",
        )

    with pytest.raises(ReglaContableError):
        SaldoInicial(
            letra="A",
            descripcion="Efectivo en lado incorrecto",
            cuenta_codigo="10",
            monto="1000",
            lado=LadoContable.HABER,
            explicacion="Debe ser DEBE",
        )
