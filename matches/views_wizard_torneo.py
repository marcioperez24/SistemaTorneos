import json
from decimal import Decimal
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction

from matches.models import Campeonato, Torneo, GrupoTorneo, Partido
from teams.models import Categoria, Academia, Equipo, FichaJugador


def _get_or_create_categoria_segura(org, nombre_raw, edad_maxima=None, anio_nacimiento_min=None):
    nombre = (nombre_raw or '').strip()
    if not nombre:
        raise ValueError("El nombre de la categoría no puede estar vacío.")

    cat = Categoria.objects.filter(nombre__iexact=nombre).first()
    if cat:
        updated = False
        if edad_maxima and not cat.edad_maxima:
            cat.edad_maxima = edad_maxima
            updated = True
        if anio_nacimiento_min and not cat.anio_nacimiento_min:
            cat.anio_nacimiento_min = anio_nacimiento_min
            updated = True
        if updated:
            cat.save()
        return cat

    return Categoria.objects.create(
        organizacion=org,
        nombre=nombre,
        edad_maxima=edad_maxima or None,
        anio_nacimiento_min=anio_nacimiento_min or None,
    )


def _crear_grupos_iniciales_personalizado(torneo, num_grupos, cupos_por_grupo):
    letras = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    total = max(1, min(int(num_grupos or 1), 16))
    cupos = max(1, int(cupos_por_grupo or 2))
    for i in range(total):
        nombre_g = f"Grupo {letras[i]}" if i < len(letras) else f"Grupo {i + 1}"
        GrupoTorneo.objects.get_or_create(
            torneo=torneo,
            nombre=nombre_g.upper(),
            defaults={
                'orden': i + 1,
                'cupos_clasificacion': cupos,
                'formato_enfrentamientos': 'una_vuelta',
                'activo': True,
            }
        )


def _inscribir_academia_en_torneos(org, usuario, nombre_academia, torneos_destino, logo_file=None, telefono=''):
    nombre_clean = (nombre_academia or '').strip()
    if not nombre_clean:
        return None, 0

    academia = Academia.objects.filter(organizacion=org, nombre__iexact=nombre_clean).first()
    if not academia:
        academia = Academia.objects.create(
            organizacion=org,
            nombre=nombre_clean,
            dirigente=usuario,
            telefono=(telefono or '').strip() or None,
            logo=logo_file if logo_file else None,
        )
    elif logo_file and not academia.logo:
        academia.logo = logo_file
        academia.save()

    inscritos = 0
    for t in torneos_destino:
        cat = t.categoria
        eq = Equipo.objects.filter(
            organizacion=org,
            nombre__iexact=academia.nombre,
            categoria=cat
        ).first()

        if not eq:
            eq = Equipo.objects.create(
                organizacion=org,
                academia=academia,
                nombre=academia.nombre,
                categoria=cat,
                dirigente=academia.dirigente or usuario,
                max_jugadores=t.max_jugadores_por_equipo or 25,
                logo=academia.logo if academia.logo else None,
            )
        else:
            changed = False
            if not eq.academia:
                eq.academia = academia
                changed = True
            if academia.logo and not eq.logo:
                eq.logo = academia.logo
                changed = True
            if changed:
                eq.save()

        if cat and not eq.categorias.filter(id=cat.id).exists():
            eq.categorias.add(cat)

        if not t.equipos.filter(id=eq.id).exists():
            t.equipos.add(eq)
            inscritos += 1

    return academia, inscritos


@login_required
def crear_torneo_wizard(request):
    """
    Asistente paso a paso para crear un Torneo (Liga, Grupos + Eliminatorias,
    Personalizado por Grupos o Campeonato de Academias Multi-Categoría).
    """
    if request.user.role not in ['superadmin', 'comision']:
        messages.error(request, "No tienes autorización para crear torneos.")
        return redirect('partidos_lista')

    org = request.organizacion

    if request.method == 'POST':
        tipo_asistente = request.POST.get('tipo_asistente', 'academia')
        nombre_base = (request.POST.get('nombre') or '').strip()
        temporada = (request.POST.get('temporada') or 'Temporada 2026').strip()
        descripcion = (request.POST.get('descripcion') or '').strip()

        def _dec(val, default):
            try:
                return Decimal(str(val).replace(',', '.'))
            except Exception:
                return Decimal(str(default))

        def _int(val, default, min_val=0):
            try:
                return max(min_val, int(val))
            except Exception:
                return default

        costo_amarilla = _dec(request.POST.get('costo_amarilla', '2.00'), '2.00')
        costo_roja = _dec(request.POST.get('costo_roja', '5.00'), '5.00')
        limite_amarillas = _int(request.POST.get('limite_amarillas_suspension', 3), 3, 1)
        pts_win = _int(request.POST.get('puntos_victoria', 3), 3, 0)
        pts_draw = _int(request.POST.get('puntos_empate', 1), 1, 0)
        pts_loss = _int(request.POST.get('puntos_derrota', 0), 0, 0)

        if not nombre_base:
            messages.error(request, "Debes ingresar el nombre del torneo o campeonato.")
            return redirect('crear_torneo_wizard')

        # --- FLUJO A: CAMPEONATO DE ACADEMIAS / MULTI-CATEGORÍA ---
        if tipo_asistente == 'academia':
            un_jugador_una_cat = request.POST.get('un_jugador_una_categoria') == '1'
            try:
                cats_config = json.loads(request.POST.get('categorias_config_json', '[]'))
                academias_config = json.loads(request.POST.get('academias_json', '[]'))
            except Exception:
                messages.error(request, "Error al leer la configuración de categorías o academias.")
                return redirect('crear_torneo_wizard')

            if not cats_config:
                messages.error(request, "Debes configurar al menos una categoría de edad (ej. Sub-10, Sub-12).")
                return redirect('crear_torneo_wizard')

            if Campeonato.objects.filter(organizacion=org, nombre__iexact=nombre_base).exists():
                messages.error(request, f"Ya existe un campeonato llamado '{nombre_base}' en esta organización.")
                return redirect('crear_torneo_wizard')

            try:
                with transaction.atomic():
                    campeonato = Campeonato.objects.create(
                        organizacion=org,
                        nombre=nombre_base,
                        temporada=temporada,
                        descripcion=descripcion,
                        un_jugador_una_categoria=un_jugador_una_cat,
                    )

                    torneos_por_cat_nombre = {}
                    for cfg in cats_config:
                        cat_nombre = (cfg.get('nombre') or '').strip()
                        if not cat_nombre:
                            continue
                        edad_max = _int(cfg.get('edad_maxima'), 0, 0) or None
                        anio_min = _int(cfg.get('anio_nacimiento_min'), 0, 0) or None
                        cat_obj = _get_or_create_categoria_segura(org, cat_nombre, edad_max, anio_min)

                        tipo_cat = cfg.get('tipo', 'personalizado')
                        if tipo_cat not in ('liga', 'torneo', 'personalizado'):
                            tipo_cat = 'personalizado'

                        num_grupos = _int(cfg.get('numero_grupos', 2), 2, 1)
                        clas_por_grupo = _int(cfg.get('clasificados_por_grupo', 2), 2, 1)
                        mejores_terceros = _int(cfg.get('mejores_terceros', 0), 0, 0)
                        max_jug = _int(cfg.get('max_jugadores_por_equipo', 20), 20, 5)
                        modalidad = (cfg.get('modalidad') or 'Fútbol 7').strip()

                        nombre_torneo_cat = f"{campeonato.nombre} - {cat_obj.nombre}"[:100]
                        if Torneo.objects.filter(organizacion=org, nombre__iexact=nombre_torneo_cat).exists():
                            nombre_torneo_cat = f"{campeonato.nombre[:75]} - {cat_obj.nombre[:20]}"

                        torneo_cat = Torneo.objects.create(
                            organizacion=org,
                            campeonato=campeonato,
                            nombre=nombre_torneo_cat,
                            tipo=tipo_cat,
                            categoria=cat_obj,
                            temporada=temporada,
                            modalidad=modalidad,
                            max_jugadores_por_equipo=max_jug,
                            limite_amarillas_suspension=limite_amarillas,
                            costo_amarilla=costo_amarilla,
                            costo_roja=costo_roja,
                            numero_grupos=num_grupos,
                            clasificados_por_grupo=clas_por_grupo,
                            mejores_terceros=mejores_terceros,
                            posicion_repesca=clas_por_grupo + 1,
                            puntos_victoria=pts_win,
                            puntos_empate=pts_draw,
                            puntos_derrota=pts_loss,
                        )
                        if tipo_cat == 'personalizado':
                            _crear_grupos_iniciales_personalizado(torneo_cat, num_grupos, clas_por_grupo)

                        torneos_por_cat_nombre[cat_nombre.lower()] = torneo_cat

                    # Inscribir academias seleccionadas en sus respectivas categorías
                    total_academias = 0
                    for ac in academias_config:
                        ac_nombre = (ac.get('nombre') or '').strip()
                        ac_cats = ac.get('categorias') or []
                        if not ac_nombre:
                            continue
                        torneos_dest = [
                            torneos_por_cat_nombre[c.strip().lower()]
                            for c in ac_cats
                            if c.strip().lower() in torneos_por_cat_nombre
                        ]
                        if torneos_dest:
                            _inscribir_academia_en_torneos(org, request.user, ac_nombre, torneos_dest)
                            total_academias += 1

                messages.success(
                    request,
                    f"¡Campeonato '{campeonato.nombre}' creado con {len(torneos_por_cat_nombre)} categoría(s) y {total_academias} academia(s) inscrita(s)!"
                )
                return redirect('detalle_campeonato', campeonato_id=campeonato.id)
            except Exception as e:
                messages.error(request, f"Error al crear el campeonato multi-categoría: {str(e)}")
                return redirect('crear_torneo_wizard')

        # --- FLUJO B: TORNEO INDIVIDUAL (LIGA / GRUPOS / PERSONALIZADO) ---
        if tipo_asistente not in ('liga', 'torneo', 'personalizado'):
            tipo_asistente = 'liga'

        if Torneo.objects.filter(organizacion=org, nombre__iexact=nombre_base).exists():
            messages.error(request, f"Ya existe un torneo llamado '{nombre_base}' en esta organización.")
            return redirect('crear_torneo_wizard')

        cat_id = request.POST.get('categoria_id')
        cat_nueva = (request.POST.get('categoria_nueva') or '').strip()

        try:
            with transaction.atomic():
                if cat_nueva:
                    cat_obj = _get_or_create_categoria_segura(org, cat_nueva)
                elif cat_id:
                    cat_obj = get_object_or_404(Categoria, id=cat_id)
                else:
                    cat_obj = _get_or_create_categoria_segura(org, "General")

                num_grupos = _int(request.POST.get('numero_grupos', 2), 2, 1)
                clas_por_grupo = _int(request.POST.get('clasificados_por_grupo', 2), 2, 1)
                mejores_terceros = _int(request.POST.get('mejores_terceros', 0), 0, 0)
                max_jug = _int(request.POST.get('max_jugadores_por_equipo', 25), 25, 5)
                modalidad = (request.POST.get('modalidad') or 'Fútbol 11').strip()

                torneo = Torneo.objects.create(
                    organizacion=org,
                    nombre=nombre_base,
                    tipo=tipo_asistente,
                    categoria=cat_obj,
                    temporada=temporada,
                    modalidad=modalidad,
                    max_jugadores_por_equipo=max_jug,
                    limite_amarillas_suspension=limite_amarillas,
                    costo_amarilla=costo_amarilla,
                    costo_roja=costo_roja,
                    numero_grupos=num_grupos,
                    clasificados_por_grupo=clas_por_grupo,
                    mejores_terceros=mejores_terceros,
                    posicion_repesca=clas_por_grupo + 1,
                    puntos_victoria=pts_win,
                    puntos_empate=pts_draw,
                    puntos_derrota=pts_loss,
                )

                equipos_ids = request.POST.getlist('equipos')
                if equipos_ids:
                    eqs = Equipo.objects.filter(id__in=equipos_ids, organizacion=org)
                    torneo.equipos.set(eqs)

                if tipo_asistente == 'personalizado':
                    _crear_grupos_iniciales_personalizado(torneo, num_grupos, clas_por_grupo)

            messages.success(request, f"Torneo '{torneo.nombre}' creado exitosamente.")
            if torneo.tipo == 'personalizado':
                return redirect('panel_torneo_personalizado', torneo_id=torneo.id)
            return redirect('detalle_torneo', torneo_id=torneo.id)
        except Exception as e:
            messages.error(request, f"Error al crear el torneo: {str(e)}")
            return redirect('crear_torneo_wizard')

    categorias = Categoria.objects.filter(organizacion=org).order_by('nombre')
    academias = Academia.objects.filter(organizacion=org).order_by('nombre')
    equipos = Equipo.objects.filter(organizacion=org).select_related('categoria').order_by('nombre')

    context = {
        'categorias': categorias,
        'academias': academias,
        'equipos': equipos,
        'categorias_existentes_json': json.dumps([
            {'id': c.id, 'nombre': c.nombre, 'edad_maxima': c.edad_maxima, 'anio_nacimiento_min': c.anio_nacimiento_min}
            for c in categorias
        ]),
        'academias_existentes_json': json.dumps([
            {'id': a.id, 'nombre': a.nombre}
            for a in academias
        ]),
    }
    return render(request, 'matches/crear_torneo_wizard.html', context)


@login_required
def detalle_campeonato_view(request, campeonato_id):
    """
    Panel Central de un Campeonato de Academias Multi-Categoría.
    Muestra todas sus categorías de edad como sub-torneos independientes,
    las academias participantes y permite inscribir academias en múltiples categorías en 1 clic.
    """
    org = request.organizacion
    campeonato = get_object_or_404(Campeonato, id=campeonato_id, organizacion=org)
    es_gestor = request.user.is_superuser or request.user.role in ['superadmin', 'comision']

    torneos_cat = list(
        campeonato.torneos_categoria.all()
        .select_related('categoria')
        .order_by('categoria__edad_maxima', 'categoria__nombre', 'id')
    )

    categorias_resumen = []
    total_equipos_global = 0
    total_partidos_global = 0
    total_jugadores_global = 0
    academias_dict = {}

    for t in torneos_cat:
        eqs = list(t.equipos.all().select_related('academia'))
        num_eq = len(eqs)
        total_equipos_global += num_eq

        p_total = Partido.objects.filter(torneo=t).count()
        p_fin = Partido.objects.filter(torneo=t, estado='finalizado').count()
        total_partidos_global += p_total

        num_jug = FichaJugador.objects.filter(torneo=t).exclude(estado_validacion='rechazado').count()
        total_jugadores_global += num_jug

        avance = round((p_fin / p_total) * 100, 1) if p_total > 0 else 0

        for eq in eqs:
            key = eq.academia.nombre if eq.academia else eq.nombre
            if key not in academias_dict:
                academias_dict[key] = {
                    'academia_id': eq.academia_id,
                    'nombre': key,
                    'logo': (eq.academia.logo.url if eq.academia and eq.academia.logo else (eq.logo.url if eq.logo else None)),
                    'categorias': []
                }
            academias_dict[key]['categorias'].append({
                'categoria': t.categoria.nombre,
                'torneo_id': t.id,
                'equipo_id': eq.id,
            })

        categorias_resumen.append({
            'torneo': t,
            'num_equipos': num_eq,
            'num_jugadores': num_jug,
            'partidos_total': p_total,
            'partidos_finalizados': p_fin,
            'avance': avance,
            'equipos': eqs,
        })

    nuevo_enlace = request.session.pop('nuevo_enlace', None)
    request.session.pop('nuevo_enlace_academia_id', None)
    request.session.pop('nuevo_enlace_equipo_id', None)

    context = {
        'campeonato': campeonato,
        'es_gestor': es_gestor,
        'nuevo_enlace': nuevo_enlace,
        'categorias_resumen': categorias_resumen,
        'academias_participantes': sorted(academias_dict.values(), key=lambda x: x['nombre']),
        'academias_org': Academia.objects.filter(organizacion=org).order_by('nombre'),
        'total_categorias': len(torneos_cat),
        'total_academias': len(academias_dict),
        'total_equipos_global': total_equipos_global,
        'total_partidos_global': total_partidos_global,
        'total_jugadores_global': total_jugadores_global,
    }
    return render(request, 'matches/detalle_campeonato.html', context)


@login_required
def inscribir_academia_campeonato(request, campeonato_id):
    if request.user.role not in ['superadmin', 'comision']:
        messages.error(request, "No tienes autorización para inscribir academias.")
        return redirect('detalle_campeonato', campeonato_id=campeonato_id)

    org = request.organizacion
    campeonato = get_object_or_404(Campeonato, id=campeonato_id, organizacion=org)

    if request.method == 'POST':
        nombre_academia = (request.POST.get('nombre_academia') or '').strip()
        telefono = (request.POST.get('telefono') or '').strip()
        logo_file = request.FILES.get('logo')
        torneos_ids = request.POST.getlist('torneos_ids')

        if not nombre_academia:
            messages.error(request, "Debes ingresar el nombre de la academia o club.")
            return redirect('detalle_campeonato', campeonato_id=campeonato.id)

        if not torneos_ids:
            messages.error(request, "Debes marcar al menos una categoría para inscribir a esta academia.")
            return redirect('detalle_campeonato', campeonato_id=campeonato.id)

        torneos_dest = list(campeonato.torneos_categoria.filter(id__in=torneos_ids).select_related('categoria'))
        try:
            with transaction.atomic():
                academia, inscritos = _inscribir_academia_en_torneos(
                    org, request.user, nombre_academia, torneos_dest, logo_file=logo_file, telefono=telefono
                )
            messages.success(
                request,
                f"Academia '{academia.nombre}' inscrita exitosamente en {inscritos} categoría(s) con plantillas independientes."
            )
        except Exception as e:
            messages.error(request, f"Error al inscribir academia: {str(e)}")

    return redirect('detalle_campeonato', campeonato_id=campeonato.id)


@login_required
def agregar_categoria_campeonato(request, campeonato_id):
    if request.user.role not in ['superadmin', 'comision']:
        messages.error(request, "No tienes autorización para agregar categorías.")
        return redirect('detalle_campeonato', campeonato_id=campeonato_id)

    org = request.organizacion
    campeonato = get_object_or_404(Campeonato, id=campeonato_id, organizacion=org)

    if request.method == 'POST':
        cat_nombre = (request.POST.get('categoria_nombre') or '').strip()
        tipo_cat = request.POST.get('tipo', 'personalizado')
        if tipo_cat not in ('liga', 'torneo', 'personalizado'):
            tipo_cat = 'personalizado'
        modalidad = (request.POST.get('modalidad') or 'Fútbol 7').strip()
        num_grupos = max(1, int(request.POST.get('numero_grupos', 2) or 2))
        clas_por_grupo = max(1, int(request.POST.get('clasificados_por_grupo', 2) or 2))
        mejores_terceros = max(0, int(request.POST.get('mejores_terceros', 0) or 0))
        max_jug = max(5, int(request.POST.get('max_jugadores_por_equipo', 20) or 20))
        edad_max = int(request.POST.get('edad_maxima') or 0) or None

        if not cat_nombre:
            messages.error(request, "Debes indicar el nombre de la categoría (ej. Sub-16).")
            return redirect('detalle_campeonato', campeonato_id=campeonato.id)

        try:
            with transaction.atomic():
                cat_obj = _get_or_create_categoria_segura(org, cat_nombre, edad_maxima=edad_max)
                if campeonato.torneos_categoria.filter(categoria=cat_obj).exists():
                    messages.warning(request, f"La categoría '{cat_obj.nombre}' ya existe en este campeonato.")
                    return redirect('detalle_campeonato', campeonato_id=campeonato.id)

                torneo_ref = campeonato.torneos_categoria.first()
                nombre_torneo = f"{campeonato.nombre} - {cat_obj.nombre}"[:100]
                t_nuevo = Torneo.objects.create(
                    organizacion=org,
                    campeonato=campeonato,
                    nombre=nombre_torneo,
                    tipo=tipo_cat,
                    categoria=cat_obj,
                    temporada=campeonato.temporada,
                    modalidad=modalidad,
                    max_jugadores_por_equipo=max_jug,
                    limite_amarillas_suspension=torneo_ref.limite_amarillas_suspension if torneo_ref else 3,
                    costo_amarilla=torneo_ref.costo_amarilla if torneo_ref else Decimal('2.00'),
                    costo_roja=torneo_ref.costo_roja if torneo_ref else Decimal('5.00'),
                    numero_grupos=num_grupos,
                    clasificados_por_grupo=clas_por_grupo,
                    mejores_terceros=mejores_terceros,
                    posicion_repesca=clas_por_grupo + 1,
                    puntos_victoria=torneo_ref.puntos_victoria if torneo_ref else 3,
                    puntos_empate=torneo_ref.puntos_empate if torneo_ref else 1,
                    puntos_derrota=torneo_ref.puntos_derrota if torneo_ref else 0,
                )
                if tipo_cat == 'personalizado':
                    _crear_grupos_iniciales_personalizado(t_nuevo, num_grupos, clas_por_grupo)

            messages.success(request, f"Categoría '{cat_obj.nombre}' agregada al campeonato '{campeonato.nombre}'.")
        except Exception as e:
            messages.error(request, f"Error al agregar categoría: {str(e)}")

    return redirect('detalle_campeonato', campeonato_id=campeonato.id)


@login_required
def eliminar_campeonato(request, campeonato_id):
    if request.user.role not in ['superadmin', 'comision']:
        messages.error(request, "No tienes autorización para eliminar campeonatos.")
        return redirect('gestion_torneos')

    campeonato = get_object_or_404(Campeonato, id=campeonato_id, organizacion=request.organizacion)
    if request.method == 'POST':
        eliminar_equipos = request.POST.get('eliminar_equipos') == '1'
        nombre = campeonato.nombre

        equipos_ids = set()
        academias_ids = set()
        if eliminar_equipos:
            for t_cat in campeonato.torneos_categoria.all().prefetch_related('equipos'):
                for eq in t_cat.equipos.all():
                    equipos_ids.add(eq.id)
                    if eq.academia_id:
                        academias_ids.add(eq.academia_id)

        with transaction.atomic():
            campeonato.delete()
            eq_eliminados = 0
            acad_eliminadas = 0
            if eliminar_equipos and equipos_ids:
                # Eliminar solo equipos que ya no pertenecen a ningún otro torneo activo
                eq_huerfanos = Equipo.objects.filter(
                    id__in=equipos_ids,
                    organizacion=request.organizacion,
                    torneos__isnull=True
                )
                eq_eliminados = eq_huerfanos.count()
                eq_huerfanos.delete()

                if academias_ids:
                    ac_huerfanas = Academia.objects.filter(
                        id__in=academias_ids,
                        organizacion=request.organizacion,
                        equipos__isnull=True
                    )
                    acad_eliminadas = ac_huerfanas.count()
                    ac_huerfanas.delete()

        if eliminar_equipos:
            messages.warning(
                request,
                f"Campeonato '{nombre}' eliminado junto con {acad_eliminadas} academia(s) y {eq_eliminados} plantel(es) exclusivos."
            )
        else:
            messages.success(
                request,
                f"Campeonato '{nombre}' eliminado. Los equipos y academias se conservaron para reutilizarlos en futuros torneos."
            )
    return redirect('gestion_torneos')
