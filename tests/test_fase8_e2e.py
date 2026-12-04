"""Pruebas finales de punta a punta (FASE 8) con 3 casos completos, errores y CLI."""

from decimal import Decimal
from pathlib import Path
import pytest
from openpyxl import load_workbook

from conftest import crear_usuarios_y_actor
from contabilidad.cli import main as cli_main
from contabilidad.domain import CategoriaSupuesto, ReglaContableError
from contabilidad.engine import (
    calcular_ratios_financieros,
    generar_paquete_estados_financieros,
)
from contabilidad.export import HOJAS_EXCEL, exportar_excel_archivo
from contabilidad.ml import FuentePrediccion, MotorAprendizajeHibrido
from contabilidad.ui import SesionCaso


def _confirmar_todo_sin_edicion(sesion: SesionCaso, motor: MotorAprendizajeHibrido) -> None:
    for idx, item in enumerate(sesion.items):
        if item.operacion.excluida:
            continue
        assert item.asiento_sugerido is not None, (
            f"Se esperaba asiento sugerido para {item.operacion.simbolo_ref}: {item.operacion.texto}"
        )
        sesion.confirmar_operacion(idx, item.filas_editables, item.glosa_editable, motor=motor,
                              actor=crear_usuarios_y_actor(motor.db, "empleado"))


# ---------------------------------------------------------------------------
# Caso E2E 1: Empresa comercial completa con exclusiones, COK y Excel
# ---------------------------------------------------------------------------

def test_e2e_caso_1_comercial_completo_con_exclusiones_cok_y_excel(tmp_path: Path):
    motor = MotorAprendizajeHibrido(
        db_path=tmp_path / "db1.sqlite",
        models_dir=tmp_path / "models1",
    )
    enunciado = """
    ① Se compra mercaderías por S/ 2,000 añadir IGV.
    ② Se vende mercaderías por S/ 5,000 añadir IGV al contado, costo de ventas S/ 2,500.
    ③ Se vende mercaderías por S/ 4,000 añadir IGV, mitad al contado y mitad al crédito; costo de ventas S/ 2,000.
    ④ Se paga la planilla de sueldos por S/ 1,500 en efectivo.
    ⑤ Operación promocional excluida por S/ 999.
    ⑥ Se obtiene un préstamo bancario por S/ 10,000 depositado en cuenta.
    ⑦ Se paga cuota del préstamo bancario: capital S/ 1,000 e intereses S/ 200 en efectivo.
    ⑧ Se compra una computadora por S/ 3,000 añadir IGV al contado.
    ⑨ Operación de publicidad excluida por S/ 700.
    ⑩ Se registra depreciación del periodo por S/ 500.
    """
    saldos_iniciales = [
        {"descripcion": "Efectivo", "cuenta_codigo": "10", "monto": "20000"},
        {"descripcion": "Cuentas por cobrar", "cuenta_codigo": "12", "monto": "4000"},
        {"descripcion": "Mercaderías", "cuenta_codigo": "20", "monto": "10000"},
        {"descripcion": "Propiedad, planta y equipo", "cuenta_codigo": "33", "monto": "12000"},
        {"descripcion": "Depreciación acumulada", "cuenta_codigo": "39", "monto": "2000"},
        {"descripcion": "Cuentas por pagar", "cuenta_codigo": "42", "monto": "6000"},
        {"descripcion": "Resultados acumulados", "cuenta_codigo": "59", "monto": "3000"},
    ]

    sesion = SesionCaso.cargar_desde_enunciado(
        titulo="E2E Caso 1 Comercial",
        enunciado=enunciado,
        texto_excluidas="⑤, ⑨",
        items_saldos_iniciales=saldos_iniciales,
        despejar_capital=True,
        cok_porcentaje="5",
        motor=motor,
    )
    assert sesion.total_n == 10
    assert sesion.total_e == 2
    assert sesion.total_m == 8

    _confirmar_todo_sin_edicion(sesion, motor)
    caso, _ = sesion.construir_caso_contable()
    paquete = generar_paquete_estados_financieros(caso)
    reporte = calcular_ratios_financieros(paquete, cok_porcentaje=sesion.cok_porcentaje)

    assert paquete.libro_mayor.referencias_completas is True
    assert paquete.libro_mayor.referencias_encontradas == ["①", "②", "③", "④", "⑥", "⑦", "⑧", "⑩"]
    assert paquete.balance_inicial.esta_cuadrado is True
    assert paquete.egp.utilidad_del_ejercicio == Decimal("2300.00")
    assert paquete.balance_final.esta_cuadrado is True
    assert paquete.flujo_efectivo.cuadra_con_cuenta_10 is True
    assert paquete.flujo_efectivo.saldo_final == Decimal("29660.00")
    assert paquete.linea_verificacion == (
        "Operaciones del enunciado: 10 (excluidas: ⑤, ⑨) | "
        "Asientos: 8 | Referencias en el mayor: completas | "
        "Flujo de efectivo: saldo final = saldo cuenta 10"
    )
    assert reporte.clasificacion.at_ratios != reporte.clasificacion.at_balance_final
    assert len(reporte.ratios) == 18

    ruta_xlsx = tmp_path / "e2e_caso1.xlsx"
    exportar_excel_archivo(paquete, reporte, ruta_xlsx)
    wb = load_workbook(ruta_xlsx, data_only=False)
    assert wb.sheetnames == HOJAS_EXCEL


# ---------------------------------------------------------------------------
# Caso E2E 2: Pérdida, 40 deudora, % sobre SI y aprendizaje ML con edición
# ---------------------------------------------------------------------------

def test_e2e_caso_2_perdida_igv_favor_y_aprendizaje_ml(tmp_path: Path):
    motor = MotorAprendizajeHibrido(
        db_path=tmp_path / "db2.sqlite",
        models_dir=tmp_path / "models2",
    )
    enunciado = """
    ① Se cobra el 50% de las cuentas por cobrar comerciales en efectivo.
    ② Se paga el 40% de las cuentas por pagar a proveedores en efectivo.
    ③ Se compra mercaderías por S/ 3,000 añadir IGV en efectivo.
    ④ Se paga membresía gremial empresarial por S/ 1,200 en efectivo.
    """
    saldos_iniciales = [
        {"descripcion": "Efectivo", "cuenta_codigo": "10", "monto": "12000"},
        {"descripcion": "Cuentas por cobrar", "cuenta_codigo": "12", "monto": "4000"},
        {"descripcion": "Cobranza dudosa", "cuenta_codigo": "19", "monto": "500"},
        {"descripcion": "Cuentas por pagar", "cuenta_codigo": "42", "monto": "5000"},
    ]

    sesion = SesionCaso.cargar_desde_enunciado(
        titulo="E2E Caso 2 Pérdida y ML",
        enunciado=enunciado,
        items_saldos_iniciales=saldos_iniciales,
        despejar_capital=True,
        motor=motor,
    )
    # Confirmar ①, ②, ③
    for idx in (0, 1, 2):
        it = sesion.items[idx]
        sesion.confirmar_operacion(idx, it.filas_editables, it.glosa_editable, motor=motor,
                              actor=crear_usuarios_y_actor(motor.db, "empleado"))

    # ④ Se edita manualmente a cuenta 65 (Otros gastos de gestión) / 10 y se confirma
    sesion.confirmar_operacion(
        3,
        [
            {"codigo": "65", "debe": 1200.0, "haber": 0.0, "explicacion": "Membresía gremial"},
            {"codigo": "10", "debe": 0.0, "haber": 1200.0, "explicacion": "Pago en efectivo"},
        ],
        "Pago membresía gremial",
        motor=motor,
        actor=crear_usuarios_y_actor(motor.db, "empleado"),
    )

    caso, _ = sesion.construir_caso_contable()
    paquete = generar_paquete_estados_financieros(caso)
    reporte = calcular_ratios_financieros(paquete)

    assert paquete.egp.utilidad_del_ejercicio == Decimal("-1200.00")
    assert paquete.balance_final.esta_cuadrado is True
    assert paquete.flujo_efectivo.cuadra_con_cuenta_10 is True
    # 40 quedó con saldo deudor de 540.00 en Activo
    assert next(l for l in paquete.balance_final.activos if l.cuenta_codigo == "40").monto == Decimal("540.00")
    # 59 refleja la pérdida
    assert next(l for l in paquete.balance_final.patrimonio if l.cuenta_codigo == "59").monto == Decimal("-1200.00")

    ruta_xlsx = tmp_path / "e2e_caso2.xlsx"
    exportar_excel_archivo(paquete, reporte, ruta_xlsx)
    assert load_workbook(ruta_xlsx).sheetnames == HOJAS_EXCEL

    # Verificar que en un caso posterior la frase aprendida sale desde MEMORIA
    sesion_nueva = SesionCaso.cargar_desde_enunciado(
        titulo="E2E Caso 2 bis",
        enunciado="① Se paga membresía gremial empresarial por S/ 2,400 en efectivo.",
        motor=motor,
    )
    item_nuevo = sesion_nueva.items[0]
    assert item_nuevo.fuente_prediccion == FuentePrediccion.MEMORIA.value
    assert next(l for l in item_nuevo.asiento_sugerido.lineas if l.cuenta_codigo == "65").debe == Decimal("2400.00")


# ---------------------------------------------------------------------------
# Caso E2E 3: Consumo periódico, otros ingresos a 70 y cuenta fuera de grupo
# ---------------------------------------------------------------------------

def test_e2e_caso_3_consumo_periodico_otros_ingresos_70_y_cuenta_24(tmp_path: Path):
    motor = MotorAprendizajeHibrido(
        db_path=tmp_path / "db3.sqlite",
        models_dir=tmp_path / "models3",
    )
    enunciado = """
    ① Se compra mercaderías por S/ 3,000 añadir IGV.
    ② Se compra materias primas por S/ 1,000 sin IGV en efectivo.
    ③ Se vende mercaderías por S/ 6,000 añadir IGV en efectivo.
    ④ Se determina el consumo de mercaderías con existencias finales de S/ 1,500.
    ⑤ Se percibe alquileres ganados por S/ 800 en efectivo.
    ⑥ Se pagan arbitrios municipales por S/ 200.
    """
    saldos_iniciales = [
        {"descripcion": "Efectivo", "cuenta_codigo": "10", "monto": "10000"},
        {"descripcion": "Mercaderías", "cuenta_codigo": "20", "monto": "2000"},
    ]

    sesion = SesionCaso.cargar_desde_enunciado(
        titulo="E2E Caso 3 Consumo y 70",
        enunciado=enunciado,
        items_saldos_iniciales=saldos_iniciales,
        despejar_capital=True,
        motor=motor,
    )
    _confirmar_todo_sin_edicion(sesion, motor)
    caso, _ = sesion.construir_caso_contable()
    paquete = generar_paquete_estados_financieros(caso)
    reporte = calcular_ratios_financieros(paquete)

    # Consumo = SI(2000) + Compras(3000) - EF(1500) = 3500
    assert paquete.egp.costo_ventas == Decimal("3500.00")
    # Ingresos 70 = 6000 (venta) + 800 (alquileres ganados llevados a 70)
    assert paquete.egp.total_ingresos == Decimal("6800.00")
    assert any(s.categoria == CategoriaSupuesto.CUENTA_70 for s in paquete.supuestos)
    assert paquete.balance_final.esta_cuadrado is True
    assert paquete.flujo_efectivo.cuadra_con_cuenta_10 is True

    # Cuenta 24 (Materias primas) fuera de grupos estándar de ratios
    assert any("24" in c for c in reporte.clasificacion.cuentas_fuera_de_grupo)
    assert reporte.obtener("RGFSV").aplica is False
    assert reporte.obtener("RGFSV").resultado_texto.startswith("No aplica: falta ")

    ruta_xlsx = tmp_path / "e2e_caso3.xlsx"
    exportar_excel_archivo(paquete, reporte, ruta_xlsx)
    assert load_workbook(ruta_xlsx).sheetnames == HOJAS_EXCEL


# ---------------------------------------------------------------------------
# Manejo de errores y CLI
# ---------------------------------------------------------------------------

def test_manejo_errores_y_cli_check(tmp_path: Path):
    with pytest.raises(ReglaContableError):
        SesionCaso.cargar_desde_enunciado(
            titulo="Error COK",
            enunciado="① Compra mercaderías S/ 500",
            cok_porcentaje="abc",
        )

    with pytest.raises(ReglaContableError):
        SesionCaso.cargar_desde_enunciado(
            titulo="Error COK negativo",
            enunciado="① Compra mercaderías S/ 500",
            cok_porcentaje="-5",
        )

    with pytest.raises(ReglaContableError):
        SesionCaso.cargar_desde_enunciado(
            titulo="Enunciado vacío",
            enunciado="   ",
        )

    sesion = SesionCaso.cargar_desde_enunciado(
        titulo="Pendiente",
        enunciado="① Compra mercaderías S/ 500",
    )
    with pytest.raises(ReglaContableError):
        sesion.construir_caso_contable()

    assert cli_main(["--check"]) == 0
