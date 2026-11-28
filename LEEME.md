# Simulador PID — Hotend Creality Ender-3 V2 (Marlin)

Simulación en tiempo real del lazo de temperatura del hotend, para el TFI de
Tecnologías para la Automatización (Contreras · Garcia Chiapparo).

## Cómo abrirlo (Windows)

Doble clic en **`iniciar.bat`**. La primera vez tarda 1–2 minutos porque instala las librerías.

A mano (Python 3.10 o superior):

```
pip install -r requirements.txt
python simulador_hotend.py
```

`python modelo.py` corre las verificaciones numéricas del modelo sin interfaz.

Los gráficos se dibujan con **OpenGL** (placa de video). Si en alguna PC no abre o los gráficos
salen en blanco, usar el modo por software:

```
.venv\Scripts\python.exe simulador_hotend.py --sin-opengl
```

El contador de abajo a la derecha muestra los **cuadros realmente dibujados por segundo**.

| Archivo | Qué es |
|---|---|
| `modelo.py` | Planta térmica, PID de Marlin, protecciones y autoajuste M303. No usa Qt. |
| `simulador_hotend.py` | Interfaz (PySide6 + pyqtgraph) |
| `captura.py` | Exporta los 6 gráficos a PNG de alta resolución (matplotlib) |
| `estilo.py` | Colores compartidos por pantalla y capturas |

## Qué se ve

**Seis señales**: θi (referencia), θo (respuesta: temperatura real del bloque), e (error = θi − M),
u (salida del controlador, con P, I y D por separado), M (medición: termistor + ADC, con retardo y
ruido) y las perturbaciones en W, junto con el margen del cartucho.

**Barras P / I / D**: el aporte de cada término en cuentas PWM, **con signo y en la misma escala**.
A la derecha empuja (más potencia) y a la izquierda frena. La marca fina es el pico de los
últimos 3 s. La columna "particip." es |X| / (|P| + |I| + |D|).

**Captura** (botón 📷, F12 o Ctrl+S): guarda en `capturas/` un PNG de 3200×2100 con solo los 6 gráficos
de la ventana visible, y lo copia al portapapeles para pegarlo directo en el informe.

**Atajos**: Espacio = pausa · R = arranque en frío · F12 / Ctrl+S = captura.
Al pasar el mouse por un gráfico se leen todas las señales en ese instante.

## El modelo (nada inventado)

- **Planta**: valores por defecto del modelo MPC de Marlin 2.1: cartucho de 40 W, 16,7 J/K,
  0,068 W/K (0,097 con ventilador), sensor de 0,22 1/s y filamento de 5,6·10⁻³ J/K/mm.
- **Tiempo muerto de 2,1 s** (el calor va del cartucho al termistor). Sin él, la planta es de 2.º orden
  y **con P solo nunca podría oscilar en forma sostenida**. Se calibró para que el **autoajuste M303
  simulado** (algoritmo de relé de Marlin) devuelva las ganancias de la Ender-3 V2:

  | | Kp | Ki | Kd | Ku | Tu |
  |---|---|---|---|---|---|
  | Marlin (Configuration.h) | 28,72 | 2,62 | 78,81 | — | — |
  | M303 simulado | 28,90 | 2,66 | 78,38 | 48,2 | 21,7 s |

- **PID**: réplica de `get_pid_output_hotend` de Marlin: banda funcional de ±10 °C, I acotado en
  0…255, D **sobre la medición** con filtro PID_K1 = 0,95 y período de cálculo de 0,1 s (aproximado).
- **Protecciones** (Configuration_adv.h, valores por defecto, a confirmar en el firmware de fábrica):
  thermal runaway 40 s / 4 °C, watch heating 40 s / +2 °C, MINTEMP 5 °C y MAXTEMP 275 °C.

## Respuestas a las preguntas del profesor

### 1. ¿Cuándo "rebota" el proporcional?
Con **solo P y Kp = Ku** (la ganancia crítica del modelo, ≈ 55). Cada corrección llega tarde por el
tiempo muerto y la inercia del termistor, así que se pasa al otro lado: la oscilación se sostiene con
período Tu ≈ 21 s. Con Kp < Ku se amortigua y con Kp > Ku crece hasta que la limita la saturación
(0–255). Es el ensayo de Ziegler-Nichols. Escena **"P oscilando (Ku)"**.

### 2. ¿Cuándo domina el derivativo?
El D responde a la **velocidad** del cambio, no a su tamaño. Su peso relativo es
D/P = Td · (velocidad)/e, con Td = Kd/Kp ≈ 2,7 s. Por eso domina **solo al comienzo** de un cambio
brusco, cuando el error todavía es chico pero ya cambia rápido. Después crece el error y manda el P.
Casos donde se ve claro:

| Escena | Qué pasa | D | P |
|---|---|---|---|
| Golpe brusco (D) | 20 W de golpe: en los primeros ~5 s van parejos; después manda P | 23 | 26 |
| Arranque en frío | al entrar en la banda, la temperatura sube ~2 °C/s y el D frena | −120 | 80 |
| Patada derivativa | D sobre el error + escalón de θi | 197 | 146 |
| Ruido EMI | picos de ±3 °C en la medición | 120 | 89 |

Ante una perturbación de calor el D **no** domina con las ganancias de Marlin: la inercia del bloque,
el tiempo muerto y el termistor suavizan el cambio antes de que el D lo vea. Domina con claridad cuando
la medición cambia rápido: llegada desde frío, cambio de referencia con D sobre el error y ruido.
Marlin deriva la **medición** y no el error justamente para evitar la "patada derivativa".

### 3. Perturbación o falla
A 200 °C el cartucho tiene **~28 W de margen** (40 W menos los ~12 W que se pierden al ambiente).

- Si la perturbación no supera el margen, o lo supera **por poco tiempo**, el lazo la corrige y el
  integrador lleva el error a cero: es una **perturbación**.
- Si supera el margen **el tiempo suficiente**, el actuador queda al 100 % y el error crece. A los
  40 s con más de 4 °C de error salta el thermal runaway, Marlin apaga el calefactor y el error queda
  **permanente** aunque la perturbación termine: es una **falla**. Solo se sale reiniciando el firmware.

| Pulso | Error máximo | Resultado |
|---|---|---|
| 15 W × 60 s | 3,6 °C | perturbación |
| 35 W × 10 s | ~9 °C | perturbación (se recupera) |
| **35 W × 60 s** | crece sin límite | **FALLA: thermal runaway** |

Con la misma amplitud, **la duración decide**. En el panel "Pulso de perturbación" se eligen la
amplitud (W) y la duración (s).
