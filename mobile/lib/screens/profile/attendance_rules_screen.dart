import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../core/theme/app_theme.dart';
import '../../models/models.dart';
import '../../providers/auth_provider.dart';
import '../../widgets/org_app_bar.dart';

class _RuleRowItem {
  String dayKey;
  String rule;

  _RuleRowItem({required this.dayKey, required this.rule});
}

/// Owner-only screen for configuring per-weekday Normal (1x) vs Double (2x) absence deduction rules.
class AttendanceRulesScreen extends StatefulWidget {
  const AttendanceRulesScreen({super.key});

  @override
  State<AttendanceRulesScreen> createState() => _AttendanceRulesScreenState();
}

class _AttendanceRulesScreenState extends State<AttendanceRulesScreen> {
  List<_RuleRowItem> _rows = OrganizationAttendanceRules.weekdayKeys
      .map((day) => _RuleRowItem(dayKey: day, rule: 'NORMAL'))
      .toList();
  bool _loading = true;
  bool _saving = false;
  String? _error;
  String? _updatedByName;

  @override
  void initState() {
    super.initState();
    _loadRules();
  }

  Future<void> _loadRules() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final res = await context.read<AuthProvider>().api.get('/attendance/rules/');
      final parsed = OrganizationAttendanceRules.fromJson(res);
      if (!mounted) return;
      setState(() {
        _rows = OrganizationAttendanceRules.weekdayKeys
            .map((day) => _RuleRowItem(dayKey: day, rule: parsed.rules[day] ?? 'NORMAL'))
            .toList();
        _updatedByName = parsed.updatedByName;
        _loading = false;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _error = e.toString();
        _loading = false;
      });
    }
  }

  void _onDayChanged(int rowIndex, String? newDayKey) {
    if (newDayKey == null) return;
    final currentDay = _rows[rowIndex].dayKey;
    if (currentDay == newDayKey) return;

    setState(() {
      final swapIdx = _rows.indexWhere((r) => r.dayKey == newDayKey);
      if (swapIdx != -1) {
        final existingRule = _rows[swapIdx].rule;
        _rows[swapIdx].dayKey = currentDay;
        _rows[swapIdx].rule = _rows[rowIndex].rule;
        _rows[rowIndex].dayKey = newDayKey;
        _rows[rowIndex].rule = existingRule;
      } else {
        _rows[rowIndex].dayKey = newDayKey;
      }
    });
  }

  Future<void> _saveRules() async {
    setState(() => _saving = true);
    try {
      final payloadRules = <String, String>{
        for (final row in _rows) row.dayKey: row.rule,
      };
      final res = await context.read<AuthProvider>().api.put(
        '/attendance/rules/',
        {'rules': payloadRules},
      );
      final parsed = OrganizationAttendanceRules.fromJson(res);
      if (!mounted) return;
      setState(() {
        _rows = OrganizationAttendanceRules.weekdayKeys
            .map((day) => _RuleRowItem(dayKey: day, rule: parsed.rules[day] ?? 'NORMAL'))
            .toList();
        _updatedByName = parsed.updatedByName;
        _saving = false;
      });
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text((res['detail'] ?? 'Attendance rules saved successfully.').toString()),
          backgroundColor: AppTheme.success,
        ),
      );
    } catch (e) {
      if (!mounted) return;
      setState(() => _saving = false);
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(e.toString()),
          backgroundColor: AppTheme.danger,
        ),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final user = context.watch<AuthProvider>().currentUser;
    if (user == null || !user.isOwner) {
      return const Scaffold(
        appBar: OrgAppBar(subtitle: 'Attendance Rules'),
        body: Center(
          child: Padding(
            padding: EdgeInsets.all(24),
            child: Text('Only the organization Owner can configure attendance rules.'),
          ),
        ),
      );
    }

    return Scaffold(
      appBar: const OrgAppBar(subtitle: 'Attendance Rules'),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : _error != null
              ? Center(
                  child: Padding(
                    padding: const EdgeInsets.all(20),
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Text(_error!, textAlign: TextAlign.center, style: const TextStyle(color: AppTheme.danger)),
                        const SizedBox(height: 12),
                        ElevatedButton(onPressed: _loadRules, child: const Text('Retry')),
                      ],
                    ),
                  ),
                )
              : RefreshIndicator(
                  onRefresh: _loadRules,
                  child: ListView(
                    padding: const EdgeInsets.all(16),
                    children: [
                      Card(
                        color: const Color(0xFFEFF6FF),
                        child: Padding(
                          padding: const EdgeInsets.all(14),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              const Row(
                                children: [
                                  Icon(Icons.rule, color: AppTheme.primary),
                                  SizedBox(width: 8),
                                  Expanded(
                                    child: Text(
                                      'Double Absence Deduction Policy',
                                      style: TextStyle(fontWeight: FontWeight.w700, fontSize: 15),
                                    ),
                                  ),
                                ],
                              ),
                              const SizedBox(height: 6),
                              const Text(
                                'Normal: Full-day leave = 1 day absent, Half-day leave = 0.5 day absent.\n'
                                'Double: Full-day leave = 2 days absent, Half-day leave = 1 day absent.\n'
                                'Present days and holidays are never affected.',
                                style: TextStyle(fontSize: 13, color: AppTheme.textSecondary, height: 1.4),
                              ),
                              if (_updatedByName != null && _updatedByName!.isNotEmpty) ...[
                                const SizedBox(height: 6),
                                Text(
                                  'Last updated by $_updatedByName',
                                  style: const TextStyle(fontSize: 12, color: AppTheme.primary, fontWeight: FontWeight.w600),
                                ),
                              ],
                            ],
                          ),
                        ),
                      ),
                      const SizedBox(height: 12),
                      ...List.generate(_rows.length, (index) {
                        final row = _rows[index];
                        final isDouble = row.rule == 'DOUBLE';
                        return Padding(
                          padding: const EdgeInsets.only(bottom: 10),
                          child: Card(
                            child: Padding(
                              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
                              child: Row(
                                children: [
                                  Expanded(
                                    flex: 3,
                                    child: DropdownButtonFormField<String>(
                                      value: row.dayKey,
                                      decoration: const InputDecoration(
                                        labelText: 'Day',
                                        isDense: true,
                                      ),
                                      items: OrganizationAttendanceRules.weekdayKeys
                                          .map(
                                            (day) => DropdownMenuItem(
                                              value: day,
                                              child: Text(OrganizationAttendanceRules.weekdayLabels[day]!),
                                            ),
                                          )
                                          .toList(),
                                      onChanged: _saving ? null : (val) => _onDayChanged(index, val),
                                    ),
                                  ),
                                  const SizedBox(width: 10),
                                  Expanded(
                                    flex: 2,
                                    child: DropdownButtonFormField<String>(
                                      value: row.rule,
                                      decoration: InputDecoration(
                                        labelText: 'Rule',
                                        isDense: true,
                                        suffixIcon: isDouble
                                            ? const Icon(Icons.looks_two, color: AppTheme.warning, size: 18)
                                            : null,
                                      ),
                                      items: const [
                                        DropdownMenuItem(value: 'NORMAL', child: Text('Normal')),
                                        DropdownMenuItem(value: 'DOUBLE', child: Text('Double')),
                                      ],
                                      onChanged: _saving
                                          ? null
                                          : (val) {
                                              if (val != null) {
                                                setState(() => row.rule = val);
                                              }
                                            },
                                    ),
                                  ),
                                ],
                              ),
                            ),
                          ),
                        );
                      }),
                      const SizedBox(height: 14),
                      ElevatedButton.icon(
                        style: ElevatedButton.styleFrom(
                          minimumSize: const Size(double.infinity, 48),
                        ),
                        onPressed: _saving ? null : _saveRules,
                        icon: _saving
                            ? const SizedBox(
                                width: 18,
                                height: 18,
                                child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white),
                              )
                            : const Icon(Icons.save),
                        label: Text(_saving ? 'Saving...' : 'Save Rules'),
                      ),
                    ],
                  ),
                ),
    );
  }
}
