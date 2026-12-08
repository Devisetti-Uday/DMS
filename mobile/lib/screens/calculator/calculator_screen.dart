import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:intl/intl.dart';

import '../../core/theme/app_theme.dart';
import '../../widgets/org_app_bar.dart';

/// Cash Denomination Calculator (in-memory only; no persistence or backend API).
class CalculatorScreen extends StatefulWidget {
  const CalculatorScreen({super.key});

  @override
  State<CalculatorScreen> createState() => _CalculatorScreenState();
}

class _CalculatorScreenState extends State<CalculatorScreen> {
  static const List<int> _denominations = [2000, 500, 200, 100, 50, 20, 10];

  late final Map<int, TextEditingController> _controllers;
  final NumberFormat _inrFormat = NumberFormat.currency(
    locale: 'en_IN',
    symbol: '₹',
    decimalDigits: 0,
  );

  @override
  void initState() {
    super.initState();
    _controllers = {
      for (final d in _denominations) d: TextEditingController(),
    };
  }

  @override
  void dispose() {
    for (final ctrl in _controllers.values) {
      ctrl.dispose();
    }
    super.dispose();
  }

  int _qtyFor(int denom) {
    final text = _controllers[denom]!.text.trim();
    if (text.isEmpty) return 0;
    final parsed = int.tryParse(text) ?? 0;
    return parsed < 0 ? 0 : parsed;
  }

  int _amountFor(int denom) => denom * _qtyFor(denom);

  int get _notesTotal => _denominations.fold(0, (sum, d) => sum + _qtyFor(d));

  int get _completeTotal => _denominations.fold(0, (sum, d) => sum + _amountFor(d));

  void _clearAll() {
    for (final ctrl in _controllers.values) {
      ctrl.clear();
    }
    setState(() {});
  }

  @override
  Widget build(BuildContext context) {
    final notesTotal = _notesTotal;
    final completeTotal = _completeTotal;

    return Scaffold(
      appBar: OrgAppBar(
        subtitle: 'Cash Calculator',
        actions: [
          TextButton.icon(
            onPressed: _clearAll,
            icon: const Icon(Icons.refresh, size: 18, color: AppTheme.danger),
            label: const Text('Clear', style: TextStyle(color: AppTheme.danger, fontWeight: FontWeight.w700)),
          ),
        ],
      ),
      body: SingleChildScrollView(
        padding: const EdgeInsets.all(14),
        child: Column(
          children: [
            Card(
              child: Padding(
                padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
                child: Column(
                  children: [
                    const Row(
                      children: [
                        Expanded(
                          flex: 3,
                          child: Text('Denomination', style: TextStyle(fontWeight: FontWeight.w700, color: AppTheme.textSecondary)),
                        ),
                        Expanded(
                          flex: 3,
                          child: Text('Quantity', textAlign: TextAlign.center, style: TextStyle(fontWeight: FontWeight.w700, color: AppTheme.textSecondary)),
                        ),
                        Expanded(
                          flex: 4,
                          child: Text('Amount', textAlign: TextAlign.end, style: TextStyle(fontWeight: FontWeight.w700, color: AppTheme.textSecondary)),
                        ),
                      ],
                    ),
                    const Divider(height: 18),
                    ..._denominations.map((denom) {
                      final amount = _amountFor(denom);
                      return Padding(
                        padding: const EdgeInsets.symmetric(vertical: 6),
                        child: Row(
                          children: [
                            Expanded(
                              flex: 3,
                              child: Text(
                                _inrFormat.format(denom),
                                style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700),
                              ),
                            ),
                            Expanded(
                              flex: 3,
                              child: TextField(
                                controller: _controllers[denom],
                                textAlign: TextAlign.center,
                                keyboardType: TextInputType.number,
                                inputFormatters: [FilteringTextInputFormatter.digitsOnly],
                                decoration: const InputDecoration(
                                  hintText: '0',
                                  isDense: true,
                                  contentPadding: EdgeInsets.symmetric(horizontal: 8, vertical: 10),
                                ),
                                onChanged: (_) => setState(() {}),
                              ),
                            ),
                            Expanded(
                              flex: 4,
                              child: Text(
                                _inrFormat.format(amount),
                                textAlign: TextAlign.end,
                                style: TextStyle(
                                  fontSize: 15,
                                  fontWeight: FontWeight.w700,
                                  color: amount > 0 ? AppTheme.primary : AppTheme.textSecondary,
                                ),
                              ),
                            ),
                          ],
                        ),
                      );
                    }),
                    const Divider(height: 22),
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        const Text('Notes Total', style: TextStyle(fontSize: 15, fontWeight: FontWeight.w600)),
                        Text(
                          '$notesTotal',
                          key: const Key('calculator_notes_total'),
                          style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700),
                        ),
                      ],
                    ),
                    const SizedBox(height: 10),
                    Container(
                      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
                      decoration: BoxDecoration(
                        color: AppTheme.primary.withValues(alpha: 0.08),
                        borderRadius: BorderRadius.circular(10),
                      ),
                      child: Row(
                        mainAxisAlignment: MainAxisAlignment.spaceBetween,
                        children: [
                          const Text('Complete Total', style: TextStyle(fontSize: 16, fontWeight: FontWeight.w800)),
                          Text(
                            _inrFormat.format(completeTotal),
                            key: const Key('calculator_complete_total'),
                            style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w800, color: AppTheme.primary),
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
