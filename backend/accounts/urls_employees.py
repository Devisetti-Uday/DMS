from django.urls import path
from accounts.views import (
    EmployeeDetailUpdateView,
    EmployeeDeviceResetView,
    EmployeeListCreateView,
    EmployeePasswordResetView,
)

urlpatterns = [
    path("", EmployeeListCreateView.as_view(), name="employees-list-create"),
    path("<int:employee_id>/", EmployeeDetailUpdateView.as_view(), name="employees-detail-update"),
    path("<int:employee_id>/reset-password/", EmployeePasswordResetView.as_view(), name="employees-reset-password"),
    path("<int:employee_id>/reset-device/", EmployeeDeviceResetView.as_view(), name="employees-reset-device"),
]
