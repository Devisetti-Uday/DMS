from django.urls import path

from accounts.views import (
    AppReleaseDetailUpdateView,
    AppReleaseListCreateView,
    AppVersionCheckView,
)

urlpatterns = [
    path("version/", AppVersionCheckView.as_view(), name="app-version-check"),
    path("releases/", AppReleaseListCreateView.as_view(), name="app-releases-list-create"),
    path("releases/<int:release_id>/", AppReleaseDetailUpdateView.as_view(), name="app-releases-detail-update"),
]
