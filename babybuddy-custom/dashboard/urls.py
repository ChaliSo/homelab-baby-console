# -*- coding: utf-8 -*-
from django.urls import path

from . import views

app_name = "dashboard"

urlpatterns = [
    path("dashboard/", views.Dashboard.as_view(), name="dashboard"),
    path(
        "solid-food/",
        views.SolidFoodCalendar.as_view(),
        name="solid-food-calendar",
    ),
    path(
        "children/<str:slug>/dashboard/",
        views.ChildDashboard.as_view(),
        name="dashboard-child",
    ),
    path("children/<str:slug>/dashboard/quick/", views.DashboardQuickAction.as_view(), name="dashboard-quick-action"),
    path(
        "children/<str:slug>/dashboard/quick/record/",
        views.DashboardQuickRecord.as_view(),
        name="dashboard-quick-record",
    ),
    path(
        "children/<str:slug>/dashboard/quick/record/undo/",
        views.DashboardQuickRecordUndo.as_view(),
        name="dashboard-quick-record-undo",
    ),
    path(
        "children/<str:slug>/solid-food/reaction/",
        views.SolidFoodReactionCreate.as_view(),
        name="solid-food-reaction-create",
    ),
    path("children/<str:slug>/dashboard/quick/settings/", views.DashboardQuickActionSettings.as_view(), name="dashboard-quick-action-settings"),
    path("children/<str:slug>/dashboard/cards/settings/", views.DashboardCardSettings.as_view(), name="dashboard-card-settings"),
]
