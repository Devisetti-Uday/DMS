import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

import 'package:dms_mobile/core/network/api_client.dart';
import 'package:dms_mobile/models/models.dart';
import 'package:dms_mobile/providers/auth_provider.dart';
import 'package:dms_mobile/screens/attendance/manual_attendance_screen.dart';

void main() {
  testWidgets('ManualAttendanceScreen excludes Owner, displays 4 timings, Attendance Status, and confirmation dialog',
      (tester) async {
    final mockClient = MockClient((request) async {
      if (request.url.path.endsWith('/employees/')) {
        return http.Response(
          jsonEncode({
            'employees': [
              {
                'id': 1,
                'organization_id': 1,
                'name': 'Owner User',
                'mobile_number': '9876543210',
                'category': 'OWNER',
                'category_display': 'Owner',
                'is_active': true,
              },
              {
                'id': 2,
                'organization_id': 1,
                'name': 'Field Employee',
                'mobile_number': '9876543211',
                'category': 'EMPLOYEE',
                'category_display': 'Employee',
                'is_active': true,
              },
              {
                'id': 3,
                'organization_id': 1,
                'name': 'Desk Operator',
                'mobile_number': '9876543212',
                'category': 'COMPUTER_OPERATOR',
                'category_display': 'Computer Operator',
                'is_active': true,
              },
            ],
          }),
          200,
        );
      }

      if (request.url.path.contains('/attendance/monitoring/employee-day/')) {
        return http.Response(
          jsonEncode({
            'employee': {'id': 2, 'name': 'Field Employee', 'category': 'EMPLOYEE', 'category_display': 'Employee'},
            'date': '2026-12-08',
            'today_ist': '2026-12-08',
            'retention_earliest_date': '2026-09-01',
            'within_retention_window': true,
            'is_future': false,
            'is_holiday': false,
            'holiday_title': null,
            'timings': {
              'work_start': {'time_24h': '09:00', 'time_display': '09:00 AM', 'source': 'QR', 'source_label': 'QR Scan'},
              'lunch_start': null,
              'lunch_end': null,
              'work_end': null,
            },
            'attendance_status': 'NORMAL',
            'daily_status': 'PRESENT',
            'daily_status_display': 'Present',
            'daily_status_source': 'AUTO_EVENT',
            'audit_history': [],
          }),
          200,
        );
      }

      return http.Response('{}', 200);
    });

    final auth = AuthProvider(apiClient: ApiClient(client: mockClient));
    auth.updateCurrentUser(
      const Employee(
        id: 1,
        organizationId: 1,
        name: 'Owner User',
        mobileNumber: '9876543210',
        category: 'OWNER',
        categoryDisplay: 'Owner',
      ),
    );

    await tester.pumpWidget(
      ChangeNotifierProvider<AuthProvider>.value(
        value: auth,
        child: const MaterialApp(home: ManualAttendanceScreen()),
      ),
    );
    await tester.pumpAndSettle();

    // Non-Owner employees loaded; Owner excluded
    expect(find.text('Field Employee (Employee)'), findsOneWidget);
    expect(find.text('Owner User (Owner)'), findsNothing);

    // 4 timing fields + QR Verified lock badge
    expect(find.text('Work Start'), findsOneWidget);
    expect(find.text('Lunch Start'), findsOneWidget);
    expect(find.text('Lunch End'), findsOneWidget);
    expect(find.text('Work End'), findsOneWidget);
    expect(find.text('QR Verified (Locked)'), findsOneWidget);

    // Attendance Status section with 3 mutually exclusive options
    expect(find.text('Attendance Status'), findsOneWidget);
    expect(find.text('Normal Attendance'), findsOneWidget);
    expect(find.text('Full-Day Absent'), findsOneWidget);
    expect(find.text('Half-Day Absent'), findsOneWidget);

    // Selecting Full-Day Absent and saving prompts for confirmation
    await tester.ensureVisible(find.text('Full-Day Absent'));
    await tester.tap(find.text('Full-Day Absent'));
    await tester.pumpAndSettle();

    await tester.ensureVisible(find.text('Save Manual Attendance'));
    await tester.tap(find.text('Save Manual Attendance'));
    await tester.pumpAndSettle();

    expect(find.text('Confirm Attendance Change'), findsOneWidget);
    expect(find.textContaining('clear active work timings'), findsOneWidget);
  });
}
