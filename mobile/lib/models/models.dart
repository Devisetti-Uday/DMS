class Organization {
  final int id;
  final String name;
  final String code;
  final String? logoUrl;

  const Organization({
    required this.id,
    required this.name,
    required this.code,
    this.logoUrl,
  });

  factory Organization.fromJson(Map<String, dynamic> json) {
    return Organization(
      id: json['id'] as int,
      name: json['name'] as String,
      code: (json['code'] ?? '') as String,
      logoUrl: json['logo_url'] as String?,
    );
  }
}

class Employee {
  final int id;
  final int? organizationId;
  final String name;
  final String mobileNumber;
  final String category; // OWNER, COMPUTER_OPERATOR, EMPLOYEE
  final String categoryDisplay;
  final bool isActive;

  const Employee({
    required this.id,
    this.organizationId,
    required this.name,
    required this.mobileNumber,
    required this.category,
    required this.categoryDisplay,
    this.isActive = true,
  });

  bool get isOwner => category == 'OWNER';
  bool get isComputerOperator => category == 'COMPUTER_OPERATOR';
  bool get isRegularEmployee => category == 'EMPLOYEE';

  factory Employee.fromJson(Map<String, dynamic> json) {
    return Employee(
      id: json['id'] as int,
      organizationId: json['organization_id'] as int?,
      name: json['name'] as String,
      mobileNumber: (json['mobile_number'] ?? '') as String,
      category: json['category'] as String,
      categoryDisplay: (json['category_display'] ?? json['category']) as String,
      isActive: (json['is_active'] ?? true) as bool,
    );
  }
}

class EligibleEvent {
  final String code;
  final String label;

  const EligibleEvent({required this.code, required this.label});

  factory EligibleEvent.fromJson(Map<String, dynamic> json) {
    return EligibleEvent(
      code: json['code'] as String,
      label: json['label'] as String,
    );
  }
}

class WorkOutsideRequestModel {
  final int id;
  final int employeeId;
  final String employeeName;
  final String attendanceDate;
  final String eventType;
  final String eventTypeDisplay;
  final String status;
  final String statusDisplay;
  final String requestedDateIst;
  final String requestedTimeIst;

  const WorkOutsideRequestModel({
    required this.id,
    required this.employeeId,
    required this.employeeName,
    required this.attendanceDate,
    required this.eventType,
    required this.eventTypeDisplay,
    required this.status,
    required this.statusDisplay,
    required this.requestedDateIst,
    required this.requestedTimeIst,
  });

  factory WorkOutsideRequestModel.fromJson(Map<String, dynamic> json) {
    return WorkOutsideRequestModel(
      id: json['id'] as int,
      employeeId: json['employee_id'] as int,
      employeeName: (json['employee_name'] ?? '') as String,
      attendanceDate: (json['attendance_date'] ?? '') as String,
      eventType: json['event_type'] as String,
      eventTypeDisplay: (json['event_type_display'] ?? '') as String,
      status: json['status'] as String,
      statusDisplay: (json['status_display'] ?? '') as String,
      requestedDateIst: (json['requested_date_ist'] ?? '') as String,
      requestedTimeIst: (json['requested_time_ist'] ?? '') as String,
    );
  }
}

class MonitoringEmployeeRow {
  final int employeeId;
  final String employeeName;
  final String categoryDisplay;
  final String workStart;
  final String lunchStart;
  final String lunchEnd;
  final String workEnd;
  final String status;
  final String statusLabel;

  const MonitoringEmployeeRow({
    required this.employeeId,
    required this.employeeName,
    required this.categoryDisplay,
    required this.workStart,
    required this.lunchStart,
    required this.lunchEnd,
    required this.workEnd,
    required this.status,
    required this.statusLabel,
  });

  factory MonitoringEmployeeRow.fromJson(Map<String, dynamic> json) {
    return MonitoringEmployeeRow(
      employeeId: json['employee_id'] as int,
      employeeName: json['employee_name'] as String,
      categoryDisplay: (json['category_display'] ?? '') as String,
      workStart: (json['work_start'] ?? '-') as String,
      lunchStart: (json['lunch_start'] ?? '-') as String,
      lunchEnd: (json['lunch_end'] ?? '-') as String,
      workEnd: (json['work_end'] ?? '-') as String,
      status: (json['status'] ?? 'NOT_MARKED') as String,
      statusLabel: (json['status_label'] ?? '-') as String,
    );
  }
}

class OrganizationHolidayModel {
  final int id;
  final String holidayDate;
  final String title;

  const OrganizationHolidayModel({
    required this.id,
    required this.holidayDate,
    required this.title,
  });

  factory OrganizationHolidayModel.fromJson(Map<String, dynamic> json) {
    return OrganizationHolidayModel(
      id: json['id'] as int,
      holidayDate: json['holiday_date'] as String,
      title: (json['title'] ?? 'Organization Holiday') as String,
    );
  }
}

class MonthlyHistoryRow {
  final String date;
  final String workStart;
  final String lunchStart;
  final String lunchEnd;
  final String workEnd;
  final String status;
  final String statusLabel;

  const MonthlyHistoryRow({
    required this.date,
    required this.workStart,
    required this.lunchStart,
    required this.lunchEnd,
    required this.workEnd,
    required this.status,
    required this.statusLabel,
  });

  factory MonthlyHistoryRow.fromJson(Map<String, dynamic> json) {
    return MonthlyHistoryRow(
      date: json['date'] as String,
      workStart: (json['work_start'] ?? '-') as String,
      lunchStart: (json['lunch_start'] ?? '-') as String,
      lunchEnd: (json['lunch_end'] ?? '-') as String,
      workEnd: (json['work_end'] ?? '-') as String,
      status: (json['status'] ?? '') as String,
      statusLabel: (json['status_label'] ?? '') as String,
    );
  }
}

class MonthlyAttendanceSummary {
  final int year;
  final int month;
  final num totalPresentDays;
  final num totalAbsentDays;
  final List<MonthlyHistoryRow> history;

  const MonthlyAttendanceSummary({
    required this.year,
    required this.month,
    required this.totalPresentDays,
    required this.totalAbsentDays,
    required this.history,
  });

  factory MonthlyAttendanceSummary.fromJson(Map<String, dynamic> json) {
    final rows = (json['history'] as List<dynamic>? ?? [])
        .map((e) => MonthlyHistoryRow.fromJson(e as Map<String, dynamic>))
        .toList();
    return MonthlyAttendanceSummary(
      year: json['year'] as int,
      month: json['month'] as int,
      totalPresentDays: (json['total_present_days'] ?? 0) as num,
      totalAbsentDays: (json['total_absent_days'] ?? 0) as num,
      history: rows,
    );
  }
}
