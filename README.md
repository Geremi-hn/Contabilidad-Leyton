# Contabilidad Financiera PCGE Perú (Nivel Universitario – UNI)

Aplicación de escritorio (Streamlit dentro de una ventana nativa con pywebview) para resolver casos contables bajo el **Plan Contable General Empresarial (PCGE)** peruano, con validación estricta de reglas contables, ventana de confirmación editable con Cuentas T en vivo, aprendizaje automático híbrido con retroalimentación del usuario, estados financieros completos, 18 ratios financieros, exportación profesional a Excel (`.xlsx`), inicio de sesión con roles (administrador y empleado) y tipo de cambio para mostrar equivalentes en dólares, euros u otras monedas.

---

## Características principales

- **Inicio de sesión con roles**: administrador (control total) y empleado (registra y consulta). Contraseñas protegidas y bloqueo tras intentos fallidos. Ver [Inicio de sesión y roles](#inicio-de-sesión-y-roles).
- **Tipo de cambio**: el administrador registra la tasa de cada moneda (USD, EUR, GBP, JPY, CHF, CNY) y los estados financieros pueden mostrar sus equivalentes en soles convertidos. La contabilidad siempre se lleva en soles. Ver [Tipo de cambio](#tipo-de-cambio).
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
- **Exportación a Excel (`.xlsx`)**: un único libro con 8 hojas (`Supuestos`, `Balance inicial`, `Asientos`, `Libro mayor`, `EGP`, `Balance final`, `Flujo de efectivo`, `Ratios`), formato `S/` y fórmulas nativas de Excel. Si eliges una moneda de equivalente, añade una hoja más, `Equivalente <MON>`.

---

## Requisitos

- **Windows 10 u 11**.
- **Microsoft Edge WebView2 Runtime** para la ventana de escritorio. Viene incluido en Windows 11; en Windows 10 suele estar instalado con Edge, y si no, debe instalarse desde la web de Microsoft.
- **Python 3.11+** solo si vas a ejecutar en modo desarrollo o compilar el ejecutable. Quien use el `.exe` ya compilado no necesita Python.
- Acceso a internet únicamente la primera vez, para instalar dependencias (modo desarrollo) o compilar.

---

## Inicio de sesión y roles

### Primer administrador

Al abrir la aplicación por primera vez, cuando no hay ningún usuario registrado, aparece la pantalla **«Crear administrador inicial»**. Escribe:

- **Usuario**: de 3 a 40 caracteres, sin espacios (letras, números, `.`, `_` o `-`).
- **Contraseña** y su repetición (ver la política de contraseñas más abajo).

Esa cuenta queda como administrador activo y la sesión se abre directamente. Esta pantalla solo aparece mientras no exista ningún usuario.

> **Si actualizas desde una versión anterior** verás también esta pantalla, porque la tabla de usuarios es nueva. Crea el administrador: tus ejercicios guardados, tu historial y el aprendizaje ML siguen en la base de datos.

### Iniciar y cerrar sesión

- Introduce tu **usuario** y **contraseña** en la pantalla de inicio de sesión.
- Para salir, usa **Cerrar sesión** en el bloque *Usuario* de la barra lateral.
- La sesión caduca tras **30 minutos sin actividad**; en ese caso vuelve a iniciar sesión.
- Recargar la ventana (o reiniciar la aplicación) también cierra la sesión.
- Si el sistema te pide cambiar la contraseña antes de continuar, no podrás usar el resto de la aplicación hasta hacerlo.

### Cambiar tu propia contraseña

En la barra lateral, en el bloque *Usuario*, despliega **Cambiar mi contraseña**, escribe la contraseña actual y la nueva (dos veces) y pulsa **Guardar contraseña**.

### Contraseñas temporales

Cuando un administrador crea una cuenta o restablece una contraseña, esa contraseña es **temporal**. Al entrar, el sistema obliga a elegir una contraseña propia antes de continuar. Pulsa **Guardar y continuar** después de escribir la temporal y la nueva.

### Política de contraseñas

- Mínimo **10** caracteres y máximo **128**.
- No puede ser igual al nombre de usuario (sin distinguir mayúsculas).
- No hay reglas obligatorias de mayúsculas, números o símbolos: basta con cumplir la longitud.
- Se guardan como hash (PBKDF2-SHA256, 600 000 iteraciones), nunca en texto plano.

### Bloqueo por intentos fallidos

- Tras **5 intentos fallidos** la cuenta se bloquea **5 minutos**.
- Cada bloqueo posterior dura el doble, con un **máximo de 15 minutos**.
- Un inicio de sesión correcto reinicia el contador.
- El mensaje indica cuántos minutos faltan. Si no puedes entrar, espera o pide a un administrador que restablezca la contraseña (ver [Recuperar contraseña](#recuperar-contraseña)).

### Roles y permisos

| Acción | Administrador | Empleado |
|---|:---:|:---:|
| Registrar casos y generar estados financieros | Sí | Sí |
| Consultar el historial de ejercicios | Sí | Sí |
| Guardar un ejercicio nuevo en el historial | Sí | Sí |
| Sobrescribir un ejercicio guardado | Sí (cualquiera) | Solo los que creó en su sesión de inicio actual |
| Eliminar ejercicios guardados | Sí | No |
| Recalcular un caso cargado desde el historial | Sí (actualiza el original) | Sí, pero se guarda como **ejercicio nuevo** (ver abajo) |
| Confirmar operaciones (entrena el modelo ML) | Sí | Sí |
| Restaurar una versión anterior del modelo ML | Sí | No |
| Borrar el aprendizaje ML (reset a `v000`) | Sí | No |
| Consultar el tipo de cambio | Sí | Sí |
| Registrar un nuevo tipo de cambio | Sí | No |
| Administrar usuarios (crear, activar/desactivar, cambiar rol, restablecer contraseña) | Sí | No |
| Ver el registro de auditoría | Sí | No |
| Cambiar su propia contraseña | Sí | Sí |

Notas:

- Los botones y secciones que un rol no puede usar **no se muestran**. Si aun así se intenta abrir una sección restringida, la aplicación muestra «Acceso denegado».
- **Recalcular como empleado**: cuando un empleado carga en *Historial* un ejercicio guardado y lo modifica, la copia se guarda como un **ejercicio nuevo** con el título `<título original> (rev. de #N)`, donde `N` es el número del ejercicio original. El ejercicio original **no se modifica**.
- **El entrenamiento del modelo es compartido**: aunque un empleado confirme operaciones, el modelo ML se reentrena. Cada reentrenamiento crea una **nueva versión** que pasa a ser la activa; el administrador puede volver a una versión anterior, y el historial de versiones se conserva.

---

## Recuperar contraseña

Quien olvida su contraseña debe pedir a un administrador que la restablezca desde **Usuarios** (la contraseña pasa a ser temporal). Si no hay ningún administrador disponible, o si el único administrador olvidó su contraseña, se usa la consola local:

**En modo desarrollo** (desde la carpeta del proyecto):

```powershell
.\.venv\Scripts\python.exe -m contabilidad.cli reset-password --usuario NOMBRE
```

**En el ejecutable compilado**:

```powershell
.\ContabilidadPCGE.exe --reset-password NOMBRE
```

Comportamiento:

- El ejecutable **abre su propia ventana de consola**. Escribe la nueva contraseña (dos veces, no se muestra al escribir) y pulsa Enter para cerrar la ventana al terminar.
- Si el usuario no existe, la herramienta pregunta si debe **crearlo como administrador** (`s` para confirmar).
- La nueva contraseña queda activa **sin obligar** a cambiarla al entrar, reinicia el bloqueo por intentos y cierra las sesiones abiertas de ese usuario.
- Queda registrado en el **registro de auditoría** (`cli.reset_password` o `cli.crear_admin`).

> **Importante**: quien puede ejecutar esta herramienta ya tiene acceso a los archivos de datos. No es un fallo de la aplicación, pero significa que la protección de contraseñas depende de quién tiene acceso a la carpeta de datos (ver [Seguridad y límites](#seguridad-y-límites)).

> **Pendiente de verificar tras compilar**: la ruta `ContabilidadPCGE.exe --reset-password` del ejecutable compilado (ventana de consola propia) está implementada, pero **aún no se ha probado en una compilación real**. Verifícala después de ejecutar `build_exe.ps1`. La versión de consola (`python -m contabilidad.cli reset-password`) sí es la ruta de desarrollo.

---

## Tipo de cambio

La **moneda base es el sol (PEN)**. Toda la contabilidad (asientos, balances, estados, ratios) se calcula siempre en soles. El tipo de cambio solo sirve para **mostrar equivalentes** de los importes en otra moneda.

### Registrar tasas (solo administrador)

1. Abre la página **Tipo de cambio** en el menú lateral.
2. Elige la moneda: **USD, EUR, GBP, JPY, CHF o CNY**.
3. Escribe la tasa como **soles por 1 unidad** de esa moneda (por ejemplo, `3.75` significa 1 USD = S/ 3.75). Se admite coma o punto decimal, hasta 6 decimales y un valor máximo de 10 000.
4. Opcionalmente escribe una nota (hasta 200 caracteres) y pulsa **Registrar tipo de cambio**.

Reglas:

- Cada registro se conserva con su **fecha, hora y autor**. El último registro de cada moneda es su **tasa vigente**.
- El **historial es inmutable**: no se pueden editar ni borrar tasas registradas; solo se añaden nuevas.
- Todos los usuarios pueden **consultar** las tasas vigentes y el historial; solo el administrador puede registrar nuevas.
- La tasa vigente de cada moneda aparece en el **bloque de tipo de cambio de la barra lateral**.

### Mostrar equivalentes

En **3 · Estados, flujo y ratios** (estados financieros) y en **4 · Historial**, el selector **«Mostrar equivalente en»** permite elegir una moneda con tasa registrada, o **«Solo PEN»**.

- Al elegir una moneda, aparece la columna **«Equivalente <MON>»** y un texto con la tasa usada y su fecha de registro.
- Con **«Solo PEN»** no cambia nada: las tablas y el documento son los de siempre.

En las **exportaciones**:

- **Excel**: si eliges una moneda, se añade una hoja **«Equivalente <MON>»** con los importes en soles y su equivalente. Sin moneda elegida, el libro tiene sus 8 hojas habituales.
- **PDF**: si eliges una moneda, se añade al final la **sección 12, «Equivalente en <MON>»**, con la tasa y su fecha.

### Redondeo

Cada línea se convierte y se redondea por separado (a céntimos). Por eso, el equivalente de un total puede diferir **en un céntimo** de la conversión del total mismo. Es esperado y no cambia la contabilidad, que sigue en soles.

---

## Menú lateral

El menú lateral tiene un icono por página y resalta la página activa. Las páginas son: **1 · Balance inicial**, **2 · Operaciones y asientos**, **3 · Estados, flujo y ratios**, **4 · Historial**, **5 · Aprendizaje**, **Tipo de cambio** (todos los usuarios) y **Usuarios** (solo administradores). Debajo del menú aparecen el **bloque de tipo de cambio** (tasas vigentes), las acciones del caso en curso y el **bloque de usuario**, con tu nombre, tu rol, *Cambiar mi contraseña* y *Cerrar sesión*.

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

El comando `contabilidad` es el entry point definido en `pyproject.toml`. Para restablecer una contraseña desde consola: `contabilidad reset-password --usuario NOMBRE`.

### Pruebas automáticas

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Ejecuta **151 pruebas**. Tardan unos **2 o 3 minutos**: es normal, porque el cifrado de contraseñas es deliberadamente lento para proteger las cuentas.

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
- Tras compilar, comprueba al menos el inicio de sesión y el `--reset-password` del `.exe` (ver [Recuperar contraseña](#recuperar-contraseña)).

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

### Migración al actualizar

La base de datos tiene una **versión de esquema** guardada en SQLite (`PRAGMA user_version`). La versión actual es **2**:

| Versión | Qué contiene |
|---|---|
| 0 o 1 | Versión anterior: ejercicios del historial, aprendizaje y modelos ML. |
| 2 | Versión actual: añade las tablas de usuarios, auditoría y tipo de cambio (`usuarios`, `auditoria`, `tipos_cambio`). |

Al iniciar una versión nueva por primera vez:

- Se **añaden** las tablas nuevas. **Los datos existentes no se modifican**: tus ejercicios del historial, tus correcciones y los modelos ML se conservan.
- Si la base de datos estaba en la versión 0 **y tenía datos**, antes de migrar se crea una **copia de seguridad** junto al archivo de base de datos, con el nombre `contabilidad.db.bak-v0-AAAAMMDD-HHMMSS` (por ejemplo, `contabilidad.db.bak-v0-20261204-153000`).
- Las migraciones posteriores no crean copia de seguridad, porque solo añaden tablas nuevas.
- La tabla de usuarios empieza vacía, por eso aparece la pantalla **«Crear administrador inicial»** (ver [Primer administrador](#primer-administrador)).

**Sobre la copia `.bak-v0-…`**: conserva el estado anterior a la migración. Guárdala hasta comprobar que la aplicación funciona bien con tus datos; después puedes borrarla. No la uses para reemplazar la base de datos salvo que quieras perder todo lo registrado desde la actualización.

---

## Icono

- El icono de la aplicación es `assets\icono.ico` (también `assets\icono.png`).
- Se regenera con `tools\generar_icono.py`:

```powershell
.\.venv\Scripts\python.exe tools\generar_icono.py
```

---

## Seguridad y límites

Este apartado explica qué protege la aplicación y qué no. Es importante leerlo antes de compartir la carpeta de datos.

**Lo que sí se aplica:**

- Las restricciones por rol se comprueban **en el servidor**, con el rol leído de la base de datos en cada acción. Por eso no sirven de nada los botones ocultos, la manipulación de la pantalla, la consola del navegador ni las llamadas directas al código sin un inicio de sesión válido.
- Un token falso, caducado, cerrado o de una cuenta desactivada no da acceso.
- Las denegaciones y los cambios relevantes quedan en el **registro de auditoría**. Para verlo: **Usuarios > Auditoría** (solo administradores), con los últimos 1 000 eventos. La auditoría es de solo lectura y no se puede modificar ni borrar desde la aplicación.
- El servidor interno escucha **solo en 127.0.0.1**: no es accesible desde otros equipos de la red.

**Lo que no se aplica:**

- Un usuario de Windows que tenga **permiso de escritura** en la carpeta de datos (`datos_contabilidad\` o `data\`) puede modificar el archivo SQLite directamente, sustituir los modelos ML, ejecutar `--reset-password` o ejecutar código de la aplicación. La aplicación corre con la misma cuenta de Windows, así que los permisos de carpeta no lo impiden.
- Los triggers de la base de datos (que impiden borrar la auditoría o editar el historial de tipos de cambio) frenan modificaciones normales, pero quien pueda editar el archivo SQLite también puede eliminarlos.
- Para una separación real, ejecuta la aplicación con **otra cuenta de Windows** y deja la carpeta de datos fuera del alcance de los usuarios que no sean administradores, o usa una carpeta de solo lectura para ellos.
- Quien conozca el nombre de usuario del administrador puede provocar su bloqueo temporal (máximo 15 minutos cada vez), porque el bloqueo es por cuenta y no por equipo.
- Recargar la ventana cierra la sesión; esto es esperado y no debe confundirse con un fallo.

---

## Guía rápida de uso

1. **Inicia sesión** con tu usuario (ver [Inicio de sesión y roles](#inicio-de-sesión-y-roles)).
2. **1. Ingreso del Caso**: pega el enunciado (`①…ⓝ`), indica las operaciones excluidas (ej. `③` o `8-10`), ingresa opcionalmente el `COK %` y los saldos iniciales (puedes activar el despeje automático de Capital `50`).
3. **2. Confirmación y Cuentas T**: revisa cada operación, edita cuentas o montos si es necesario viendo el cuadre `Debe = Haber` y las **Cuentas T en vivo**, y pulsa **Confirmar**. Cada confirmación entrena y mejora el modelo ML.
4. **3. Aprendizaje ML**: inspecciona las correcciones memorizadas, las versiones del modelo (`v000`, `v001`…), la evolución de precisión y, si eres administrador, restaura una versión anterior o borra el aprendizaje si lo deseas.
5. **4. Estados Financieros**: consulta *Supuestos*, *Balance Inicial*, *Asientos*, *Libro Mayor*, *EGP*, *Balance Final*, *Flujo de Efectivo* y descarga el Excel con **Exportar a Excel (.xlsx)**. Si lo necesitas, elige una moneda en **Mostrar equivalente en** (ver [Tipo de cambio](#tipo-de-cambio)).
6. **5. Ratios Financieros**: revisa la tabla de clasificación (sin `19`, `29`, `39`), ajusta el `COK %` en vivo si deseas comparar rentabilidad y exporta a Excel.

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
| Aparece «Crear administrador inicial» | No hay usuarios todavía. Es normal la primera vez y tras actualizar desde una versión anterior. Crea el administrador; tus datos siguen ahí. |
| «Demasiados intentos fallidos» | La cuenta está bloqueada temporalmente (5 minutos, o hasta 15 si se repite). Espera el tiempo indicado. |
| Olvidé mi contraseña | Pide a un administrador que la restablezca en **Usuarios**. Si no hay administrador disponible, usa `--reset-password` (ver [Recuperar contraseña](#recuperar-contraseña)). |
| «Debe cambiar su contraseña» | La contraseña es temporal. Elige una propia en la pantalla que aparece al entrar. |
| «Acceso denegado» en una sección | Tu rol no tiene permiso para esa sección. Consulta la [tabla de roles](#roles-y-permisos). |
| El selector «Mostrar equivalente en» solo muestra «Solo PEN» | No hay ningún tipo de cambio registrado. Un administrador debe registrar al menos una tasa. |
| «Su sesión no es válida o ha caducado» | La sesión expira tras 30 minutos sin actividad o al recargar la ventana. Vuelve a iniciar sesión. |

---

## Estructura del proyecto

```text
Contabilidad/
├── app.py                        # Punto de entrada Streamlit (inicio de sesión, menú y páginas)
├── launcher_exe.py               # Launcher de escritorio (pywebview), --check y --reset-password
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
│   ├── config.py                 # Constantes, rutas configurables y monedas
│   ├── cli.py                    # CLI (`contabilidad`, `--check` y `reset-password`)
│   ├── domain/                   # Modelos Pydantic, PCGE, reglas duras y dominio nuevo:
│   │   ├── permisos.py           #   Roles y matriz de permisos (fija en código)
│   │   ├── passwords.py          #   Hash PBKDF2 y política de contraseñas
│   │   └── moneda.py             #   Tipo de cambio: validación y conversión desde PEN
│   ├── engine/                   # Asientos, Cuentas T, Mayor, Estados, Flujo y Ratios
│   ├── nlp/                      # Segmentación, extractor y Capa 1 (reglas)
│   ├── ml/                       # Capa 3 (memoria), Capa 2 (TF-IDF) y versionado
│   ├── db/                       # Esquema SQLite y repositorios
│   │   └── autorizacion.py       #   Sesiones, bloqueos, auditoría y comprobación de permisos
│   ├── export/                   # Exportador profesional a Excel (.xlsx) y PDF
│   │   └── equivalentes.py       #   Equivalentes en moneda extranjera para Excel y PDF
│   └── ui/                       # Estado de sesión, componentes y vistas Streamlit
│       ├── sesion_usuario.py     #   Actor de la sesión, bloque de usuario y cierre de sesión
│       ├── tipo_cambio_ui.py     #   Selector de equivalente y bloque de tipo de cambio
│       └── views/
│           ├── login_view.py     #   Inicio de sesión, admin inicial y cambio forzado
│           ├── usuarios_view.py  #   Administración de usuarios y auditoría (solo admin)
│           └── tipo_cambio_view.py  # Página de tipo de cambio
└── tests/                        # Suite pytest (fases 1 a 8, más pruebas de roles, tipo de cambio y seguridad)
    ├── conftest.py               # Configuración común de las pruebas
    ├── test_roles_login.py       # Roles, inicio de sesión y contraseñas
    ├── test_tipo_cambio.py       # Tipo de cambio y equivalentes
    └── test_correcciones_seguridad.py  # Pruebas de las correcciones de seguridad
```
