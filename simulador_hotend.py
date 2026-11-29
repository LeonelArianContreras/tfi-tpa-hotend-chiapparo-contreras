"""
Simulador en tiempo real del lazo de temperatura del hotend (Ender-3 V2 · Marlin).

    python simulador_hotend.py

La física y el controlador están en `modelo.py`; acá solo está la interfaz.
"""
from __future__ import annotations

import csv
import datetime as dt
import math
import os
import sys
import threading
from collections import deque

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QElapsedTimer, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QFont, QGuiApplication, QImage, QKeySequence, QPainter, QPen,
                           QShortcut, QSurfaceFormat)
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog,
                               QDoubleSpinBox, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QMainWindow, QMessageBox, QPushButton, QScrollArea, QSizePolicy,
                               QSlider, QSplitter, QVBoxLayout, QWidget)

import estilo as E
from modelo import (AMBIENTE_NOMINAL, MODO_FALLA, MODO_MAX, MODO_OFF, MODO_PID, NOMBRE_MODO,
                    SP_NOMINAL, Parametros, Simulador, autotune_m303, ganancia_critica,
                    margen_actuador)

SP = int(SP_NOMINAL)            # referencia nominal (PLA a 210 °C), para los textos
AQUI = os.path.dirname(os.path.abspath(__file__))
CARPETA_CAPTURAS = os.path.join(AQUI, "capturas")
MARLIN = (28.72, 2.62, 78.81)


def coma(x: float, dec: int = 1) -> str:
    return f"{x:.{dec}f}".replace(".", ",")


def diezmar(datos: np.ndarray, columnas: int) -> np.ndarray:
    """Reduce un bloque (fila 0 = tiempo, resto = señales) a ~2 puntos por columna
    de píxeles: en cada tramo se conservan el mínimo y el máximo de cada señal, así
    ningún pico (por ejemplo un pico de EMI) desaparece del gráfico."""
    n = datos.shape[1]
    k = n // columnas
    if k < 2:
        return datos
    inicio = n - (n // k) * k                      # el resto sobrante se toma del lado viejo
    cuerpo = datos[:, inicio:].reshape(datos.shape[0], -1, k)
    out = np.empty((datos.shape[0], cuerpo.shape[1] * 2))
    out[0, 0::2] = cuerpo[0, :, 0]
    out[0, 1::2] = cuerpo[0, :, -1]
    out[1:, 0::2] = cuerpo[1:].min(axis=2)
    out[1:, 1::2] = cuerpo[1:].max(axis=2)
    out[1:, -1] = datos[1:, -1]                    # el último valor siempre es el actual
    out[0, -1] = datos[0, -1]
    return out


# ═════════════════════════════════════════════════════════════════════════════
#  Controles reutilizables
# ═════════════════════════════════════════════════════════════════════════════
class Deslizador(QWidget):
    """Etiqueta + slider + casilla numérica, sincronizados."""
    cambio = Signal(float)

    def __init__(self, nombre, vmin, vmax, inicial, paso, dec, sufijo="", ayuda=""):
        super().__init__()
        self.escala = 10 ** dec
        lay = QGridLayout(self)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setHorizontalSpacing(8)
        lay.setVerticalSpacing(1)
        self.etq = QLabel(nombre)
        self.etq.setObjectName("etqControl")
        if ayuda:
            self.etq.setToolTip(ayuda)
            self.setToolTip(ayuda)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(int(round(vmin * self.escala)), int(round(vmax * self.escala)))
        self.slider.setFocusPolicy(Qt.StrongFocus)
        self.spin = QDoubleSpinBox()
        self.spin.setRange(vmin, vmax)
        self.spin.setDecimals(dec)
        self.spin.setSingleStep(paso)
        self.spin.setSuffix(sufijo)
        self.spin.setKeyboardTracking(False)
        self.spin.setMinimumWidth(92)
        self.spin.setAlignment(Qt.AlignRight)
        lay.addWidget(self.etq, 0, 0, 1, 2)
        lay.addWidget(self.slider, 1, 0)
        lay.addWidget(self.spin, 1, 1)
        lay.setColumnStretch(0, 1)
        self.slider.valueChanged.connect(self._de_slider)
        self.spin.valueChanged.connect(self._de_spin)
        self.fijar(inicial)

    def _de_slider(self, v):
        x = v / self.escala
        self.spin.blockSignals(True)
        self.spin.setValue(x)
        self.spin.blockSignals(False)
        self.cambio.emit(x)

    def _de_spin(self, x):
        self.slider.blockSignals(True)
        self.slider.setValue(int(round(x * self.escala)))
        self.slider.blockSignals(False)
        self.cambio.emit(x)

    def fijar(self, x, emitir=False):
        for w in (self.slider, self.spin):
            w.blockSignals(True)
        self.spin.setValue(x)
        self.slider.setValue(int(round(x * self.escala)))
        for w in (self.slider, self.spin):
            w.blockSignals(False)
        if emitir:
            self.cambio.emit(x)

    def valor(self):
        return self.spin.value()


def tarjeta(titulo: str, subtitulo: str | None = None):
    caja = QFrame()
    caja.setObjectName("tarjeta")
    lay = QVBoxLayout(caja)
    lay.setContentsMargins(12, 10, 12, 12)
    lay.setSpacing(6)
    t = QLabel(titulo)
    t.setObjectName("tituloTarjeta")
    lay.addWidget(t)
    if subtitulo:
        s = QLabel(subtitulo)
        s.setObjectName("subTarjeta")
        s.setWordWrap(True)
        lay.addWidget(s)
    return caja, lay


def boton(texto, ayuda="", al_click=None, clase=None):
    b = QPushButton(texto)
    b.setToolTip(ayuda)
    b.setCursor(Qt.PointingHandCursor)
    b.setFocusPolicy(Qt.NoFocus)
    if clase:
        b.setObjectName(clase)
    if al_click:
        b.clicked.connect(al_click)
    return b


# ═════════════════════════════════════════════════════════════════════════════
#  Barras de acción P / I / D
# ═════════════════════════════════════════════════════════════════════════════
class BarrasPID(QWidget):
    """Aporte de cada término en cuentas PWM, con signo, en la MISMA escala.

    Cero en el centro: a la derecha empuja (más potencia), a la izquierda frena.
    La marca fina es el pico de los últimos 3 s (para no perder un golpe del D).
    A la derecha: participación |X| / (|P|+|I|+|D|)."""

    ESCALA = 255.0

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(196)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.v = (0.0, 0.0, 0.0)
        self.u = 0.0
        self.pot = 0.0
        self.activos = (True, True, True)
        self.modo = MODO_PID
        self.hist = deque()

    def actualizar(self, t, p, i, d, u, pot, activos, modo):
        self.v = (p, i, d)
        self.u, self.pot, self.activos, self.modo = u, pot, activos, modo
        self.hist.append((t, p, i, d))
        while self.hist and self.hist[0][0] < t - 3.0:
            self.hist.popleft()
        if self.hist and self.hist[-1][0] < t - 10:      # reinicio del tiempo
            self.hist.clear()
        self.update()

    def _pico(self, k):
        if not self.hist:
            return 0.0
        vals = [h[k + 1] for h in self.hist]
        return max(vals, key=abs)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        W, H = self.width(), self.height()
        f = QFont(self.font())
        base = f.pointSizeF()
        fm_h = p.fontMetrics().height()
        col_nom = int(max(118, W * 0.27))
        col_pct = int(max(46, W * 0.12))
        x0 = col_nom
        x1 = W - col_pct - 6
        cx = 0.5 * (x0 + x1)
        half = 0.5 * (x1 - x0)
        filas = 3
        alto_u = fm_h * 2.6
        alto_fila = (H - alto_u - fm_h * 1.6) / filas
        y = fm_h * 1.3

        # encabezado de escala
        f.setPointSizeF(base * 0.82)
        p.setFont(f)
        p.setPen(QColor(E.TINTA3))
        p.drawText(QRectF(x0 - 40, 0, 80, fm_h), Qt.AlignCenter, "−255")
        p.drawText(QRectF(cx - 40, 0, 80, fm_h), Qt.AlignCenter, "0")
        p.drawText(QRectF(x1 - 40, 0, 80, fm_h), Qt.AlignCenter, "+255")
        p.drawText(QRectF(x1 + 6, 0, col_pct, fm_h), Qt.AlignRight | Qt.AlignVCenter, "particip.")

        mags = [abs(x) if a else 0.0 for x, a in zip(self.v, self.activos)]
        total = sum(mags)
        dom = int(np.argmax(mags)) if total > 1e-6 else -1
        nombres = (("P", "proporcional", E.C_P), ("I", "integral", E.C_I), ("D", "derivativo", E.C_D))
        for k, (letra, nombre, color) in enumerate(nombres):
            yy = y + k * alto_fila
            hb = max(10.0, alto_fila * 0.46)
            yb = yy + (alto_fila - hb) * 0.5
            # nombre
            f.setPointSizeF(base * 1.25); f.setBold(True); p.setFont(f)
            p.setPen(QColor(color if self.activos[k] else E.TINTA3))
            p.drawText(QRectF(0, yy, 22 + base, alto_fila), Qt.AlignLeft | Qt.AlignVCenter, letra)
            f.setPointSizeF(base * 0.85); f.setBold(False); p.setFont(f)
            p.setPen(QColor(E.TINTA2))
            txt = nombre if self.activos[k] else f"{nombre} (apagado)"
            p.drawText(QRectF(24 + base, yy, col_nom - 28 - base, alto_fila),
                       Qt.AlignLeft | Qt.AlignVCenter, txt)
            # pista
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(E.GRILLA))
            p.drawRoundedRect(QRectF(x0, yb, x1 - x0, hb), 4, 4)
            # valor
            val = self.v[k] if self.activos[k] else 0.0
            frac = max(-1.0, min(1.0, val / self.ESCALA))
            if abs(frac) > 0.002:
                c = QColor(color)
                if k != dom:
                    c.setAlphaF(0.55)
                p.setBrush(c)
                ancho = frac * half
                r = QRectF(cx, yb, ancho, hb).normalized()
                p.drawRoundedRect(r, 4, 4)
            # pico 3 s
            pk = self._pico(k) if self.activos[k] else 0.0
            if abs(pk) > 1:
                xp = cx + max(-1.0, min(1.0, pk / self.ESCALA)) * half
                p.setPen(QPen(QColor(color), 2))
                p.drawLine(int(xp), int(yb - 3), int(xp), int(yb + hb + 3))
            # eje cero
            p.setPen(QPen(QColor(E.TINTA2), 1))
            p.drawLine(int(cx), int(yb - 4), int(cx), int(yb + hb + 4))
            # texto del valor (en tinta, no en color de serie)
            f.setPointSizeF(base * 0.9); f.setBold(k == dom); p.setFont(f)
            p.setPen(QColor(E.TINTA))
            s = f"{val:+.0f}"
            if frac >= 0:
                p.drawText(QRectF(x0 + 4, yb, half - 8, hb), Qt.AlignLeft | Qt.AlignVCenter, s)
            else:
                p.drawText(QRectF(cx + 4, yb, half - 8, hb), Qt.AlignRight | Qt.AlignVCenter, s)
            pct = 100 * mags[k] / total if total > 1e-6 else 0
            f.setPointSizeF(base * 1.05); p.setFont(f)
            p.drawText(QRectF(x1 + 6, yy, col_pct, alto_fila), Qt.AlignRight | Qt.AlignVCenter,
                       f"{pct:.0f} %")

        # barra de la salida total u
        yu = y + filas * alto_fila + fm_h * 0.35
        f.setPointSizeF(base * 0.92); f.setBold(True); p.setFont(f)
        p.setPen(QColor(E.TINTA))
        p.drawText(QRectF(0, yu, col_nom, fm_h * 1.2), Qt.AlignLeft | Qt.AlignVCenter, "u = P+I+D")
        f.setBold(False); p.setFont(f)
        hb = fm_h * 0.9
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(E.GRILLA))
        p.drawRoundedRect(QRectF(cx, yu + 2, half, hb), 4, 4)
        p.setBrush(QColor(E.C_U))
        p.drawRoundedRect(QRectF(cx, yu + 2, half * self.u / 255.0, hb), 4, 4)
        f.setPointSizeF(base * 0.88); p.setFont(f)
        p.setPen(QColor(E.TINTA))
        modo = "" if self.modo == MODO_PID else f"  ·  {NOMBRE_MODO[self.modo]}"
        p.drawText(QRectF(0, yu + fm_h * 1.25, W, fm_h * 1.2), Qt.AlignLeft | Qt.AlignVCenter,
                   f"u = {self.u:.0f} cuentas  ·  ciclo de trabajo {100 * self.u / 255:.0f} %  ·  "
                   f"A = {coma(self.pot)} W{modo}")
        p.end()


# ═════════════════════════════════════════════════════════════════════════════
#  Un gráfico de señal
# ═════════════════════════════════════════════════════════════════════════════
class Grafico:
    def __init__(self, clave, span_min, fijos=None):
        _, unidad = E.TITULOS[clave]
        self.titulo = E.TITULOS_CORTOS[clave]
        self.items = []
        self.por_linea = 9
        self.clave = clave
        self.span_min = span_min
        self.fijos = fijos or ()             # valores que siempre deben verse
        self.w = pg.PlotWidget()
        self.w.setMinimumSize(220, 150)
        pi = self.w.getPlotItem()
        self._componer_titulo()
        pi.setLabel("left", unidad, color=E.TINTA2)
        pi.showGrid(x=True, y=True, alpha=0.18)
        pi.setMouseEnabled(x=False, y=False)
        pi.hideButtons()
        pi.setMenuEnabled(False)
        for ax in ("left", "bottom"):
            a = pi.getAxis(ax)
            a.setPen(pg.mkPen(E.BORDE))
            a.setTextPen(pg.mkPen(E.TINTA2))
        pi.getAxis("left").setWidth(52)
        self.leyenda = None
        self.curvas = {}
        self._y = None
        self.vline = pg.InfiniteLine(angle=90, movable=False, pen=pg.mkPen(E.TINTA3, width=1))
        self.vline.setVisible(False)
        pi.addItem(self.vline, ignoreBounds=True)
        self.falla = pg.InfiniteLine(angle=90, movable=False, pen=pg.mkPen(E.ROJO, width=1.5))
        self.falla.setVisible(False)
        pi.addItem(self.falla, ignoreBounds=True)

    def _componer_titulo(self):
        """Título + leyenda en una línea debajo: la leyenda nunca tapa los datos."""
        html = f"<span style='color:{E.TINTA};font-weight:600;font-size:10pt'>{self.titulo}</span>"
        if self.items:
            marcas = []
            for n, (nombre, color, estilo) in enumerate(self.items):
                if n and n % self.por_linea == 0:
                    marcas.append("<br>")
                trazo = {Qt.SolidLine: "━━", Qt.DashLine: "╍╍", Qt.DotLine: "┈┈"}.get(estilo, "━━")
                marcas.append(f"<span style='color:{color};font-weight:700'>{trazo}</span>"
                              f"&nbsp;<span style='color:{E.TINTA2}'>{nombre}</span>")
            html += ("<br><span style='font-size:8pt'>" + "&nbsp;&nbsp; ".join(marcas)
                     .replace("&nbsp;&nbsp; <br>&nbsp;&nbsp; ", "<br>") + "</span>")
        self.w.getPlotItem().setTitle(html)

    def curva(self, clave, color, nombre=None, ancho=2.0, estilo=Qt.SolidLine, paso=False, z=0):
        if nombre:
            self.items.append((nombre, color, estilo))
            self._componer_titulo()
        c = self.w.plot([], [], pen=pg.mkPen(color, width=ancho, style=estilo),
                        skipFiniteCheck=True)
        c.setZValue(z)
        self.curvas[clave] = c
        return c

    def linea_h(self, y, estilo=Qt.DotLine):
        l = pg.InfiniteLine(pos=y, angle=0, movable=False, pen=pg.mkPen(E.TINTA3, width=1, style=estilo))
        self.w.getPlotItem().addItem(l, ignoreBounds=True)
        return l

    def rango_y(self, series):
        datos = [s for s in series if len(s)]
        if not datos:
            return
        lo = min(float(s.min()) for s in datos)
        hi = max(float(s.max()) for s in datos)
        for v in self.fijos:
            lo, hi = min(lo, v), max(hi, v)
        if hi - lo < self.span_min:
            c = 0.5 * (lo + hi)
            lo, hi = c - self.span_min / 2, c + self.span_min / 2
        pad = 0.08 * (hi - lo)
        lo, hi = lo - pad, hi + pad
        if self._y is not None:
            a, b = self._y
            span = b - a
            dentro = lo >= a and hi <= b
            holgado = (hi - lo) < 0.55 * span
            if dentro and not holgado:
                return
            if not holgado:            # se sale: ampliar con un margen extra
                extra = 0.15 * (hi - lo)
                lo, hi = min(lo, a) if lo >= a else lo - extra, max(hi, b) if hi <= b else hi + extra
        self._y = (lo, hi)
        self.w.getPlotItem().setYRange(lo, hi, padding=0)


# ═════════════════════════════════════════════════════════════════════════════
#  Diálogo del autoajuste M303
# ═════════════════════════════════════════════════════════════════════════════
class DialogoM303(QDialog):
    def __init__(self, padre, res, objetivo):
        super().__init__(padre)
        self.setWindowTitle("Autoajuste M303 simulado")
        self.res = res
        lay = QVBoxLayout(self)
        txt = QLabel(
            f"<b>Relé alrededor de {objetivo:.0f} °C</b> (como <code>M303 E0 S{objetivo:.0f} C5</code>): "
            "el firmware alterna el calefactor entre <i>bias+d</i> y <i>bias−d</i>, mide la amplitud "
            "<i>a</i> y el período <i>Tu</i> de la oscilación y aplica Ziegler-Nichols.<br><br>"
            f"Ku = 4·d / (π·a) = 4·{res['d']:.0f} / (π·{coma(res['amplitud'], 2)}) = "
            f"<b>{coma(res['Ku'])}</b> cuentas/°C &nbsp;·&nbsp; Tu = <b>{coma(res['Tu'])} s</b><br>"
            f"Kp = 0,6·Ku = <b>{coma(res['kp'], 2)}</b> &nbsp;·&nbsp; Ki = 2·Kp/Tu = "
            f"<b>{coma(res['ki'], 2)}</b> &nbsp;·&nbsp; Kd = Kp·Tu/8 = <b>{coma(res['kd'], 2)}</b><br>"
            f"<span style='color:{E.TINTA2}'>Marlin (Ender-3 V2): Kp 28,72 · Ki 2,62 · Kd 78,81</span>")
        txt.setWordWrap(True)
        txt.setTextFormat(Qt.RichText)
        lay.addWidget(txt)
        tr = res["traza"]
        g1 = pg.PlotWidget()
        g1.setMinimumHeight(170)
        g1.plot(tr[:, 0], tr[:, 1], pen=pg.mkPen(E.C_MED, width=2))
        g1.getPlotItem().setTitle("M (°C)", size="9pt")
        g1.getPlotItem().showGrid(x=True, y=True, alpha=0.18)
        g1.addLine(y=objetivo, pen=pg.mkPen(E.TINTA3, style=Qt.DashLine))
        g2 = pg.PlotWidget()
        g2.setMinimumHeight(120)
        g2.plot(tr[:, 0], tr[:, 2], pen=pg.mkPen(E.C_U, width=2))
        g2.getPlotItem().setTitle("salida del relé (cuentas)", size="9pt")
        g2.getPlotItem().showGrid(x=True, y=True, alpha=0.18)
        g2.setXLink(g1)
        lay.addWidget(g1, 3)
        lay.addWidget(g2, 2)
        fila = QHBoxLayout()
        fila.addStretch(1)
        self.aplicar = False
        b1 = QPushButton("Aplicar estas ganancias")
        b1.clicked.connect(self._aplicar)
        b2 = QPushButton("Cerrar")
        b2.clicked.connect(self.reject)
        fila.addWidget(b1)
        fila.addWidget(b2)
        lay.addLayout(fila)
        self.resize(760, 620)

    def _aplicar(self):
        self.aplicar = True
        self.accept()


# ═════════════════════════════════════════════════════════════════════════════
#  Ventana principal
# ═════════════════════════════════════════════════════════════════════════════
class Ventana(QMainWindow):
    VENTANAS = (("30 s", 30), ("1 min", 60), ("2 min", 120), ("5 min", 300), ("Todo", None))
    VELOCIDADES = (1, 2, 5, 10, 20)

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Simulador PID · Hotend Ender-3 V2 (Marlin)")
        self.sim = Simulador()
        self.sim.reiniciar()
        self.ventana_s = 120
        self.velocidad = 1
        self.pausado = False
        self.tolerancia = 10.0
        self.eventos: list[tuple[float, callable]] = []
        self.ultima_captura = None
        self.cols = 0
        self._acum = 0.0
        self._fps_n = 0
        self._fps = 0.0
        self.hover_t = None
        self._vp_fps = None

        central = QWidget()
        self.setCentralWidget(central)
        raiz = QVBoxLayout(central)
        raiz.setContentsMargins(10, 8, 10, 6)
        raiz.setSpacing(8)
        raiz.addWidget(self._encabezado())
        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        split.addWidget(self._panel_graficos())
        split.addWidget(self._panel_lateral())
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 0)
        raiz.addWidget(split, 1)
        self.split = split

        self.estado_bar = self.statusBar()
        self.lbl_fps = QLabel()
        self.estado_bar.addPermanentWidget(self.lbl_fps)
        self.btn_abrir = boton("Abrir última captura", al_click=self._abrir_captura)
        self.btn_abrir.setVisible(False)
        self.estado_bar.addPermanentWidget(self.btn_abrir)

        self._atajos()
        self.reloj = QElapsedTimer()
        self.reloj.start()
        self.reloj_fps = QElapsedTimer()
        self.reloj_fps.start()
        # El próximo cuadro se programa al TERMINAR el actual (no a intervalo fijo): si un
        # cuadro tarda más de lo previsto, igual queda un respiro para que Windows atienda
        # el mouse, los clics y el repintado. Con intervalo fijo la interfaz se trababa.
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        # temporizador común: Windows lo despacha solo cuando no hay mouse/teclado/repintado
        # pendientes, así la simulación nunca le quita prioridad a la interfaz
        self.timer.setTimerType(Qt.CoarseTimer)
        self.timer.timeout.connect(self._tick)
        self.reloj_cuadro = QElapsedTimer()
        self.timer.start(33)
        # matplotlib tarda en importarse: se precarga en segundo plano para la 1.ª captura
        threading.Thread(target=lambda: __import__("captura"), daemon=True).start()

    # ------------------------------------------------------------- encabezado
    def _encabezado(self):
        w = QFrame()
        w.setObjectName("encabezado")
        lay = QHBoxLayout(w)
        lay.setContentsMargins(14, 8, 14, 8)
        lay.setSpacing(14)
        col = QVBoxLayout()
        col.setSpacing(0)
        t = QLabel("Lazo de temperatura del hotend")
        t.setObjectName("titulo")
        s = QLabel("Creality Ender-3 V2 · PID de Marlin · planta MPC")
        s.setObjectName("subtitulo")
        col.addWidget(t)
        col.addWidget(s)
        lay.addLayout(col)
        self.badge = QLabel()
        self.badge.setObjectName("badge")
        self.badge.setWordWrap(True)
        self.badge.setMinimumWidth(260)
        self.badge.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        lay.addWidget(self.badge, 1)
        self.lecturas = {}
        for clave, nombre in (("sp", "θi"), ("tb", "θo"), ("m", "M"), ("e", "e"), ("u", "u")):
            caja = QVBoxLayout()
            caja.setSpacing(0)
            n = QLabel(nombre)
            n.setObjectName("lecturaNombre")
            v = QLabel("—")
            v.setObjectName("lecturaValor")
            v.setMinimumWidth(78)
            caja.addWidget(n)
            caja.addWidget(v)
            lay.addLayout(caja)
            self.lecturas[clave] = v
        return w

    # ---------------------------------------------------------------- gráficos
    def _panel_graficos(self):
        cont = QWidget()
        lay = QVBoxLayout(cont)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)

        barra = QHBoxLayout()
        barra.setSpacing(6)
        self.btn_pausa = boton("⏸  Pausa", "Espacio", self._alternar_pausa, "primario")
        barra.addWidget(self.btn_pausa)
        barra.addWidget(boton("↺  Reiniciar", "R · arranque en frío a 25 °C", self._escena_frio))
        barra.addSpacing(6)
        barra.addWidget(QLabel("Velocidad"))
        self.cmb_vel = QComboBox()
        self.cmb_vel.setToolTip("Cuántas veces más rápido que el tiempo real")
        self.cmb_vel.addItems([f"×{v}" for v in self.VELOCIDADES])
        self.cmb_vel.currentIndexChanged.connect(lambda i: self._fijar_velocidad(self.VELOCIDADES[i]))
        barra.addWidget(self.cmb_vel)
        barra.addSpacing(6)
        barra.addWidget(QLabel("Ventana"))
        self.cmb_ven = QComboBox()
        self.cmb_ven.setToolTip("Cuánto historial muestran los gráficos")
        self.cmb_ven.addItems([n for n, _ in self.VENTANAS])
        self.cmb_ven.setCurrentIndex([s for _, s in self.VENTANAS].index(self.ventana_s))
        self.cmb_ven.currentIndexChanged.connect(
            lambda i: setattr(self, "ventana_s", self.VENTANAS[i][1]))
        barra.addWidget(self.cmb_ven)
        barra.addStretch(1)
        barra.addWidget(boton("📷  Capturar", "F12 o Ctrl+S · PNG de alta resolución "
                              "con solo los 6 gráficos", self._capturar, "primario"))
        barra.addWidget(boton("CSV", "Exportar los datos registrados", self._exportar_csv))
        lay.addLayout(barra)

        self.lbl_hover = QLabel("Pasá el mouse por un gráfico para leer todas las señales en ese instante.")
        self.lbl_hover.setObjectName("hover")
        self.lbl_hover.setTextFormat(Qt.RichText)
        self.lbl_hover.setWordWrap(True)
        self.lbl_hover.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        lay.addWidget(self.lbl_hover)

        self.grilla_w = QWidget()
        self.grilla = QGridLayout(self.grilla_w)
        self.grilla.setContentsMargins(0, 0, 0, 0)
        self.grilla.setSpacing(6)
        lay.addWidget(self.grilla_w, 1)

        g = {}
        g["ref"] = Grafico("ref", 10)
        g["ref"].curva("sp", E.C_REF, ancho=2.2)
        g["resp"] = Grafico("resp", 4)
        g["resp"].curva("sp", E.C_REF, "θi", 1.4, Qt.DashLine)
        self.banda_hi = g["resp"].curva("tol_hi", E.TINTA3, "tolerancia", 1, Qt.DotLine, z=-5)
        self.banda_lo = g["resp"].curva("tol_lo", E.TINTA3, None, 1, Qt.DotLine, z=-5)
        g["resp"].curva("tb", E.C_RESP, "θo", 2.2, z=2)
        g["err"] = Grafico("err", 2, fijos=(-1, 1))
        g["err"].linea_h(0, Qt.SolidLine)
        self.l_hist = g["err"].linea_h(4)
        g["err"].curva("e", E.C_ERR, ancho=2.0)
        g["u"] = Grafico("u", 20, fijos=(0, 255))
        g["u"].linea_h(0, Qt.SolidLine)
        g["u"].linea_h(255)
        g["u"].curva("p", E.C_P, "P", 1.3)
        g["u"].curva("i", E.C_I, "I", 1.3)
        g["u"].curva("d", E.C_D, "D", 1.3)
        g["u"].curva("u", E.C_U, "u", 2.4, z=3)
        g["med"] = Grafico("med", 4)
        g["med"].curva("tb", E.C_RESP, "θo real", 1.1, Qt.DashLine)
        g["med"].curva("m", E.C_MED, "M medida", 2.0, z=2)
        g["pert"] = Grafico("pert", 5, fijos=(0,))
        g["pert"].linea_h(0, Qt.SolidLine)
        g["pert"].curva("margen", E.C_MARGEN, "margen", 1.4, Qt.DashLine)
        g["pert"].curva("q_fan", E.C_FAN, "ventil.", 1.4)
        g["pert"].curva("q_fil", E.C_FIL, "filam.", 1.4)
        g["pert"].curva("q_pulso", E.C_PULSO, "pulso", 1.4)
        g["pert"].curva("q_amb", E.C_AMB, "amb.", 1.4)
        g["pert"].curva("q_total", E.C_TOTAL, "total", 2.4, z=3)
        self.g = g
        for k in E.ORDEN:
            if k != "ref":
                g[k].w.setXLink(g["ref"].w)
            g[k].w.scene().sigMouseMoved.connect(lambda pos, k=k: self._hover(k, pos))
        self.grilla_w.installEventFilter(self)
        self._vp_fps = g["u"].w.viewport()
        self._vp_fps.installEventFilter(self)
        self._reacomodar()
        return cont

    def _reacomodar(self):
        w, h = self.grilla_w.width(), self.grilla_w.height()
        # 3 columnas solo si cada gráfico queda cómodo; si no, 2 (o 1 en ventanas angostas)
        if w / 3 >= 380 and h / 2 >= 200:
            cols = 3
        elif w / 2 >= 260:
            cols = 2
        else:
            cols = 1
        if cols == self.cols:
            return
        self.cols = cols
        for k in E.ORDEN:
            self.grilla.removeWidget(self.g[k].w)
        for n, k in enumerate(E.ORDEN):
            self.grilla.addWidget(self.g[k].w, n // cols, n % cols)
        for c in range(3):
            self.grilla.setColumnStretch(c, 1 if c < cols else 0)
        for r in range(6):
            self.grilla.setRowStretch(r, 1 if r < math.ceil(6 / cols) else 0)

    def eventFilter(self, obj, ev):
        if obj is self.grilla_w and ev.type() == ev.Type.Resize:
            self._reacomodar()
        elif obj is self._vp_fps and ev.type() == ev.Type.Paint:
            self._fps_n += 1                 # fps = cuadros realmente dibujados en pantalla
        return super().eventFilter(obj, ev)

    # ------------------------------------------------------------ panel lateral
    def _panel_lateral(self):
        cont = QWidget()
        cont.setMinimumWidth(300)
        cont.setMaximumWidth(520)
        lay = QVBoxLayout(cont)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)

        # Barras PID: siempre visibles, fuera del scroll
        caja, cl = tarjeta("Acción de cada término del PID",
                           "Cuentas PWM con signo, misma escala para los tres. "
                           "Derecha = empuja · izquierda = frena · marca fina = pico de los últimos 3 s.")
        self.barras = BarrasPID()
        cl.addWidget(self.barras)
        lay.addWidget(caja)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        interior = QWidget()
        il = QVBoxLayout(interior)
        il.setContentsMargins(0, 0, 4, 0)
        il.setSpacing(8)
        il.addWidget(self._tarjeta_escenas())
        il.addWidget(self._tarjeta_pid())
        il.addWidget(self._tarjeta_perturbaciones())
        il.addWidget(self._tarjeta_referencia())
        il.addWidget(self._tarjeta_firmware())
        il.addStretch(1)
        scroll.setWidget(interior)
        lay.addWidget(scroll, 1)
        return cont

    def _tarjeta_escenas(self):
        caja, lay = tarjeta("Escenas para la demostración",
                            f"Cada escena arranca desde el régimen a {SP} °C (salvo el arranque en frío).")
        g = QGridLayout()
        g.setSpacing(5)
        escenas = (
            ("★ Caso completo", f"Arranque en frío → régimen a {SP} °C → imprime (filamento + ventilador) "
                                "→ termina de imprimir. Todo el lazo en una sola captura",
             self._escena_completa),
            (f"Régimen {SP} °C", f"Estable a {SP} °C, sin perturbaciones ni eventos: punto de partida "
                                 "para probar a mano", self._escena_regimen),
            ("Arranque en frío", f"25 → {SP} °C con el PID de Marlin", self._escena_frio),
            ("Imprimir", "Filamento a 4 mm/s y luego ventilador al 100 %", self._escena_imprimir),
            ("Golpe brusco (D)", "Se pierden 20 W de golpe: mirá el D en los primeros segundos",
             self._escena_golpe),
            ("Patada derivativa", f"D sobre el error + escalón de θi {SP} → {SP + 5} °C",
             self._escena_patada),
            ("P oscilando (Ku)", "Solo P con Kp = Ku: oscilación sostenida (ensayo de Ziegler-Nichols)",
             self._escena_ku),
            ("Sin I: error fijo", "Se apaga el integral y se prende el ventilador: queda error permanente (tipo 0)",
             self._escena_sin_i),
            ("Perturbación 35 W·10 s", "Supera el margen pero dura poco: se recupera", self._escena_recupera),
            ("Falla 35 W·60 s", "Misma amplitud, más tiempo: salta la protección térmica", self._escena_falla),
            ("Ruido EMI", "Picos sobre la medición: el D los amplifica", self._escena_emi),
            ("Termistor desconectado", "Falla del transductor: MINTEMP", self._escena_termistor),
        )
        for n, (nom, ayuda, fn) in enumerate(escenas):
            g.addWidget(boton(nom, ayuda, fn, "escena"), n // 2, n % 2)
        lay.addLayout(g)
        self.lbl_escena = QLabel("")
        self.lbl_escena.setObjectName("nota")
        self.lbl_escena.setWordWrap(True)
        lay.addWidget(self.lbl_escena)
        return caja

    def _tarjeta_pid(self):
        caja, lay = tarjeta("Controlador PID (Gc)", "Se cambian en vivo. u = Kp·e + Ki·∫e·dt + Kd·d/dt")
        self.s_kp = Deslizador("Kp · proporcional", 0, 200, MARLIN[0], 0.5, 2, "",
                               "Cuentas PWM por °C de error")
        self.s_ki = Deslizador("Ki · integral", 0, 20, MARLIN[1], 0.05, 2, " 1/s",
                               "Cuentas por °C·s acumulado")
        self.s_kd = Deslizador("Kd · derivativo", 0, 400, MARLIN[2], 1, 2, " s",
                               "Cuentas por °C/s de velocidad")
        self.s_kp.cambio.connect(lambda v: setattr(self.sim.p, "kp", v))
        self.s_ki.cambio.connect(self._cambiar_ki)
        self.s_kd.cambio.connect(lambda v: setattr(self.sim.p, "kd", v))
        for s in (self.s_kp, self.s_ki, self.s_kd):
            lay.addWidget(s)
        fila = QHBoxLayout()
        self.chk = {}
        for k, nombre, color in (("p", "P", E.C_P), ("i", "I", E.C_I), ("d", "D", E.C_D)):
            c = QCheckBox(f"Usar {nombre}")
            c.setChecked(True)
            c.toggled.connect(lambda v, k=k: setattr(self.sim, f"usar_{k}", v))
            self.chk[k] = c
            fila.addWidget(c)
        lay.addLayout(fila)
        fila = QHBoxLayout()
        fila.addWidget(QLabel("D calculado sobre"))
        self.cmb_d = QComboBox()
        self.cmb_d.addItems(["la medición (Marlin)", "el error (PID de libro)"])
        self.cmb_d.currentIndexChanged.connect(lambda i: setattr(self.sim, "d_sobre_error", i == 1))
        fila.addWidget(self.cmb_d, 1)
        lay.addLayout(fila)
        self.chk_banda = QCheckBox("Banda funcional de Marlin (±10 °C: fuera de ella, 100 % / 0 %)")
        self.chk_banda.setChecked(True)
        self.chk_banda.toggled.connect(lambda v: setattr(self.sim, "banda_funcional", v))
        lay.addWidget(self.chk_banda)
        g = QGridLayout()
        g.setSpacing(5)
        g.addWidget(boton("Ganancias de Marlin", "Kp 28,72 · Ki 2,62 · Kd 78,81 (Ender-3 V2)",
                          self._ganancias_marlin), 0, 0)
        g.addWidget(boton("Autoajuste M303", "Simula el autoajuste por relé de Marlin y calcula "
                          "Ku, Tu y las ganancias de Ziegler-Nichols", self._m303), 0, 1)
        lay.addLayout(g)
        return caja

    def _tarjeta_perturbaciones(self):
        caja, lay = tarjeta("Perturbaciones",
                            "Internas θPI: calor que se extrae del bloque (W). Externa θPE: ambiente.")
        self.s_fan = Deslizador("Ventilador de capa (θPI)", 0, 100, 0, 5, 0, " %")
        self.s_fan.cambio.connect(lambda v: setattr(self.sim, "ventilador", v / 100))
        self.s_fil = Deslizador("Caudal de filamento frío (θPI)", 0, 20, 0, 0.5, 1, " mm/s",
                                "Filamento de 1,75 mm. 4 mm/s ≈ 9,6 mm³/s, una impresión rápida")
        self.s_fil.cambio.connect(lambda v: setattr(self.sim, "flujo", v))
        self.s_amb = Deslizador("Temperatura ambiente (θPE)", 5, 45, 25, 1, 0, " °C")
        self.s_amb.cambio.connect(lambda v: setattr(self.sim, "ambiente", v))
        for s in (self.s_fan, self.s_fil, self.s_amb):
            lay.addWidget(s)

        sep = QLabel("Pulso de perturbación: amplitud y duración")
        sep.setObjectName("seccion")
        lay.addWidget(sep)
        self.s_amp = Deslizador("Amplitud", 0, 80, 20, 1, 0, " W",
                                "Calor extraído: una corriente de aire, un golpe de filamento, etc.")
        self.s_dur = Deslizador("Duración", 1, 300, 10, 1, 0, " s")
        lay.addWidget(self.s_amp)
        lay.addWidget(self.s_dur)
        self.chk_sost = QCheckBox("Sostenida (hasta quitarla)")
        self.chk_sost.toggled.connect(lambda v: self.s_dur.setEnabled(not v))
        lay.addWidget(self.chk_sost)
        fila = QHBoxLayout()
        fila.addWidget(boton("Aplicar pulso", "Empieza ahora", self._aplicar_pulso, "primario"), 1)
        fila.addWidget(boton("Quitar", "Termina todos los pulsos", self.sim.quitar_pulsos))
        lay.addLayout(fila)
        self.lbl_margen = QLabel()
        self.lbl_margen.setObjectName("nota")
        self.lbl_margen.setWordWrap(True)
        self.lbl_margen.setTextFormat(Qt.RichText)
        lay.addWidget(self.lbl_margen)

        sep = QLabel("Sobre la medición (trayectoria inversa H)")
        sep.setObjectName("seccion")
        lay.addWidget(sep)
        self.s_emi = Deslizador("Ruido EMI: picos de", 0, 10, 0, 0.5, 1, " °C",
                                "Picos aleatorios (~0,5 por segundo) sobre la lectura del termistor")
        self.s_emi.cambio.connect(lambda v: setattr(self.sim, "emi", v))
        lay.addWidget(self.s_emi)
        self.btn_termistor = boton("Desconectar termistor", "Falla del transductor", self._alternar_termistor)
        lay.addWidget(self.btn_termistor)
        self.s_pot = Deslizador("Potencia del cartucho (envejecimiento)", 30, 100, 100, 5, 0, " %",
                                "Sensibilidad de componentes: un cartucho degradado entrega menos W")
        self.s_pot.cambio.connect(lambda v: setattr(self.sim, "factor_potencia", v / 100))
        lay.addWidget(self.s_pot)
        return caja

    def _tarjeta_referencia(self):
        caja, lay = tarjeta("Referencia y carga")
        self.s_sp = Deslizador("θi · temperatura pedida (M104)", 0, 260, SP, 1, 0, " °C",
                               "0 = calefactor apagado")
        self.s_sp.cambio.connect(lambda v: setattr(self.sim, "setpoint", v))
        lay.addWidget(self.s_sp)
        fila = QHBoxLayout()
        for v in (0, 200, 210, 220, 230):
            fila.addWidget(boton(f"{v}", f"θi = {v} °C", lambda _=False, v=v: self.s_sp.fijar(v, True),
                                 "segmento"))
        lay.addLayout(fila)
        self.s_tol = Deslizador("Tolerancia de la carga (PLA ±10 °C)", 1, 20, 10, 1, 0, " °C",
                                "Fuera de esta banda la pieza sale defectuosa")
        self.s_tol.cambio.connect(lambda v: setattr(self, "tolerancia", v))
        lay.addWidget(self.s_tol)
        return caja

    def _tarjeta_firmware(self):
        caja, lay = tarjeta("Protecciones del firmware",
                            "No son la ley de control: detienen la máquina. Thermal runaway: 40 s más de 4 °C "
                            "por debajo de θi. Watch heating: al calentar, +2 °C cada 40 s. "
                            "MINTEMP 0 °C · MAXTEMP 275 °C.")
        self.chk_prot = QCheckBox("Protecciones térmicas activadas")
        self.chk_prot.setChecked(True)
        self.chk_prot.toggled.connect(lambda v: setattr(self.sim, "protecciones", v))
        lay.addWidget(self.chk_prot)
        self.btn_reset_fw = boton("Reiniciar firmware (tras una falla)",
                                  "Como apagar y prender la placa: borra la falla; la temperatura física sigue",
                                  self._reiniciar_firmware, "peligro")
        self.btn_reset_fw.setEnabled(False)
        lay.addWidget(self.btn_reset_fw)
        return caja

    # ------------------------------------------------------------------ atajos
    def _atajos(self):
        for tecla, fn in (("Space", self._alternar_pausa), ("R", self._escena_frio),
                          ("F12", self._capturar), ("Ctrl+S", self._capturar)):
            QShortcut(QKeySequence(tecla), self, activated=fn)

    # --------------------------------------------------------------- acciones
    def _alternar_pausa(self):
        self.pausado = not self.pausado
        self.btn_pausa.setText("▶  Seguir" if self.pausado else "⏸  Pausa")

    def _fijar_velocidad(self, v):
        self.velocidad = v

    def _cambiar_ki(self, v):
        """Al cambiar Ki se conserva la acción integral acumulada (sin salto en u)."""
        p = self.sim.p
        i_actual = p.ki * p.dt_control * self.sim.i_suma
        p.ki = v
        if v > 0:
            self.sim.i_suma = i_actual / (v * p.dt_control)

    def _ganancias_marlin(self):
        self.s_kp.fijar(MARLIN[0], True)
        self.s_ki.fijar(MARLIN[1], True)
        self.s_kd.fijar(MARLIN[2], True)
        for c in self.chk.values():
            c.setChecked(True)
        self.cmb_d.setCurrentIndex(0)
        self.chk_banda.setChecked(True)

    def _aplicar_pulso(self):
        dur = None if self.chk_sost.isChecked() else self.s_dur.valor()
        self.sim.aplicar_pulso(self.s_amp.valor(), dur)

    def _alternar_termistor(self):
        self.sim.termistor_ok = not self.sim.termistor_ok
        self.btn_termistor.setText("Reconectar termistor" if not self.sim.termistor_ok
                                   else "Desconectar termistor")

    def _reiniciar_firmware(self):
        self.sim.reiniciar_firmware()

    def _m303(self):
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            p = Parametros(**self.sim.p.__dict__)
            p.potencia_max *= self.sim.factor_potencia
            obj = self.sim.setpoint if self.sim.setpoint > 0 else SP_NOMINAL
            res = autotune_m303(p, objetivo=obj, ambiente=self.sim.ambiente,
                                ventilador=self.sim.ventilador)
        finally:
            QApplication.restoreOverrideCursor()
        if res is None:
            QMessageBox.warning(self, "M303", "El autoajuste no llegó a oscilar (¿potencia insuficiente?).")
            return
        d = DialogoM303(self, res, obj)
        if d.exec() and d.aplicar:
            self.s_kp.fijar(res["kp"], True)
            self.s_ki.fijar(res["ki"], True)
            self.s_kd.fijar(res["kd"], True)

    # ---------------------------------------------------------------- escenas
    def _base_escena(self, frio=False, nota=""):
        """Deja todo en condición nominal y reinicia la simulación."""
        s = self.sim
        self.eventos.clear()
        self._ganancias_marlin()
        for d, v in ((self.s_fan, 0), (self.s_fil, 0), (self.s_amb, AMBIENTE_NOMINAL), (self.s_emi, 0),
                     (self.s_pot, 100), (self.s_sp, SP)):
            d.fijar(v, True)
        s.termistor_ok = True
        self.btn_termistor.setText("Desconectar termistor")
        self.chk_prot.setChecked(True)
        s.reiniciar(en_equilibrio=not frio)
        self.barras.hist.clear()
        self.lbl_escena.setText(nota)
        if self.pausado:
            self._alternar_pausa()

    def _en(self, t, fn):
        self.eventos.append((t, fn))

    def _escena_regimen(self):
        self._base_escena(nota=f"Régimen a {SP} °C con las ganancias de Marlin y sin perturbaciones. "
                               "Desde acá se puede cambiar cualquier cosa a mano.")

    def _escena_frio(self):
        self._base_escena(True, "Arranque en frío: con e > 10 °C Marlin pone el 100 % (fuera de la banda "
                                "funcional). Al entrar en la banda, el D frena fuerte (la temperatura sube "
                                "rápido) y el I arranca desde cero.")

    def _escena_completa(self):
        self._base_escena(True, f"Caso completo. 0–100 s: arranque en frío (100 % fijo, al llegar el D "
                                f"frena). 100–150 s: régimen a {SP} °C (el I sostiene la potencia). "
                                "t = 150 s: empieza a imprimir (filamento 5 mm/s + ventilador 100 %, ~10 W): "
                                "reaccionan P y D, y el I absorbe la perturbación hasta error 0. "
                                "t = 270 s: termina de imprimir: sobrepasa un poco y el I se descarga. "
                                "Ventana 'Todo' y capturar en t ≈ 370 s.")
        self.cmb_ven.setCurrentIndex(len(self.VENTANAS) - 1)       # "Todo"

        def imprimir():
            self.s_fil.fijar(5, True)
            self.s_fan.fijar(100, True)

        def terminar():
            self.s_fil.fijar(0, True)
            self.s_fan.fijar(0, True)
        self._en(150, imprimir)
        self._en(270, terminar)

    def _escena_imprimir(self):
        self._base_escena(nota="t = 5 s: filamento a 4 mm/s. t = 60 s: ventilador al 100 %. "
                               "El I va absorbiendo cada perturbación hasta anular el error.")
        self._en(5, lambda: self.s_fil.fijar(4, True))
        self._en(60, lambda: self.s_fan.fijar(100, True))

    def _escena_golpe(self):
        self._base_escena(nota="t = 5 s: se pierden 20 W de golpe y quedan (perturbación sostenida). Los "
                               "primeros segundos el error es casi cero pero la temperatura ya cae: el D "
                               "reacciona tanto como el P. Después crece el error y manda el P; al final "
                               "el I sostiene los 20 W extra y el error vuelve a cero. 'Quitar' la "
                               "perturbación es otro escalón (−20 W): sobrepasa y el I se descarga.")
        self._en(5, lambda: self.sim.aplicar_pulso(20, None))

    def _escena_patada(self):
        self._base_escena(nota=f"D sobre el ERROR (PID de libro): el escalón de θi a {SP + 5} °C hace que "
                               "de/dt sea enorme durante un período: el D satura la salida. Marlin deriva la "
                               "medición justamente para evitar esta 'patada'. Probalo con 'la medición'.")
        self.cmb_d.setCurrentIndex(1)
        self._en(5, lambda: self.s_sp.fijar(SP + 5, True))

    def _escena_ku(self):
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            Ku, Tu = ganancia_critica(self.sim.p)
        finally:
            QApplication.restoreOverrideCursor()
        self._base_escena(nota=f"Solo P con Kp = Ku = {coma(Ku)}: la ganancia crítica del modelo. Cada "
                               f"corrección llega tarde (tiempo muerto + inercia del termistor) y se pasa "
                               f"para el otro lado: oscila con período Tu ≈ {coma(Tu)} s sin amortiguarse. "
                               f"Bajá Kp y se amortigua; subilo y crece hasta que lo limita la saturación.")
        self.chk["i"].setChecked(False)
        self.chk["d"].setChecked(False)
        self.s_kp.fijar(round(Ku, 2), True)
        g = Ku * self.sim.p.potencia_max / self.sim.p.pid_max
        h = self.sim.p.h_amb
        self.sim.reiniciar(temp_inicial=(g * SP_NOMINAL + h * AMBIENTE_NOMINAL) / (g + h))
        self.sim._sp_ant = self.sim.setpoint
        self.sim._tr_estado = "estable"
        self.sim._tr_timer = self.sim.p.tr_periodo
        self.sim.pid_reset = False
        self._en(3, lambda: self.sim.aplicar_pulso(15, 3))

    def _escena_sin_i(self):
        self._base_escena(nota="Sin integral el lazo es de tipo 0: para sostener la potencia, P necesita "
                               "un error distinto de cero (e = u/Kp). Con el ventilador la pérdida crece y el "
                               "error permanente también. Volvé a activar I y el error se anula.")
        self.chk["i"].setChecked(False)
        self._en(40, lambda: self.s_fan.fijar(100, True))

    def _escena_recupera(self):
        margen = margen_actuador(self.sim.p, SP_NOMINAL)
        self._base_escena(nota=f"35 W durante 10 s: supera el margen del cartucho (~{coma(margen)} W a "
                               f"{SP} °C) y el actuador satura, pero dura poco: el error no pasa 40 s por "
                               "encima de 4 °C. Es una PERTURBACIÓN: el lazo la corrige y el error vuelve "
                               "a cero.")
        self.s_amp.fijar(35)
        self.s_dur.fijar(10)
        self._en(5, lambda: self.sim.aplicar_pulso(35, 10))

    def _escena_falla(self):
        self._base_escena(nota="La misma amplitud (35 W) durante 60 s. El actuador está al 100 % y no "
                               "alcanza: el error crece (con e > 10 °C Marlin ya no usa el PID: 100 % fijo). Tras 40 s con más de 4 °C de error salta el "
                               "thermal runaway, Marlin apaga el calefactor y el error queda PERMANENTE "
                               "aunque la perturbación termine. Es una FALLA: hay que reiniciar el firmware.")
        self.s_amp.fijar(35)
        self.s_dur.fijar(60)
        self._en(5, lambda: self.sim.aplicar_pulso(35, 60))

    def _escena_emi(self):
        self._base_escena(nota="Picos de ±3 °C sobre la medición (no sobre la temperatura real). El D "
                               "reacciona a cada salto mucho más que P e I: es su contrapartida. El filtro "
                               "K1 = 0,95 lo atenúa. Probá con Kd = 0.")
        self.s_emi.fijar(3, True)

    def _escena_termistor(self):
        self._base_escena(nota="t = 5 s: se desconecta el termistor. La lectura cae a −14 °C (fuera de "
                               "rango): sin protección el PID calentaría al 100 % sin parar. Marlin lo "
                               "detecta (MINTEMP) y detiene la máquina.")

        def desconectar():
            self.sim.termistor_ok = False
            self.btn_termistor.setText("Reconectar termistor")
        self._en(5, desconectar)

    # ------------------------------------------------------------------- tick
    CUADRO_MS = 33          # objetivo ~30 fps
    RESPIRO_MS = 12         # mínimo libre entre cuadros para la interfaz

    def _tick(self):
        self.reloj_cuadro.start()
        try:
            self._cuadro()
        finally:
            usado = self.reloj_cuadro.elapsed()
            self.timer.start(max(self.RESPIRO_MS, self.CUADRO_MS - usado))

    def _cuadro(self):
        ms = self.reloj.restart()
        s = self.sim
        if not self.pausado:
            self._acum += min(ms, 250) / 1000.0 * self.velocidad
            dtc = s.p.dt_control
            n = int(self._acum / dtc)
            self._acum -= n * dtc
            for _ in range(n):
                if self.eventos:
                    pend = [ev for ev in self.eventos if ev[0] <= s.t + 1e-9]
                    for ev in pend:
                        self.eventos.remove(ev)
                        ev[1]()
                s.paso()
        self._refrescar()
        if self.reloj_fps.elapsed() >= 1000:
            self._fps = self._fps_n * 1000.0 / self.reloj_fps.restart()
            self._fps_n = 0
            self.lbl_fps.setText(f"{self._fps:.0f} fps · t = {coma(s.t)} s")

    # -------------------------------------------------------------- refresco
    def _refrescar(self):
        s = self.sim
        R = s.registro
        if R.n < 2:
            return
        i0 = R.ventana(self.ventana_s)
        sl = slice(max(i0 - 1, 0), R.n)
        canales = ("sp", "tb", "m", "e", "u", "p", "i", "d", "q_fan",
                   "q_fil", "q_pulso", "q_amb", "q_total", "margen")
        filas = [0] + [R.idx[c] for c in canales]
        # nunca más de ~2 puntos por píxel: el costo de dibujar no crece con el historial
        ancho = int(max(g.w.getPlotItem().vb.width() for g in self.g.values()))
        bloque = diezmar(R.datos[filas, sl], max(ancho, 200))
        t = bloque[0]
        col = dict(zip(canales, bloque[1:]))
        g = self.g
        g["ref"].curvas["sp"].setData(t, col["sp"])
        self.banda_hi.setData(t, col["sp"] + self.tolerancia)
        self.banda_lo.setData(t, col["sp"] - self.tolerancia)
        g["resp"].curvas["sp"].setData(t, col["sp"])
        g["resp"].curvas["tb"].setData(t, col["tb"])
        g["err"].curvas["e"].setData(t, col["e"])
        for k in ("p", "i", "d", "u"):
            g["u"].curvas[k].setData(t, col[k])
        g["med"].curvas["tb"].setData(t, col["tb"])
        g["med"].curvas["m"].setData(t, col["m"])
        for k in ("margen", "q_fan", "q_fil", "q_pulso", "q_amb", "q_total"):
            g["pert"].curvas[k].setData(t, col[k])
        self.l_hist.setPos(s.p.tr_histeresis)

        t1 = t[-1]
        if self.ventana_s:
            t0 = max(t1 - self.ventana_s, 0.0)
            t1v = max(t1, self.ventana_s)
        else:
            t0, t1v = t[0], max(t1, t[0] + 10)
        g["ref"].w.getPlotItem().setXRange(t0, t1v, padding=0)
        g["ref"].rango_y([col["sp"]])
        g["resp"].rango_y([col["tb"], col["sp"]])
        g["err"].rango_y([col["e"]])
        uu = np.clip(np.concatenate([col["u"], col["p"], col["i"], col["d"]]), -300, 400)
        g["u"].rango_y([uu])
        g["med"].rango_y([col["m"].clip(-20, 300), col["tb"]])
        g["pert"].rango_y([col["q_total"], col["margen"], col["q_amb"]])
        for k in E.ORDEN:
            g[k].falla.setVisible(s.t_falla is not None)
            if s.t_falla is not None:
                g[k].falla.setPos(s.t_falla)

        pt, it, dt_ = s.terminos
        pot = s.u / s.p.pid_max * s.p.potencia_max * s.factor_potencia
        self.barras.actualizar(s.t, pt, it, dt_, s.u, pot,
                               (s.usar_p, s.usar_i, s.usar_d), s.modo)
        L = self.lecturas
        L["sp"].setText(f"{coma(s.setpoint, 0)} °C")
        L["tb"].setText(f"{coma(s.tb)} °C")
        L["m"].setText(f"{coma(s.ultima_m)} °C")
        L["e"].setText(f"{coma(s.setpoint - s.ultima_m):>5} °C")
        L["u"].setText(f"{100 * s.u / 255:.0f} %")
        self._estado()
        self._margen()
        if self.hover_t is not None:
            self._texto_hover(self.hover_t)

    def _estado(self):
        s = self.sim
        e_real = s.setpoint - s.tb
        q = s.registro["q_total"][-1] if s.registro.n else 0.0
        cuenta = s.cuenta_runaway()
        extra = ""
        if s.falla:
            est, txt = E.EST_CRITICO, f"✖  FALLA — {s.falla}. Calefactor apagado: el error queda permanente. " \
                                      f"Reiniciá el firmware."
        elif s.setpoint <= 0:
            est, txt = E.EST_NEUTRO, "○  Calefactor apagado (θi = 0)"
        elif s._tr_estado == "calentando":
            est, txt = E.EST_NEUTRO, "↗  Calentando hacia la referencia"
        elif abs(e_real) > self.tolerancia:
            est, txt = E.EST_SERIO, f"■  Fuera de la tolerancia de la carga (±{self.tolerancia:.0f} °C): " \
                                    f"la pieza sale defectuosa"
        elif s.u >= 254.9 and s.setpoint - s.ultima_m > 0.5:
            est, txt = E.EST_AVISO, "▲  Actuador saturado (100 %): no puede entregar más potencia"
        elif self._oscila():
            est, txt = E.EST_AVISO, "〜  Oscilación sostenida: cada corrección se pasa para el otro lado " \
                                    "(no hay perturbación que la explique)"
        elif not s.usar_i and abs(s.setpoint - s.ultima_m) > 0.5 and self._quieto():
            est, txt = E.EST_AVISO, "━  Error en estado estable: sin acción integral el lazo es de tipo 0 " \
                                    "(e = u / Kp)"
        elif q > 0.5 and abs(s.setpoint - s.ultima_m) < 0.5 and self._quieto():
            est, txt = E.EST_BIEN, f"●  Perturbación compensada ({coma(q)} W): error ≈ 0, " \
                                   f"la acción integral sostiene la potencia extra"
        elif q > 0.5 or abs(s.setpoint - s.ultima_m) > 1.0:
            est, txt = E.EST_AVISO, "▲  Perturbación: el lazo está corrigiendo"
        else:
            est, txt = E.EST_BIEN, "●  Régimen estable: error ≈ 0"
        if cuenta is not None and not s.falla:
            extra = f"<br><span style='font-weight:400'>Protección térmica: corta en {coma(cuenta, 0)} s " \
                    f"si el error no baja de {s.p.tr_histeresis:.0f} °C</span>"
        if not s.protecciones and not s.falla:
            extra += "<br><span style='font-weight:400'>Protecciones desactivadas</span>"
        texto = f"{txt}{extra}"
        if texto != self.badge.text():
            self.badge.setText(texto)
        if est is not getattr(self, "_est_ant", None):
            self._est_ant = est
            self.badge.setStyleSheet(f"background:{est[0]};color:{est[1]};")
        self.btn_reset_fw.setEnabled(s.falla is not None)

    def _ultimos(self, canal, segundos):
        R = self.sim.registro
        n = int(segundos / self.sim.p.dt_control)
        return R.datos[R.idx[canal], max(R.n - n, 0):R.n] if R.n >= n else None

    def _oscila(self):
        """θo sube y baja más de 1,5 °C en cada uno de los últimos dos tramos de 25 s,
        sin perturbación activa en ese lapso."""
        tb = self._ultimos("tb", 50)
        q = self._ultimos("q_total", 50)
        if tb is None or np.abs(q - q[-1]).max() > 0.5 or q[-1] > 0.5:
            return False
        mitad = len(tb) // 2
        return np.ptp(tb[:mitad]) > 1.5 and np.ptp(tb[mitad:]) > 1.5

    def _quieto(self):
        tb = self._ultimos("tb", 20)
        return tb is not None and np.ptp(tb) < 0.4

    def _margen(self):
        s = self.sim
        R = s.registro
        if not R.n:
            return
        m = R["margen"][-1]
        q = R["q_total"][-1]
        resto = s.resto_pulso()
        pulso = ""
        if resto is not None:
            pulso = " · pulso: " + ("sostenido" if math.isinf(resto) else f"faltan {coma(resto, 0)} s")
        if q > m:
            txt = (f"<b style='color:{E.EST_CRITICO[1]}'>Perturbación {coma(q)} W &gt; margen {coma(m)} W</b>: "
                   f"ni con el 100 % el cartucho la compensa. Si dura, es falla.{pulso}")
        else:
            txt = f"Perturbación total {coma(q)} W · margen del cartucho a θi {coma(m)} W{pulso}"
        self.lbl_margen.setText(txt)

    # ------------------------------------------------------------------ hover
    def _hover(self, clave, pos):
        vb = self.g[clave].w.getPlotItem().vb
        if not vb.sceneBoundingRect().contains(pos):
            self.hover_t = None
            for k in E.ORDEN:
                self.g[k].vline.setVisible(False)
            return
        x = vb.mapSceneToView(pos).x()
        self.hover_t = x
        for k in E.ORDEN:
            self.g[k].vline.setPos(x)
            self.g[k].vline.setVisible(True)
        self._texto_hover(x)

    def _texto_hover(self, x):
        R = self.sim.registro
        if R.n < 2:
            return
        t = R.datos[0, :R.n]
        k = int(np.clip(np.searchsorted(t, x), 0, R.n - 1))
        v = {c: R.datos[R.idx[c], k] for c in R.idx}
        self.lbl_hover.setText(
            f"<b>t = {coma(v['t'])} s</b> &nbsp; θi {coma(v['sp'])} · θo {coma(v['tb'])} · "
            f"M {coma(v['m'])} °C · e {coma(v['e'], 2)} °C &nbsp;│&nbsp; u {v['u']:.0f} "
            f"(<span style='color:{E.C_P}'>P</span> {v['p']:+.0f} · <span style='color:{E.C_I}'>I</span> "
            f"{v['i']:+.0f} · <span style='color:{E.C_D}'>D</span> {v['d']:+.0f}) &nbsp;│&nbsp; "
            f"perturbación {coma(v['q_total'])} W")

    # --------------------------------------------------------------- captura
    def _info(self):
        s = self.sim
        dsobre = "error" if s.d_sobre_error else "medición"
        act = "".join(k.upper() for k in "pid" if getattr(s, f"usar_{k}")) or "ninguno"
        return (f"Kp = {coma(s.p.kp, 2)} · Ki = {coma(s.p.ki, 2)} 1/s · Kd = {coma(s.p.kd, 2)} s · "
                f"términos activos: {act} · D sobre la {dsobre} · "
                f"ventilador {s.ventilador * 100:.0f} % · filamento {coma(s.flujo)} mm/s · "
                f"ambiente {coma(s.ambiente, 0)} °C · cartucho {s.factor_potencia * 100:.0f} %   —   "
                f"captura {dt.datetime.now():%d/%m/%Y %H:%M:%S}")

    def _capturar(self):
        R = self.sim.registro
        if R.n < 2:
            return
        os.makedirs(CARPETA_CAPTURAS, exist_ok=True)
        ruta = os.path.join(CARPETA_CAPTURAS, f"captura_{dt.datetime.now():%Y%m%d_%H%M%S}.png")
        t = R["t"]
        t1 = float(t[-1])
        t0 = t1 - self.ventana_s if self.ventana_s else float(t[0])
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            import captura
            captura.exportar(R, t0, t1, ruta, self._info(), self.tolerancia,
                             self.sim.t_falla, self.sim.falla)
            QGuiApplication.clipboard().setImage(QImage(ruta))
        finally:
            QApplication.restoreOverrideCursor()
        self.ultima_captura = ruta
        self.btn_abrir.setVisible(True)
        self.estado_bar.showMessage(f"Captura guardada y copiada al portapapeles: {ruta}", 10000)

    def _abrir_captura(self):
        if self.ultima_captura and os.path.exists(self.ultima_captura):
            if sys.platform == "win32":
                os.startfile(self.ultima_captura)

    def _exportar_csv(self):
        R = self.sim.registro
        if R.n < 2:
            return
        os.makedirs(CARPETA_CAPTURAS, exist_ok=True)
        ruta = os.path.join(CARPETA_CAPTURAS, f"datos_{dt.datetime.now():%Y%m%d_%H%M%S}.csv")
        nombres = list(R.idx)
        with open(ruta, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(nombres)
            for k in range(R.n):
                w.writerow([f"{R.datos[j, k]:.4f}".replace(".", ",") for j in range(len(nombres))])
        self.estado_bar.showMessage(f"Datos exportados: {ruta}", 10000)


# ═════════════════════════════════════════════════════════════════════════════
QSS = f"""
QMainWindow, QWidget {{ background: {E.FONDO}; color: {E.TINTA}; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: {E.FONDO}; }}
#encabezado {{ background: {E.TARJETA}; border: 1px solid {E.BORDE}; border-radius: 10px; }}
#encabezado QLabel {{ background: transparent; }}
#titulo {{ font-size: 14pt; font-weight: 700; }}
#subtitulo {{ color: {E.TINTA2}; font-size: 8.5pt; }}
#badge {{ border-radius: 8px; padding: 6px 12px; font-weight: 600; font-size: 9.5pt; }}
#lecturaNombre {{ color: {E.TINTA2}; font-size: 8.5pt; }}
#lecturaValor {{ font-size: 13pt; font-weight: 700; }}
#tarjeta {{ background: {E.TARJETA}; border: 1px solid {E.BORDE}; border-radius: 10px; }}
#tarjeta QLabel, #tarjeta QCheckBox, #tarjeta QWidget {{ background: transparent; }}
#tituloTarjeta {{ font-weight: 700; font-size: 10.5pt; }}
#subTarjeta, #nota {{ color: {E.TINTA2}; font-size: 8.5pt; }}
#seccion {{ font-weight: 600; margin-top: 6px; }}
#etqControl {{ color: {E.TINTA}; }}
#hover {{ color: {E.TINTA2}; font-size: 9pt; padding: 0 4px; }}
QPushButton {{ background: {E.TARJETA}; border: 1px solid {E.BORDE}; border-radius: 6px;
              padding: 5px 10px; }}
QPushButton:hover {{ border-color: {E.TINTA3}; background: #f7f6f3; }}
QPushButton:disabled {{ color: {E.TINTA3}; }}
QPushButton#primario {{ background: {E.TINTA}; color: white; border-color: {E.TINTA}; font-weight: 600; }}
QPushButton#primario:hover {{ background: #2b2b2a; }}
QPushButton#segmento {{ padding: 4px 8px; }}
QPushButton#segmento:checked {{ background: {E.TINTA}; color: white; border-color: {E.TINTA}; }}
QPushButton#escena {{ text-align: left; padding: 6px 8px; }}
QPushButton#peligro:enabled {{ background: {E.EST_CRITICO[0]}; color: {E.EST_CRITICO[1]};
              border-color: {E.EST_CRITICO[1]}; font-weight: 600; }}
QDoubleSpinBox, QComboBox {{ background: white; border: 1px solid {E.BORDE}; border-radius: 5px;
              padding: 3px 5px; }}
QSlider::groove:horizontal {{ height: 4px; background: {E.GRILLA}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {E.TINTA2}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: white; border: 2px solid {E.TINTA}; width: 12px; height: 12px;
              margin: -6px 0; border-radius: 7px; }}
QStatusBar {{ color: {E.TINTA2}; }}
QSplitter::handle {{ background: {E.FONDO}; width: 6px; }}
QToolTip {{ background: white; color: {E.TINTA}; border: 1px solid {E.BORDE}; padding: 4px; }}
"""


def configurar(usar_gl: bool = True):
    """OpenGL dibuja las curvas con la placa de video: ~2 veces más cuadros reales por
    segundo que por software. Se desactiva la espera de sincronización vertical para que
    los 6 gráficos no se esperen entre sí. Si una PC no soporta OpenGL:
        python simulador_hotend.py --sin-opengl"""
    if usar_gl:
        fmt = QSurfaceFormat()
        fmt.setSamples(4)              # antialiasing por hardware
        fmt.setSwapInterval(0)         # sin vsync por gráfico
        QSurfaceFormat.setDefaultFormat(fmt)
    pg.setConfigOptions(antialias=True, background=E.SUPERFICIE, foreground=E.TINTA2,
                        useOpenGL=usar_gl)


def main():
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    configurar(usar_gl="--sin-opengl" not in sys.argv)
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    f = QFont("Segoe UI", 9)
    app.setFont(f)
    app.setStyleSheet(QSS)
    v = Ventana()
    geo = app.primaryScreen().availableGeometry()
    v.resize(int(geo.width() * 0.92), int(geo.height() * 0.9))
    v.move(geo.x() + int(geo.width() * 0.04), geo.y() + int(geo.height() * 0.03))
    lateral = max(310, min(440, int(geo.width() * 0.28)))
    v.split.setSizes([v.width() - lateral, lateral])
    if geo.width() < 1300 or geo.height() < 760:
        v.showMaximized()
    else:
        v.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
