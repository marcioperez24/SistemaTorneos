from django.urls import path
from django.contrib.auth import views as auth_views
from django.views.generic import TemplateView
from . import views

urlpatterns = [
    # PWA
    path('manifest.json', TemplateView.as_view(template_name='teams/manifest.json', content_type='application/json'), name='manifest'),
    path('sw.js', TemplateView.as_view(template_name='teams/sw.js', content_type='application/javascript'), name='sw'),

    # Auth
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    
    # Dirigente Portal
    path('', views.club_portal, name='club_portal'),
    path('equipo/nuevo/', views.crear_equipo, name='crear_equipo'),
    path('equipo/plantilla-excel/', views.descargar_plantilla_equipos, name='descargar_plantilla_equipos'),
    path('equipo/cargar-excel/', views.cargar_equipos_excel, name='cargar_equipos_excel'),
    path('equipo/<int:equipo_id>/editar/', views.editar_equipo, name='editar_equipo'),
    path('equipo/<int:equipo_id>/invitar/', views.generar_invitacion, name='generar_invitacion'),
    path('academia/<int:academia_id>/invitar/', views.generar_invitacion_academia, name='generar_invitacion_academia'),
    path('academia/<int:academia_id>/eliminar/', views.eliminar_academia_completa, name='eliminar_academia_completa'),
    path('equipos/eliminar-masivo/', views.eliminar_equipos_masivo, name='eliminar_equipos_masivo'),
    
    # Registro de Jugador via Token
    path('invitacion/<uuid:token>/', views.registro_jugador, name='registro_jugador'),
    path('registro/exito/', views.registro_exito, name='registro_exito'),
    
    # Secretaría / Comisión Técnica
    path('secretaria/', views.secretaria_dashboard, name='secretaria_dashboard'),
    path('secretaria/aprobar/<int:ficha_id>/', views.aprobar_jugador, name='aprobar_jugador'),
    path('secretaria/rechazar/<int:ficha_id>/', views.rechazar_jugador, name='rechazar_jugador'),
    path('secretaria/aprobar-masivo/', views.aprobar_masivo, name='aprobar_masivo'),
    path('secretaria/rechazar-masivo/', views.rechazar_masivo, name='rechazar_masivo'),
    
    # Carnet y Verificación Pública (QR)
    path('carnet/<int:ficha_id>/', views.ver_carnet, name='ver_carnet'),
    path('equipo/<int:equipo_id>/carnets/', views.carnets_equipo, name='carnets_equipo'),
    path('equipo/<int:equipo_id>/carnets/imprimir/', views.imprimir_carnets_equipo, name='imprimir_carnets_equipo'),
    path('equipo/<int:equipo_id>/plantilla/imprimir/', views.imprimir_plantilla_equipo, name='imprimir_plantilla_equipo'),
    path('equipo/<int:equipo_id>/carnets/excel/', views.descargar_carnets_excel, name='descargar_carnets_excel'),
    path('verificar/jugador/<int:ficha_id>/', views.verificar_jugador, name='verificar_jugador'),
    path('ficha/<int:ficha_id>/', views.ver_ficha, name='ver_ficha'),
    path('ficha/<int:ficha_id>/editar/', views.editar_jugador, name='editar_jugador'),
    path('ficha/<int:ficha_id>/eliminar/', views.eliminar_jugador, name='eliminar_jugador'),
    path('equipo/<int:equipo_id>/alineacion/guardar/', views.guardar_alineacion, name='guardar_alineacion'),
    path('jugador/<int:ficha_id>/lesion/', views.toggle_lesion, name='toggle_lesion'),
    path('buscar-cedula/', views.buscar_cedula, name='buscar_cedula'),
    
    # Categorías CRUD
    path('categorias/', views.lista_categorias, name='lista_categorias'),
    path('categorias/nueva/', views.crear_categoria, name='crear_categoria'),
    path('categorias/<int:categoria_id>/editar/', views.editar_categoria, name='editar_categoria'),
    path('categorias/<int:categoria_id>/eliminar/', views.eliminar_categoria, name='eliminar_categoria'),
]

