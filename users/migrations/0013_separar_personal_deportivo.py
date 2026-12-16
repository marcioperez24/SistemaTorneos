from django.db import migrations


def separar_personal_deportivo(apps, schema_editor):
    CustomUser = apps.get_model('users', 'CustomUser')
    CustomUser.objects.filter(
        role__in=['jugador', 'dt', 'vocal', 'arbitro'],
        is_superuser=False,
        is_staff=False,
    ).update(es_usuario_sistema=False)


def revertir_separacion(apps, schema_editor):
    CustomUser = apps.get_model('users', 'CustomUser')
    CustomUser.objects.filter(
        role__in=['jugador', 'dt', 'vocal', 'arbitro']
    ).update(es_usuario_sistema=True)


class Migration(migrations.Migration):

    dependencies = [
        ('users', '0012_customuser_acceso_pin_activo_and_more'),
    ]

    operations = [
        migrations.RunPython(separar_personal_deportivo, revertir_separacion),
    ]
