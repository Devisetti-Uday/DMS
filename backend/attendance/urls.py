from django.urls import path
from attendance.views import (
    OrganizationHolidayDeleteView,
    OrganizationHolidayListCreateView,
    OwnerEmployeeDayDetailView,
    OwnerEmployeeMonthlyReportView,
    OwnerManualAbsenceView,
    OwnerManualEntryView,
    OwnerMonitoringOverviewView,
    OwnerWorkOutsideDecisionView,
    OwnerWorkOutsideRequestListView,
    QRSubmitAttendanceView,
    TodayAttendanceView,
    VerifyLocationView,
    VerifyQRView,
    WorkOutsideListCreateView,
)

urlpatterns = [
    path("today/", TodayAttendanceView.as_view(), name="attendance-today"),
    path("verify-location/", VerifyLocationView.as_view(), name="attendance-verify-location"),
    path("verify-qr/", VerifyQRView.as_view(), name="attendance-verify-qr"),
    path("qr-submit/", QRSubmitAttendanceView.as_view(), name="attendance-qr-submit"),
    path("work-outside/", WorkOutsideListCreateView.as_view(), name="attendance-work-outside"),
    path("monitoring/overview/", OwnerMonitoringOverviewView.as_view(), name="attendance-monitoring-overview"),
    path("monitoring/requests/", OwnerWorkOutsideRequestListView.as_view(), name="attendance-monitoring-requests"),
    path(
        "monitoring/requests/<int:request_id>/accept/",
        OwnerWorkOutsideDecisionView.as_view(decision="ACCEPT"),
        name="attendance-request-accept",
    ),
    path(
        "monitoring/requests/<int:request_id>/reject/",
        OwnerWorkOutsideDecisionView.as_view(decision="REJECT"),
        name="attendance-request-reject",
    ),
    path("monitoring/manual-status/", OwnerManualAbsenceView.as_view(), name="attendance-manual-status"),
    path("monitoring/employee-day/", OwnerEmployeeDayDetailView.as_view(), name="attendance-employee-day"),
    path("monitoring/manual-entry/", OwnerManualEntryView.as_view(), name="attendance-manual-entry"),
    path(
        "monitoring/employees/<int:employee_id>/report/",
        OwnerEmployeeMonthlyReportView.as_view(),
        name="attendance-employee-report",
    ),
    path("holidays/", OrganizationHolidayListCreateView.as_view(), name="attendance-holidays"),
    path("holidays/<int:holiday_id>/", OrganizationHolidayDeleteView.as_view(), name="attendance-holiday-delete"),
]
