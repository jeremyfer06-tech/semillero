"""
Cierre de temporada.

Cerrar una temporada deja sus campeonatos como histórico (con su tabla de
posiciones, partidos y estadísticas intactos) y prepara la siguiente:
crea el campeonato de cada categoría y, si se pide, copia los equipos de los
clubes y pasa a sus jugadores al equipo nuevo. Las estadísticas viejas no se
tocan: siguen apuntando al equipo de la temporada en que se jugaron.
"""
import re
from datetime import date

from django.db import transaction


def siguiente_temporada(texto):
    """'2026-2027' -> '2027-2028'; '2026' -> '2027'; otro formato -> ''."""
    texto = texto or ''
    m = re.fullmatch(r'\s*(\d{4})\s*[-/]\s*(\d{4})\s*', texto)
    if m:
        return f"{int(m.group(1)) + 1}-{int(m.group(2)) + 1}"
    m = re.fullmatch(r'\s*(\d{4})\s*', texto)
    if m:
        return str(int(m.group(1)) + 1)
    return ''


@transaction.atomic
def cerrar_temporada(temporada, nueva_temporada, pasar_equipos=True):
    from .models import Campeonato, Equipo, Jugador, Plantilla

    abiertos = list(Campeonato.objects.filter(temporada=temporada, cerrado=False))
    resumen = {'campeonatos_cerrados': 0, 'campeonatos_nuevos': 0,
               'equipos_nuevos': 0, 'jugadores_movidos': 0}
    if not abiertos:
        return resumen

    equivalencia = {}
    for c in abiertos:
        nuevo, creado = Campeonato.objects.get_or_create(
            liga=c.liga, categoria=c.categoria, temporada=nueva_temporada,
            defaults={'nombre': c.nombre.replace(temporada, nueva_temporada)},
        )
        equivalencia[c.id] = nuevo
        if creado:
            resumen['campeonatos_nuevos'] += 1

    # Guardar quién jugó en cada equipo, para que el histórico conserve la plantilla.
    for equipo in Equipo.objects.filter(campeonato__in=abiertos):
        for jugador in Jugador.objects.filter(equipo=equipo):
            Plantilla.objects.get_or_create(jugador=jugador, equipo=equipo)

    if pasar_equipos:
        for equipo in Equipo.objects.filter(campeonato__in=abiertos):
            nuevo_equipo, creado = Equipo.objects.get_or_create(
                club=equipo.club, campeonato=equivalencia[equipo.campeonato_id],
                escuadra=equipo.escuadra,
            )
            if creado:
                resumen['equipos_nuevos'] += 1
            resumen['jugadores_movidos'] += Jugador.objects.filter(equipo=equipo).update(equipo=nuevo_equipo)

    Campeonato.objects.filter(id__in=[c.id for c in abiertos]).update(cerrado=True, fecha_cierre=date.today())
    resumen['campeonatos_cerrados'] = len(abiertos)
    return resumen


@transaction.atomic
def completar_categorias(temporada):
    """Crea el campeonato de la temporada para cada categoría que todavía no lo tenga.
    Devuelve cuántos creó."""
    from .models import Campeonato, Categoria

    base = Campeonato.objects.filter(temporada=temporada, cerrado=False).select_related('liga').first()
    if base is None:
        return 0
    existentes = set(
        Campeonato.objects.filter(temporada=temporada, liga=base.liga).values_list('categoria_id', flat=True)
    )
    creados = 0
    for categoria in Categoria.objects.all():
        if categoria.id not in existentes:
            Campeonato.objects.create(liga=base.liga, categoria=categoria, nombre=base.nombre, temporada=temporada)
            creados += 1
    return creados
