"""
Modelo del lazo de temperatura del hotend (Creality Ender-3 V2, firmware Marlin).

No depende de Qt: se puede usar y probar solo con `python modelo.py`.

─────────────────────────────────────────────────────────────────────────────
PLANTA TÉRMICA (proceso + elemento de medición)
─────────────────────────────────────────────────────────────────────────────
Valores por defecto del modelo MPC de Marlin 2.1.x (Configuration.h):
    MPC_HEATER_POWER               40 W
    MPC_BLOCK_HEAT_CAPACITY        16.7 J/K
    MPC_SENSOR_RESPONSIVENESS      0.22 1/s
    MPC_AMBIENT_XFER_COEFF         0.068 W/K   (ventilador de capa apagado)
    MPC_AMBIENT_XFER_COEFF_FAN255  0.097 W/K   (ventilador de capa al 100 %)
    FILAMENT_HEAT_CAPACITY_PERMM   5.6e-3 J/(K·mm)  (PLA de 1,75 mm)

Balance de energía del bloque (θo = temperatura real del bloque/boquilla):
    C · dθo/dt = A − h·(θo − Ta) − Q_perturbaciones
    A = (u/255) · Pmax                (potencia media del PWM)

El termistor no ve θo al instante. El calor tarda en viajar por el aluminio
desde el cartucho hasta el termistor (tiempo muerto L) y el termistor tiene su
propia inercia (respuesta r):
    θd(t) = θo(t − L)
    dθs/dt = r · (θd − θs)
    M = redondeo(θs + ruido)          (lo que lee el conversor A/D)

TIEMPO MUERTO L — por qué no es un número inventado
    Sin L, la planta es de 2.º orden y con P solo NUNCA oscila en forma
    sostenida (no existe ganancia crítica). Pero Marlin obtiene sus ganancias
    con el autoajuste M303, que se basa en una oscilación sostenida, y para la
    Ender-3 V2 da Kp 28,72 · Ki 2,62 · Kd 78,81. Despejando la regla de
    Ziegler-Nichols que usa M303:
        Kp = 0,6·Ku → Ku ≈ 47,9 cuentas/°C
        Ki = 2·Kp/Tu, Kd = Kp·Tu/8 → Tu ≈ 21,9 s
    L se eligió para que el autoajuste M303 simulado (función `autotune_m303`)
    devuelva esas mismas ganancias. Ver `python modelo.py`.

─────────────────────────────────────────────────────────────────────────────
CONTROLADOR (réplica de Temperature::get_pid_output_hotend de Marlin 2.1)
─────────────────────────────────────────────────────────────────────────────
  * Error e = θi − M. Salida u en cuentas 0..255 (PID_MAX).
  * PID_FUNCTIONAL_RANGE = 10 °C: con e > 10 el calefactor va al 100 % y el
    PID se reinicia; con e < −10 se apaga.
  * P = Kp·e
  * I = Ki·Σe·dt, acotado a 0..PID_MAX (anti-windup de Marlin 2.1).
  * D = Kd·(M_anterior − M)/dt   ← sobre la MEDICIÓN, no sobre el error,
    filtrado con PID_K1 = 0,95:  D ← D + (1−K1)·(D_crudo − D)
    (opción "sobre el error" para comparar con el PID de libro).

PROTECCIONES DEL FIRMWARE (no son la ley de control; detienen la máquina)
  * Thermal runaway: ya estable, si M < θi − 4 °C durante 40 s → FALLA.
    (THERMAL_PROTECTION_PERIOD / HYSTERESIS)
  * Watch heating: al calentar, si en 40 s no sube 2 °C → FALLA.
    (WATCH_TEMP_PERIOD / WATCH_TEMP_INCREASE)
  * MINTEMP 0 °C / MAXTEMP 275 °C (config. Ender-3 V2): fallas del transductor.
  Una falla apaga el calefactor hasta reiniciar el firmware: es un error
  permanente, a diferencia de una perturbación, que el lazo corrige.
"""
from __future__ import annotations

import math
import random
from collections import deque
from dataclasses import dataclass, field

import numpy as np


# ═════════════════════════════════════════════════════════════════════════════
@dataclass
class Parametros:
    # ---- planta (MPC de Marlin) ----
    potencia_max: float = 40.0       # W
    capacidad: float = 16.7          # J/K
    h_amb: float = 0.068             # W/K, ventilador apagado
    h_amb_fan: float = 0.097         # W/K, ventilador al 100 %
    resp_sensor: float = 0.22        # 1/s
    c_filamento: float = 5.6e-3      # J/(K·mm)
    tiempo_muerto: float = 2.1       # s, cartucho → termistor (calibrado con M303)
    # ---- medición ----
    ruido: float = 0.04              # °C, ruido gaussiano del ADC
    resolucion: float = 0.1          # °C, resolución de la tabla a 200-210 °C
    # ---- PID de Marlin (Ender-3 V2) ----
    kp: float = 28.72
    ki: float = 2.62                 # 1/s
    kd: float = 78.81                # s
    k1: float = 0.95                 # PID_K1, filtro del D
    rango_funcional: float = 10.0    # °C
    pid_max: float = 255.0
    # ---- protecciones de Marlin ----
    tr_periodo: float = 40.0         # s
    tr_histeresis: float = 4.0       # °C
    watch_periodo: float = 40.0      # s
    watch_incremento: float = 2.0    # °C
    temp_hister: float = 3.0         # TEMP_HYSTERESIS
    mintemp: float = 0.0             # °C (HEATER_0_MINTEMP de la Ender-3 V2)
    maxtemp: float = 275.0           # °C
    # ---- tiempo ----
    dt_control: float = 0.1          # s, período del PID (aprox. PID_dT)
    sub_pasos: int = 5               # pasos de física por período de control


# Referencia nominal del caso de estudio: PLA a 210 °C (Prusament PLA: 210 ± 10 °C)
SP_NOMINAL = 210.0
AMBIENTE_NOMINAL = 25.0


def margen_actuador(p: "Parametros", setpoint: float = SP_NOMINAL,
                    factor_potencia: float = 1.0) -> float:
    """W que le sobran al cartucho para compensar perturbaciones sosteniendo θi:
    Pmax − h·(θi − 25 °C). Por encima de esto ningún controlador puede sostener θi."""
    return p.potencia_max * factor_potencia - p.h_amb * (setpoint - AMBIENTE_NOMINAL)


# Códigos de estado (se guardan como números en el registro)
MODO_PID, MODO_MAX, MODO_OFF, MODO_FALLA = 0, 1, 2, 3
NOMBRE_MODO = {MODO_PID: "PID", MODO_MAX: "100 % (fuera de banda)",
               MODO_OFF: "Apagado", MODO_FALLA: "DETENIDO"}

# Canales que se registran en cada período de control
CANALES = ("t", "sp", "tb", "m", "e", "u", "p", "i", "d",
           "q_fan", "q_fil", "q_pulso", "q_amb", "q_total", "margen", "modo")


# ═════════════════════════════════════════════════════════════════════════════
class Registro:
    """Historial en arrays de numpy (rápido para graficar)."""

    def __init__(self, capacidad: int = 72_000):
        self.cap = capacidad
        self.n = 0
        self.datos = np.zeros((len(CANALES), capacidad), dtype=np.float64)
        self.idx = {c: k for k, c in enumerate(CANALES)}

    def limpiar(self):
        self.n = 0

    def agregar(self, fila):
        if self.n >= self.cap:                         # descarta la mitad más vieja
            mitad = self.cap // 2
            self.datos[:, :mitad] = self.datos[:, self.n - mitad:self.n]
            self.n = mitad
        self.datos[:, self.n] = fila
        self.n += 1

    def __getitem__(self, canal):
        return self.datos[self.idx[canal], :self.n]

    def ventana(self, segundos: float | None):
        """Índice inicial de los últimos `segundos` de datos."""
        if self.n == 0 or segundos is None:
            return 0
        t = self.datos[0, :self.n]
        return int(np.searchsorted(t, t[-1] - segundos))


# ═════════════════════════════════════════════════════════════════════════════
@dataclass
class Pulso:
    inicio: float
    fin: float                 # math.inf = sostenida
    amplitud: float            # W extraídos


class Simulador:
    def __init__(self, params: Parametros | None = None, semilla: int | None = 1):
        self.p = params or Parametros()
        self.rng = random.Random(semilla)
        # ---- entradas que la interfaz puede cambiar en cualquier momento ----
        self.setpoint = SP_NOMINAL
        self.ventilador = 0.0          # 0..1
        self.flujo = 0.0               # mm/s de filamento
        self.ambiente = 25.0           # °C
        self.emi = 0.0                 # °C, amplitud de los picos de ruido EMI
        self.termistor_ok = True
        self.usar_p = self.usar_i = self.usar_d = True
        self.d_sobre_error = False
        self.banda_funcional = True
        self.protecciones = True
        self.factor_potencia = 1.0     # 1 = cartucho sano
        self.pulsos: list[Pulso] = []
        self.registro = Registro()
        self.reiniciar()

    # ------------------------------------------------------------------ estado
    def reiniciar(self, temp_inicial: float | None = None, en_equilibrio=False):
        """Arranque desde cero (o en equilibrio en el setpoint)."""
        p = self.p
        T0 = self.ambiente if temp_inicial is None else temp_inicial
        if en_equilibrio:
            T0 = self.setpoint
        self.t = 0.0
        self.tb = T0
        self.ts = T0
        n_retardo = max(1, int(round(p.tiempo_muerto / (p.dt_control / p.sub_pasos))))
        self.retardo = deque([T0] * n_retardo, maxlen=n_retardo)
        self.pulsos.clear()
        self.registro.limpiar()
        self._reset_pid()
        self.prev_m = T0
        self.prev_e = self.setpoint - T0
        self.ultima_m = T0
        self.u = 0.0
        self.modo = MODO_PID
        self.falla: str | None = None
        self.t_falla = None
        self._sp_ant = None
        self._tr_estado = "inactivo"
        self._tr_timer = 0.0
        self._watch_obj = None
        self._watch_t = 0.0
        self.t_fuera_tol = 0.0
        if en_equilibrio:
            # integrador cargado con la potencia de régimen (como si viniera estable)
            q = self._perdida_base(T0)
            u_ss = q / (p.potencia_max * self.factor_potencia) * p.pid_max
            if p.ki > 0:
                self.i_suma = u_ss / (p.ki * p.dt_control)
            self.pid_reset = False
            self._sp_ant = self.setpoint
            self._tr_estado = "estable"
            self._tr_timer = p.tr_periodo
        self.terminos = (0.0, 0.0, 0.0)

    def _reset_pid(self):
        self.i_suma = 0.0
        self.d_term = 0.0
        self.pid_reset = True

    def reiniciar_firmware(self):
        """Lo que hace el usuario tras un "Printer halted": resetea la placa.
        La temperatura física se conserva; el PID y las protecciones arrancan."""
        self.falla = None
        self.t_falla = None
        self._reset_pid()
        self._sp_ant = None
        self._tr_estado = "inactivo"

    # ------------------------------------------------------------ perturbaciones
    def aplicar_pulso(self, amplitud_w: float, duracion_s: float | None):
        fin = math.inf if duracion_s is None else self.t + duracion_s
        self.pulsos.append(Pulso(self.t, fin, amplitud_w))

    def quitar_pulsos(self):
        self.pulsos.clear()

    def pulso_activo(self) -> float:
        return sum(pl.amplitud for pl in self.pulsos if pl.inicio <= self.t < pl.fin)

    def resto_pulso(self) -> float | None:
        activos = [pl.fin - self.t for pl in self.pulsos if pl.inicio <= self.t < pl.fin]
        return max(activos) if activos else None

    def _perdida_base(self, T):
        """Pérdida al ambiente nominal (25 °C, sin ventilador): no es perturbación."""
        return self.p.h_amb * (T - 25.0)

    def _perturbaciones(self, T):
        """W extraídos por cada perturbación, respecto de la condición nominal."""
        p = self.p
        q_fan = (p.h_amb_fan - p.h_amb) * self.ventilador * (T - self.ambiente)
        q_fil = p.c_filamento * self.flujo * (T - self.ambiente)
        q_amb = p.h_amb * (25.0 - self.ambiente)        # θPE: cambio de ambiente
        q_pul = self.pulso_activo()
        return q_fan, q_fil, q_pul, q_amb

    # ---------------------------------------------------------------- medición
    def _medir(self) -> float:
        p = self.p
        if not self.termistor_ok:
            return -14.0                                   # circuito abierto: ADC al tope
        m = self.ts + self.rng.gauss(0.0, p.ruido)
        if self.emi > 0 and self.rng.random() < 0.5 * p.dt_control:   # ~0,5 picos/s
            m += self.emi * self.rng.choice((-1.0, 1.0)) * (0.5 + 0.5 * self.rng.random())
        return round(m / p.resolucion) * p.resolucion

    # -------------------------------------------------------------- controlador
    def _pid(self, m: float):
        p = self.p
        dt = p.dt_control
        e = self.setpoint - m
        if self.setpoint <= 0:
            self._reset_pid(); self.prev_m = m; self.prev_e = e
            return 0.0, 0.0, 0.0, 0.0, MODO_OFF
        if self.banda_funcional:
            if e > p.rango_funcional:
                self._reset_pid(); self.prev_m = m; self.prev_e = e
                return p.pid_max, 0.0, 0.0, 0.0, MODO_MAX
            if e < -p.rango_funcional:
                self._reset_pid(); self.prev_m = m; self.prev_e = e
                return 0.0, 0.0, 0.0, 0.0, MODO_OFF
        if self.pid_reset:
            self.i_suma = 0.0
            self.d_term = 0.0
            self.prev_m = m
            self.prev_e = e
            self.pid_reset = False

        # P
        pt = p.kp * e if self.usar_p else 0.0
        # I (Marlin 2.1: el acumulador se acota para que Ki·Σe·dt quede en 0..PID_MAX)
        if self.usar_i and p.ki > 0:
            lim = p.pid_max / (p.ki * dt)
            self.i_suma = min(max(self.i_suma + e, 0.0), lim)
            it = p.ki * dt * self.i_suma
        else:
            self.i_suma = 0.0
            it = 0.0
        # D filtrado con K1
        if self.d_sobre_error:
            d_crudo = p.kd * (e - self.prev_e) / dt
        else:
            d_crudo = p.kd * (self.prev_m - m) / dt
        self.d_term += (1.0 - p.k1) * (d_crudo - self.d_term)
        self.prev_m = m
        self.prev_e = e
        dt_ = self.d_term if self.usar_d else 0.0

        u = min(max(pt + it + dt_, 0.0), p.pid_max)
        return u, pt, it, dt_, MODO_PID

    # ------------------------------------------------------------- protecciones
    def _proteger(self, m: float):
        p = self.p
        if m < p.mintemp:
            return f"MINTEMP: termistor desconectado o en corto (lectura < {p.mintemp:.0f} °C)"
        if m > p.maxtemp:
            return "MAXTEMP: la temperatura superó 275 °C"
        sp = self.setpoint
        if sp != self._sp_ant:                              # nueva referencia
            self._sp_ant = sp
            self._tr_estado = "calentando" if sp > 0 else "inactivo"
            self._watch_obj = None
            if sp > 0 and m < sp - (p.watch_incremento + p.temp_hister + 1):
                self._watch_obj = m + p.watch_incremento
                self._watch_t = p.watch_periodo
        if sp <= 0:
            return None
        dt = p.dt_control
        # watch heating
        if self._watch_obj is not None:
            self._watch_t -= dt
            if self._watch_t <= 0:
                if m < self._watch_obj:
                    return (f"HEATING FAILED: en {p.watch_periodo:.0f} s no subió "
                            f"{p.watch_incremento:.0f} °C")
                if m < sp - (p.watch_incremento + p.temp_hister + 1):
                    self._watch_obj = m + p.watch_incremento
                    self._watch_t = p.watch_periodo
                else:
                    self._watch_obj = None
        # thermal runaway
        if self._tr_estado == "calentando":
            if m >= sp:
                self._tr_estado = "estable"
                self._tr_timer = p.tr_periodo
        elif self._tr_estado == "estable":
            if m >= sp - p.tr_histeresis:
                self._tr_timer = p.tr_periodo
            else:
                self._tr_timer -= dt
                if self._tr_timer <= 0:
                    return (f"THERMAL RUNAWAY: {p.tr_periodo:.0f} s más de "
                            f"{p.tr_histeresis:.0f} °C por debajo de θi")
        return None

    def cuenta_runaway(self) -> float | None:
        """Segundos que faltan para que salte la protección (None si no corre)."""
        if self._tr_estado == "estable" and self._tr_timer < self.p.tr_periodo:
            return max(self._tr_timer, 0.0)
        return None

    # -------------------------------------------------------------------- paso
    def paso(self):
        """Avanza un período de control y registra la muestra."""
        p = self.p
        m = self._medir()
        self.ultima_m = m

        if self.falla is None and self.protecciones:
            f = self._proteger(m)
            if f:
                self.falla = f
                self.t_falla = self.t
        if self.falla is not None:
            u, pt, it, dt_, modo = 0.0, 0.0, 0.0, 0.0, MODO_FALLA
            self._reset_pid()
        else:
            u, pt, it, dt_, modo = self._pid(m)
        self.u, self.modo, self.terminos = u, modo, (pt, it, dt_)
        potencia = u / p.pid_max * p.potencia_max * self.factor_potencia

        h = p.dt_control / p.sub_pasos
        for _ in range(p.sub_pasos):
            qf, ql, qp, qa = self._perturbaciones(self.tb)
            perdida = self._perdida_base(self.tb) + qf + ql + qp + qa
            self.tb += h * (potencia - perdida) / p.capacidad
            self.retardo.append(self.tb)
            self.ts += h * p.resp_sensor * (self.retardo[0] - self.ts)
        self.t += p.dt_control

        qf, ql, qp, qa = self._perturbaciones(self.tb)
        margen = margen_actuador(p, self.setpoint, self.factor_potencia)
        e = self.setpoint - m
        if abs(self.setpoint - self.tb) > 10.0 and self._tr_estado == "estable":
            self.t_fuera_tol += p.dt_control
        self.registro.agregar((self.t, self.setpoint, self.tb, m, e, u, pt, it, dt_,
                               qf, ql, qp, qa, qf + ql + qp + qa, margen, modo))

    def avanzar(self, segundos: float):
        n = int(round(segundos / self.p.dt_control))
        for _ in range(n):
            self.paso()


# ═════════════════════════════════════════════════════════════════════════════
#  Autoajuste M303 (réplica del algoritmo de relé de Marlin 2.1, PID_autotune)
# ═════════════════════════════════════════════════════════════════════════════
def autotune_m303(params: Parametros | None = None, objetivo: float = SP_NOMINAL,
                  ciclos: int = 5, ambiente: float = 25.0, ventilador: float = 0.0):
    """Hace oscilar la temperatura con un relé (calefactor bias±d) alrededor del
    objetivo, mide amplitud y período y aplica Ziegler-Nichols, igual que M303:
        Ku = 4·d / (π·a)      a = (máx − mín)/2
        Tu = t_alto + t_bajo
        Kp = 0,6·Ku   Ki = 2·Kp/Tu   Kd = Kp·Tu/8
    Devuelve dict con Ku, Tu, kp, ki, kd y la traza (t, M, u)."""
    p = Parametros(**{**(params or Parametros()).__dict__})
    s = Simulador(p, semilla=7)
    s.ambiente = ambiente
    s.ventilador = ventilador
    s.protecciones = False
    s.reiniciar()
    s.setpoint = objetivo
    pmax = p.pid_max
    bias = d = pmax / 2
    salida = bias + d
    calentando = True
    t1 = t2 = 0.0
    t_alto = t_bajo = 0.0
    maxT, minT = objetivo, objetivo
    ciclo = 0
    res = None
    traza = []
    dt = p.dt_control
    h = dt / p.sub_pasos
    t = 0.0
    while t < 3000 and ciclo <= ciclos:
        m = s._medir()
        maxT = max(maxT, m)
        minT = min(minT, m)
        if calentando and m > objetivo and t - t2 > 5.0:
            calentando = False
            salida = bias - d
            t1 = t
            t_alto = t1 - t2
            maxT = objetivo
        if not calentando and m < objetivo and t - t1 > 5.0:
            calentando = True
            t2 = t
            t_bajo = t2 - t1
            if ciclo > 0:
                bias += d * (t_alto - t_bajo) / (t_bajo + t_alto)
                bias = min(max(bias, 20.0), pmax - 20.0)
                d = pmax - 1 - bias if bias > pmax / 2 else bias
                if ciclo > 2:
                    a = (maxT - minT) * 0.5
                    Ku = 4.0 * d / (math.pi * a)
                    Tu = t_bajo + t_alto
                    kp = 0.6 * Ku
                    res = dict(Ku=Ku, Tu=Tu, kp=kp, ki=2 * kp / Tu, kd=kp * Tu / 8,
                               amplitud=a, bias=bias, d=d)
            salida = bias + d
            ciclo += 1
            minT = objetivo
        pot = salida / pmax * p.potencia_max
        for _ in range(p.sub_pasos):
            qf, ql, qp, qa = s._perturbaciones(s.tb)
            s.tb += h * (pot - s._perdida_base(s.tb) - qf - ql - qp - qa) / p.capacidad
            s.retardo.append(s.tb)
            s.ts += h * p.resp_sensor * (s.retardo[0] - s.ts)
        t += dt
        s.t = t
        traza.append((t, m, salida))
    if res is not None:
        res["traza"] = np.array(traza)
    return res


def ganancia_critica(params: Parametros | None = None, setpoint: float = SP_NOMINAL):
    """Ku y Tu "exactos" del modelo: barrido de Kp con P solo (sin banda funcional,
    sin ruido) hasta que la oscilación ni crece ni decae."""
    base = params or Parametros()

    def razon(kp):
        p = Parametros(**{**base.__dict__, "ruido": 0.0, "resolucion": 1e-6})
        s = Simulador(p)
        s.usar_i = s.usar_d = False
        s.banda_funcional = False
        s.protecciones = False
        s.setpoint = setpoint
        s.p.kp = kp
        # equilibrio con P solo: θ queda debajo del setpoint (error de tipo 0)
        g = kp * p.potencia_max / p.pid_max
        s.reiniciar(temp_inicial=(g * setpoint + p.h_amb * 25.0) / (g + p.h_amb))
        s.aplicar_pulso(10.0, 1.0)
        s.avanzar(240)
        m = s.registro["m"]
        t = s.registro["t"]
        x = m - m[-600:].mean()
        a1 = np.ptp(x[(t > 60) & (t < 120)])
        a2 = np.ptp(x[(t > 180) & (t < 240)])
        return a2 / max(a1, 1e-9), t, x

    lo, hi = 10.0, 200.0             # rango de búsqueda de Kp (cuentas/°C)
    for _ in range(22):
        mid = 0.5 * (lo + hi)
        r, _, _ = razon(mid)
        if r > 1.0:
            hi = mid
        else:
            lo = mid
    Ku = 0.5 * (lo + hi)
    _, t, x = razon(Ku)
    sel = t > 100
    tt, xx = t[sel], x[sel]
    cruces = tt[1:][(xx[:-1] < 0) & (xx[1:] >= 0)]
    Tu = float(np.mean(np.diff(cruces))) if len(cruces) > 2 else float("nan")
    return Ku, Tu


# ═════════════════════════════════════════════════════════════════════════════
if __name__ == "__main__":
    np.set_printoptions(suppress=True)
    p = Parametros()
    print("== Autoajuste M303 simulado (debe dar ≈ Kp 28,7 · Ki 2,6 · Kd 79) ==")
    r = autotune_m303(p)
    print(f"Ku={r['Ku']:.1f}  Tu={r['Tu']:.1f} s  ->  Kp={r['kp']:.2f}  "
          f"Ki={r['ki']:.2f}  Kd={r['kd']:.2f}")
    Ku, Tu = ganancia_critica(p)
    print(f"Ganancia crítica exacta del modelo (P solo): Ku={Ku:.1f}  Tu={Tu:.1f} s")

    SP = SP_NOMINAL
    print(f"\n== Arranque en frío 25 → {SP:.0f} °C ==")
    s = Simulador(p)
    s.avanzar(240)
    R = s.registro
    llega = R["t"][np.argmax(R["m"] >= SP - 1)]
    print(f"llega a {SP - 1:.0f} °C en {llega:.0f} s · sobrepico {R['tb'].max() - SP:.1f} °C · "
          f"u en régimen {R['u'][-1]:.0f} cuentas ({R['u'][-1] / 2.55:.0f} %)")

    print(f"\n== Perturbación vs falla (margen del cartucho a {SP:.0f} °C: "
          f"{margen_actuador(p):.1f} W) ==")
    for A, d in [(15, 60), (30, 10), (35, 10), (35, 30), (35, 40), (45, 10), (30, 60)]:
        s = Simulador(p); s.reiniciar(en_equilibrio=True)
        s.avanzar(20); s.aplicar_pulso(A, d); s.avanzar(200)
        e = s.registro["e"]
        print(f"{A:3.0f} W × {d:3.0f} s: error máx {e.max():5.1f} °C  ->  "
              f"{'FALLA: ' + s.falla if s.falla else 'perturbación, e final %.2f °C' % e[-1]}")

    print("\n== Quién actúa ante un golpe de 20 W (desde régimen) ==")
    s = Simulador(p); s.reiniciar(en_equilibrio=True); s.avanzar(20)
    s.aplicar_pulso(20, None); s.avanzar(30)
    R = s.registro
    for tq in (21, 23, 25, 27, 30, 35, 40, 50):
        k = int(np.argmin(abs(R["t"] - tq)))
        print(f"t={tq:3d}s  e={R['e'][k]:5.2f}  P={R['p'][k]:6.1f}  I={R['i'][k]:6.1f}  "
              f"D={R['d'][k]:6.1f}  u={R['u'][k]:6.1f}")

    print(f"\n== Patada derivativa: escalón {SP:.0f} → {SP + 5:.0f} °C ==")
    for sobre_error in (False, True):
        s = Simulador(p); s.reiniciar(en_equilibrio=True); s.d_sobre_error = sobre_error
        s.avanzar(10); s.setpoint = SP + 5; s.avanzar(10)
        R = s.registro
        sel = R["t"] > 10
        print(f"D sobre {'error   ' if sobre_error else 'medición'}: D máx {R['d'][sel].max():6.1f}  "
              f"P máx {R['p'][sel].max():6.1f}")
