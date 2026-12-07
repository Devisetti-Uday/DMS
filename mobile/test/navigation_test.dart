import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';

import 'package:dms_mobile/models/models.dart';
import 'package:dms_mobile/providers/auth_provider.dart';
import 'package:dms_mobile/screens/main_shell_screen.dart';
import 'package:dms_mobile/screens/profile/my_profile_screen.dart';
import 'package:dms_mobile/screens/profile/profile_screen.dart';

void main() {
  AuthProvider authForRole(String category, String display) {
    final auth = AuthProvider();
    auth.updateCurrentUser(
      Employee(
        id: 1,
        organizationId: 1,
        name: 'Test User',
        mobileNumber: '9876543210',
        category: category,
        categoryDisplay: display,
      ),
    );
    return auth;
  }

  testWidgets(
      'Owner bottom navigation has Attendance, Employees, and Profile only',
      (tester) async {
    await tester.pumpWidget(
      ChangeNotifierProvider<AuthProvider>.value(
        value: authForRole('OWNER', 'Owner'),
        child: const MaterialApp(home: MainShellScreen()),
      ),
    );

    expect(
      find.descendant(
        of: find.byType(BottomNavigationBar),
        matching: find.text('Attendance'),
      ),
      findsOneWidget,
    );
    expect(
      find.descendant(
        of: find.byType(BottomNavigationBar),
        matching: find.text('Employees'),
      ),
      findsOneWidget,
    );
    expect(
      find.descendant(
        of: find.byType(BottomNavigationBar),
        matching: find.text('Profile'),
      ),
      findsOneWidget,
    );
    expect(find.text('Order'), findsNothing);
    expect(find.text('Calculator'), findsNothing);
  });

  testWidgets('Employee bottom navigation has Attendance and Profile only',
      (tester) async {
    await tester.pumpWidget(
      ChangeNotifierProvider<AuthProvider>.value(
        value: authForRole('EMPLOYEE', 'Employee'),
        child: const MaterialApp(home: MainShellScreen()),
      ),
    );

    expect(
      find.descendant(
        of: find.byType(BottomNavigationBar),
        matching: find.text('Attendance'),
      ),
      findsOneWidget,
    );
    expect(
      find.descendant(
        of: find.byType(BottomNavigationBar),
        matching: find.text('Profile'),
      ),
      findsOneWidget,
    );
    expect(find.text('Employees'), findsNothing);
    expect(find.text('Order'), findsNothing);
    expect(find.text('Calculator'), findsNothing);
  });

  testWidgets(
      'Computer Operator bottom navigation has Attendance and Profile only',
      (tester) async {
    await tester.pumpWidget(
      ChangeNotifierProvider<AuthProvider>.value(
        value: authForRole('COMPUTER_OPERATOR', 'Computer Operator'),
        child: const MaterialApp(home: MainShellScreen()),
      ),
    );

    expect(
      find.descendant(
        of: find.byType(BottomNavigationBar),
        matching: find.text('Attendance'),
      ),
      findsOneWidget,
    );
    expect(
      find.descendant(
        of: find.byType(BottomNavigationBar),
        matching: find.text('Profile'),
      ),
      findsOneWidget,
    );
    expect(find.text('Employees'), findsNothing);
    expect(find.text('Order'), findsNothing);
    expect(find.text('Calculator'), findsNothing);
  });

  testWidgets(
      'Owner Profile shows View Organization QR Code and no profile picture controls',
      (tester) async {
    await tester.pumpWidget(
      ChangeNotifierProvider<AuthProvider>.value(
        value: authForRole('OWNER', 'Owner'),
        child: const MaterialApp(home: ProfileScreen()),
      ),
    );

    expect(find.text('View Organization QR Code'), findsOneWidget);
    expect(find.text('My Profile'), findsOneWidget);
    expect(find.text('Change Profile Picture'), findsNothing);
    expect(find.text('Add Profile Picture'), findsNothing);
  });

  testWidgets(
      'Staff Profile is read-only and hides Organization QR Code and profile picture controls',
      (tester) async {
    for (final role in [
      ['EMPLOYEE', 'Employee'],
      ['COMPUTER_OPERATOR', 'Computer Operator'],
    ]) {
      await tester.pumpWidget(
        ChangeNotifierProvider<AuthProvider>.value(
          value: authForRole(role[0], role[1]),
          child: const MaterialApp(home: ProfileScreen()),
        ),
      );

      expect(find.text('View Organization QR Code'), findsNothing);
      expect(find.text('Change Profile Picture'), findsNothing);
      expect(find.text('Add Profile Picture'), findsNothing);
      expect(find.byType(TextField), findsNothing);
    }
  });

  testWidgets('MyProfileScreen is strictly read-only', (tester) async {
    await tester.pumpWidget(
      ChangeNotifierProvider<AuthProvider>.value(
        value: authForRole('OWNER', 'Owner'),
        child: const MaterialApp(home: MyProfileScreen()),
      ),
    );

    expect(find.text('Test User'), findsOneWidget);
    expect(find.text('9876543210'), findsOneWidget);
    expect(find.byType(TextField), findsNothing);
    expect(find.text('Save Personal Details'), findsNothing);
    expect(find.text('Change Profile Picture'), findsNothing);
  });
}
