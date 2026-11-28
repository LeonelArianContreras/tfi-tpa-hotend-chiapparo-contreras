# Guía de casos de uso del simulador

Cada caso indica la forma rápida (botón de escena) y la forma manual (para hacerlo en vivo frente al
profesor), qué mirar y qué concepto muestra. Los números salen del modelo (`python modelo.py`).

**Antes de cada caso manual:** tocar la escena **"Régimen 200 °C"**, que deja el sistema estable a 200 °C
con las ganancias de Marlin y sin nada programado, y después hacer los cambios. Ojo: **toda escena
restablece las ganancias de Marlin**, así que Kp, Ki y Kd se cambian *después* de tocarla. Conviene usar **Velocidad ×5**
para no esperar y **Ventana 2 min**. Con **Espacio** se pausa para explicar.

---

## 1. El proporcional que "rebota" (oscilación sostenida · Ziegler-Nichols)

**Rápido:** escena **"P oscilando (Ku)"**.

**Manual:**
1. En *Controlador PID*, destildar **Usar I** y **Usar D** (queda solo P).
2. Poner **Kp = 54,8**: es la ganancia crítica Ku del modelo.
3. En *Pulso de perturbación*: amplitud **15 W**, duración **3 s** → **Aplicar pulso** (un "empujón").

**Qué mirar:** θo y e oscilan **sin apagarse**, con período de ~21 s. El indicador dice
"Oscilación sostenida". En la barra P se ve que empuja y frena alternadamente.

**Variantes para comparar:**

| Kp | Qué pasa (oscilación de θo en los últimos 100 s) |
|---|---|
| 40 | se amortigua (0,1 °C) |
| 54,8 = Ku | se sostiene (4,7 °C) |
| 80 | crece hasta que la frena la saturación del cartucho (8,3 °C) |

**Explicación:** cada corrección llega tarde, por el tiempo muerto de 2,1 s y la inercia del termistor,
y se pasa al otro lado. En Ku la ganancia del lazo es 1 a la frecuencia en que el retardo suma 180°.
Es el ensayo de Ziegler-Nichols: Kp = 0,6·Ku, Ki = 2·Kp/Tu, Kd = Kp·Tu/8.

---

## 2. El poder del derivativo

El D responde a la **velocidad** con que cambia la medición, no al tamaño del error. Domina cuando la
medición cambia rápido. Hay cuatro formas de verlo:

### 2a. El D frena la llegada (el más claro para la defensa)
1. Escena **"Arranque en frío"** y mirar el sobrepico de θo.
2. Tocar otra vez **"Arranque en frío"** y enseguida poner **Kd = 0** (hay ~80 s hasta que entra en la
   banda del PID, sobra tiempo).
3. Repetir con **Kd = 200**.

| Kd | Sobrepico |
|---|---|
| 0 | 7,7 °C |
| 78,81 (Marlin) | 4,3 °C |
| 200 | 2,6 °C |

**Qué mirar:** al entrar en la banda de ±10 °C la temperatura sube ~2 °C/s. La barra **D se va a la
izquierda (≈ −120)**: frena antes de llegar. Es la "anticipación" del derivativo.

### 2b. La patada derivativa
1. Escena **"Patada derivativa"**. Pone "D calculado sobre: **el error**" y sube θi de 200 a 205 °C.
2. Mirar el gráfico u: el D salta a **≈ 197** (más que P, ≈ 146) en un instante.
3. Repetir con "D calculado sobre: **la medición (Marlin)**" y el mismo cambio de θi (botón 205):
   el D casi no reacciona.

**Explicación:** un escalón de referencia tiene derivada enorme. Por eso Marlin deriva la medición:
la temperatura real no puede saltar.

### 2c. El D amplifica el ruido
1. Escena **"Ruido EMI"** (picos de ±3 °C en la medición).
2. La barra D da golpes de hasta ≈ 120 y u salta de 0 a 255. P e I casi no se mueven.
3. Mirar θo: la temperatura real casi no cambia (± 0,3 °C). El ruido está en la medición, no en el bloque.

**Explicación:** es la contrapartida del derivativo (Tabla 1 del informe). El filtro K1 = 0,95 lo atenúa.

### 2d. Ante un golpe de calor el D NO domina (honestidad teórica)
Escena **"Golpe brusco (D)"**: se pierden 20 W de golpe. En los primeros ~5 s el D va parejo con el P
(≈ 23 contra 26). Después manda el P y al final el I. La inercia del bloque, el tiempo muerto y el
termistor suavizan el cambio antes de que el D lo vea.

---

## 3. La acción integral

### 3a. Sin I queda error permanente (sistema tipo 0)
1. Escena **"Sin I: error fijo"** (o destildar **Usar I** a mano).
2. **Qué mirar:** el error se queda en **≈ 2,6 °C** y no baja. A los 40 s se prende el ventilador
   y pasa a **≈ 3,7 °C**. El indicador dice "Error en estado estable".
3. Volver a tildar **Usar I**: el error va a 0.

**Explicación:** sin integrador, para sostener la potencia el P necesita un error distinto de cero
(e = u/Kp). Subir Kp achica ese error, pero si pasás Ku ≈ 55 el sistema oscila (caso 1).
El integrador agrega el polo en el origen: tipo 1 y e_ss = 0 ante escalón (sección 5 del informe).

### 3b. El I compensa una perturbación sostenida
1. Escena **"Imprimir"**: filamento a 4 mm/s y luego ventilador al 100 %.
2. **Qué mirar:** en cada perturbación el error sube un poco y vuelve a 0. La barra I crece y se queda
   alta. El indicador dice "Perturbación compensada (9 W): la acción integral sostiene la potencia extra".

---

## 4. Hacer fallar el sistema (perturbación vs. falla)

**El dato clave:** a 200 °C el cartucho tiene **~28 W de margen** (40 W menos ~12 W de pérdidas). Se ve
como la línea punteada "margen" en el gráfico de perturbaciones.

### 4a. Misma amplitud, distinta duración
En *Pulso de perturbación*, amplitud **35 W**:

| Duración | Resultado |
|---|---|
| 10 s | perturbación: el error llega a ~9 °C y vuelve a 0 |
| 30 s | perturbación: el error llega a ~18 °C y vuelve a 0 |
| **40 s o más** | **FALLA: thermal runaway** |

(Escenas **"Perturbación 35 W·10 s"** y **"Falla 35 W·60 s"**.)

**Qué mirar en la falla:**
- u se clava en 255: el actuador está al 100 % y no alcanza.
- El indicador cuenta "Protección térmica: corta en X s".
- A los 40 s con más de 4 °C de error, línea roja vertical: Marlin apaga el calefactor.
- El error queda **permanente aunque el pulso termine**. Solo se sale con **"Reiniciar firmware"**
  (panel *Protecciones del firmware*), y ahí el PID vuelve a calentar.

### 4b. Amplitud sostenida
Tildar **Sostenida**:
- **25 W** → el lazo la compensa (error máximo 6,5 °C, después 0).
- **28 W o más** → supera el margen: falla aunque se espere todo lo que se quiera.

### 4c. Sin las protecciones
Desde "Régimen 200 °C", destildar **Protecciones térmicas** y aplicar un pulso de 35 W × 60 s: el error llega a ~26 °C y, cuando el pulso
termina, **se recupera solo**. Sirve para explicar que la falla la declara el firmware: la ley de
control no "sabe" que es una falla, es un mecanismo de seguridad aparte.

### 4d. Falla del transductor
Escena **"Termistor desconectado"** (o botón **Desconectar termistor**): la lectura cae a −14 °C.
Sin protección, el PID calentaría al 100 % sin control. Marlin detecta **MINTEMP** y detiene la máquina.

### 4e. Sensibilidad de componentes (cartucho envejecido)
1. Escena **"Régimen 200 °C"** y bajar **Potencia del cartucho** al **50 %**.
2. Ventilador al 100 % y filamento a 6 mm/s → el margen cae a ~8 W y aparece la **falla**.
   Con el cartucho al 60 % el mismo caso todavía se compensa (margen ~12 W contra ~11 W).

**Explicación:** el mismo disturbio que antes era una perturbación pasa a ser falla porque cambió un
parámetro de la planta, no la perturbación.

---

## 5. Otros casos útiles

| Caso | Cómo | Qué muestra |
|---|---|---|
| Perturbación externa θPE | Desde "Régimen 200 °C", temperatura ambiente de 25 a 10 °C | Pérdidas extra de ~1 W: el error casi no se nota (0,3 °C) y vuelve a 0 |
| Medición ≠ respuesta | Cualquier escena, gráfico M | La línea punteada θo va adelante de M: es el retardo de la trayectoria inversa H |
| Banda funcional de Marlin | Arranque en frío: mirar el modo en el gráfico u / barras | Con e > 10 °C, u = 255 fijo y P, I, D valen 0 (Marlin no usa el PID) |
| Autoajuste M303 | Botón **Autoajuste M303** | Oscilación por relé, Ku = 48,2 y Tu = 21,7 s → Kp 28,90 · Ki 2,66 · Kd 78,38 (Marlin: 28,72 · 2,62 · 78,81) |
| Tolerancia de la carga | Desde "Régimen 200 °C", bajar **Tolerancia** a 3 °C y aplicar un pulso de 25 W | Pasa a "Fuera de tolerancia": la pieza sale mal aunque el firmware no corte |

---

## 6. Sacar los gráficos para el informe

- **📷 Capturar**, **F12** o **Ctrl+S**: guarda en `capturas/` un PNG de alta resolución con solo los
  6 gráficos de la ventana visible (2 min, 5 min, Todo…) y lo copia al portapapeles.
- Truco: **pausar (Espacio)** en el momento justo y después capturar.
- **CSV** exporta todos los datos para hacer tablas.
- Pasando el mouse por un gráfico se leen todas las señales en ese instante.
