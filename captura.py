"""Captura de los 6 gráficos en un PNG de alta resolución (para el informe).

Se dibuja con matplotlib a partir de los mismos datos del simulador, así la
imagen no depende del tamaño ni de la resolución de la pantalla.
"""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

import estilo as E  # noqa: E402


def _ejes(ax, clave, t0, t1):
    titulo, unidad = E.TITULOS[clave]
    ax.set_title(titulo, loc="left", fontsize=11.5, color=E.TINTA, fontweight="bold", pad=8)
    ax.set_ylabel(unidad, fontsize=9.5, color=E.TINTA2)
    ax.set_xlim(t0, t1)
    ax.grid(True, color=E.GRILLA, linewidth=0.8)
    ax.set_axisbelow(True)
    for lado in ("top", "right"):
        ax.spines[lado].set_visible(False)
    for lado in ("left", "bottom"):
        ax.spines[lado].set_color(E.BORDE)
    ax.tick_params(colors=E.TINTA2, labelsize=9)
    ax.set_facecolor(E.SUPERFICIE)


def _rango(ax, series, span_min, abajo=None, arriba=None):
    datos = np.concatenate([s for s in series if len(s)])
    if not len(datos):
        return
    lo, hi = float(np.nanmin(datos)), float(np.nanmax(datos))
    if abajo is not None:
        lo = min(lo, abajo)
    if arriba is not None:
        hi = max(hi, arriba)
    if hi - lo < span_min:
        c = 0.5 * (lo + hi)
        lo, hi = c - span_min / 2, c + span_min / 2
    pad = 0.08 * (hi - lo)
    ax.set_ylim(lo - pad, hi + pad)


def exportar(registro, t0: float, t1: float, ruta: str, info: str, tolerancia: float,
             t_falla: float | None = None, texto_falla: str | None = None):
    R = registro
    t = R["t"]
    sel = (t >= t0) & (t <= t1)
    if sel.sum() < 2:
        sel = np.ones_like(t, dtype=bool)
    g = {c: R[c][sel] for c in ("t", "sp", "tb", "m", "e", "u", "p", "i", "d",
                                 "q_fan", "q_fil", "q_pulso", "q_amb", "q_total", "margen")}
    x = g["t"]
    t0, t1 = float(x[0]), float(x[-1])

    plt.rcParams.update({"font.family": ["Segoe UI", "DejaVu Sans"], "axes.unicode_minus": False})
    fig, axs = plt.subplots(3, 2, figsize=(16, 10.5), dpi=200, sharex=True)
    fig.patch.set_facecolor(E.SUPERFICIE)
    ax = {c: a for c, a in zip(E.ORDEN, axs.flat)}
    lw = 1.8

    # 1 · referencia
    a = ax["ref"]; _ejes(a, "ref", t0, t1)
    a.plot(x, g["sp"], color=E.C_REF, lw=lw, drawstyle="steps-post")
    _rango(a, [g["sp"]], 10)

    # 2 · respuesta
    a = ax["resp"]; _ejes(a, "resp", t0, t1)
    a.fill_between(x, g["sp"] - tolerancia, g["sp"] + tolerancia, color=E.GRILLA, alpha=0.6,
                   lw=0, label=f"tolerancia ±{tolerancia:g} °C")
    a.plot(x, g["sp"], color=E.C_REF, lw=1.2, ls="--", label="θi")
    a.plot(x, g["tb"], color=E.C_RESP, lw=lw, label="θo")
    _rango(a, [g["tb"], g["sp"]], 4)

    # 3 · error
    a = ax["err"]; _ejes(a, "err", t0, t1)
    a.axhline(0, color=E.TINTA3, lw=0.9)
    a.axhline(4, color=E.TINTA3, lw=0.9, ls=":", label="histéresis protección (4 °C)")
    a.plot(x, g["e"], color=E.C_ERR, lw=lw, label="e")
    _rango(a, [g["e"]], 2, abajo=-1, arriba=1)

    # 4 · salida del controlador
    a = ax["u"]; _ejes(a, "u", t0, t1)
    a.axhline(0, color=E.TINTA3, lw=0.9)
    a.axhline(255, color=E.TINTA3, lw=0.9, ls=":")
    a.plot(x, g["p"], color=E.C_P, lw=1.2, label="P")
    a.plot(x, g["i"], color=E.C_I, lw=1.2, label="I")
    a.plot(x, g["d"], color=E.C_D, lw=1.2, label="D")
    a.plot(x, g["u"], color=E.C_U, lw=2.2, label="u (acotado 0–255)")
    _rango(a, [g["u"], g["p"], g["i"], g["d"]], 20, abajo=0, arriba=255)
    lo, hi = a.get_ylim(); a.set_ylim(max(lo, -300), min(hi, 400))

    # 5 · medición
    a = ax["med"]; _ejes(a, "med", t0, t1)
    a.plot(x, g["tb"], color=E.C_RESP, lw=1.0, ls="--", alpha=0.8, label="θo real")
    a.plot(x, g["m"], color=E.C_MED, lw=lw, label="M medida")
    _rango(a, [g["m"], g["tb"]], 4)

    # 6 · perturbaciones
    a = ax["pert"]; _ejes(a, "pert", t0, t1)
    a.axhline(0, color=E.TINTA3, lw=0.9)
    a.plot(x, g["margen"], color=E.C_MARGEN, lw=1.3, ls="--", label="margen del actuador")
    a.plot(x, g["q_fan"], color=E.C_FAN, lw=1.3, label="ventilador")
    a.plot(x, g["q_fil"], color=E.C_FIL, lw=1.3, label="filamento")
    a.plot(x, g["q_pulso"], color=E.C_PULSO, lw=1.3, label="pulso")
    a.plot(x, g["q_amb"], color=E.C_AMB, lw=1.3, label="ambiente (θPE)")
    a.plot(x, g["q_total"], color=E.C_TOTAL, lw=2.2, label="total")
    _rango(a, [g["q_total"], g["margen"], g["q_amb"]], 5, abajo=0)

    for c in E.ORDEN:
        if t_falla is not None and t0 <= t_falla <= t1:
            ax[c].axvline(t_falla, color=E.ROJO, lw=1.2)
        if c != "ref":
            # leyenda fuera del área de datos, a la derecha del título: nunca tapa curvas
            ax[c].legend(loc="lower right", bbox_to_anchor=(1.0, 1.0), fontsize=8.2, frameon=False,
                         ncol=3 if c == "pert" else 4, borderaxespad=0.2, handlelength=1.8,
                         columnspacing=1.1)
    for a in axs[-1]:
        a.set_xlabel("tiempo (s)", fontsize=9.5, color=E.TINTA2)

    fig.suptitle("Lazo de temperatura del hotend · Ender-3 V2 (Marlin)", x=0.012, ha="left",
                 fontsize=15, fontweight="bold", color=E.TINTA)
    pie = info
    if t_falla is not None and texto_falla:
        pie += f"\nFALLA en t = {t_falla:.1f} s — {texto_falla}".replace(".", ",", 1)
    fig.text(0.012, 0.012, pie, fontsize=9, color=E.TINTA2, ha="left", va="bottom")
    fig.tight_layout(rect=(0, 0.045, 1, 0.965), h_pad=2.4, w_pad=2.2)
    fig.savefig(ruta, facecolor=fig.get_facecolor())
    plt.close(fig)
    return ruta
