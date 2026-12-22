import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../core/theme/app_theme.dart';
import '../../models/models.dart';
import '../../providers/auth_provider.dart';
import '../../widgets/org_app_bar.dart';

class EmployeeReportScreen extends StatefulWidget {
  final Employee employee;

  const EmployeeReportScreen({super.key, required this.employee});

  @override
  State<EmployeeReportScreen> createState() => _EmployeeReportScreenState();
}

class _EmployeeReportScreenState extends State<EmployeeReportScreen> {
  static const _months = [
    'January',
    'February',
    'March',
    'April',
    'May',
    'June',
    'July',
    'August',
    'September',
    'October',
    'November',
    'December',
  ];

  late int _selectedYear;
  late int _selectedMonth;
  MonthlyAttendanceSummary? _report;
  bool _loading = true;
  String? _error;

  @override
  void initState() {
    super.initState();
    final now = DateTime.now();
    _selectedYear = now.year;
    _selectedMonth = now.month;
    _loadReport();
  }

  Future<void> _loadReport() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final res = await context.read<AuthProvider>().api.get(
        '/attendance/monitoring/employees/${widget.employee.id}/report/',
        query: {'year': _selectedYear.toString(), 'month': _selectedMonth.toString()},
      );
      if (mounted) {
        setState(() {
          _report = MonthlyAttendanceSummary.fromJson(res['report'] as Map<String, dynamic>);
          _loading = false;
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _error = e.toString();
          _loading = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final currentYear = DateTime.now().year;
    final years = List.generate(5, (i) => currentYear - 2 + i);

    return Scaffold(
      appBar: OrgAppBar(subtitle: '${widget.employee.name} • Attendance Report'),
      body: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          children: [
            Row(
              children: [
                Expanded(
                  child: DropdownButtonFormField<int>(
                    value: _selectedYear,
                    decoration: const InputDecoration(labelText: 'Year'),
                    items: years.map((y) => DropdownMenuItem(value: y, child: Text('$y'))).toList(),
                    onChanged: (val) {
                      if (val != null) {
                        setState(() => _selectedYear = val);
                        _loadReport();
                      }
                    },
                  ),
                ),
                const SizedBox(width: 10),
                Expanded(
                  flex: 2,
                  child: DropdownButtonFormField<int>(
                    value: _selectedMonth,
                    decoration: const InputDecoration(labelText: 'Month'),
                    items: List.generate(
                      12,
                      (idx) => DropdownMenuItem(value: idx + 1, child: Text(_months[idx])),
                    ),
                    onChanged: (val) {
                      if (val != null) {
                        setState(() => _selectedMonth = val);
                        _loadReport();
                      }
                    },
                  ),
                ),
              ],
            ),
            const SizedBox(height: 14),
            Expanded(
              child: _loading
                  ? const Center(child: CircularProgressIndicator())
                  : _error != null
                      ? Center(child: Text(_error!, style: const TextStyle(color: AppTheme.danger)))
                      : ListView(
                          children: [
                            Row(
                              children: [
                                Expanded(
                                  child: Card(
                                    color: const Color(0xFFECFDF5),
                                    child: Padding(
                                      padding: const EdgeInsets.all(16),
                                      child: Column(
                                        children: [
                                          const Text('Total Days Present', style: TextStyle(fontSize: 13, color: AppTheme.textSecondary)),
                                          const SizedBox(height: 6),
                                          Text(
                                            '${_report!.totalPresentDays}',
                                            style: const TextStyle(fontSize: 26, fontWeight: FontWeight.w800, color: AppTheme.success),
                                          ),
                                        ],
                                      ),
                                    ),
                                  ),
                                ),
                                const SizedBox(width: 10),
                                Expanded(
                                  child: Card(
                                    color: const Color(0xFFFEF2F2),
                                    child: Padding(
                                      padding: const EdgeInsets.all(16),
                                      child: Column(
                                        children: [
                                          const Text('Total Days Absent', style: TextStyle(fontSize: 13, color: AppTheme.textSecondary)),
                                          const SizedBox(height: 6),
                                          Text(
                                            '${_report!.totalAbsentDays}',
                                            style: const TextStyle(fontSize: 26, fontWeight: FontWeight.w800, color: AppTheme.danger),
                                          ),
                                        ],
                                      ),
                                    ),
                                  ),
                                ),
                              ],
                            ),
                            const SizedBox(height: 14),
                            const Text('Attendance History', style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700)),
                            const SizedBox(height: 8),
                            if (_report!.history.isEmpty)
                              const Card(
                                child: Padding(
                                  padding: EdgeInsets.all(20),
                                  child: Center(child: Text('No attendance records for this month.')),
                                ),
                              )
                            else
                              Card(
                                child: SingleChildScrollView(
                                  scrollDirection: Axis.horizontal,
                                  child: DataTable(
                                    columns: const [
                                      DataColumn(label: Text('Date', style: TextStyle(fontWeight: FontWeight.w700))),
                                      DataColumn(label: Text('Work Start', style: TextStyle(fontWeight: FontWeight.w700))),
                                      DataColumn(label: Text('Lunch Start', style: TextStyle(fontWeight: FontWeight.w700))),
                                      DataColumn(label: Text('Lunch End', style: TextStyle(fontWeight: FontWeight.w700))),
                                      DataColumn(label: Text('Work End', style: TextStyle(fontWeight: FontWeight.w700))),
                                      DataColumn(label: Text('Status', style: TextStyle(fontWeight: FontWeight.w700))),
                                    ],
                                    rows: _report!.history
                                        .map(
                                          (r) => DataRow(
                                            cells: [
                                              DataCell(Text(r.date)),
                                              DataCell(Text(r.workStart)),
                                              DataCell(Text(r.lunchStart)),
                                              DataCell(Text(r.lunchEnd)),
                                              DataCell(Text(r.workEnd)),
                                              DataCell(
                                                Text(
                                                  '${r.hasManualEntries ? '${r.statusLabel} (Manual)' : r.statusLabel}'
                                                  '${r.deductionRule == 'DOUBLE' && (r.status == 'FULL_ABSENT' || r.status == 'HALF_DAY') ? ' (2x Deduction)' : ''}',
                                                ),
                                              ),
                                            ],
                                          ),
                                        )
                                        .toList(),
                                  ),
                                ),
                              ),
                          ],
                        ),
            ),
          ],
        ),
      ),
    );
  }
}
