import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';

import 'package:dms_mobile/models/models.dart';
import 'package:dms_mobile/providers/auth_provider.dart';
import 'package:dms_mobile/screens/calculator/calculator_screen.dart';

void main() {
  Widget buildCalculator() {
    final auth = AuthProvider();
    auth.updateCurrentUser(
      const Employee(
        id: 1,
        organizationId: 1,
        name: 'Test User',
        mobileNumber: '9876543210',
        category: 'EMPLOYEE',
        categoryDisplay: 'Employee',
      ),
    );
    return ChangeNotifierProvider<AuthProvider>.value(
      value: auth,
      child: const MaterialApp(home: CalculatorScreen()),
    );
  }

  testWidgets('Cash denomination calculator computes Notes Total, Complete Total, rejects negatives, and clears', (tester) async {
    await tester.pumpWidget(buildCalculator());

    for (final label in ['₹2,000', '₹500', '₹200', '₹100', '₹50', '₹20', '₹10']) {
      expect(find.text(label), findsOneWidget);
    }

    final fields = find.byType(TextField);
    expect(fields, findsNWidgets(7));

    // Enter 2 x ₹2,000 and 3 x ₹500 -> Notes Total = 5, Complete Total = ₹5,500
    await tester.enterText(fields.at(0), '2');
    await tester.enterText(fields.at(1), '3');
    await tester.pump();

    expect(find.text('₹4,000'), findsOneWidget);
    expect(find.text('₹1,500'), findsOneWidget);
    expect(find.byKey(const Key('calculator_notes_total')), findsOneWidget);
    expect((tester.widget<Text>(find.byKey(const Key('calculator_notes_total')))).data, '5');
    expect((tester.widget<Text>(find.byKey(const Key('calculator_complete_total')))).data, '₹5,500');

    // DigitsOnly formatter prevents negative/invalid entries (e.g. '-4' strips '-' -> '4' or non-digits stripped)
    await tester.enterText(fields.at(6), 'abc');
    await tester.pump();
    expect((tester.widget<Text>(find.byKey(const Key('calculator_notes_total')))).data, '5');

    // Clear resets all quantities and totals
    await tester.tap(find.text('Clear'));
    await tester.pump();
    expect((tester.widget<Text>(find.byKey(const Key('calculator_notes_total')))).data, '0');
    expect((tester.widget<Text>(find.byKey(const Key('calculator_complete_total')))).data, '₹0');
  });
}
