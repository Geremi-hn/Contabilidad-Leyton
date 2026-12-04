"""Pruebas integrales contra el solucionario oficial caso1_omega_sac.pdf y casos UNI."""

from decimal import Decimal

from contabilidad.domain import CasoContable
from contabilidad.engine import (
    calcular_ratios_financieros,
    construir_saldos_iniciales,
    generar_paquete_estados_financieros,
)
from contabilidad.export import exportar_pdf_bytes
from contabilidad.nlp.balance_parser import parsear_balance_inicial_texto
from contabilidad.nlp.rules import procesar_enunciado
from contabilidad.ui.casos_uni import CASOS_UNI
from contabilidad.ui.state import SesionCaso


def test_omega_sac_identico_al_solucionario_pdf_de_punta_a_punta():
    cfg = CASOS_UNI["omega_sac"]
    sesion = SesionCaso.cargar_desde_enunciado(
        titulo=cfg["titulo"],
        enunciado=cfg["enunciado"],
        empresa=cfg["empresa"],
        periodo=cfg["periodo"],
        fecha_inicial=cfg["fecha_inicial"],
        fecha_caso=cfg["fecha_cierre"],
        meses_periodo=cfg["meses_periodo"],
        tasa_ir_porcentaje=cfg["tasa_ir_porcentaje"],
        items_saldos_iniciales=cfg["saldos_iniciales"],
        despejar_capital=False,
    )
    assert sesion.total_n == 15
    assert sesion.total_e == 0
    assert sesion.total_m == 15

    confirmadas = sesion.confirmar_todos_pendientes(aprender=False)
    assert confirmadas == 15

    paquete = sesion.generar_paquete_estados()
    mayor = paquete.libro_mayor

    # Verificación exacta del Libro Mayor (sin Cuenta T para la 59)
    assert mayor.obtener_cuenta("59") is None
    assert mayor.saldo_neto_deudor("10") == Decimal("98520.00")
    assert mayor.saldo_neto_deudor("11") == Decimal("5000.00")
    assert mayor.saldo_neto_deudor("12") == Decimal("23600.00")
    assert mayor.saldo_neto_acreedor("19") == Decimal("472.00")
    assert mayor.saldo_neto_deudor("20") == Decimal("21000.00")
    assert mayor.saldo_neto_acreedor("29") == Decimal("1050.00")
    assert mayor.saldo_neto_deudor("33") == Decimal("75000.00")
    assert mayor.saldo_neto_acreedor("39") == Decimal("625.00")
    assert mayor.saldo_neto_acreedor("40") == Decimal("1620.00")
    assert mayor.saldo_neto_acreedor("42") == Decimal("15900.00")
    assert mayor.saldo_neto_acreedor("46") == Decimal("23600.00")
    assert mayor.saldo_neto_acreedor("50") == Decimal("120000.00")
    assert mayor.saldo_neto_acreedor("58") == Decimal("18000.00")
    assert mayor.obtener_cuenta("60").saldo_final == Decimal("0.00")
    assert mayor.obtener_cuenta("61").saldo_final == Decimal("0.00")

    # Balance Inicial
    assert paquete.balance_inicial.total_activo == Decimal("190000.00")
    assert paquete.balance_inicial.total_pasivo == Decimal("10000.00")
    assert paquete.balance_inicial.total_patrimonio == Decimal("180000.00")

    # EGP exacto
    assert paquete.egp.total_ingresos == Decimal("50000.00")
    assert paquete.egp.costo_ventas == Decimal("24000.00")
    assert paquete.egp.utilidad_bruta == Decimal("26000.00")
    assert paquete.egp.total_gastos == Decimal("50147.00")
    assert paquete.egp.utilidad_del_ejercicio == Decimal("-147.00")
    assert paquete.impuesto_renta_calculado == Decimal("0.00")
    assert paquete.utilidad_despues_impuesto == Decimal("-147.00")

    # Balance Final exacto (incluyendo 59 = 60,000 - 18,000 - 147 = 41,853)
    assert paquete.balance_final.total_activo == Decimal("220973.00")
    assert paquete.balance_final.total_pasivo == Decimal("41120.00")
    assert paquete.balance_final.total_patrimonio == Decimal("179853.00")
    cta_59_bf = next(l for l in paquete.balance_final.patrimonio if l.cuenta_codigo == "59")
    assert cta_59_bf.monto == Decimal("41853.00")

    # Flujo de Efectivo exacto
    fe = paquete.flujo_efectivo
    assert fe.saldo_inicial == Decimal("85000.00")
    assert fe.operacion.saldo == Decimal("3520.00")
    assert fe.inversion.saldo == Decimal("10000.00")
    assert fe.financiamiento.saldo == Decimal("0.00")
    assert fe.saldo_final == Decimal("98520.00")

    # Ratios exactos
    reporte = calcular_ratios_financieros(paquete)
    assert reporte.clasificacion.ac == Decimal("148120.00")
    assert reporte.clasificacion.anc == Decimal("75000.00")
    assert reporte.clasificacion.at_ratios == Decimal("223120.00")
    assert reporte.obtener("RC").resultado == Decimal("3.60")
    assert reporte.obtener("PA").resultado == Decimal("3.09")
    assert reporte.obtener("REf").resultado == Decimal("2.40")
    assert reporte.obtener("KT").resultado == Decimal("107000.00")
    assert reporte.obtener("RE").resultado == Decimal("0.18")
    assert reporte.obtener("ESPA").resultado == Decimal("0.23")

    # Exportación PDF válida de 11 secciones
    pdf_bytes = exportar_pdf_bytes(paquete, reporte)
    assert pdf_bytes.startswith(b"%PDF-")
    assert len(pdf_bytes) > 50_000


def test_parseo_balance_inicial_word_y_casos_uni_2_y_3():
    texto_bi_omega = """
    10 Efectivo 85.000   42 C X P comerciales 10.000
    11 Inversiones financieras 15.000
    20 Mercaderías 35.000   50 Capital 120.000
    33 Inmueble, maquinaria y equipo 55.000   59 Res. Acum. 60.000
    """
    items = parsear_balance_inicial_texto(texto_bi_omega)
    saldos = construir_saldos_iniciales(items, despejar_capital=False)
    assert sum(s.monto for s in saldos if s.lado.value == "DEBE") == Decimal("190000.00")
    assert sum(s.monto for s in saldos if s.lado.value == "HABER") == Decimal("190000.00")

    for clave in ("problema_2", "maria_bonita"):
        cfg = CASOS_UNI[clave]
        res = procesar_enunciado(
            cfg["enunciado"],
            saldos_iniciales=construir_saldos_iniciales(cfg["saldos_iniciales"]),
            meses_periodo=cfg["meses_periodo"],
        )
        assert all(r.asiento is not None and r.asiento.esta_cuadrado for r in res)
        caso = CasoContable(
            titulo=cfg["titulo"],
            operaciones=[r.operacion for r in res],
            saldos_iniciales=construir_saldos_iniciales(cfg["saldos_iniciales"]),
            asientos=[r.asiento for r in res if r.asiento is not None],
            supuestos=[s for r in res for s in r.supuestos],
        )
        paquete = generar_paquete_estados_financieros(caso)
        assert paquete.balance_final.esta_cuadrado is True
        assert paquete.flujo_efectivo.cuadra_con_cuenta_10 is True
