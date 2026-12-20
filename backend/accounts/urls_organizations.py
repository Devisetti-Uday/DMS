from django.urls import path
from accounts.views import (
    OrganizationEmailRequestVerificationView,
    OrganizationEmailTestView,
    OrganizationEmailVerifyView,
    OrganizationEmailView,
    OrganizationEmployeesForLoginView,
    OrganizationListView,
    OrganizationLocationView,
    OrganizationQRRegenerateView,
    OrganizationQRView,
)

urlpatterns = [
    path("", OrganizationListView.as_view(), name="organizations-list"),
    path("<int:org_id>/employees/", OrganizationEmployeesForLoginView.as_view(), name="organizations-login-employees"),
    path("current/location/", OrganizationLocationView.as_view(), name="organizations-current-location"),
    path("current/qr/", OrganizationQRView.as_view(), name="organizations-current-qr"),
    path("current/qr/regenerate/", OrganizationQRRegenerateView.as_view(), name="organizations-current-qr-regenerate"),
    path("current/email/", OrganizationEmailView.as_view(), name="organizations-current-email"),
    path(
        "current/email/request-verification/",
        OrganizationEmailRequestVerificationView.as_view(),
        name="organizations-email-request-verification",
    ),
    path("current/email/verify/", OrganizationEmailVerifyView.as_view(), name="organizations-email-verify"),
    path("current/email/test/", OrganizationEmailTestView.as_view(), name="organizations-email-test"),
]
