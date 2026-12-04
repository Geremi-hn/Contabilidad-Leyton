"""Casos propuestos precargados de Contabilidad Financiera (UNI - FIIS)."""

from __future__ import annotations

from typing import Any

CASOS_UNI: dict[str, dict[str, Any]] = {
    "omega_sac": {
        "etiqueta": "Problema 1 — OMEGA SAC (enero 20X1, 15 operaciones)",
        "titulo": "Contabilidad Financiera — Caso 1 (Problema 1)",
        "empresa": "OMEGA SAC (producción de neumáticos) — UNI, FIIS",
        "periodo": "enero 20X1",
        "fecha_inicial": "31/12/20XX",
        "fecha_cierre": "31/01/20X1",
        "meses_periodo": 1,
        "tasa_ir_porcentaje": "30",
        "cok_porcentaje": "",
        "igv_por_defecto": False,
        "excluidas": "",
        "saldos_iniciales": [
            {"descripcion": "Efectivo", "cuenta_codigo": "10", "monto": 85000.0, "explicacion": "Dato del enunciado"},
            {"descripcion": "Inversiones financieras", "cuenta_codigo": "11", "monto": 15000.0, "explicacion": "Dato del enunciado"},
            {"descripcion": "Mercaderías", "cuenta_codigo": "20", "monto": 35000.0, "explicacion": "Dato del enunciado"},
            {"descripcion": "Inm., maquinaria y equipo", "cuenta_codigo": "33", "monto": 55000.0, "explicacion": "Dato del enunciado"},
            {"descripcion": "CxP comerciales", "cuenta_codigo": "42", "monto": 10000.0, "explicacion": "Dato del enunciado"},
            {"descripcion": "Capital", "cuenta_codigo": "50", "monto": 120000.0, "explicacion": "Dato del enunciado"},
            {"descripcion": "Resultados acumulados", "cuenta_codigo": "59", "monto": 60000.0, "explicacion": "Dato del enunciado"},
        ],
        "despejar_capital": False,
        "enunciado": (
            "① Se compran S/. 10 000 (añadir el IGV) de mercaderías.50% al contado y 50% al crédito.\n"
            "② Se pagan planillas por S/. 10.000 en el mes de enero de 20X1.\n"
            "③ Vendió 1,000 acciones a un precio de S/. 10.00 cada una, de la empresa Backus que había comprado en la Bolsa de Valores de Lima.\n"
            "④ Se venden mercaderías por un valor de S/. 30 000 (añadir IGV), el costo es de S/. 12.000.\n"
            "⑤ Se compra una máquina por S/. 20 000 al crédito, añadir IGV.\n"
            "⑥ Pagamos alquiler de planta por S/. 2 000 en efectivo.\n"
            "⑦ Pagamos impuestos a la Municipalidad por concepto de arbitrios por S/.500.\n"
            "⑧ La depreciación de los inmuebles, maquinaria y equipo se deprecian en línea recta, a una tasa del 10% anual.\n"
            "⑨ Se venden mercaderías por un valor de S/. 20.000 al crédito (añadir IGV), el costo es de S/. 12 000.\n"
            "⑩ Se paga publicidad por S/. 10.000 (Incluir adicional el IGV).\n"
            "⑪ Se provisiona el 5% del valor actual de los inventarios por desvalorización de existencias.\n"
            "⑫ Se provisiona el 2% por cobranza dudosa.\n"
            "⑬ Se entrega una donación por S/. 500 a una hermandad.\n"
            "⑭ Paga mantenimiento a terceros por S/.1.000 (añadir IGV).\n"
            "⑮ De las utilidades de ejercicios anteriores se reservas el 30%."
        ),
    },
    "problema_2": {
        "etiqueta": "Problema 2 — Caso Agosto 2023 (14 operaciones)",
        "titulo": "Contabilidad Financiera — Problema 2",
        "empresa": "Empresa Comercial — UNI, FIIS",
        "periodo": "agosto 2023",
        "fecha_inicial": "31/07/2023",
        "fecha_cierre": "31/08/2023",
        "meses_periodo": 1,
        "tasa_ir_porcentaje": "",
        "cok_porcentaje": "",
        "igv_por_defecto": False,
        "excluidas": "",
        "saldos_iniciales": [
            {"descripcion": "Efectivo", "cuenta_codigo": "10", "monto": 110000.0, "explicacion": "Dato del enunciado"},
            {"descripcion": "Inversiones financieras", "cuenta_codigo": "11", "monto": 20000.0, "explicacion": "Dato del enunciado"},
            {"descripcion": "C x C Comerciales", "cuenta_codigo": "12", "monto": 25000.0, "explicacion": "Dato del enunciado"},
            {"descripcion": "C x C accionistas", "cuenta_codigo": "14", "monto": 10000.0, "explicacion": "Dato del enunciado"},
            {"descripcion": "C x C diversas", "cuenta_codigo": "16", "monto": 5000.0, "explicacion": "Dato del enunciado"},
            {"descripcion": "Mercaderías", "cuenta_codigo": "20", "monto": 160000.0, "explicacion": "Dato del enunciado"},
            {"descripcion": "Desvalorización de existencias", "cuenta_codigo": "29", "monto": 10000.0, "explicacion": "Dato del enunciado"},
            {"descripcion": "Inm. Maquinaria y equipos", "cuenta_codigo": "33", "monto": 80000.0, "explicacion": "Dato del enunciado"},
            {"descripcion": "Activos diferidos", "cuenta_codigo": "37", "monto": 10000.0, "explicacion": "Dato del enunciado"},
            {"descripcion": "Depreciación acumulada", "cuenta_codigo": "39", "monto": 10000.0, "explicacion": "Dato del enunciado"},
            {"descripcion": "Tributos por pagar", "cuenta_codigo": "40", "monto": 15000.0, "explicacion": "Dato del enunciado"},
            {"descripcion": "C x P Comerciales", "cuenta_codigo": "42", "monto": 20000.0, "explicacion": "Dato del enunciado"},
            {"descripcion": "Obligaciones financieras", "cuenta_codigo": "45", "monto": 40000.0, "explicacion": "Dato del enunciado"},
            {"descripcion": "C x P diversas", "cuenta_codigo": "46", "monto": 10000.0, "explicacion": "Dato del enunciado"},
            {"descripcion": "Provisiones", "cuenta_codigo": "48", "monto": 4000.0, "explicacion": "Dato del enunciado"},
            {"descripcion": "Pasivos diferidos", "cuenta_codigo": "49", "monto": 6000.0, "explicacion": "Dato del enunciado"},
            {"descripcion": "Capital", "cuenta_codigo": "50", "monto": 210000.0, "explicacion": "Dato del enunciado"},
            {"descripcion": "Resultados acumulados", "cuenta_codigo": "59", "monto": 95000.0, "explicacion": "Dato del enunciado"},
        ],
        "despejar_capital": False,
        "enunciado": (
            "① Vendió mercaderías por un valor de S/. 100.000 (falta añadir el IGV), ganando el 25% por la transacción.\n"
            "② Paga planillas a los trabajadores por un monto de S/ 30.000, provisionando el 30% adicional para Compensación de Tiempo de Servicios (CTS).\n"
            "③ Vende mercaderías en efectivo por un monto de S/. 150.000 (falta incluir el IGV), ganando el 40% por la venta.\n"
            "④ Cobra el 60% de las cuentas por cobrar comerciales a terceros.\n"
            "⑤ El 40% de los activos diferidos eran pagos de alquileres que se usaron en julio del año 2013.\n"
            "⑥ Se paga el 30% de las cuenta por pagar comerciales a terceros.\n"
            "⑦ Se paga al banco S/. 30.000 de la deuda contraída.\n"
            "⑧ La empresa paga luz por S/. 4.000, agua por S/. 1.000, cable S/. 300, internet S/. 400 (a cada rubro deben añadir por concepto de IGV).\n"
            "⑨ Pagamos impuestos a la Municipalidad por concepto de arbitrios por S/.300.\n"
            "⑩ Se pagan tributos adeudados por S/. 5.000.\n"
            "⑪ La depreciación de los inmuebles, maquinaria y equipo se deprecian en línea recta, a una tasa del 10% anual.\n"
            "⑫ Se compra mercaderías por S/. 40.000 (añadir IGV)\n"
            "⑬ Se provisiona el 5% del valor actual de los inventarios por desvalorización de existencias.\n"
            "⑭ Se pagan intereses por préstamos anteriores por el monto de S/. 4.000."
        ),
    },
    "maria_bonita": {
        "etiqueta": "Problema 3 — María Bonita Corredores (diciembre 2024, 12 operaciones)",
        "titulo": "Contabilidad Financiera — Problema 3",
        "empresa": "María Bonita Corredores de Inmuebles",
        "periodo": "diciembre 2024",
        "fecha_inicial": "30/11/2024",
        "fecha_cierre": "31/12/2024",
        "meses_periodo": 1,
        "tasa_ir_porcentaje": "",
        "cok_porcentaje": "",
        "igv_por_defecto": False,
        "excluidas": "",
        "saldos_iniciales": [
            {"descripcion": "Efectivo", "cuenta_codigo": "10", "monto": 6750.0, "explicacion": "Balance de comprobación"},
            {"descripcion": "Cuentas por cobrar comerciales terceros", "cuenta_codigo": "12", "monto": 6300.0, "explicacion": "Balance de comprobación"},
            {"descripcion": "Cuentas por cobrar comerciales relacionadas", "cuenta_codigo": "13", "monto": 5100.0, "explicacion": "Balance de comprobación"},
            {"descripcion": "Seguro pagado por adelantado", "cuenta_codigo": "18", "monto": 2900.0, "explicacion": "Balance de comprobación"},
            {"descripcion": "Edificio + Mobiliario de oficina", "cuenta_codigo": "33", "monto": 61800.0, "explicacion": "Edificio 55,000 + Mobiliario 6,800"},
            {"descripcion": "Depreciación acumulada (Edificio + Mobiliario)", "cuenta_codigo": "39", "monto": 7000.0, "explicacion": "Depreciación 5,000 + 2,000"},
            {"descripcion": "Cuentas por pagar comerciales terceros", "cuenta_codigo": "42", "monto": 15000.0, "explicacion": "Balance de comprobación"},
            {"descripcion": "Cuentas por pagar diversas", "cuenta_codigo": "46", "monto": 6700.0, "explicacion": "Balance de comprobación"},
            {"descripcion": "Obligaciones financieras", "cuenta_codigo": "45", "monto": 2500.0, "explicacion": "Balance de comprobación"},
            {"descripcion": "Capital social", "cuenta_codigo": "50", "monto": 42700.0, "explicacion": "Balance de comprobación"},
            {"descripcion": "Utilidades retenidas", "cuenta_codigo": "59", "monto": 8950.0, "explicacion": "Utilidades retenidas 9,650 neto de tributo a favor 700"},
        ],
        "despejar_capital": False,
        "enunciado": (
            "① Se compró papelería para las oficinas por un monto de S/. 350 falta añadir el IGV respectivo, la papelería se pagó con cheque N°0415.\n"
            "② Se recibieron ingresos por S/ 7.500, los cuales no incluyen el IGV correspondiente y fueron depositados en la cuenta de la empresa.\n"
            "③ Se recibieron ingresos por S/ 1.550 los cuáles fueron a crédito, falta considerar el IGV adicional.\n"
            "④ Un corredor de empresa tuvo que viajar a una ciudad cercana para cerrar un trato, el costo del viaje que reportó acompañado debidamente de los comprobantes correspondientes fue de S/. 2.180, no incluye el IGV y se le pagaron inmediatamente.\n"
            "⑤ Se pagó a los empleados por la primera quincena del mes la cantidad de S/ 3.600.\n"
            "⑥ Se recibieron ingresos por S/. 1.670, no incluyen el IGV correspondiente, fueron depositados ese mismo día en la cuenta de la empresa.\n"
            "⑦ Se publicó un anuncio en el periódico que saldrá durante una semana a partir del 23. El costo del anuncio fue de S/. 780, adicionar el IGV y se pagó al contado.\n"
            "⑧ Se pagó al banco una parte de un documento, la cantidad de S/. 1.800 más S/. 200 de intereses.\n"
            "⑨ Se recibió el pago de un documento por cobrar por S/. 2.100.\n"
            "⑩ Se pagó un impuesto del mes por S/. 360.\n"
            "⑪ Se reconoció el importe de los intereses del documento por pagar que queda pendiente. El total de los intereses correspondiente al mes es de S/. 570 y se pagarán el día 5 del mes siguiente.\n"
            "⑫ Se pagaron sueldos a los empleados por S/. 3.600."
        ),
    },
}
