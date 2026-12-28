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

  Finder navText(String label) => find.descendant(
        of: find.byType(BottomNavigationBar),
        matching: find.text(label),
      );

  testWidgets(
    'Owner bottom navigation has Attendance, Employees, Calculator, and Profile',
    (tester) async {
      await tester.pumpWidget(
        ChangeNotifierProvider<AuthProvider>.value(
          value: authForRole('OWNER', 'Owner'),
          child: const MaterialApp(home: MainShellScreen()),
        ),
      );

      expect(navText('Attendance'), findsOneWidget);
      expect(navText('Employees'), findsOneWidget);
      expect(navText('Calculator'), findsOneWidget);
      expect(navText('Profile'), findsOneWidget);
      expect(navText('Order'), findsNothing);
    },
  );

  testWidgets(
    'Employee bottom navigation has Attendance, Calculator, and Profile',
    (tester) async {
      await tester.pumpWidget(
        ChangeNotifierProvider<AuthProvider>.value(
          value: authForRole('EMPLOYEE', 'Employee'),
          child: const MaterialApp(home: MainShellScreen()),
        ),
      );

      expect(navText('Attendance'), findsOneWidget);
      expect(navText('Calculator'), findsOneWidget);
      expect(navText('Profile'), findsOneWidget);
      expect(navText('Employees'), findsNothing);
      expect(navText('Order'), findsNothing);
    },
  );

  testWidgets(
    'Computer Operator bottom navigation has Attendance, Calculator, and Profile',
    (tester) async {
      await tester.pumpWidget(
        ChangeNotifierProvider<AuthProvider>.value(
          value: authForRole('COMPUTER_OPERATOR', 'Computer Operator'),
          child: const MaterialApp(home: MainShellScreen()),
        ),
      );

      expect(navText('Attendance'), findsOneWidget);
      expect(navText('Calculator'), findsOneWidget);
      expect(navText('Profile'), findsOneWidget);
      expect(navText('Employees'), findsNothing);
      expect(navText('Order'), findsNothing);
    },
  );

  testWidgets(
    'Owner Profile shows organization settings and no profile picture controls',
    (tester) async {
      await tester.pumpWidget(
        ChangeNotifierProvider<AuthProvider>.value(
          value: authForRole('OWNER', 'Owner'),
          child: const MaterialApp(home: ProfileScreen()),
        ),
      );

      // Options near the top of the Owner Profile.
      expect(find.text('My Profile'), findsOneWidget);
      expect(find.text('Employee Management'), findsOneWidget);
      expect(find.text('Organization Email'), findsOneWidget);

      // Scroll to Attendance Rules.
      await tester.scrollUntilVisible(
        find.text('Attendance Rules'),
        300,
        scrollable: find.byType(Scrollable).first,
      );
      expect(find.text('Attendance Rules'), findsOneWidget);

      // Scroll to Organization QR Code.
      await tester.scrollUntilVisible(
        find.text('View Organization QR Code'),
        300,
        scrollable: find.byType(Scrollable).first,
      );
      expect(find.text('View Organization QR Code'), findsOneWidget);

      expect(find.text('Change Profile Picture'), findsNothing);
      expect(find.text('Add Profile Picture'), findsNothing);
    },
  );

  testWidgets(
    'Staff Profile is read-only and hides Owner-only options',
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
        expect(find.text('Attendance Rules'), findsNothing);
        expect(find.text('Organization Email'), findsNothing);
        expect(find.text('Employee Management'), findsNothing);
        expect(find.text('Change Profile Picture'), findsNothing);
        expect(find.text('Add Profile Picture'), findsNothing);
        expect(find.byType(TextField), findsNothing);
      }
    },
  );

  testWidgets(
    'MyProfileScreen is strictly read-only',
    (tester) async {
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
    },
  );
}
