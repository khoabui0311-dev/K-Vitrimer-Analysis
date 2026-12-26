"""A synthetic export with many results below each other, laid out as Anton Paar RheoCompass writes it in French.

Every number is generated here: G(t) = 80 kPa * exp(-(t / tau)^0.8), tau = 60 s * exp(Ea / R * (1 / T - 1 / 433.15 K)), Ea = 90 kJ/mol. The clock of
each result runs on through a conditioning interval of 55 s, so the loading is at 55 s of the file.
"""
import math

EA, LOADING = 90_000., 55.


def tau(celsius):
    return 60 * math.exp(EA / 8.314462618 * (1 / (celsius + 273.15) - 1 / 433.15))


def export(temperatures=(150, 160, 170, 180, 160), test="Material A") -> bytes:
    def number(v):
        return f"{v:.3f}".replace(".", ",")

    head = ["Interval données:\tPoint No.\tTemps\tModule de Relaxation\tCouple\tTempérature\tTemps du Test\tEtat", "\t\t\t\t\t\t\t",
            "\t\t[s]\t[Pa]\t[mN·m]\t[°C]\t[s]\t"]
    lines = ["Application:\tSynthetic example", f"Test:\t{test}", "Le nombre de résultats:\t%d" % len(temperatures)]
    for i, t in enumerate(temperatures):
        lines += ["", f"Résultat:\t{t} C Test {1 + list(temperatures[:i]).count(t)}", "Nombre d'intervalles:\t2", "\tInstrument\tnone", "Intervalle et points de données:\t1\t10", *head]
        lines += [f"\t{k}\t{number(LOADING / 10 * k)}\t0\t0\t{number(t)}\t{number(LOADING / 10 * k)}\tM-" for k in range(1, 11)]
        lines += ["", "Intervalle et points de données:\t2\t60", *head]
        for k in range(60):
            s = .1 * 10 ** (k * 4 / 59)
            g = 80_000 * math.exp(-(s / tau(t)) ** .8)
            lines.append(f"\t{k + 1}\t{number(LOADING + s)}\t{f'{g:.6E}'.replace('.', ',')}\t1\t{number(t + .01 * (k % 2))}\t{number(LOADING + s)}\tDy_auto")
    return ("\r\n".join(lines) + "\r\n").encode("utf-16")
