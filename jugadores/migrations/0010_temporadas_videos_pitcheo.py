from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('jugadores', '0009_jugador_foto'),
    ]

    operations = [
        migrations.AddField(
            model_name='categoria',
            name='distancia_lanzador_pies',
            field=models.DecimalField(
                blank=True, decimal_places=1, max_digits=4, null=True,
                help_text='Ej: 46 (Pequeñas Ligas) o 60.5 (Grandes Ligas). Se usa para calcular el equivalente MLB de las velocidades.',
                verbose_name='Distancia lanzador–home (pies)',
            ),
        ),
        migrations.AddField(
            model_name='campeonato',
            name='cerrado',
            field=models.BooleanField(
                default=False,
                help_text='Un campeonato cerrado queda como histórico: ya no admite equipos ni partidos nuevos.',
            ),
        ),
        migrations.AddField(
            model_name='campeonato',
            name='fecha_cierre',
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='video',
            name='zona_bateo',
            field=models.CharField(
                blank=True, max_length=10,
                choices=[
                    ('izq', 'Jardín izquierdo'), ('izq_cen', 'Izquierda-centro'), ('cen', 'Jardín central'),
                    ('der_cen', 'Centro-derecha'), ('der', 'Jardín derecho'),
                ],
                help_text='Solo para tomas de bateo: zona del campo hacia donde se bateó.',
                verbose_name='Hacia dónde fue la pelota',
            ),
        ),
        migrations.AddField(
            model_name='video',
            name='velocidad_salida_mph',
            field=models.DecimalField(
                blank=True, decimal_places=1, max_digits=4, null=True,
                help_text='Solo para tomas de bateo, si se midió con radar.',
                verbose_name='Velocidad de salida del batazo (mph)',
            ),
        ),
        migrations.AddField(
            model_name='video',
            name='velocidad_lanzamiento_mph',
            field=models.DecimalField(
                blank=True, decimal_places=1, max_digits=4, null=True,
                help_text='En tomas de lanzamiento: la velocidad del pitcher. En bateo: la del lanzamiento que recibió.',
                verbose_name='Velocidad del lanzamiento (mph)',
            ),
        ),
        migrations.AddField(
            model_name='estadisticajuego',
            name='strikes_lanzados',
            field=models.PositiveIntegerField(
                default=0, help_text='Total de lanzamientos que fueron strike en este juego.',
                verbose_name='Strikes lanzados',
            ),
        ),
        migrations.AddField(
            model_name='estadisticajuego',
            name='bolas_lanzadas',
            field=models.PositiveIntegerField(
                default=0, help_text='Total de lanzamientos que fueron bola en este juego.',
                verbose_name='Bolas lanzadas',
            ),
        ),
    ]
