from django.urls import path

from control_tower import views
from control_tower.api import ha

app_name = "control_tower"

urlpatterns = [
    path("control-api/status/", ha.status, name="status"),
    path("control-api/sleep/start/", ha.sleep_start, name="sleep-start"),
    path("control-api/sleep/stop/", ha.sleep_stop, name="sleep-stop"),
    path("children/<str:slug>/control/night-feeding/", views.night_feeding, name="night-feeding"),
    path("children/<str:slug>/control/night-diaper/", views.night_diaper, name="night-diaper"),
    path("children/<str:slug>/control/sleep/start/", views.dashboard_sleep_start, name="dashboard-sleep-start"),
    path("children/<str:slug>/control/sleep/stop/", views.dashboard_sleep_stop, name="dashboard-sleep-stop"),
    path("children/<str:slug>/control/sleep/start-time/", views.dashboard_sleep_update_start, name="dashboard-sleep-update-start"),
    path("children/<str:slug>/control/records/<str:kind>/<int:record_id>/", views.timeline_record, name="timeline-record"),
    path("settings/memory/", views.memory_photos, name="memory-photos"),
    path("family-media/<path:path>", views.family_media, name="family-media"),
]
