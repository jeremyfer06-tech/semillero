import unicodedata

from django.db.models import Count, Q, Sum
from django.http import HttpResponse as _HttpResponseRobots
from django.shortcuts import get_object_or_404, render

from .estadisticas import (
    calcular_bateo, calcular_defensa, calcular_ops_plus, calcular_pitcheo,
    distribucion_zonas, equivalente_mlb_lanzamiento, equivalente_mlb_salida,
)
from .models import Campeonato, Categoria, Club, Equipo, EstadisticaJuego, Jugador, Liga, Plantilla, Posicion, Video


def robots_txt(request):
    lineas = [
        "User-agent: *",
        "Allow: /",
        "Disallow: /panel/",
        "Disallow: /admin/",
        f"Sitemap: {request.scheme}://{request.get_host()}/sitemap.xml",
    ]
    return _HttpResponseRobots("\n".join(lineas), content_type="text/plain")


def normalizar(texto):
    """Quita tildes/acentos y pasa a minúsculas, para comparar sin importar cómo se haya escrito."""
    texto = texto or ''
    sin_acentos = ''.join(
        c for c in unicodedata.normalize('NFD', texto)
        if unicodedata.category(c) != 'Mn'
    )
    return sin_acentos.lower()

UMBRAL_POSICION_REGULAR = 20  # % mínimo de juegos en una posición para considerarla "regular"

CAMPOS_BATEO = ['turnos', 'hits', 'dobles', 'triples', 'jonrones', 'carreras_anotadas',
                'impulsadas', 'bases_robadas', 'ponches', 'base_por_bolas']
CAMPOS_DEFENSA = ['putouts', 'asistencias', 'errores']
CAMPOS_PITCHEO = ['outs_lanzados', 'carreras_permitidas', 'hits_permitidos',
                   'base_por_bolas_permitidas', 'ponches_pitcheo',
                   'strikes_lanzados', 'bolas_lanzadas']


def _agregar(queryset, campos):
    return queryset.aggregate(**{c: Sum(c) for c in campos})


def inicio(request):
    context = {
        'total_jugadores': Jugador.objects.count(),
        'total_equipos': Equipo.objects.filter(campeonato__cerrado=False).count(),
        'total_clubes': Club.objects.count(),
        'total_categorias': Categoria.objects.count(),
    }
    return render(request, 'jugadores/inicio.html', context)


def categorias_lista(request):
    categorias = Categoria.objects.annotate(
        total_equipos=Count('campeonatos__equipos', distinct=True, filter=Q(campeonatos__cerrado=False)),
        total_jugadores=Count('campeonatos__equipos__jugadores', distinct=True, filter=Q(campeonatos__cerrado=False)),
    ).order_by('orden')
    return render(request, 'jugadores/categorias.html', {'categorias': categorias})


def _jugadores_de_equipo(equipo):
    """Plantilla de un equipo. Si su temporada ya se cerró, es la que quedó guardada en el histórico
    (más cualquier jugador con estadísticas en ese equipo)."""
    if equipo.campeonato.cerrado:
        return Jugador.objects.filter(
            Q(plantillas__equipo=equipo) | Q(estadisticas_juego__equipo=equipo)
        ).distinct().order_by('nombre')
    return equipo.jugadores.all().order_by('nombre')


def categoria_detalle(request, categoria_id):
    categoria = get_object_or_404(Categoria, pk=categoria_id)

    # Por defecto se muestra la temporada abierta; ?temporada=2025-2026 muestra una cerrada (histórico).
    temporadas_anteriores = sorted(set(
        Campeonato.objects.filter(categoria=categoria, cerrado=True).values_list('temporada', flat=True)
    ), reverse=True)
    temporada_vista = request.GET.get('temporada', '')
    if temporada_vista in temporadas_anteriores:
        filtro_camp = Q(campeonato__temporada=temporada_vista, campeonato__cerrado=True)
        filtro_pos = Q(equipo__campeonato__temporada=temporada_vista, equipo__campeonato__cerrado=True)
    else:
        temporada_vista = ''
        filtro_camp = Q(campeonato__cerrado=False)
        filtro_pos = Q(equipo__campeonato__cerrado=False)

    equipos = (
        Equipo.objects
        .filter(campeonato__categoria=categoria).filter(filtro_camp)
        .select_related('club', 'campeonato', 'campeonato__liga')
        .annotate(total_jugadores=Count('jugadores'))
        .order_by('club__nombre', 'escuadra')
    )
    if temporada_vista:
        equipos = list(equipos)
        for e in equipos:
            e.total_jugadores = _jugadores_de_equipo(e).count()

    posiciones = (
        Posicion.objects
        .filter(equipo__campeonato__categoria=categoria).filter(filtro_pos)
        .select_related('equipo', 'equipo__club')
        .order_by('fase', '-puntos', '-carreras_favor')
    )
    return render(request, 'jugadores/categoria_detalle.html', {
        'categoria': categoria, 'equipos': equipos, 'posiciones': posiciones,
        'temporadas_anteriores': temporadas_anteriores, 'temporada_vista': temporada_vista,
    })


def equipo_detalle(request, equipo_id):
    equipo = get_object_or_404(
        Equipo.objects.select_related('club', 'campeonato', 'campeonato__categoria', 'campeonato__liga'),
        pk=equipo_id,
    )
    jugadores = _jugadores_de_equipo(equipo)
    return render(request, 'jugadores/equipo_detalle.html', {
        'equipo': equipo, 'jugadores': jugadores, 'historico': equipo.campeonato.cerrado,
    })


def buscador_jugadores(request):
    q = request.GET.get('q', '').strip()
    liga_id = request.GET.get('liga', '')
    categoria_id = request.GET.get('categoria', '')
    club_id = request.GET.get('club', '')
    anio_min = request.GET.get('anio_min', '')
    anio_max = request.GET.get('anio_max', '')

    hay_busqueda = bool(q or liga_id or categoria_id or club_id or anio_min or anio_max)

    jugadores = None
    categorias_browse = None

    if hay_busqueda:
        jugadores_qs = (
            Jugador.objects
            .select_related(
                'equipo', 'equipo__club', 'equipo__campeonato',
                'equipo__campeonato__categoria', 'equipo__campeonato__liga',
            )
        )
        if liga_id:
            jugadores_qs = jugadores_qs.filter(equipo__campeonato__liga_id=liga_id)
        if categoria_id:
            jugadores_qs = jugadores_qs.filter(equipo__campeonato__categoria_id=categoria_id)
        if club_id:
            jugadores_qs = jugadores_qs.filter(equipo__club_id=club_id)
        if anio_min:
            jugadores_qs = jugadores_qs.filter(fecha_nacimiento__year__gte=anio_min)
        if anio_max:
            jugadores_qs = jugadores_qs.filter(fecha_nacimiento__year__lte=anio_max)

        if q:
            q_normalizado = normalizar(q)
            jugadores = [j for j in jugadores_qs if q_normalizado in normalizar(j.nombre)]
        else:
            jugadores = list(jugadores_qs)
    else:
        categorias_browse = Categoria.objects.annotate(
            total_equipos=Count('campeonatos__equipos', distinct=True, filter=Q(campeonatos__cerrado=False)),
            total_jugadores=Count('campeonatos__equipos__jugadores', distinct=True, filter=Q(campeonatos__cerrado=False)),
        ).order_by('orden')

    panel_url_name = None
    if request.user.is_authenticated:
        perfil = PerfilAdministrador.objects.filter(user=request.user).first()
        if perfil:
            panel_url_name = {
                'admin_club': 'panel_dashboard',
                'admin_liga': 'panel_liga_dashboard',
                'camarografo': 'panel_videos',
            }.get(perfil.rol)

    context = {
        'hay_busqueda': hay_busqueda,
        'jugadores': jugadores,
        'total_resultados': len(jugadores) if jugadores is not None else 0,
        'categorias_browse': categorias_browse,
        'ligas': Liga.objects.all(),
        'categorias': Categoria.objects.all(),
        'clubes': Club.objects.all(),
        'filtros': {
            'q': q, 'liga': liga_id, 'categoria': categoria_id,
            'club': club_id, 'anio_min': anio_min, 'anio_max': anio_max,
        },
        'panel_url_name': panel_url_name,
    }
    return render(request, 'jugadores/buscador.html', context)


def ficha_jugador(request, jugador_id):
    jugador = get_object_or_404(
        Jugador.objects.select_related(
            'equipo', 'equipo__club', 'equipo__campeonato',
            'equipo__campeonato__categoria', 'equipo__campeonato__liga',
        ),
        pk=jugador_id,
    )

    todos_los_juegos = jugador.estadisticas_juego.select_related('equipo', 'partido', 'partido__equipo_local', 'partido__equipo_visitante').order_by('partido__fecha')
    juegos_temporada = todos_los_juegos.filter(equipo__campeonato_id=jugador.equipo.campeonato_id)

    # --- Bateo: temporada actual vs. de por vida ---
    bateo_temporada = calcular_bateo(_agregar(juegos_temporada, CAMPOS_BATEO))
    bateo_vida = calcular_bateo(_agregar(todos_los_juegos, CAMPOS_BATEO))

    # OPS+ relativo al promedio de la misma categoría y temporada en esta base de datos
    liga_qs = EstadisticaJuego.objects.filter(
        equipo__campeonato__categoria=jugador.equipo.campeonato.categoria,
        equipo__campeonato__temporada=jugador.equipo.campeonato.temporada,
    )
    bateo_liga = calcular_bateo(_agregar(liga_qs, CAMPOS_BATEO))
    ops_plus_temporada = calcular_ops_plus(bateo_temporada, bateo_liga['obp'], bateo_liga['slg'])

    # --- Defensa ---
    defensa_temporada = calcular_defensa(_agregar(juegos_temporada, CAMPOS_DEFENSA))
    defensa_vida = calcular_defensa(_agregar(todos_los_juegos, CAMPOS_DEFENSA))

    # --- Pitcheo (solo si alguna vez lanzó) ---
    pitcheo_temporada = calcular_pitcheo(_agregar(juegos_temporada, CAMPOS_PITCHEO))
    pitcheo_vida = calcular_pitcheo(_agregar(todos_los_juegos, CAMPOS_PITCHEO))

    # --- Posiciones regulares vs. ocasionales (de por vida) ---
    posiciones_conteo = (
        todos_los_juegos.exclude(posicion_jugada='')
        .values('posicion_jugada')
        .annotate(total=Count('id'))
        .order_by('-total')
    )
    total_con_posicion = sum(p['total'] for p in posiciones_conteo)
    nombres_posicion = dict(Jugador.POSICION_CHOICES)

    posiciones_regulares, posiciones_ocasionales = [], []
    for p in posiciones_conteo:
        pct = round(p['total'] / total_con_posicion * 100) if total_con_posicion else 0
        entry = {'nombre': nombres_posicion.get(p['posicion_jugada'], p['posicion_jugada']), 'pct': pct}
        (posiciones_regulares if pct >= UMBRAL_POSICION_REGULAR else posiciones_ocasionales).append(entry)

    if not posiciones_conteo and jugador.posicion_campo:
        posiciones_regulares = [{'nombre': jugador.get_posicion_campo_display(), 'pct': None}]

    logros_por_temporada = {}
    for logro in jugador.logros.all():
        logros_por_temporada.setdefault(logro.temporada, []).append(logro)

    # --- Historial por temporada (una fila por campeonato en el que jugó) ---
    historial_temporadas = []
    camp_ids = set(todos_los_juegos.order_by().values_list('equipo__campeonato_id', flat=True))
    for camp in (Campeonato.objects.filter(id__in=camp_ids)
                 .select_related('categoria').order_by('-temporada', 'categoria__orden')):
        qs = todos_los_juegos.filter(equipo__campeonato_id=camp.id)
        primero = qs.first()
        historial_temporadas.append({
            'temporada': camp.temporada,
            'categoria': camp.categoria.nombre,
            'equipo': primero.equipo if primero else None,
            'actual': camp.id == jugador.equipo.campeonato_id,
            'juegos': qs.count(),
            'bateo': calcular_bateo(_agregar(qs, CAMPOS_BATEO)),
            'pitcheo': calcular_pitcheo(_agregar(qs, CAMPOS_PITCHEO)),
        })

    # --- Hacia dónde batea y velocidades registradas en sus videos ---
    categoria_actual = jugador.equipo.campeonato.categoria
    videos_metricas = list(jugador.videos.select_related('juego__equipo__campeonato__categoria'))

    def _distancia_monticulo(v):
        cat = v.juego.equipo.campeonato.categoria if v.juego_id else categoria_actual
        return cat.distancia_lanzador_pies

    zonas = [v.zona_bateo for v in videos_metricas if v.zona_bateo]
    zonas_bateo = distribucion_zonas(zonas, Video.ZONA_BATEO_CHOICES) if zonas else None

    salidas, lanzamientos = [], []
    for v in videos_metricas:
        dist = _distancia_monticulo(v)
        if v.velocidad_salida_mph:
            salidas.append({
                'mph': float(v.velocidad_salida_mph),
                'eq': equivalente_mlb_salida(v.velocidad_salida_mph, v.velocidad_lanzamiento_mph, dist),
            })
        if v.tipo_toma == 'lanzamiento' and v.velocidad_lanzamiento_mph:
            lanzamientos.append({
                'mph': float(v.velocidad_lanzamiento_mph),
                'eq': equivalente_mlb_lanzamiento(v.velocidad_lanzamiento_mph, dist),
            })
    velocidades = None
    if salidas or lanzamientos:
        velocidades = {}
        if salidas:
            mejor = max(salidas, key=lambda s: s['mph'])
            velocidades.update({
                'salida_max': mejor['mph'], 'salida_max_eq': mejor['eq'],
                'salida_prom': round(sum(s['mph'] for s in salidas) / len(salidas), 1),
                'salidas_total': len(salidas),
            })
        if lanzamientos:
            mejor = max(lanzamientos, key=lambda s: s['mph'])
            velocidades.update({
                'lanz_max': mejor['mph'], 'lanz_max_eq': mejor['eq'],
                'lanz_total': len(lanzamientos),
            })

    context = {
        'jugador': jugador,
        'historial_temporadas': historial_temporadas,
        'zonas_bateo': zonas_bateo,
        'total_zonas': len(zonas),
        'velocidades': velocidades,
        'bateo_temporada': bateo_temporada,
        'bateo_vida': bateo_vida,
        'ops_plus_temporada': ops_plus_temporada,
        'defensa_temporada': defensa_temporada,
        'defensa_vida': defensa_vida,
        'pitcheo_temporada': pitcheo_temporada,
        'pitcheo_vida': pitcheo_vida,
        'posiciones_regulares': posiciones_regulares,
        'posiciones_ocasionales': posiciones_ocasionales,
        'logros_por_temporada': logros_por_temporada,
        'juegos_lista': juegos_temporada.order_by('-partido__fecha')[:20],
        'total_juegos_temporada': juegos_temporada.count(),
    }
    return render(request, 'jugadores/ficha.html', context)


def detalle_juego(request, jugador_id, juego_id):
    jugador = get_object_or_404(
        Jugador.objects.select_related('equipo', 'equipo__club', 'equipo__campeonato'),
        pk=jugador_id,
    )
    juego = get_object_or_404(
        EstadisticaJuego.objects.select_related(
            'partido', 'partido__equipo_local', 'partido__equipo_visitante',
            'equipo', 'equipo__campeonato', 'equipo__campeonato__categoria',
        ),
        pk=juego_id, jugador=jugador,
    )

    # Acumulado de temporada tal como quedó justo después de este juego específico
    # (no necesariamente el más reciente — puede ser cualquier juego del historial).
    juegos_hasta_este = (
        jugador.estadisticas_juego
        .filter(equipo__campeonato_id=juego.equipo.campeonato_id)
        .order_by('partido__fecha', 'id')
    )
    acumulado = {c: 0 for c in CAMPOS_BATEO}
    for g in juegos_hasta_este:
        for c in CAMPOS_BATEO:
            acumulado[c] += getattr(g, c)
        if g.id == juego.id:
            break
    acumulado_stats = calcular_bateo(acumulado)

    pitcheo_juego = calcular_pitcheo({c: getattr(juego, c) for c in CAMPOS_PITCHEO}) if juego.lanzo else None
    defensa_juego = calcular_defensa({c: getattr(juego, c) for c in CAMPOS_DEFENSA})

    distancia = juego.equipo.campeonato.categoria.distancia_lanzador_pies
    videos = list(juego.videos.all())
    for v in videos:
        v.eq_lanzamiento = (
            equivalente_mlb_lanzamiento(v.velocidad_lanzamiento_mph, distancia)
            if v.tipo_toma == 'lanzamiento' else None
        )
        v.eq_salida = (
            equivalente_mlb_salida(v.velocidad_salida_mph, v.velocidad_lanzamiento_mph, distancia)
            if v.tipo_toma == 'bateo' else None
        )

    context = {
        'jugador': jugador,
        'juego': juego,
        'acumulado': acumulado_stats,
        'pitcheo_juego': pitcheo_juego,
        'defensa_juego': defensa_juego,
        'videos': videos,
    }
    return render(request, 'jugadores/detalle_juego.html', context)


# ============================================================
# Panel del administrador de equipo
# ============================================================

from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.shortcuts import redirect

from .forms import EquipoForm, JugadorForm, VideoForm
from .models import PerfilAdministrador, Video


def _perfil_por_rol(user, roles_permitidos=None):
    """Devuelve el PerfilAdministrador del usuario si su rol está entre los
    permitidos (o cualquiera si no se especifica). None si no aplica."""
    try:
        perfil = user.perfil_admin
    except PerfilAdministrador.DoesNotExist:
        return None
    if roles_permitidos and perfil.rol not in roles_permitidos:
        return None
    return perfil


def _perfil_club_admin(user):
    """Admin de club: requiere club asignado (siempre está acotado a uno solo)."""
    perfil = _perfil_por_rol(user, roles_permitidos=['admin_club'])
    if perfil is None or perfil.club is None:
        return None
    return perfil


def _perfil_camarografo(user):
    """Camarógrafo: el club puede venir vacío, y eso significa 'todos los equipos'."""
    return _perfil_por_rol(user, roles_permitidos=['camarografo'])


def _perfil_valido_para_panel(user):
    """Para decidir a dónde redirigir tras el login. admin_club exige club; camarógrafo no."""
    perfil = _perfil_por_rol(user)
    if perfil is None:
        return None
    if perfil.rol == 'admin_club' and perfil.club is None:
        return None
    return perfil


def _perfil_admin_liga(user):
    """Admin de liga: acceso a toda la liga, no depende de ningún club."""
    return _perfil_por_rol(user, roles_permitidos=['admin_liga'])


def _redirigir_segun_rol(perfil):
    if perfil.rol == 'camarografo':
        return redirect('panel_videos')
    if perfil.rol == 'admin_liga':
        return redirect('panel_liga_dashboard')
    return redirect('panel_dashboard')


def panel_login(request):
    if request.user.is_authenticated:
        perfil = _perfil_valido_para_panel(request.user)
        if perfil is not None:
            return _redirigir_segun_rol(perfil)
        # Sesión iniciada pero con una cuenta sin perfil válido asignado
        # (por ejemplo, tu superusuario). La cerramos para evitar un ciclo
        # de redirección y dejamos que inicie sesión con la cuenta correcta.
        logout(request)

    error = None
    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')
        user = authenticate(request, username=username, password=password)
        perfil = _perfil_valido_para_panel(user) if user is not None else None
        if perfil is not None:
            login(request, user)
            return _redirigir_segun_rol(perfil)
        error = 'Usuario o contraseña incorrectos, o esta cuenta no tiene un rol asignado.'

    return render(request, 'jugadores/panel_login.html', {'error': error})


def panel_logout(request):
    logout(request)
    return redirect('panel_login')


@login_required(login_url='panel_login')
def panel_dashboard(request):
    perfil = _perfil_club_admin(request.user)
    if perfil is None:
        messages.error(request, 'Tu usuario no tiene un perfil de administrador de club asignado.')
        return redirect('panel_login')

    equipos = (
        Equipo.objects
        .filter(club=perfil.club, campeonato__cerrado=False)
        .select_related('campeonato', 'campeonato__categoria')
        .prefetch_related('jugadores')
        .annotate(total_jugadores=Count('jugadores'))
        .order_by('campeonato__categoria__orden', 'escuadra')
    )
    return render(request, 'jugadores/panel_dashboard.html', {
        'club': perfil.club, 'equipos': equipos,
    })


@login_required(login_url='panel_login')
def panel_equipo_form(request, equipo_id=None):
    perfil = _perfil_club_admin(request.user)
    if perfil is None:
        messages.error(request, 'Tu usuario no tiene un perfil de administrador de club asignado.')
        return redirect('panel_login')

    instancia = None
    if equipo_id:
        instancia = get_object_or_404(Equipo, pk=equipo_id, club=perfil.club)

    if request.method == 'POST':
        form = EquipoForm(request.POST, instance=instancia, club=perfil.club)
        if form.is_valid():
            form.save()
            messages.success(request, 'Equipo guardado correctamente.')
            return redirect('panel_dashboard')
    else:
        form = EquipoForm(instance=instancia, club=perfil.club)

    return render(request, 'jugadores/panel_equipo_form.html', {
        'form': form, 'club': perfil.club, 'editando': instancia is not None,
        'equipo': instancia,
    })


@login_required(login_url='panel_login')
def panel_equipo_eliminar(request, equipo_id):
    perfil = _perfil_club_admin(request.user)
    if perfil is None:
        messages.error(request, 'Tu usuario no tiene un perfil de administrador de club asignado.')
        return redirect('panel_login')

    equipo = get_object_or_404(Equipo, pk=equipo_id, club=perfil.club)
    if request.method != 'POST':
        return redirect('panel_equipo_editar', equipo_id=equipo.id)

    # Solo se puede borrar un equipo vacío: así nunca se pierden jugadores, partidos ni estadísticas.
    jugadores = equipo.jugadores.count()
    partidos = Partido.objects.filter(Q(equipo_local=equipo) | Q(equipo_visitante=equipo)).count()
    estadisticas = EstadisticaJuego.objects.filter(equipo=equipo).count()
    if jugadores or partidos or estadisticas:
        partes = []
        if jugadores:
            partes.append(f'{jugadores} jugador(es)')
        if partidos:
            partes.append(f'{partidos} partido(s)')
        if estadisticas and not partidos:
            partes.append(f'{estadisticas} registro(s) de estadísticas')
        messages.error(
            request,
            'No se puede eliminar este equipo porque tiene ' + ' y '.join(partes) + '. '
            'Pasa a los jugadores a otro equipo desde su ficha (Editar) y, si hay partidos, '
            'pídele al administrador de liga que los quite. Luego vuelve a intentarlo.',
        )
        return redirect('panel_equipo_editar', equipo_id=equipo.id)

    nombre = str(equipo)
    equipo.delete()
    messages.success(request, f'Equipo "{nombre}" eliminado.')
    return redirect('panel_dashboard')


@login_required(login_url='panel_login')
def panel_jugador_form(request, jugador_id=None):
    perfil = _perfil_club_admin(request.user)
    if perfil is None:
        messages.error(request, 'Tu usuario no tiene un perfil de administrador de club asignado.')
        return redirect('panel_login')

    instancia = None
    if jugador_id:
        instancia = get_object_or_404(Jugador, pk=jugador_id, equipo__club=perfil.club)

    if request.method == 'POST':
        form = JugadorForm(request.POST, request.FILES, instance=instancia, club=perfil.club)
        if form.is_valid():
            form.save()
            messages.success(request, 'Jugador guardado correctamente.')
            return redirect('panel_dashboard')
    else:
        form = JugadorForm(instance=instancia, club=perfil.club)

    return render(request, 'jugadores/panel_jugador_form.html', {
        'form': form, 'club': perfil.club, 'editando': instancia is not None,
        'jugador': instancia,
    })


@login_required(login_url='panel_login')
def panel_jugador_consentimiento_pdf(request, jugador_id):
    perfil = _perfil_club_admin(request.user)
    if perfil is None:
        messages.error(request, 'Tu usuario no tiene un perfil de administrador de club asignado.')
        return redirect('panel_login')

    jugador = get_object_or_404(
        Jugador.objects.select_related('equipo', 'equipo__club', 'equipo__campeonato', 'equipo__campeonato__categoria', 'equipo__campeonato__liga'),
        pk=jugador_id, equipo__club=perfil.club,
    )

    from .consentimiento_pdf import generar_pdf_consentimiento
    buffer = generar_pdf_consentimiento(jugador)
    nombre_archivo = f"consentimiento_{jugador.nombre.replace(' ', '_').lower()}.pdf"
    response = _HttpResponse(buffer.read(), content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="{nombre_archivo}"'
    return response


@login_required(login_url='panel_login')
def panel_videos(request):
    perfil = _perfil_camarografo(request.user)
    if perfil is None:
        messages.error(request, 'Tu usuario no tiene permiso de camarógrafo.')
        return redirect('panel_login')

    juegos_qs = (
        EstadisticaJuego.objects
        .select_related('jugador', 'equipo', 'equipo__club', 'partido', 'partido__equipo_local', 'partido__equipo_visitante')
        .prefetch_related('videos')
        .order_by('-partido__fecha')
    )
    if perfil.club is not None:
        juegos_qs = juegos_qs.filter(jugador__equipo__club=perfil.club)

    return render(request, 'jugadores/panel_videos.html', {
        'club': perfil.club, 'juegos': juegos_qs[:50],
    })


@login_required(login_url='panel_login')
def panel_video_form(request, juego_id):
    perfil = _perfil_camarografo(request.user)
    if perfil is None:
        messages.error(request, 'Tu usuario no tiene permiso de camarógrafo.')
        return redirect('panel_login')

    juego_qs = EstadisticaJuego.objects.select_related('jugador', 'equipo', 'equipo__club', 'partido', 'partido__equipo_local', 'partido__equipo_visitante')
    if perfil.club is not None:
        juego_qs = juego_qs.filter(jugador__equipo__club=perfil.club)
    juego = get_object_or_404(juego_qs, pk=juego_id)

    if request.method == 'POST':
        form = VideoForm(request.POST, request.FILES, juego=juego)
        if form.is_valid():
            form.save()
            messages.success(request, 'Video cargado correctamente.')
            return redirect('panel_video_nuevo', juego_id=juego.id)
    else:
        form = VideoForm(juego=juego)

    return render(request, 'jugadores/panel_video_form.html', {
        'form': form, 'club': perfil.club, 'juego': juego,
        'videos_cargados': juego.videos.all().order_by('-id'),
    })


@login_required(login_url='panel_login')
def panel_video_eliminar(request, video_id):
    perfil = _perfil_camarografo(request.user)
    if perfil is None:
        messages.error(request, 'Tu usuario no tiene permiso de camarógrafo.')
        return redirect('panel_login')

    video_qs = Video.objects.select_related('jugador__equipo__club', 'juego')
    if perfil.club is not None:
        video_qs = video_qs.filter(jugador__equipo__club=perfil.club)
    video = get_object_or_404(video_qs, pk=video_id)
    juego_id = video.juego_id

    if request.method == 'POST':
        # Borra también el archivo físico del storage, no solo el registro.
        if video.archivo:
            video.archivo.delete(save=False)
        video.delete()
        messages.success(request, 'Video eliminado.')

    if juego_id:
        return redirect('panel_video_nuevo', juego_id=juego_id)
    return redirect('panel_videos')


# ============================================================
# Vista temporal de diagnóstico — quitar cuando ya no se necesite
# ============================================================
from django.conf import settings as _settings
from django.contrib.auth.models import User as _User
from django.http import HttpResponse as _HttpResponse


def debug_conexion(request):
    if not request.user.is_authenticated or not request.user.is_superuser:
        return _HttpResponse(
            "No autorizado. Inicia sesión en /admin/ con un superusuario primero, "
            "y vuelve a esta misma URL en la misma pestaña.",
            status=403,
        )

    db = _settings.DATABASES['default']
    lineas = [
        "=== Conexión real que está usando la aplicación ahora mismo ===",
        f"ENGINE: {db.get('ENGINE')}",
        f"HOST: {db.get('HOST')}",
        f"PORT: {db.get('PORT')}",
        f"NAME (base de datos): {db.get('NAME')}",
        f"USER: {db.get('USER')}",
        "",
        "=== Lo que hay realmente en esa base ahora mismo ===",
        f"Jugadores: {Jugador.objects.count()}",
        f"Usuarios (auth_user): {_User.objects.count()}",
        f"Equipos: {Equipo.objects.count()}",
    ]
    return _HttpResponse("<pre>" + "\n".join(lineas) + "</pre>")


# ============================================================
# Panel del administrador de liga
# ============================================================
from .forms import CampeonatoForm, EstadisticaJuegoForm, PartidoForm, PosicionForm
from .models import Partido, Posicion
from .temporadas import cerrar_temporada, completar_categorias, siguiente_temporada


@login_required(login_url='panel_login')
def panel_liga_dashboard(request):
    perfil = _perfil_admin_liga(request.user)
    if perfil is None:
        messages.error(request, 'Tu usuario no tiene permiso de administrador de liga.')
        return redirect('panel_login')

    context = {
        'total_partidos': Partido.objects.count(),
        'total_jugadores': Jugador.objects.count(),
        'total_equipos': Equipo.objects.count(),
        'proximos_partidos': Partido.objects.select_related(
            'equipo_local', 'equipo_visitante', 'equipo_local__club', 'equipo_visitante__club',
        ).order_by('-fecha')[:5],
    }
    return render(request, 'jugadores/panel_liga_dashboard.html', context)


@login_required(login_url='panel_login')
def panel_liga_temporadas(request):
    perfil = _perfil_admin_liga(request.user)
    if perfil is None:
        messages.error(request, 'Tu usuario no tiene permiso de administrador de liga.')
        return redirect('panel_login')

    campeonatos = (
        Campeonato.objects
        .select_related('categoria', 'liga')
        .annotate(total_equipos=Count('equipos', distinct=True))
        .order_by('-temporada', 'categoria__orden')
    )
    agrupados = {}
    for camp in campeonatos:
        agrupados.setdefault(camp.temporada, []).append(camp)

    temporadas = []
    for temporada, camps in agrupados.items():
        presentes = {camp.categoria_id for camp in camps}
        abierta = any(not camp.cerrado for camp in camps)
        temporadas.append({
            'temporada': temporada,
            'campeonatos': camps,
            'abierta': abierta,
            'siguiente': siguiente_temporada(temporada),
            'faltan': Categoria.objects.exclude(id__in=presentes).count() if abierta else 0,
            'total_equipos': sum(camp.total_equipos for camp in camps),
        })

    return render(request, 'jugadores/panel_liga_temporadas.html', {
        'temporadas': temporadas, 'form': CampeonatoForm(),
    })


@login_required(login_url='panel_login')
def panel_liga_campeonato_crear(request):
    perfil = _perfil_admin_liga(request.user)
    if perfil is None:
        messages.error(request, 'Tu usuario no tiene permiso de administrador de liga.')
        return redirect('panel_login')
    if request.method != 'POST':
        return redirect('panel_liga_temporadas')

    form = CampeonatoForm(request.POST)
    if form.is_valid():
        datos = form.cleaned_data
        existe = Campeonato.objects.filter(
            liga=datos['liga'], categoria=datos['categoria'], temporada=datos['temporada'].strip(),
        ).exists()
        if existe:
            messages.error(request, 'Ya existe un campeonato de esa categoría en esa temporada.')
        else:
            camp = form.save(commit=False)
            camp.temporada = camp.temporada.strip()
            camp.save()
            messages.success(request, 'Campeonato creado. Ya se pueden crear equipos en esa categoría.')
    else:
        messages.error(request, 'Revisa los datos del campeonato: faltan campos o son inválidos.')
    return redirect('panel_liga_temporadas')


@login_required(login_url='panel_login')
def panel_liga_campeonatos_completar(request):
    perfil = _perfil_admin_liga(request.user)
    if perfil is None:
        messages.error(request, 'Tu usuario no tiene permiso de administrador de liga.')
        return redirect('panel_login')
    if request.method == 'POST':
        creados = completar_categorias(request.POST.get('temporada', ''))
        if creados:
            messages.success(request, f'Se crearon {creados} campeonato(s) para las categorías que faltaban.')
        else:
            messages.info(request, 'Todas las categorías ya tenían campeonato en esa temporada.')
    return redirect('panel_liga_temporadas')


@login_required(login_url='panel_login')
def panel_liga_temporada_cerrar(request):
    perfil = _perfil_admin_liga(request.user)
    if perfil is None:
        messages.error(request, 'Tu usuario no tiene permiso de administrador de liga.')
        return redirect('panel_login')
    if request.method != 'POST':
        return redirect('panel_liga_temporadas')

    temporada = request.POST.get('temporada', '').strip()
    nueva = request.POST.get('nueva_temporada', '').strip()
    pasar = request.POST.get('pasar_equipos') == 'on'

    if not nueva or nueva == temporada:
        messages.error(request, 'Escribe el nombre de la nueva temporada (distinto al de la que se cierra).')
    elif Campeonato.objects.filter(temporada=nueva, cerrado=True).exists():
        messages.error(request, f'La temporada {nueva} ya está cerrada; elige otro nombre para la nueva.')
    elif not Campeonato.objects.filter(temporada=temporada, cerrado=False).exists():
        messages.error(request, 'Esa temporada no tiene campeonatos abiertos para cerrar.')
    else:
        r = cerrar_temporada(temporada, nueva, pasar_equipos=pasar)
        texto = (f'Temporada {temporada} cerrada ({r["campeonatos_cerrados"]} campeonato(s) quedaron como histórico). '
                 f'Temporada {nueva} lista: {r["campeonatos_nuevos"]} campeonato(s) nuevo(s)')
        if pasar:
            texto += f', {r["equipos_nuevos"]} equipo(s) copiado(s) y {r["jugadores_movidos"]} jugador(es) pasados al equipo nuevo'
        messages.success(request, texto + '.')
    return redirect('panel_liga_temporadas')


@login_required(login_url='panel_login')
def panel_liga_calendario(request):
    perfil = _perfil_admin_liga(request.user)
    if perfil is None:
        messages.error(request, 'Tu usuario no tiene permiso de administrador de liga.')
        return redirect('panel_login')

    if request.method == 'POST':
        form = PartidoForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Partido agregado al calendario.')
            return redirect('panel_liga_calendario')
    else:
        form = PartidoForm()

    partidos = Partido.objects.select_related(
        'equipo_local', 'equipo_visitante', 'equipo_local__club', 'equipo_visitante__club',
        'campeonato', 'campeonato__categoria',
    ).order_by('-fecha')[:50]

    return render(request, 'jugadores/panel_liga_calendario.html', {'form': form, 'partidos': partidos})


@login_required(login_url='panel_login')
def panel_liga_partido_detalle(request, partido_id):
    perfil = _perfil_admin_liga(request.user)
    if perfil is None:
        messages.error(request, 'Tu usuario no tiene permiso de administrador de liga.')
        return redirect('panel_login')

    partido = get_object_or_404(
        Partido.objects.select_related('equipo_local', 'equipo_visitante', 'campeonato'),
        pk=partido_id,
    )
    jugadores_local = partido.equipo_local.jugadores.all().order_by('nombre')
    jugadores_visitante = partido.equipo_visitante.jugadores.all().order_by('nombre')

    con_stats_ids = set(
        EstadisticaJuego.objects.filter(partido=partido).values_list('jugador_id', flat=True)
    )

    return render(request, 'jugadores/panel_liga_partido_detalle.html', {
        'partido': partido,
        'jugadores_local': jugadores_local,
        'jugadores_visitante': jugadores_visitante,
        'con_stats_ids': con_stats_ids,
    })


@login_required(login_url='panel_login')
def panel_liga_stats_form(request, partido_id, jugador_id):
    perfil = _perfil_admin_liga(request.user)
    if perfil is None:
        messages.error(request, 'Tu usuario no tiene permiso de administrador de liga.')
        return redirect('panel_login')

    partido = get_object_or_404(Partido, pk=partido_id)
    jugador = get_object_or_404(Jugador, pk=jugador_id)
    instancia = EstadisticaJuego.objects.filter(partido=partido, jugador=jugador).first()

    if request.method == 'POST':
        form = EstadisticaJuegoForm(request.POST, instance=instancia, jugador=jugador, partido=partido)
        if form.is_valid():
            form.save()
            messages.success(request, f'Estadísticas de {jugador.nombre} guardadas.')
            return redirect('panel_liga_partido_detalle', partido_id=partido.id)
    else:
        form = EstadisticaJuegoForm(instance=instancia, jugador=jugador, partido=partido)

    return render(request, 'jugadores/panel_liga_stats_form.html', {
        'form': form, 'partido': partido, 'jugador': jugador,
    })


@login_required(login_url='panel_login')
def panel_liga_partido_eliminar(request, partido_id):
    perfil = _perfil_admin_liga(request.user)
    if perfil is None:
        messages.error(request, 'Tu usuario no tiene permiso de administrador de liga.')
        return redirect('panel_login')

    partido = get_object_or_404(Partido, pk=partido_id)
    if request.method == 'POST':
        partido.delete()
        messages.success(request, 'Partido eliminado, junto con sus estadísticas.')
        return redirect('panel_liga_calendario')
    return redirect('panel_liga_partido_detalle', partido_id=partido.id)


@login_required(login_url='panel_login')
def panel_liga_posicion_eliminar(request, posicion_id):
    perfil = _perfil_admin_liga(request.user)
    if perfil is None:
        messages.error(request, 'Tu usuario no tiene permiso de administrador de liga.')
        return redirect('panel_login')

    posicion = get_object_or_404(Posicion, pk=posicion_id)
    if request.method == 'POST':
        posicion.delete()
        messages.success(request, 'Registro eliminado.')
    return redirect('panel_liga_equipos')


@login_required(login_url='panel_login')
def panel_liga_equipos(request):
    perfil = _perfil_admin_liga(request.user)
    if perfil is None:
        messages.error(request, 'Tu usuario no tiene permiso de administrador de liga.')
        return redirect('panel_login')

    if request.method == 'POST':
        form = PosicionForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Estadísticas de equipo guardadas.')
            return redirect('panel_liga_equipos')
    else:
        form = PosicionForm()

    posiciones = Posicion.objects.select_related(
        'equipo', 'equipo__club', 'campeonato', 'campeonato__categoria',
    ).order_by('campeonato__categoria__orden', '-puntos')[:100]

    return render(request, 'jugadores/panel_liga_equipos.html', {'form': form, 'posiciones': posiciones})
