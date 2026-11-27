from django.db import migrations, models
import django.db.models.deletion


def reconstruir_plantillas(apps, schema_editor):
    """Para la última temporada ya cerrada de cada categoría: los jugadores que hoy están en el
    equipo equivalente de la temporada abierta (mismo club, escuadra y categoría) son los que
    estaban en el equipo cerrado, porque el cierre los movió automáticamente."""
    Equipo = apps.get_model('jugadores', 'Equipo')
    Jugador = apps.get_model('jugadores', 'Jugador')
    Plantilla = apps.get_model('jugadores', 'Plantilla')

    ultima = {}
    for e in Equipo.objects.filter(campeonato__cerrado=True).select_related('campeonato'):
        cat = e.campeonato.categoria_id
        if cat not in ultima or e.campeonato.temporada > ultima[cat]:
            ultima[cat] = e.campeonato.temporada

    for viejo in Equipo.objects.filter(campeonato__cerrado=True).select_related('campeonato'):
        if viejo.campeonato.temporada != ultima.get(viejo.campeonato.categoria_id):
            continue
        if Plantilla.objects.filter(equipo=viejo).exists():
            continue
        nuevo = Equipo.objects.filter(
            club_id=viejo.club_id, escuadra=viejo.escuadra,
            campeonato__categoria_id=viejo.campeonato.categoria_id, campeonato__cerrado=False,
        ).first()
        if nuevo is None:
            continue
        for j in Jugador.objects.filter(equipo=nuevo):
            Plantilla.objects.get_or_create(jugador=j, equipo=viejo)


class Migration(migrations.Migration):

    dependencies = [
        ('jugadores', '0010_temporadas_videos_pitcheo'),
    ]

    operations = [
        migrations.CreateModel(
            name='Plantilla',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('equipo', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='plantilla_historica', to='jugadores.equipo')),
                ('jugador', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='plantillas', to='jugadores.jugador')),
            ],
            options={
                'verbose_name': 'Plantilla histórica',
                'verbose_name_plural': 'Plantillas históricas',
                'unique_together': {('jugador', 'equipo')},
            },
        ),
        migrations.RunPython(reconstruir_plantillas, migrations.RunPython.noop),
    ]
