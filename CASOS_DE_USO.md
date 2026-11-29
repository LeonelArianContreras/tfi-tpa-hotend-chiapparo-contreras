# Casos de uso — paso a paso

Guía para demostrar cada concepto de teoría de control con el simulador. Cada caso tiene:

- **Objetivo**: qué concepto se muestra.
- **Atajo**: el botón de escena que lo prepara solo.
- **Paso a paso**: cómo hacerlo a mano, frente al profesor.
- **Qué tenés que ver**: el resultado esperado, con los números del modelo.
- **Por qué pasa**: la explicación teórica.

Cómo abrir el simulador: ver el [README](README.md). Todos los números se reproducen con
`.\.venv\Scripts\python.exe modelo.py`.

---

## Antes de empezar

1. Abrir el simulador (`iniciar.bat`).
2. En la barra superior, poner **Velocidad ×5** (para no esperar) y **Ventana 2 min**.
3. En el panel derecho, tarjeta **Escenas para la demostración**, tocar **"Régimen 210 °C"**: deja el
   sistema estable a 210 °C, con las ganancias de Marlin y sin nada programado. Es el punto de partida
   de todos los casos manuales.

> ⚠️ **Toda escena restablece las ganancias de Marlin** (Kp 28,72 · Ki 2,62 · Kd 78,81). Kp, Ki y Kd se
> cambian **después** de tocar la escena.
>
> **Espacio** pausa en cualquier momento para explicar; **📷 Capturar** (o F12) guarda los 6 gráficos.

| # | Caso | Escena |
|---|---|---|
| 1 | El proporcional que "rebota" (oscilación sostenida) | P oscilando (Ku) |
| 2 | El derivativo frena la llegada | Arranque en frío |
| 3 | La patada derivativa | Patada derivativa |
| 4 | El derivativo amplifica el ruido | Ruido EMI |
| 5 | Ante un golpe de calor el derivativo no domina | Golpe brusco (D) |
| 6 | Sin integral queda error permanente | Sin I: error fijo |
| 7 | El integral compensa perturbaciones | Imprimir |
| 8 | Perturbación vs. falla: la duración decide | Perturbación 35 W·10 s / Falla 35 W·60 s |
| 9 | Perturbación sostenida mayor al margen | — |
| 10 | La falla la declara el firmware | — |
| 11 | Falla del transductor | Termistor desconectado |
| 12 | Sensibilidad de componentes (cartucho envejecido) | — |
| 13 | Autoajuste M303 y Ziegler-Nichols | — (botón Autoajuste M303) |
| 14 | Otros: θPE, medición vs. respuesta, banda funcional, tolerancia | — |

---

## Caso 1 — El proporcional que "rebota" (oscilación sostenida)

**Objetivo:** mostrar que con solo acción proporcional y la ganancia crítica Ku, cada corrección se
pasa para el otro lado y la temperatura oscila sin parar (ensayo de Ziegler-Nichols).

**Atajo:** escena **"P oscilando (Ku)"**.

**Paso a paso:**
1. Tocar **"Régimen 210 °C"**.
2. Tarjeta **Controlador PID (Gc)**: destildar **Usar I** y **Usar D**. Queda solo P.
3. En **Kp**, escribir **54,8** (la ganancia crítica Ku del modelo).
4. Tarjeta **Perturbaciones** → *Pulso de perturbación*: **Amplitud 15 W**, **Duración 3 s**.
5. Tocar **Aplicar pulso** (es el "empujón" inicial).
6. Esperar ~1 minuto simulado mirando θo y e.

**Qué tenés que ver:**
- θo y e oscilan **sin amortiguarse**, con un período de ~21 s.
- La barra **P** va alternadamente a la derecha (empuja) y a la izquierda (frena).
- El indicador muestra **"〜 Oscilación sostenida"**.

**Variante (repetir desde el paso 3 con otro Kp):**

| Kp | Resultado (oscilación de θo en los últimos 100 s) |
|---|---|
| 40 | se amortigua (0,1 °C) |
| **54,8 = Ku** | **se sostiene (4,9 °C)** |
| 80 | crece hasta que la limita la saturación del cartucho (8,8 °C) |

**Por qué pasa:** el calor tarda en llegar al termistor (tiempo muerto de 2,1 s) y el termistor tiene
inercia. Cuando el controlador corrige, lo hace con información vieja y se pasa. Con Kp = Ku, la ganancia
del lazo vale 1 justo a la frecuencia en que el retardo suma 180°: la oscilación ni crece ni decae.
Ziegler-Nichols usa ese Ku y su período Tu para calcular Kp = 0,6·Ku, Ki = 2·Kp/Tu y Kd = Kp·Tu/8.

---

## Caso 2 — El derivativo frena la llegada

**Objetivo:** mostrar la "anticipación" del derivativo: reduce el sobrepico frenando antes de llegar.

**Atajo:** escena **"Arranque en frío"**.

**Paso a paso:**
1. Tocar **"Arranque en frío"** (arranca a 25 °C con las ganancias de Marlin).
2. Mirar las barras cuando θo se acerca a 200 °C (al entrar en la banda de ±10 °C).
3. Al estabilizarse, anotar el sobrepico de θo (máximo por encima de 210 °C). Pasar el mouse por el
   gráfico θo sirve para leerlo.
4. Tocar otra vez **"Arranque en frío"** y **enseguida** escribir **Kd = 0** (hay ~85 s antes de que
   actúe el PID, sobra tiempo). Anotar el sobrepico.
5. Repetir con **Kd = 200**.

**Qué tenés que ver:**
- Al entrar en la banda, la barra **D se va a la izquierda hasta ≈ −116**: frena.
- El sobrepico depende de Kd:

| Kd | Sobrepico |
|---|---|
| 0 | 7,4 °C |
| 78,81 (Marlin) | 4,1 °C |
| 200 | 2,5 °C |

**Por qué pasa:** el D responde a la velocidad con que cambia la medición. Al llegar desde frío la
temperatura sube ~2 °C/s; el D lo "ve" y resta potencia antes de que el error se haga negativo.

---

## Caso 3 — La patada derivativa

**Objetivo:** mostrar por qué Marlin calcula el D sobre la medición y no sobre el error.

**Atajo:** escena **"Patada derivativa"**.

**Paso a paso:**
1. Tocar **"Régimen 210 °C"**.
2. Tarjeta **Controlador PID (Gc)** → *D calculado sobre*: elegir **"el error (PID de libro)"**.
3. Tarjeta **Referencia y carga** → llevar **θi** a **215 °C**.
4. Mirar el gráfico **u** y la barra **D** justo después del cambio.
5. Volver θi a **210 °C** y elegir *D calculado sobre*: **"la medición (Marlin)"**.
6. Repetir el paso 3.

**Qué tenés que ver:**

| D calculado sobre | D máximo | P máximo |
|---|---|---|
| el error | **≈ 197** (le gana al P) | ≈ 146 |
| la medición (Marlin) | ≈ 4 | ≈ 146 |

**Por qué pasa:** un escalón de referencia hace que el error salte de golpe y su derivada sea enorme:
la salida se dispara un instante ("patada"). La temperatura real nunca salta, así que derivar la
medición evita el golpe sin perder la anticipación.

---

## Caso 4 — El derivativo amplifica el ruido

**Objetivo:** mostrar la contrapartida del D (Tabla 1 del informe).

**Atajo:** escena **"Ruido EMI"**.

**Paso a paso:**
1. Tocar **"Régimen 210 °C"**.
2. Tarjeta **Perturbaciones** → *Sobre la medición*: **Ruido EMI** en **3 °C**.
3. Mirar las barras y los gráficos u, M y θo.
4. Para comparar, poner **Kd = 0**.

**Qué tenés que ver:**
- La barra **D** da golpes de hasta **≈ 120** (P ≈ 89) y u salta de 0 a 255.
- En **M** se ven los picos; en **θo** la temperatura real casi no cambia (± 0,3 °C).

**Por qué pasa:** cada pico de la medición es un cambio rapidísimo y el D lo amplifica. El ruido está
en la medición (trayectoria inversa H), no en el bloque. El filtro PID_K1 = 0,95 de Marlin lo atenúa.

---

## Caso 5 — Ante un golpe de calor el derivativo no domina

**Objetivo:** aclarar un malentendido común: el D no siempre es el que más actúa ante un cambio brusco.

**Atajo:** escena **"Golpe brusco (D)"**.

**Paso a paso:**
1. Tocar **"Régimen 210 °C"**.
2. *Pulso de perturbación*: **Amplitud 20 W**, tildar **Sostenida**, tocar **Aplicar pulso**.
3. Pausar (Espacio) a los 3–5 s y comparar las barras P y D. Seguir y mirar cómo cambian.

**Qué tenés que ver:**
- En los primeros ~5 s, **D y P van parejos** (≈ 23 contra 26).
- Después manda el **P** y al final el **I**, que queda sosteniendo los 20 W extra. El error vuelve a 0.
- **Quitar** la perturbación es otro escalón (−20 W): la temperatura sobrepasa y el I se descarga.

**Por qué pasa:** el D domina cuando la medición cambia rápido. Acá la inercia del bloque, el tiempo
muerto y el termistor suavizan el cambio antes de que llegue a la medición. El D domina con claridad
en los casos 2, 3 y 4.

---

## Caso 6 — Sin integral queda error permanente (sistema tipo 0)

**Objetivo:** mostrar que la acción integral es la que anula el error en estado estable.

**Atajo:** escena **"Sin I: error fijo"**.

**Paso a paso:**
1. Tocar **"Régimen 210 °C"**.
2. Destildar **Usar I**.
3. Esperar a que se estabilice y leer el error.
4. Tarjeta **Perturbaciones**: **Ventilador de capa** al **100 %**. Esperar y leer el error.
5. Volver a tildar **Usar I**.

**Qué tenés que ver:**
- Paso 3: el error queda fijo en **≈ 2,8 °C**. El indicador dice **"━ Error en estado estable"**.
- Paso 4: con el ventilador el error crece a **≈ 3,9 °C**.
- Paso 5: el error vuelve a **0**.

**Por qué pasa:** sin integrador, el P necesita un error distinto de cero para sostener la potencia
(e = u/Kp). Subir Kp achica el error, pero si se pasa de Ku ≈ 55 el sistema oscila (caso 1). El
integrador agrega un polo en el origen: el sistema pasa a tipo 1 y el error ante escalón es cero
(sección 5 del informe).

---

## Caso 7 — El integral compensa perturbaciones

**Objetivo:** mostrar el rechazo de perturbaciones internas (θPI) durante una impresión.

**Atajo:** escena **"Imprimir"**.

**Paso a paso:**
1. Tocar **"Régimen 210 °C"**.
2. **Caudal de filamento frío** en **4 mm/s**. Esperar ~1 minuto.
3. **Ventilador de capa** al **100 %**. Esperar ~1 minuto.

**Qué tenés que ver:**
- En cada cambio el error sube un poco y vuelve a 0.
- La barra **I** crece y queda alta. En el gráfico de perturbaciones el total llega a ~9,5 W.
- El indicador dice **"● Perturbación compensada (9,5 W): la acción integral sostiene la potencia extra"**.

**Por qué pasa:** el integrador acumula el error hasta que la potencia extra iguala al calor que se
lleva la perturbación; recién ahí el error se anula.

---

## Caso 8 — Perturbación vs. falla: la duración decide

**Objetivo:** "romper" el sistema. Con la misma amplitud, una perturbación corta se corrige y una larga
se vuelve falla.

**Atajos:** escenas **"Perturbación 35 W·10 s"** y **"Falla 35 W·60 s"**.

**Dato clave:** a 210 °C el cartucho tiene **~27,4 W de margen** (40 W menos ~12,6 W de pérdidas al
ambiente). Es la línea punteada "margen" del gráfico de perturbaciones.

**Paso a paso:**
1. Tocar **"Régimen 210 °C"**.
2. *Pulso de perturbación*: **Amplitud 35 W**, **Duración 10 s**, **Sostenida** destildada.
3. Tocar **Aplicar pulso** y esperar a que se recupere.
4. Tocar **"Régimen 210 °C"** de nuevo y repetir con **Duración 30 s**.
5. Tocar **"Régimen 210 °C"** de nuevo y repetir con **Duración 60 s**.
6. Después de la falla, tocar **Reiniciar firmware** (tarjeta *Protecciones del firmware*).

**Qué tenés que ver:**

| Duración | Error máximo | Resultado |
|---|---|---|
| 10 s | 9,6 °C | **perturbación**: vuelve a 0 |
| 30 s | 18,4 °C | **perturbación**: vuelve a 0 |
| 35 s o más | crece sin límite | **FALLA** |

En la falla (paso 5):
- **u** se clava en 255: el actuador está al 100 % y no alcanza. El texto de la tarjeta marca
  "Perturbación > margen".
- El indicador cuenta **"Protección térmica: corta en X s"**.
- Tras 40 s con más de 4 °C de error aparece una **línea roja vertical**: salta el **thermal runaway**
  y Marlin apaga el calefactor.
- El error queda **permanente aunque el pulso termine**. Con **Reiniciar firmware** el PID vuelve a
  calentar.

**Por qué pasa:** una perturbación es algo que el lazo puede corregir; una falla, algo que no. Si la
perturbación supera el margen del actuador, el error crece mientras dure. Si dura más que lo que
tolera la protección (40 s con más de 4 °C de error), el firmware declara la falla.

---

## Caso 9 — Perturbación sostenida mayor al margen

**Objetivo:** mostrar el límite físico del actuador.

**Paso a paso:**
1. Tocar **"Régimen 210 °C"**.
2. *Pulso de perturbación*: **Amplitud 25 W**, tildar **Sostenida**, **Aplicar pulso**. Esperar.
3. Tocar **"Régimen 210 °C"** y repetir con **27 W**.

**Qué tenés que ver:**
- **25 W**: el error llega a ~6,7 °C y vuelve a 0. El indicador pasa a "Perturbación compensada".
- **27 W**: queda al límite del margen (27,4 W), el actuador no tiene resto para recuperar y **salta la
  protección**.

**Por qué pasa:** ningún controlador puede entregar más potencia que la del cartucho. Las ganancias del
PID cambian la rapidez de la respuesta, no ese límite.

---

## Caso 10 — La falla la declara el firmware, no la ley de control

**Objetivo:** separar la ley de control (PID) de los mecanismos de seguridad.

**Paso a paso:**
1. Tocar **"Régimen 210 °C"**.
2. Tarjeta **Protecciones del firmware**: destildar **Protecciones térmicas activadas**.
3. Pulso de **35 W** durante **60 s** → **Aplicar pulso**.

**Qué tenés que ver:** el error llega a **~28 °C** y, cuando el pulso termina, **se recupera solo** hasta 0.

**Por qué pasa:** el PID no "sabe" que algo es una falla: solo corrige el error. Es el firmware el que
decide cortar para proteger la máquina. Sin protección, la misma situación es solo una perturbación
grande.

---

## Caso 11 — Falla del transductor

**Objetivo:** mostrar una falla en la trayectoria inversa (elemento de medición).

**Atajo:** escena **"Termistor desconectado"**.

**Paso a paso:**
1. Tocar **"Régimen 210 °C"**.
2. Tarjeta **Perturbaciones**: tocar **Desconectar termistor**.

**Qué tenés que ver:** la medición M cae a **−14 °C** y salta **MINTEMP**: la máquina se detiene.

**Por qué pasa:** con el termistor abierto, el controlador "cree" que el hotend está frío y calentaría
al 100 % sin control. La protección de temperatura mínima lo evita.

---

## Caso 12 — Sensibilidad de componentes (cartucho envejecido)

**Objetivo:** mostrar que la misma perturbación puede ser compensada o ser falla según el estado de un
componente.

**Paso a paso:**
1. Tocar **"Régimen 210 °C"**.
2. **Ventilador de capa** al **100 %** y **Caudal de filamento** en **6 mm/s** (~11,6 W extraídos).
3. Bajar **Potencia del cartucho** al **65 %** y esperar.
4. Repetir desde el paso 1 con el cartucho al **60 %**, y después al **50 %**.

**Qué tenés que ver:**

| Cartucho | Margen a 210 °C | Resultado |
|---|---|---|
| 65 % | 13,4 W | se compensa: el error vuelve a 0 |
| 60 % | 11,4 W | no alcanza: u queda en 255 y el error se estanca en ~1,3 °C. Es un error permanente, pero menor que 4 °C, así que el firmware no corta |
| 50 % | 7,4 W | **FALLA: thermal runaway** |

**Por qué pasa:** al envejecer, el cartucho entrega menos potencia y el margen se achica. La
perturbación es la misma; cambió un parámetro de la planta.

---

## Caso 13 — Autoajuste M303 y Ziegler-Nichols

**Objetivo:** verificar numéricamente las ganancias de Marlin (objetivo 2.3 del informe).

**Paso a paso:**
1. Tocar **"Régimen 210 °C"**.
2. Tarjeta **Controlador PID (Gc)**: tocar **Autoajuste M303**.
3. Se abre una ventana con la oscilación por relé y el cálculo.
4. Opcional: **Aplicar estas ganancias**.

**Qué tenés que ver:** Ku = 48,2 y Tu = 21,9 s → **Kp 28,94 · Ki 2,64 · Kd 79,22**, frente a los
valores de Marlin para la Ender-3 V2: **28,72 · 2,62 · 78,81**.

**Por qué pasa:** M303 alterna el calefactor entre dos potencias alrededor de la referencia, mide la
amplitud y el período de la oscilación y aplica Ziegler-Nichols, igual que el firmware real.

---

## Caso 14 — Otros casos útiles

Todos se hacen después de tocar **"Régimen 210 °C"**.

| Caso | Pasos | Qué tenés que ver |
|---|---|---|
| **Perturbación externa θPE** | **Temperatura ambiente** de 25 a 10 °C | ~1 W de pérdidas extra: el error apenas se nota (0,3 °C) y vuelve a 0 |
| **Medición ≠ respuesta** | Cualquier caso; mirar el gráfico **M** | La línea punteada θo (real) va adelante de M (medida): es el retardo de la trayectoria inversa H |
| **Banda funcional de Marlin** | Escena **"Arranque en frío"**; mirar u y las barras mientras e > 10 °C | u = 255 fijo y P, I, D en 0: fuera de la banda Marlin no usa el PID |
| **Tolerancia de la carga** | **Tolerancia** en 3 °C y pulso de 25 W durante 10 s | El indicador pasa a "■ Fuera de la tolerancia de la carga": la pieza sale mal aunque el firmware no corte |

---

## Sacar las imágenes para el informe

1. Preparar el caso y **pausar (Espacio)** en el momento que se quiere mostrar.
2. Elegir la **Ventana** adecuada (por ejemplo 2 min).
3. Tocar **📷 Capturar** (o F12): queda el PNG en `capturas/` y copiado en el portapapeles.
4. Pegarlo directo en el documento (Ctrl+V).
