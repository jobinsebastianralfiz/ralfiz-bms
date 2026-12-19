from django.urls import path

from . import views

app_name = 'wishes'

urlpatterns = [
    path('w/<str:token>/', views.public_wish, name='public'),
    path('wish/<str:token>/', views.public_wish, name='public_long'),  # links sent before the short form
    path('greetings/clients/', views.wish_list, name='list'),
    path('greetings/clients/new/', views.wish_form, name='create'),
    path('greetings/clients/<uuid:pk>/', views.wish_send, name='send'),
    path('greetings/clients/<uuid:pk>/edit/', views.wish_form, name='edit'),
    path('greetings/clients/<uuid:pk>/delete/', views.wish_delete, name='delete'),
    path('greetings/clients/quick/', views.wish_quick_add, name='quick'),
    path('greetings/clients/<uuid:pk>/add/', views.wish_quick_add, name='add'),
    path('greetings/clients/<uuid:pk>/make-links/', views.wish_make_links, name='make_links'),
    path('greetings/clients/<uuid:pk>/add/<str:group>/', views.wish_add_group, name='add_group'),
    path('greetings/clients/<uuid:pk>/links/<uuid:link_pk>/', views.wish_link_update, name='link_update'),
]
