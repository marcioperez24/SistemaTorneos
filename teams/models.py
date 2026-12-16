import uuid
from django.db import models
from django.conf import settings
from django.utils import timezone

class Categoria(models.Model):
    organizacion = models.ForeignKey('users.Organizacion', on_delete=models.CASCADE, verbose_name="Organización")
    nombre = models.CharField(max_length=50, unique=True, verbose_name="Nombre de la Categoría")
    anio_nacimiento_min = models.IntegerField(null=True, blank=True, verbose_name="Año de Nacimiento Mínimo (Opcional)")
    edad_maxima = models.IntegerField(null=True, blank=True, verbose_name="Edad Máxima (Opcional)")

    class Meta:
        verbose_name = "Categoría"
        verbose_name_plural = "Categorías"

    def __str__(self):
        return self.nombre


class Academia(models.Model):
    organizacion = models.ForeignKey('users.Organizacion', on_delete=models.CASCADE, related_name='academias', verbose_name="Organización")
    nombre = models.CharField(max_length=100, verbose_name="Nombre de la Academia / Club")
    logo = models.ImageField(upload_to='logos_academias/', null=True, blank=True, verbose_name="Escudo / Logo")
    dirigente = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='academias_dirigidas',
        verbose_name="Coordinador / Dirigente Principal"
    )
    telefono = models.CharField(max_length=20, blank=True, null=True, verbose_name="Teléfono de Contacto")
    fecha_creacion = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Academia / Club"
        verbose_name_plural = "Academias / Clubes"
        unique_together = ('organizacion', 'nombre')
        ordering = ['nombre']

    def __str__(self):
        return self.nombre


class Equipo(models.Model):
    organizacion = models.ForeignKey('users.Organizacion', on_delete=models.CASCADE, verbose_name="Organización")
    academia = models.ForeignKey(
        Academia,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='equipos',
        verbose_name="Academia / Club Padre"
    )
    nombre = models.CharField(max_length=100, verbose_name="Nombre del Equipo")
    logo = models.ImageField(upload_to='logos_equipos/', null=True, blank=True, verbose_name="Escudo/Logo")
    categoria = models.ForeignKey(Categoria, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="Categoría Principal (Opcional)")
    categorias = models.ManyToManyField(Categoria, blank=True, related_name='equipos', verbose_name="Categorías en las que participa")
    entrenador = models.CharField(max_length=100, blank=True, null=True, verbose_name="Entrenador / DT")
    telefono_entrenador = models.CharField(max_length=20, blank=True, null=True, verbose_name="Teléfono del Entrenador")
    alineacion = models.JSONField(default=dict, blank=True, null=True, verbose_name="Alineación Táctica")
    dirigente = models.ForeignKey(
        settings.AUTH_USER_MODEL, 
        on_delete=models.CASCADE, 
        related_name='equipos_dirigidos',
        verbose_name="Dirigente / Representante"
    )
    max_jugadores = models.IntegerField(default=25, verbose_name="Máximo de Jugadores")
    fecha_creacion = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Equipo"
        verbose_name_plural = "Equipos"
        unique_together = ('organizacion', 'nombre', 'categoria')

    def __str__(self):
        return f"{self.nombre} ({self.get_categoria_display()})"

    def get_categoria_display(self):
        cats = list(self.categorias.all())
        if cats:
            return ", ".join([c.nombre for c in cats])
        elif self.categoria:
            return self.categoria.nombre
        return "Todas las Categorías"

    def pertenece_a_categoria(self, cat):
        if not cat:
            return True
        if not self.categorias.exists() and not self.categoria:
            return True
        return self.categorias.filter(id=cat.id).exists() or self.categoria == cat

    def get_dt(self):
        if not hasattr(self, '_cached_dt'):
            dt = self.cuerpo_tecnico.filter(estado_validacion='aprobado').first()
            if not dt:
                dt = self.cuerpo_tecnico.first()
            self._cached_dt = dt
        return self._cached_dt

    def get_dt_name(self):
        dt = self.get_dt()
        if dt:
            return dt.user.get_full_name() or dt.user.username
        return self.entrenador or "Sin Entrenador"

    def get_dt_telefono(self):
        dt = self.get_dt()
        if dt:
            return dt.user.telefono or ""
        return self.telefono_entrenador or ""

    def save(self, *args, **kwargs):
        if self.logo and hasattr(self.logo, 'file') and hasattr(self.logo.file, 'content_type'):
            from .utils import optimizar_imagen
            optimizar_imagen(self.logo, max_dimension=600, quality=85)
        super().save(*args, **kwargs)


class InvitacionEquipo(models.Model):
    TIPO_CHOICES = (
        ('jugador', 'Jugador'),
        ('dt', 'Director Técnico / Staff'),
    )
    equipo = models.ForeignKey(Equipo, on_delete=models.CASCADE, related_name='invitaciones', null=True, blank=True)
    academia = models.ForeignKey(Academia, on_delete=models.CASCADE, related_name='invitaciones', null=True, blank=True, verbose_name="Academia (Enlace Único Multi-Categoría)")
    campeonato = models.ForeignKey('matches.Campeonato', on_delete=models.CASCADE, related_name='invitaciones', null=True, blank=True, verbose_name="Campeonato Multi-Categoría")
    organizacion = models.ForeignKey('users.Organizacion', on_delete=models.CASCADE, verbose_name="Organización")
    torneo = models.ForeignKey('matches.Torneo', on_delete=models.CASCADE, related_name='invitaciones', null=True, blank=True)
    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    tipo = models.CharField(max_length=20, choices=TIPO_CHOICES, default='jugador', verbose_name="Tipo de Invitado")
    creado_en = models.DateTimeField(auto_now_add=True)
    expira_en = models.DateTimeField()
    activo = models.BooleanField(default=True)

    class Meta:
        verbose_name = "Invitación de Equipo"
        verbose_name_plural = "Invitaciones de Equipos"

    def esta_valida(self):
        return self.activo and timezone.now() < self.expira_en

    def __str__(self):
        status = "Activa" if self.esta_valida() else "Expirada/Inactiva"
        target_name = self.academia.nombre if self.academia else (self.equipo.nombre if self.equipo else "Sin Equipo")
        return f"Invitación ({self.get_tipo_display()}) para {target_name} ({status})"


class FichaJugador(models.Model):
    ESTADOS_VALIDACION = (
        ('pendiente', 'Pendiente de Validación'),
        ('aprobado', 'Aprobado (Habilitado)'),
        ('rechazado', 'Rechazado'),
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, 
        on_delete=models.CASCADE, 
        related_name='fichas_jugador',
        verbose_name="Usuario Jugador"
    )
    organizacion = models.ForeignKey('users.Organizacion', on_delete=models.CASCADE, verbose_name="Organización")
    equipo = models.ForeignKey(
        Equipo, 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True, 
        related_name='jugadores',
        verbose_name="Equipo"
    )
    torneo = models.ForeignKey(
        'matches.Torneo',
        on_delete=models.CASCADE,
        related_name='fichas_jugadores',
        verbose_name="Torneo / Liga",
        null=True, 
        blank=True
    )
    
    # Documentos
    foto = models.ImageField(upload_to='jugadores/selfies/', null=True, blank=True, verbose_name="Foto / Selfie Carnet")
    cedula_frontal = models.ImageField(upload_to='jugadores/cedulas/', null=True, blank=True, verbose_name="Cédula Frontal")
    cedula_posterior = models.ImageField(upload_to='jugadores/cedulas/', null=True, blank=True, verbose_name="Cédula Posterior")
    nro_cedula = models.CharField(max_length=20, blank=True, null=True, verbose_name="Número de Cédula")
    fecha_nacimiento = models.DateField(blank=True, null=True, verbose_name="Fecha de Nacimiento")
    numero_camiseta = models.IntegerField(blank=True, null=True, verbose_name="Número de Camiseta")
    
    # Validación (Secretaría / Tinder-like validation)
    estado_validacion = models.CharField(
        max_length=20, 
        choices=ESTADOS_VALIDACION, 
        default='pendiente',
        verbose_name="Estado de Carnet"
    )
    motivo_rechazo = models.TextField(blank=True, null=True, verbose_name="Motivo de Rechazo")
    fecha_aprobacion = models.DateTimeField(blank=True, null=True, verbose_name="Fecha de Aprobación")
    partidos_suspension = models.IntegerField(default=0, verbose_name="Partidos de Suspensión Pendientes")
    aprobado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, 
        on_delete=models.SET_NULL, 
        blank=True, 
        null=True, 
        related_name='fichas_aprobadas', 
        verbose_name="Aprobado Por"
    )
    
    # Datos Médicos / Emergencia
    es_lesionado = models.BooleanField(default=False, verbose_name="¿Está Lesionado?")
    tipo_sangre = models.CharField(max_length=10, blank=True, null=True, verbose_name="Tipo de Sangre")
    contacto_emergencia = models.CharField(max_length=100, blank=True, null=True, verbose_name="Contacto de Emergencia")
    telefono_emergencia = models.CharField(max_length=20, blank=True, null=True, verbose_name="Teléfono de Emergencia")
    
    # Firma / Aceptación
    firma_digital = models.BooleanField(default=False, verbose_name="Aceptación de Responsabilidad y Salud")
    firma_imagen = models.TextField(blank=True, null=True, verbose_name="Firma Dibujada (Base64)")
    fecha_firma = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Ficha de Jugador"
        verbose_name_plural = "Fichas de Jugadores"
        unique_together = ('organizacion', 'user', 'torneo')

    def __str__(self):
        equipo_str = self.equipo.nombre if self.equipo else "Sin Equipo"
        return f"{self.user.get_full_name() or self.user.username} - {equipo_str} ({self.get_estado_validacion_display()})"

    def save(self, *args, **kwargs):
        from .utils import optimizar_imagen, normalizar_firma_base64
        if self.firma_imagen:
            self.firma_imagen = normalizar_firma_base64(self.firma_imagen)
            self.firma_digital = True
        for field_name in ['foto', 'cedula_frontal', 'cedula_posterior']:
            field = getattr(self, field_name, None)
            if field and hasattr(field, 'file') and hasattr(field.file, 'content_type'):
                optimizar_imagen(field, max_dimension=1280, quality=80)
        super().save(*args, **kwargs)


class FichaDT(models.Model):
    ESTADOS_VALIDACION = (
        ('pendiente', 'Pendiente de Validación'),
        ('aprobado', 'Aprobado (Habilitado)'),
        ('rechazado', 'Rechazado'),
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, 
        on_delete=models.CASCADE, 
        related_name='fichas_dt',
        verbose_name="Usuario DT"
    )
    organizacion = models.ForeignKey('users.Organizacion', on_delete=models.CASCADE, verbose_name="Organización")
    equipo = models.ForeignKey(
        Equipo, 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True, 
        related_name='cuerpo_tecnico',
        verbose_name="Equipo"
    )
    torneo = models.ForeignKey(
        'matches.Torneo',
        on_delete=models.CASCADE,
        related_name='fichas_dts',
        verbose_name="Torneo / Liga",
        null=True, 
        blank=True
    )
    
    # Documentos e Identificación
    foto = models.ImageField(upload_to='dt/selfies/', null=True, blank=True, verbose_name="Foto / Selfie Carnet")
    cedula_frontal = models.ImageField(upload_to='dt/cedulas/', null=True, blank=True, verbose_name="Cédula Frontal")
    cedula_posterior = models.ImageField(upload_to='dt/cedulas/', null=True, blank=True, verbose_name="Cédula Posterior")
    nro_cedula = models.CharField(max_length=20, blank=True, null=True, verbose_name="Número de Cédula")
    
    # Validación (Secretaría)
    estado_validacion = models.CharField(
        max_length=20, 
        choices=ESTADOS_VALIDACION, 
        default='pendiente',
        verbose_name="Estado de Carnet"
    )
    motivo_rechazo = models.TextField(blank=True, null=True, verbose_name="Motivo de Rechazo")
    fecha_aprobacion = models.DateTimeField(blank=True, null=True, verbose_name="Fecha de Aprobación")
    aprobado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, 
        on_delete=models.SET_NULL, 
        blank=True, 
        null=True, 
        related_name='dts_aprobados', 
        verbose_name="Aprobado Por"
    )
    
    # Datos Médicos / Emergencia
    tipo_sangre = models.CharField(max_length=10, blank=True, null=True, verbose_name="Tipo de Sangre")
    contacto_emergencia = models.CharField(max_length=100, blank=True, null=True, verbose_name="Contacto de Emergencia")
    telefono_emergencia = models.CharField(max_length=20, blank=True, null=True, verbose_name="Teléfono de Emergencia")
    
    # Firma / Aceptación
    firma_digital = models.BooleanField(default=False, verbose_name="Aceptación de Responsabilidad y Salud")
    firma_imagen = models.TextField(blank=True, null=True, verbose_name="Firma Dibujada (Base64)")
    fecha_firma = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Ficha de Director Técnico"
        verbose_name_plural = "Fichas de Directores Técnicos"
        unique_together = ('organizacion', 'user', 'torneo')

    def __str__(self):
        equipo_str = self.equipo.nombre if self.equipo else "Sin Equipo"
        return f"{self.user.get_full_name() or self.user.username} - {equipo_str} ({self.get_estado_validacion_display()})"

    def save(self, *args, **kwargs):
        from .utils import optimizar_imagen, normalizar_firma_base64
        if self.firma_imagen:
            self.firma_imagen = normalizar_firma_base64(self.firma_imagen)
            self.firma_digital = True
        for field_name in ['foto', 'cedula_frontal', 'cedula_posterior']:
            field = getattr(self, field_name, None)
            if field and hasattr(field, 'file') and hasattr(field.file, 'content_type'):
                optimizar_imagen(field, max_dimension=1280, quality=80)
        super().save(*args, **kwargs)
