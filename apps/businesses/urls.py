from django.urls import path

from . import views

app_name = "businesses"

urlpatterns = [
    path("business/switch/", views.switch_business, name="switch"),
    path("activity/", views.activity, name="activity"),
    path("invite/<str:token>/", views.invite, name="invite"),
    path("setup/", views.setup_wizard, name="setup"),
    path("setup/hide/", views.setup_hide, name="setup_hide"),
    path("team/", views.team, name="team"),
    path("team/invite/", views.team_invite, name="team_invite"),
    path("team/<uuid:public_id>/", views.team_member, name="team_member"),
    path("team/<uuid:public_id>/role/", views.team_role, name="team_role"),
    path("team/<uuid:public_id>/turn-off/", views.team_turn_off, name="team_turn_off"),
    path("team/<uuid:public_id>/turn-on/", views.team_turn_on, name="team_turn_on"),
    path("team/<uuid:public_id>/sign-in-link/", views.team_sign_in_link, name="team_sign_in_link"),
    path(
        "team/invites/<uuid:public_id>/cancel/",
        views.team_invite_cancel,
        name="team_invite_cancel",
    ),
]
