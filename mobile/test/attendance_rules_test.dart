import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

import 'package:dms_mobile/core/network/api_client.dart';
import 'package:dms_mobile/models/models.dart';
import 'package:dms_mobile/providers/auth_provider.dart';
import 'package:dms_mobile/screens/profile/attendance_rules_screen.dart';

void main() {
  testWidgets('Owner AttendanceRulesScreen loads saved rules, updates weekdays independently, and saves',
      (tester) async {
    Map<String, dynamic>? capturedPutBody;

    final mockClient = MockClient((request) async {
      if (request.url.path.endsWith('/attendance/rules/') && request.method == 'GET') {
        return http.Response(
          jsonEncode({
            'rules': {
              'monday': 'NORMAL',
              'tuesday': 'NORMAL',
              'wednesday': 'NORMAL',
              'thursday': 'NORMAL',
              'friday': 'NORMAL',
              'saturday': 'DOUBLE',
              'sunday': 'NORMAL',
            },
            'updated_by_name': 'Owner User',
          }),
          200,
        );
      }

      if (request.url.path.endsWith('/attendance/rules/') && request.method == 'PUT') {
        capturedPutBody = jsonDecode(request.body) as Map<String, dynamic>;
        return http.Response(
          jsonEncode({
            'detail': 'Attendance rules saved successfully.',
            'rules': capturedPutBody!['rules'],
            'updated_by_name': 'Owner User',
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
        child: const MaterialApp(home: AttendanceRulesScreen()),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Double Absence Deduction Policy'), findsOneWidget);
    expect(find.text('Monday'), findsOneWidget);

    // Change Monday's rule dropdown (row 0 day=0, row 0 rule=1)
    final dropdowns = find.byType(DropdownButtonFormField<String>);
    await tester.tap(dropdowns.at(1));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Double').last);
    await tester.pumpAndSettle();

    // Scroll down to Saturday and Save Rules
    await tester.scrollUntilVisible(find.text('Saturday'), 200, scrollable: find.byType(Scrollable).first);
    expect(find.text('Saturday'), findsOneWidget);
    await tester.scrollUntilVisible(find.text('Save Rules'), 200, scrollable: find.byType(Scrollable).first);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Save Rules'));
    await tester.pumpAndSettle();

    expect(capturedPutBody, isNotNull);
    final savedRules = capturedPutBody!['rules'] as Map<String, dynamic>;
    expect(savedRules['monday'], 'DOUBLE');
    expect(savedRules['saturday'], 'DOUBLE');
    expect(savedRules['tuesday'], 'NORMAL');
    expect(find.text('Attendance rules saved successfully.'), findsOneWidget);
  });

  testWidgets('Non-Owner roles see access guard on AttendanceRulesScreen', (tester) async {
    for (final role in ['EMPLOYEE', 'COMPUTER_OPERATOR']) {
      final auth = AuthProvider();
      auth.updateCurrentUser(
        Employee(
          id: 2,
          organizationId: 1,
          name: 'Staff Member',
          mobileNumber: '9876543211',
          category: role,
          categoryDisplay: role,
        ),
      );

      await tester.pumpWidget(
        ChangeNotifierProvider<AuthProvider>.value(
          value: auth,
          child: const MaterialApp(home: AttendanceRulesScreen()),
        ),
      );

      expect(find.text('Only the organization Owner can configure attendance rules.'), findsOneWidget);
      expect(find.text('Save Rules'), findsNothing);
    }
  });
}
