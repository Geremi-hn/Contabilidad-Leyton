# Contabilidad Financiera PCGE Perú (Nivel Universitario – UNI)

Aplicación de escritorio (Streamlit dentro de una ventana nativa con pywebview) para resolver casos contables bajo el **Plan Contable General Empresarial (PCGE)** peruano, con validación estricta de reglas contables, ventana de confirmación editable con Cuentas T en vivo, aprendizaje automático híbrido con retroalimentación del usuario, estados financieros completos, 18 ratios financieros y exportación profesional a Excel (`.xlsx`).

---

## Características principales

- **Lectura inteligente de enunciados**: segmenta operaciones numeradas (`①…ⓝ`, listas `1.`, `2.` o frases sueltas), detecta montos, porcentajes, modalidades (`en efectivo`, `al crédito`, `mitad`, `%`), `añadir IGV` / `IGV incluido`, costo de ventas, intereses y operaciones excluidas.
- **Reglas contables duras (inviolables)**:
  - Exclusiones manteniendo la numeración original (`M = N − E`).
  - Un único asiento por operación, sin asientos de apertura, cierre, ajuste o reclasificación.
  - Elemento 7 restringido únicamente a la cuenta `70` (Ventas).
  - Efectivo por defecto (`10`) si no se indica crédito expreso, documentado en *Supuestos*.
  - Compras de mercaderías en formato combinado (`20/40/60/61` con `60` y `61` saldadas en `0`).
  - Costo de ventas (`69/20`) integrado dentro de la misma operación de venta cuando aplica.
  - Saldos iniciales con letras (`A, B, C...`) directo al mayor (con despeje automático de Capital `Activo − Pasivo`), y prohibición de Cuenta T para la `59`.
- **Ventana de confirmación con edición y Cuentas T en vivo**: edita cuentas, montos, glosas y explicaciones en tabla dinámica con validación instantánea de `Debe = Haber`, botones **Confirmar / Editar / Rechazar / Restaurar** y alerta amarilla para baja confianza (`< 55%`).
- **Aprendizaje híbrido (Capas 3 → 2 → 1 → 4)**:
  1. **Memoria prioritaria del usuario** (SQLite): recuerda tus correcciones y las aplica automáticamente ante frases similares con nuevos montos o IGV.
  2. **Clasificador ML** (`scikit-learn`: TF-IDF + `LogisticRegression`) con reentrenamiento incremental, métricas de precisión antes/después, historial de versiones, rollback y reset a `v000`.
  3. **Diccionario de reglas base** y **validador contable duro** posterior a la predicción.
- **Estados Financieros completos**: Libro Mayor, Balance Inicial, Estado de Ganancias y Pérdidas (sin cierre), Balance Final (`59 = SI + Resultado`, verificando `A = P + Pt`), Estado de Flujo de Efectivo armado exclusivamente desde la cuenta `10` (con `Por IGV` y `Pago de IGV` separados), *Supuestos y aclaraciones* y línea de verificación final.
- **18 Ratios Financieros** (Liquidez, Solidez, Solvencia, Actividad a 365 días y Rentabilidad) excluyendo estrictamente `19`, `29` y `39`, con comparación opcional contra `COK`.
- **Exportación a Excel (`.xlsx`)**: un único libro con 8 hojas (`Supuestos`, `Balance inicial`, `Asientos`, `Libro mayor`, `EGP`, `Balance final`, `Flujo de efectivo`, `Ratios`), formato `S/` y fórmulas nativas de Excel.

---

## Requisitos

- **Windows 10 u 11**.
- **Microsoft Edge WebView2 Runtime** para la ventana de escritorio. Viene incluido en Windows 11; en Windows 10 suele estar instalado con Edge, y si no, debe instalarse desde la web de Microsoft.
- **Python 3.11+** solo si vas a ejecutar en modo desarrollo o compilar el ejecutable. Quien use el `.exe` ya compilado no necesita Python.
- Acceso a internet únicamente la primera vez, para instalar dependencias (modo desarrollo) o compilar.

---

## Ejecutar en modo desarrollo

Desde la carpeta raíz del proyecto:

### Opción recomendada: `run.bat`

Doble clic sobre `run.bat` (o ejecutarlo desde CMD / PowerShell). En la primera ejecución crea `.venv`, instala las dependencias de `requirements.txt` y abre la aplicación en su ventana de escritorio. En ejecuciones posteriores solo arranca la aplicación.

### Ejecución directa del launcher

```powershell
.\.venv\Scripts\python.exe launcher_exe.py
```

Requiere que `.venv` ya exista (ejecuta `run.bat` una vez).

### Autoverificación

```powershell
.\.venv\Scripts\python.exe launcher_exe.py --check
```

Comprueba recursos, catálogo PCGE, modelo semilla ML y rutas de datos, sin abrir la ventana.

### Modo navegador alternativo

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Abre la aplicación en el navegador. El servidor escucha **solo en 127.0.0.1** (no es accesible desde otros equipos de la red). Para fijar el puerto: `--server.port=8501`.

### Instalación manual (opcional)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install -e . --no-deps
contabilidad --check
```

El comando `contabilidad` es el entry point definido en `pyproject.toml`.

### Pruebas automáticas

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

---

## Generar el ejecutable (`.exe`)

```powershell
powershell -ExecutionPolicy Bypass -File .\build_exe.ps1
```

- Resultado: `dist\ContabilidadPCGE\ContabilidadPCGE.exe`.
- **Cierra la aplicación antes de compilar** (si está abierta, los archivos de `dist\` pueden estar bloqueados).
- El script respalda `dist\ContabilidadPCGE\datos_contabilidad\` antes de compilar y lo restaura al terminar, para no perder tus datos.
- Si no existe `assets\icono.ico`, el script lo genera con `tools\generar_icono.py`.
- Compilación con `contabilidad.spec` (PyInstaller, modo *onedir*).

---

## Distribuir la aplicación

- Copia **toda la carpeta** `dist\ContabilidadPCGE` (contiene `ContabilidadPCGE.exe` y la subcarpeta `_internal`). No basta con copiar solo el `.exe`.
- **No instales la aplicación en `Program Files`**: los datos se escriben junto al `.exe`, dentro de `datos_contabilidad\`, y Windows no permite escribir ahí sin permisos de administrador.
- **Para actualizar**: reemplaza todo el contenido de la carpeta **excepto** `datos_contabilidad\`, que debe conservarse.
- Opcionalmente, comprime la carpeta en un `.zip` para compartirla.

---

## Datos y respaldo

| Modo | Base de datos SQLite | Modelos ML |
|---|---|---|
| Desarrollo (`run.bat`, `launcher_exe.py`, `streamlit`) | `data\contabilidad.db` | `data\models\` |
| Ejecutable (`ContabilidadPCGE.exe`) | `datos_contabilidad\contabilidad.db` (junto al `.exe`) | `datos_contabilidad\models\` |

- Variables de entorno opcionales para cambiar las rutas:
  - `CONTABILIDAD_DB_PATH`: ruta completa del archivo SQLite.
  - `CONTABILIDAD_MODELS_DIR`: carpeta de los modelos ML.
- **Respaldo**: cierra la aplicación y copia la carpeta de datos completa (`datos_contabilidad\` en el ejecutable, `data\` en desarrollo).

---

## Icono

- El icono de la aplicación es `assets\icono.ico` (también `assets\icono.png`).
- Se regenera con `tools\generar_icono.py`:

```powershell
.\.venv\Scripts\python.exe tools\generar_icono.py
```

---

## Guía rápida de uso

1. **1. Ingreso del Caso**: pega el enunciado (`①…ⓝ`), indica las operaciones excluidas (ej. `③` o `8-10`), ingresa opcionalmente el `COK %` y los saldos iniciales (puedes activar el despeje automático de Capital `50`).
2. **2. Confirmación y Cuentas T**: revisa cada operación, edita cuentas o montos si es necesario viendo el cuadre `Debe = Haber` y las **Cuentas T en vivo**, y pulsa **Confirmar**. Cada confirmación entrena y mejora el modelo ML.
3. **3. Aprendizaje ML**: inspecciona las correcciones memorizadas, las versiones del modelo (`v000`, `v001`…), la evolución de precisión y restaura una versión anterior o borra el aprendizaje si lo deseas.
4. **4. Estados Financieros**: consulta *Supuestos*, *Balance Inicial*, *Asientos*, *Libro Mayor*, *EGP*, *Balance Final*, *Flujo de Efectivo* y descarga el Excel con **Exportar a Excel (.xlsx)**.
5. **5. Ratios Financieros**: revisa la tabla de clasificación (sin `19`, `29`, `39`), ajusta el `COK %` en vivo si deseas comparar rentabilidad y exporta a Excel.

---

## Solución de problemas

| Síntoma | Causa probable y solución |
|---|---|
| `No module named streamlit` | Falta el entorno de desarrollo. El launcher intenta relanzarse con `.venv` automáticamente; si no existe, ejecuta `run.bat` para crearlo e instalar dependencias. |
| Logs de la aplicación | Modo desarrollo: `data\app_desktop.log`. Ejecutable: `datos_contabilidad\app_desktop.log`. |
| Error al arrancar | Revisa `ultimo_error.log` en la misma carpeta de datos (`data\` o `datos_contabilidad\`). |
| Ventana en blanco | Instala o repara **Microsoft Edge WebView2 Runtime** (incluido en Windows 11). |
| El antivirus marca el `.exe` como amenaza | Falso positivo habitual en ejecutables de PyInstaller sin firma digital. Puedes añadir la carpeta a excepciones, o compilar tú mismo con `build_exe.ps1`. |
| `Ocurrio un error al iniciar` en `run.bat` | Revisa el mensaje mostrado y los logs indicados arriba. |

---

## Estructura del proyecto

```text
Contabilidad/
├── app.py                        # Punto de entrada Streamlit
├── launcher_exe.py               # Launcher de escritorio (pywebview) y --check
├── run.bat / run.ps1             # Arranque en un solo comando (Windows)
├── build_exe.ps1                 # Compilación del ejecutable con PyInstaller
├── contabilidad.spec             # Especificación de PyInstaller
├── pyproject.toml                # Metadatos, scripts CLI y config pytest
├── requirements.txt              # Dependencias del proyecto
├── assets/                       # Icono de la aplicación (icono.ico / icono.png)
├── tools/generar_icono.py        # Genera assets\icono.ico
├── data/
│   ├── pcge_catalogo.json        # Catálogo PCGE 2 dígitos (57 cuentas)
│   └── seed_operaciones.json     # Dataset semilla para modelo ML v000
├── src/contabilidad/
│   ├── config.py                 # Constantes y rutas configurables
│   ├── cli.py                    # CLI (`contabilidad` / `contabilidad --check`)
│   ├── domain/                   # Modelos Pydantic, PCGE, referencias y reglas duras
│   ├── engine/                   # Asientos, Cuentas T, Mayor, Estados, Flujo y Ratios
│   ├── nlp/                      # Segmentación, extractor y Capa 1 (reglas)
│   ├── ml/                       # Capa 3 (memoria), Capa 2 (TF-IDF) y versionado
│   ├── db/                       # Esquema SQLite y repositorios
│   ├── export/                   # Exportador profesional a Excel (.xlsx)
│   └── ui/                       # Estado de sesión, componentes y vistas Streamlit
└── tests/                        # Suite pytest por fase (Fases 1 a 8)
```
