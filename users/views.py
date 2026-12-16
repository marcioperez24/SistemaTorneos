from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.contrib.auth import get_user_model
from .models import RolePermission

User = get_user_model()

@login_required
def gestion_usuarios(request):
    if not request.user.has_module_access('usuarios'):
        messages.error(request, "No tienes permisos para acceder a la gestión de usuarios.")
        return redirect('club_portal')

    base_qs = User.objects.filter(organizaciones__organizacion=request.organizacion).distinct()

    # Separar estrictamente Usuarios del Sistema (administrativos) vs. Personal Deportivo (acceso limitado por PIN)
    roles_no_sistema = ('jugador', 'dt', 'vocal', 'arbitro')
    usuarios_staff = list(
        base_qs.filter(es_usuario_sistema=True).exclude(role__in=roles_no_sistema).order_by('-id')
    )
    personal_deportivo = list(
        base_qs.filter(es_usuario_sistema=False)
        .prefetch_related('fichas_jugador__equipo', 'fichas_dt__equipo')
        .order_by('-acceso_pin_activo', 'role', '-id')
    )
    todos_los_usuarios = usuarios_staff

    # Roles disponibles para crear usuarios del sistema (excluimos jugadores, DTs, vocales y árbitros)
    role_choices_crear = [c for c in User.ROLE_CHOICES if c[0] not in roles_no_sistema]
    role_choices = User.ROLE_CHOICES
    
    modules = [
        ('partidos', '⚽ Partidos y Resultados'),
        ('equipos', '🛡️ Portal del Club'),
        ('vocalia', '📝 Vocalía de Campo'),
        ('secretaria', '📋 Secretaría (Validación)'),
        ('arbitros', '🟨 Árbitros'),
        ('vocales', '📋 Vocales'),
        ('torneos', '🏆 Torneos/Ligas'),
        ('categorias', '🏷️ Categorías'),
        ('tesoreria', '💳 Tesorería y Caja chica'),
        ('usuarios', '👥 Usuarios'),
    ]
    
    permisos_roles = {}
    for r_code, r_name in role_choices:
        permisos_roles[r_code] = {}
        for m_code, m_name in modules:
            perm = RolePermission.objects.filter(role=r_code, module=m_code).first()
            if perm:
                permisos_roles[r_code][m_code] = perm.allowed
            else:
                defaults = {
                    'partidos': ['superadmin', 'comision', 'vocal'],
                    'equipos': ['dirigente'],
                    'vocalia': ['vocal'],
                    'secretaria': ['comision'],
                    'arbitros': ['comision'],
                    'vocales': ['comision'],
                    'torneos': ['comision'],
                    'categorias': ['comision'],
                    'tesoreria': ['tesorero', 'tesoreria'],
                    'usuarios': [],
                }
                permisos_roles[r_code][m_code] = r_code in defaults.get(m_code, [])

    context = {
        'usuarios_staff': usuarios_staff,
        'personal_deportivo': personal_deportivo,
        'usuarios_jugadores': personal_deportivo,
        'todos_los_usuarios': todos_los_usuarios,
        'total_staff': len(usuarios_staff),
        'total_personal': len(personal_deportivo),
        'total_pines_activos': sum(1 for p in personal_deportivo if p.acceso_pin_activo),
        'total_jugadores': len(personal_deportivo),
        'total_todos': len(todos_los_usuarios),
        'role_choices': role_choices,
        'role_choices_crear': role_choices_crear,
        'modules': modules,
        'permisos_roles': permisos_roles,
    }
    return render(request, 'users/gestion_usuarios.html', context)


@login_required
def generar_pin_personal(request, user_id):
    if not request.user.has_module_access('usuarios'):
        messages.error(request, "No tienes permisos para administrar PINs de acceso.")
        return redirect('club_portal')

    if request.method == 'POST':
        persona = get_object_or_404(User, id=user_id, organizaciones__organizacion=request.organizacion)
        pin = persona.generar_pin_acceso(activar=True)
        nombre = persona.get_full_name() or persona.username
        messages.success(
            request,
            f"PIN de acceso limitado generado para {nombre} ({persona.get_role_display()}): {pin}"
        )
    next_url = request.POST.get('next')
    if next_url:
        return redirect(next_url)
    return redirect('gestion_usuarios')


@login_required
def revocar_pin_personal(request, user_id):
    if not request.user.has_module_access('usuarios'):
        messages.error(request, "No tienes permisos para administrar PINs de acceso.")
        return redirect('club_portal')

    if request.method == 'POST':
        persona = get_object_or_404(User, id=user_id, organizaciones__organizacion=request.organizacion)
        persona.revocar_pin_acceso()
        nombre = persona.get_full_name() or persona.username
        messages.info(request, f"Acceso por PIN revocado para {nombre}.")
    next_url = request.POST.get('next')
    if next_url:
        return redirect(next_url)
    return redirect('gestion_usuarios')

@login_required
def crear_usuario(request):
    if not request.user.has_module_access('usuarios'):
        return redirect('club_portal')
        
    if request.method == 'POST':
        username = request.POST.get('username')
        first_name = request.POST.get('first_name')
        last_name = request.POST.get('last_name')
        email = request.POST.get('email')
        telefono = request.POST.get('telefono')
        role = request.POST.get('role')
        password = request.POST.get('password')
        
        if User.objects.filter(username=username).exists():
            messages.error(request, f"El nombre de usuario '{username}' ya existe.")
            return redirect('gestion_usuarios')
            
        if not role:
            messages.error(request, "Debes seleccionar un rol para el usuario.")
            return redirect('gestion_usuarios')

        user = User.objects.create_user(
            username=username,
            first_name=first_name,
            last_name=last_name,
            email=email or '',
            password=password,
            role=role,
            telefono=telefono,
            es_usuario_sistema=True
        )
        
        from .models import UsuarioOrganizacion
        UsuarioOrganizacion.objects.create(
            usuario=user,
            organizacion=request.organizacion,
            rol=role
        )
        
        messages.success(request, f"Usuario '{user.username}' creado con éxito.")
    return redirect('gestion_usuarios')

@login_required
def editar_usuario(request, user_id):
    if not request.user.has_module_access('usuarios'):
        return redirect('club_portal')
        
    user = get_object_or_404(User, id=user_id)
    if request.method == 'POST':
        new_role = request.POST.get('role')
        user.first_name = request.POST.get('first_name')
        user.last_name = request.POST.get('last_name')
        user.email = request.POST.get('email') or ''
        user.telefono = request.POST.get('telefono')
        if new_role:
            user.role = new_role
        
        password = request.POST.get('password')
        if password and password.strip() != "":
            user.set_password(password)
            
        user.save()

        # Sincronizar también el rol dentro de la organización actual
        if new_role and getattr(request, 'organizacion', None):
            from .models import UsuarioOrganizacion
            UsuarioOrganizacion.objects.update_or_create(
                usuario=user,
                organizacion=request.organizacion,
                defaults={'rol': new_role, 'activo': True}
            )

        messages.success(request, f"Usuario '{user.username}' actualizado con rol '{user.get_role_display()}'.")
    return redirect('gestion_usuarios')

@login_required
def eliminar_usuario(request, user_id):
    if not request.user.has_module_access('usuarios'):
        return redirect('club_portal')
        
    user = get_object_or_404(User, id=user_id)
    if user == request.user:
        messages.error(request, "No puedes eliminarte a ti mismo.")
    else:
        username = user.username
        user.delete()
        messages.warning(request, f"Usuario '{username}' eliminado permanentemente.")
    return redirect('gestion_usuarios')

@login_required
def guardar_permisos(request):
    if not request.user.has_module_access('usuarios'):
        return redirect('club_portal')
        
    if request.method == 'POST':
        role_choices = User.ROLE_CHOICES
        modules = ['partidos', 'equipos', 'vocalia', 'secretaria', 'arbitros', 'vocales', 'torneos', 'categorias', 'tesoreria', 'usuarios']
        
        for r_code, _ in role_choices:
            for m_code in modules:
                checkbox_name = f"perm_{r_code}_{m_code}"
                allowed = checkbox_name in request.POST
                
                RolePermission.objects.update_or_create(
                    role=r_code,
                    module=m_code,
                    defaults={'allowed': allowed}
                )
                
        messages.success(request, "Permisos de roles actualizados y aplicados con éxito.")
    return redirect('gestion_usuarios')
