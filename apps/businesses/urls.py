from django.urls import path

from . import role_views, views

app_name = "businesses"

urlpatterns = [
    path("business/switch/", views.switch_business, name="switch"),
    path("activity/", views.activity, name="activity"),
    path("invite/<str:token>/", views.invite, name="invite"),
    path("setup/", views.setup_wizard, name="setup"),
    path("setup/hide/", views.setup_hide, name="setup_hide"),
    path("settings/", views.business_settings, name="settings"),
    path("settings/purchase-orders/", views.purchase_settings, name="purchase_settings"),
    path("team/", views.team, name="team"),
    path("team/invite/", views.team_invite, name="team_invite"),
    path("team/<uuid:public_id>/", views.team_member, name="team_member"),
    path("team/<uuid:public_id>/role/", views.team_role, name="team_role"),
    path("team/<uuid:public_id>/turn-off/", views.team_turn_off, name="team_turn_off"),
    path("team/<uuid:public_id>/turn-on/", views.team_turn_on, name="team_turn_on"),
    path("team/<uuid:public_id>/sign-in-link/", views.team_sign_in_link, name="team_sign_in_link"),
    path("roles/", role_views.role_list, name="roles"),
    path("roles/new/", role_views.role_create, name="role_create"),
    path("roles/<uuid:public_id>/", role_views.role_detail, name="role_detail"),
    path("roles/<uuid:public_id>/archive/", role_views.role_archive, name="role_archive"),
    path("roles/<uuid:public_id>/restore/", role_views.role_restore, name="role_restore"),
    path(
        "team/invites/<uuid:public_id>/cancel/",
        views.team_invite_cancel,
        name="team_invite_cancel",
    ),
]
