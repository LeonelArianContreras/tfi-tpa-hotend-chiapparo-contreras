# Simulador PID — Hotend Creality Ender-3 V2 (Marlin)

Simulación en tiempo real del lazo de control de temperatura del hotend de una impresora 3D.
Forma parte del Trabajo Final Integrador de **Tecnologías para la Automatización**
(Contreras · Garcia Chiapparo, K4521).

Para probar los casos de uso paso a paso (oscilación del P, poder del D, hacer fallar el sistema,
etc.) ver **[CASOS_DE_USO.md](CASOS_DE_USO.md)**.

---

## 1. Cómo ejecutarlo

### Qué se necesita

| Recurso | Detalle |
|---|---|
| Sistema operativo | Windows 10 u 11 (también funciona en Linux y macOS ejecutándolo a mano) |
| **Python 3.10 o superior** | Probado con Python 3.11. Se descarga de [python.org](https://www.python.org/downloads/). Al instalarlo, tildar **"Add python.exe to PATH"**. |
| Conexión a internet | Solo la primera vez, para descargar las bibliotecas (unos cientos de MB) |
| Placa de video con OpenGL | Cualquier notebook actual lo tiene. Si no, existe el modo `--sin-opengl` (ver abajo) |

### Bibliotecas de Python

Están listadas en [`requirements.txt`](requirements.txt) y se instalan solas con `iniciar.bat`.

| Biblioteca | Versión mínima | Para qué se usa |
|---|---|---|
| **PySide6** | 6.5 | La ventana y los controles (Qt para Python) |
| **pyqtgraph** | 0.13.3 | Los 6 gráficos en tiempo real |
| **numpy** | 1.24 | Los cálculos y el historial de señales |
| **matplotlib** | 3.7 | Las capturas de los gráficos en PNG de alta resolución |

### Opción A — Doble clic (la más fácil)

1. Abrir la carpeta del proyecto en el Explorador de Windows.
2. Doble clic en **`iniciar.bat`**.
3. La primera vez tarda 1–2 minutos: crea un entorno virtual (`.venv`) e instala las bibliotecas.
   Las siguientes veces abre directo.

### Opción B — Desde la terminal

En PowerShell, parado en la carpeta del proyecto:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe simulador_hotend.py
```

Los dos primeros comandos se hacen una sola vez. Después alcanza con el último.

En Linux o macOS:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python simulador_hotend.py
```

### Si algo no anda

| Problema | Solución |
|---|---|
| `python` no se reconoce como comando | Reinstalar Python tildando **"Add python.exe to PATH"**, o usar `py` en lugar de `python` |
| La ventana abre pero los gráficos salen en blanco o se cierra al abrir | La PC no soporta OpenGL. Ejecutar en modo por software: `.\.venv\Scripts\python.exe simulador_hotend.py --sin-opengl` |
| `iniciar.bat` muestra un error | Lo más común es que falte Python o internet. Si la instalación quedó a medias, borrar la carpeta `.venv` y volver a ejecutar `iniciar.bat` |
| Va lento | Mirar el contador de fps (abajo a la derecha). Usar la ventana de **2 min** en lugar de "Todo" y no maximizar en PCs muy viejas |

### Verificar el modelo sin abrir la interfaz

```powershell
.\.venv\Scripts\python.exe modelo.py
```

Imprime el autoajuste M303 simulado, el arranque en frío, los casos de perturbación y falla y la
patada derivativa: los números que aparecen en esta documentación.

---

## 2. Cómo usar la simulación

### La pantalla

```
┌───────────────────────────────────────────────────────────────────────────┐
│ Título · INDICADOR DE ESTADO · lecturas θi  θo  M  e  u                    │
├───────────────────────────────────────────────┬───────────────────────────┤
│ Pausa · Reiniciar · Velocidad · Ventana · 📷  │ BARRAS P / I / D           │
│ lectura del mouse                             ├───────────────────────────┤
│ ┌──────────┐ ┌──────────┐ ┌──────────┐        │ Escenas para la demostr.  │
│ │ θi       │ │ θo       │ │ e        │        │ Controlador PID (Gc)      │
│ └──────────┘ └──────────┘ └──────────┘        │ Perturbaciones            │
│ ┌──────────┐ ┌──────────┐ ┌──────────┐        │ Referencia y carga        │
│ │ u        │ │ M        │ │ θPI/θPE  │        │ Protecciones del firmware │
│ └──────────┘ └──────────┘ └──────────┘        │        (con scroll)        │
└───────────────────────────────────────────────┴───────────────────────────┘
```

La ventana se adapta al tamaño de la pantalla: los gráficos pasan a 2 columnas en pantallas chicas y el
panel derecho tiene scroll. El divisor entre gráficos y panel se puede arrastrar.

### Los 6 gráficos (las señales del lazo)

| Gráfico | Señal | Unidad |
|---|---|---|
| **θi · Referencia** | Temperatura pedida (setpoint) | °C |
| **θo · Respuesta** | Temperatura **real** del bloque, con θi y la banda de tolerancia de la carga | °C |
| **e · Error** | e = θi − M, con la línea de 4 °C de la protección térmica | °C |
| **u · Salida del controlador** | Comando PWM (0–255) y los aportes P, I y D por separado | cuentas |
| **M · Medición** | Lo que lee el termistor + ADC: retrasado y con ruido. Se compara con θo | °C |
| **θPI / θPE · Perturbaciones** | Calor que extrae cada perturbación, el total y el **margen del cartucho** | W |

Al pasar el mouse por cualquier gráfico se leen **todas las señales en ese instante** (línea vertical
en los seis y texto arriba de los gráficos).

### Barras P / I / D

Muestran cuánto actúa cada término **en el mismo instante y en la misma escala** (cuentas PWM, con
signo):

- **Hacia la derecha** el término empuja (pide más potencia); **hacia la izquierda** frena.
- La **marca fina** es el pico de los últimos 3 s, para no perderse un golpe corto del derivativo.
- La columna **"particip."** es |X| / (|P| + |I| + |D|): quién domina en ese momento.
- Abajo: la salida total u, el ciclo de trabajo en % y la potencia del cartucho en W.

### Indicador de estado

| Indicador | Significado |
|---|---|
| ● Régimen estable | Error ≈ 0, sin perturbaciones |
| ● Perturbación compensada | Hay perturbación, pero el integral ya la absorbió (error ≈ 0) |
| ▲ Perturbación: el lazo está corrigiendo | Error distinto de cero, el controlador está actuando |
| ▲ Actuador saturado | u = 255: el cartucho ya da el 100 % y no puede más |
| 〜 Oscilación sostenida | La temperatura oscila sin perturbación que lo explique |
| ━ Error en estado estable | Sin acción integral queda un error fijo (sistema tipo 0) |
| ■ Fuera de la tolerancia de la carga | θo salió de la banda que tolera el filamento: la pieza sale mal |
| ✖ FALLA | Saltó una protección del firmware: calefactor apagado, error permanente |

Cuando la protección térmica está contando, el indicador muestra cuántos segundos faltan para el corte.

### Controles

**Barra superior**

| Control | Qué hace |
|---|---|
| ⏸ Pausa / ▶ Seguir | Congela la simulación (atajo **Espacio**) |
| ↺ Reiniciar | Arranque en frío desde 25 °C (atajo **R**) |
| Velocidad | ×1 (tiempo real) a ×20 |
| Ventana | Cuánto historial muestran los gráficos: 30 s, 1 min, 2 min, 5 min o Todo |
| 📷 Capturar | PNG de alta resolución con solo los 6 gráficos (atajo **F12** o **Ctrl+S**) |
| CSV | Exporta todos los datos registrados |

**Panel derecho**

| Tarjeta | Controles |
|---|---|
| **Escenas para la demostración** | Botones que preparan cada caso de uso automáticamente (ver [CASOS_DE_USO.md](CASOS_DE_USO.md)) |
| **Controlador PID (Gc)** | **Kp, Ki y Kd en vivo** (slider o número) · Usar P / I / D · D calculado sobre la medición (Marlin) o sobre el error (PID de libro) · Banda funcional de Marlin · Ganancias de Marlin · Autoajuste M303 |
| **Perturbaciones** | Ventilador de capa · Caudal de filamento · Temperatura ambiente · **Pulso de perturbación con amplitud (W) y duración (s)**, o sostenido · Ruido EMI sobre la medición · Desconectar termistor · Potencia del cartucho (envejecimiento) |
| **Referencia y carga** | θi (0–260 °C) y botones rápidos 0 / 200 / 210 / 220 / 230 · Tolerancia de la carga |
| **Protecciones del firmware** | Activar/desactivar protecciones · Reiniciar firmware (después de una falla) |

### Capturas y datos

- **📷 Capturar** guarda en la carpeta `capturas/` un PNG de 3200×2100 con los 6 gráficos de la ventana
  visible, sobre fondo claro, con las ganancias y las perturbaciones en el pie. **También lo copia al
  portapapeles**, así se pega directo en el documento. Truco: pausar en el momento justo y después
  capturar.
- **CSV** guarda en `capturas/` todas las señales (separador `;` y coma decimal, para abrir en Excel).

### Atajos de teclado

| Tecla | Acción |
|---|---|
| Espacio | Pausa / seguir |
| R | Arranque en frío |
| F12 o Ctrl+S | Capturar gráficos |

---

## 3. El modelo

Todo sale de datos del firmware o se calibra contra ellos; nada está puesto a ojo.

- **Referencia nominal θi = 210 °C** (PLA, 210 ± 10 °C). Está definida una sola vez, como `SP_NOMINAL`
  en `modelo.py`.
- **Planta térmica**: valores por defecto del modelo MPC de Marlin 2.1: cartucho de 40 W, capacidad de
  16,7 J/K, pérdidas de 0,068 W/K (0,097 con el ventilador al 100 %), respuesta del sensor de 0,22 1/s
  y filamento de 5,6·10⁻³ J/K/mm.
- **Tiempo muerto de 2,1 s** (el calor viaja del cartucho al termistor). Sin él la planta es de 2.º orden
  y con P solo nunca podría oscilar en forma sostenida. Se calibró para que el **autoajuste M303
  simulado** (el algoritmo de relé de Marlin) devuelva las ganancias de la Ender-3 V2:

  | | Kp | Ki | Kd | Ku | Tu |
  |---|---|---|---|---|---|
  | Marlin (Configuration.h) | 28,72 | 2,62 | 78,81 | — | — |
  | M303 simulado a 210 °C | 28,94 | 2,64 | 79,22 | 48,2 | 21,9 s |

- **Controlador**: réplica del PID de Marlin (`get_pid_output_hotend`): banda funcional de ±10 °C, I
  acotado en 0…255, D **sobre la medición** con filtro PID_K1 = 0,95 y período de cálculo de 0,1 s
  (aproximado).
- **Medición**: ruido de 0,04 °C y resolución de 0,1 °C.
- **Protecciones** (valores por defecto de Marlin, a confirmar en el firmware de fábrica): thermal
  runaway de 40 s / 4 °C, watch heating de 40 s / +2 °C, MINTEMP de 0 °C y MAXTEMP de 275 °C (configuración de ejemplo de la Ender-3 V2).
- **Margen del cartucho a 210 °C**: 40 W − 0,068 W/K · (210 − 25) K ≈ **27,4 W**. Una perturbación
  mayor que eso no se puede compensar; si dura lo suficiente, se vuelve falla.

---

## 4. Archivos

| Archivo | Qué es |
|---|---|
| `simulador_hotend.py` | La interfaz: ventana, gráficos, barras y controles |
| `modelo.py` | Planta térmica, PID de Marlin, protecciones y autoajuste M303. No usa Qt; se prueba solo con `python modelo.py` |
| `captura.py` | Exportación de los 6 gráficos a PNG (matplotlib) |
| `estilo.py` | Colores compartidos por la pantalla y las capturas |
| `requirements.txt` | Bibliotecas necesarias |
| `iniciar.bat` | Lanzador para Windows (instala todo la primera vez) |
| `CASOS_DE_USO.md` | Casos de uso paso a paso para la demostración |
