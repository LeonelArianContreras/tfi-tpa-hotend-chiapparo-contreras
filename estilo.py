"""Colores y estilo compartidos por la interfaz y la captura de gráficos.

Paleta categórica validada (orden fijo, apta para daltonismo) sobre superficie
clara. Cada señal tiene SIEMPRE el mismo color en pantalla y en las capturas.
"""

SUPERFICIE = "#fcfcfb"
FONDO = "#f1f0ec"
TARJETA = "#ffffff"
BORDE = "#dddbd4"
TINTA = "#0b0b0b"
TINTA2 = "#52514e"
TINTA3 = "#8a8983"
GRILLA = "#e6e4de"

AZUL = "#2a78d6"
NARANJA = "#eb6834"
AQUA = "#1baf7a"
AMARILLO = "#eda100"
MAGENTA = "#e87ba4"
VERDE = "#008300"
VIOLETA = "#6250d6"
ROJO = "#e34948"

# Señales del lazo
C_REF = TINTA2       # θi
C_RESP = NARANJA     # θo
C_MED = AQUA         # M
C_ERR = VIOLETA      # e
C_U = TINTA          # u
C_P = AZUL
C_I = VERDE
C_D = ROJO
# Perturbaciones
C_FAN = AZUL
C_FIL = AMARILLO
C_PULSO = MAGENTA
C_AMB = VERDE
C_TOTAL = TINTA
C_MARGEN = TINTA2

# Estados (reservados: solo para el indicador de estado)
EST_BIEN = ("#e3f3e3", "#0a6b0a")
EST_AVISO = ("#fdf1d6", "#8a5a00")
EST_SERIO = ("#fde5d8", "#a33f12")
EST_CRITICO = ("#fbe0e0", "#a51d1c")
EST_NEUTRO = ("#ecebe7", "#3d3c39")

TITULOS = {
    "ref": ("θi · Valor de referencia", "°C"),
    "resp": ("θo · Respuesta (temperatura real del bloque)", "°C"),
    "err": ("e · Señal de error  (θi − M)", "°C"),
    "u": ("u · Salida del controlador", "cuentas PWM (0–255)"),
    "med": ("M · Señal de medición (termistor + ADC)", "°C"),
    "pert": ("θPI / θPE · Perturbaciones (calor extraído)", "W"),
}
ORDEN = ("ref", "resp", "err", "u", "med", "pert")

# Títulos cortos para la pantalla (las capturas usan los largos)
TITULOS_CORTOS = {
    "ref": "θi · Referencia",
    "resp": "θo · Respuesta (temperatura real)",
    "err": "e · Error  (θi − M)",
    "u": "u · Salida del controlador",
    "med": "M · Medición (termistor + ADC)",
    "pert": "θPI / θPE · Perturbaciones",
}
