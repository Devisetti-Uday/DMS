import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../core/theme/app_theme.dart';
import '../../models/models.dart';
import '../../providers/auth_provider.dart';
import '../../widgets/org_app_bar.dart';

/// Owner-only screen for recording and editing current or historical employee attendance (IST).
class ManualAttendanceScreen extends StatefulWidget {
  final int? initialEmployeeId;
  final String? initialDate;

  const ManualAttendanceScreen({
    super.key,
    this.initialEmployeeId,
    this.initialDate,
  });

  @override
  State<ManualAttendanceScreen> createState() => _ManualAttendanceScreenState();
}

class _ManualAttendanceScreenState extends State<ManualAttendanceScreen> {
  static const List<MapEntry<String, String>> _timingFields = [
    MapEntry('work_start', 'Work Start'),
    MapEntry('lunch_start', 'Lunch Start'),
    MapEntry('lunch_end', 'Lunch End'),
    MapEntry('work_end', 'Work End'),
  ];

  bool _loadingEmployees = true;
  bool _loadingDay = false;
  bool _saving = false;
  String? _error;

  List<Employee> _employees = [];
  int? _selectedEmployeeId;
  late String _selectedDateStr;
  String _todayIstStr = '';
  String _earliestRetentionStr = '';

  bool _isHoliday = false;
  String? _holidayTitle;
  String _initialAttendanceStatus = 'NORMAL';
  String _selectedAttendanceStatus = 'NORMAL';
  String _dailyStatusDisplay = 'Not Recorded';

  final Map<String, TimeOfDay?> _times = {
    'work_start': null,
    'lunch_start': null,
    'lunch_end': null,
    'work_end': null,
  };
  final Map<String, String?> _sources = {
    'work_start': null,
    'lunch_start': null,
    'lunch_end': null,
    'work_end': null,
  };
  List<ManualAttendanceAuditModel> _audits = [];

  @override
  void initState() {
    super.initState();
    final now = DateTime.now();
    _selectedDateStr = widget.initialDate ??
        '${now.year}-${now.month.toString().padLeft(2, '0')}-${now.day.toString().padLeft(2, '0')}';
    _loadEmployees();
  }

  Future<void> _loadEmployees() async {
    setState(() {
      _loadingEmployees = true;
      _error = null;
    });
    try {
      final res = await context.read<AuthProvider>().api.get('/employees/');
      final list = (res['employees'] as List<dynamic>? ?? [])
          .map((e) => Employee.fromJson(e as Map<String, dynamic>))
          .where((e) => e.isActive && !e.isOwner)
          .toList();

      int? chosenId = widget.initialEmployeeId;
      if (chosenId == null || !list.any((e) => e.id == chosenId)) {
        chosenId = list.isNotEmpty ? list.first.id : null;
      }

      if (mounted) {
        setState(() {
          _employees = list;
          _selectedEmployeeId = chosenId;
          _loadingEmployees = false;
        });
        if (chosenId != null) {
          await _loadEmployeeDay();
        }
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _error = e.toString();
          _loadingEmployees = false;
        });
      }
    }
  }

  Future<void> _loadEmployeeDay() async {
    if (_selectedEmployeeId == null) return;
    setState(() {
      _loadingDay = true;
      _error = null;
    });
    try {
      final res = await context.read<AuthProvider>().api.get(
        '/attendance/monitoring/employee-day/',
        query: {
          'employee_id': _selectedEmployeeId.toString(),
          'date': _selectedDateStr,
        },
      );

      final timingsMap = Map<String, dynamic>.from(res['timings'] as Map? ?? {});
      final auditsList = (res['audit_history'] as List<dynamic>? ?? [])
          .map((e) => ManualAttendanceAuditModel.fromJson(e as Map<String, dynamic>))
          .toList();

      if (mounted) {
        setState(() {
          _todayIstStr = (res['today_ist'] ?? _selectedDateStr) as String;
          _earliestRetentionStr = (res['retention_earliest_date'] ?? _selectedDateStr) as String;
          _isHoliday = (res['is_holiday'] ?? false) as bool;
          _holidayTitle = res['holiday_title'] as String?;
          _initialAttendanceStatus = (res['attendance_status'] ?? 'NORMAL') as String;
          _selectedAttendanceStatus = _initialAttendanceStatus;
          _dailyStatusDisplay = (res['daily_status_display'] ?? 'Not Recorded') as String;

          for (final entry in _timingFields) {
            final key = entry.key;
            final info = timingsMap[key] as Map<String, dynamic>?;
            if (info != null) {
              _times[key] = _parse24h(info['time_24h']?.toString());
              _sources[key] = info['source']?.toString();
            } else {
              _times[key] = null;
              _sources[key] = null;
            }
          }
          _audits = auditsList;
          _loadingDay = false;
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _error = e.toString();
          _loadingDay = false;
        });
      }
    }
  }

  TimeOfDay? _parse24h(String? raw) {
    if (raw == null || !raw.contains(':')) return null;
    final parts = raw.split(':');
    final h = int.tryParse(parts[0]);
    final m = int.tryParse(parts[1]);
    if (h == null || m == null) return null;
    return TimeOfDay(hour: h, minute: m);
  }

  String? _format24h(TimeOfDay? t) {
    if (t == null) return null;
    return '${t.hour.toString().padLeft(2, '0')}:${t.minute.toString().padLeft(2, '0')}';
  }

  String _format12h(TimeOfDay? t) {
    if (t == null) return 'Not set';
    final hour12 = t.hourOfPeriod == 0 ? 12 : t.hourOfPeriod;
    final period = t.period == DayPeriod.am ? 'AM' : 'PM';
    return '${hour12.toString().padLeft(2, '0')}:${t.minute.toString().padLeft(2, '0')} $period';
  }

  bool _isProtected(String key) {
    final src = _sources[key];
    return src == 'QR' || src == 'WORK_OUTSIDE';
  }

  String _sourceLabel(String? src) {
    switch (src) {
      case 'QR':
        return 'QR Verified (Locked)';
      case 'WORK_OUTSIDE':
        return 'Work Outside (Locked)';
      case 'MANUAL_OWNER':
        return 'Manual (Owner)';
      default:
        return 'Not Recorded';
    }
  }

  Future<void> _pickDate() async {
    final current = DateTime.tryParse(_selectedDateStr) ?? DateTime.now();
    final today = DateTime.tryParse(_todayIstStr) ?? DateTime.now();
    final earliest = DateTime.tryParse(_earliestRetentionStr) ??
        DateTime(today.year, today.month - 3, 1);

    final picked = await showDatePicker(
      context: context,
      initialDate: current.isAfter(today)
          ? today
          : (current.isBefore(earliest) ? earliest : current),
      firstDate: earliest,
      lastDate: today,
    );
    if (picked != null && mounted) {
      final str =
          '${picked.year}-${picked.month.toString().padLeft(2, '0')}-${picked.day.toString().padLeft(2, '0')}';
      setState(() => _selectedDateStr = str);
      await _loadEmployeeDay();
    }
  }

  Future<void> _pickTime(String key, String label) async {
    if (_isProtected(key) || _isHoliday || _selectedAttendanceStatus == 'FULL_ABSENT') return;
    final picked = await showTimePicker(
      context: context,
      initialTime: _times[key] ?? const TimeOfDay(hour: 9, minute: 0),
      helpText: '$label (Asia/Kolkata IST)',
    );
    if (picked != null && mounted) {
      setState(() => _times[key] = picked);
    }
  }

  Future<void> _save() async {
    if (_selectedEmployeeId == null || _isHoliday) return;

    final isFullAbsent = _selectedAttendanceStatus == 'FULL_ABSENT';
    final isHalfDay = _selectedAttendanceStatus == 'HALF_DAY';
    final statusChanged = _selectedAttendanceStatus != _initialAttendanceStatus;

    bool confirmed = false;
    if (isFullAbsent || isHalfDay || statusChanged) {
      final hasExistingTimings = _times.values.any((t) => t != null);
      String promptMsg;
      if (isFullAbsent) {
        promptMsg = hasExistingTimings
            ? 'Marking Full-Day Absent for $_selectedDateStr will clear active work timings '
                'for this date (previous timings are saved in the audit log). Continue?'
            : 'Confirm marking Full-Day Absent for $_selectedDateStr?';
      } else if (isHalfDay) {
        promptMsg =
            'Confirm marking Half-Day Absent (0.5 present / 0.5 absent) for $_selectedDateStr?';
      } else {
        promptMsg = 'Confirm changing attendance status for $_selectedDateStr?';
      }

      final ok = await showDialog<bool>(
        context: context,
        builder: (ctx) => AlertDialog(
          title: const Text('Confirm Attendance Change'),
          content: Text(promptMsg),
          actions: [
            TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancel')),
            ElevatedButton(
              style: ElevatedButton.styleFrom(minimumSize: const Size(110, 40)),
              onPressed: () => Navigator.pop(ctx, true),
              child: const Text('Confirm'),
            ),
          ],
        ),
      );
      if (ok != true || !mounted) return;
      confirmed = true;
    }

    setState(() => _saving = true);
    try {
      final payload = <String, dynamic>{
        'employee_id': _selectedEmployeeId,
        'date': _selectedDateStr,
        'attendance_status': _selectedAttendanceStatus,
        'confirm': confirmed,
      };
      if (!isFullAbsent) {
        for (final entry in _timingFields) {
          final key = entry.key;
          if (!_isProtected(key)) {
            payload[key] = _format24h(_times[key]);
          }
        }
      }

      final res = await context.read<AuthProvider>().api.post(
        '/attendance/monitoring/manual-entry/',
        payload,
      );
      if (mounted) {
        setState(() => _saving = false);
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text(res['detail']?.toString() ?? 'Attendance saved.')),
        );
        await _loadEmployeeDay();
      }
    } catch (e) {
      if (mounted) {
        setState(() => _saving = false);
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.toString())));
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final isFullAbsent = _selectedAttendanceStatus == 'FULL_ABSENT';

    return Scaffold(
      appBar: const OrgAppBar(subtitle: 'Manual Attendance Entry'),
      body: _loadingEmployees
          ? const Center(child: CircularProgressIndicator())
          : _employees.isEmpty
              ? const Center(
                  child: Padding(
                    padding: EdgeInsets.all(20),
                    child: Text('No active employees or computer operators found.'),
                  ),
                )
              : SingleChildScrollView(
                  padding: const EdgeInsets.all(14),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      // Employee & Date Selection Card
                      Card(
                        child: Padding(
                          padding: const EdgeInsets.all(14),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.stretch,
                            children: [
                              DropdownButtonFormField<int>(
                                value: _selectedEmployeeId,
                                decoration: const InputDecoration(
                                  labelText: 'Select Employee (IST)',
                                  prefixIcon: Icon(Icons.person_outline),
                                ),
                                items: _employees
                                    .map(
                                      (emp) => DropdownMenuItem<int>(
                                        value: emp.id,
                                        child: Text('${emp.name} (${emp.categoryDisplay})'),
                                      ),
                                    )
                                    .toList(),
                                onChanged: (val) {
                                  if (val != null && val != _selectedEmployeeId) {
                                    setState(() => _selectedEmployeeId = val);
                                    _loadEmployeeDay();
                                  }
                                },
                              ),
                              const SizedBox(height: 12),
                              InkWell(
                                onTap: _pickDate,
                                child: InputDecorator(
                                  decoration: const InputDecoration(
                                    labelText: 'Attendance Date (IST)',
                                    prefixIcon: Icon(Icons.calendar_today),
                                    suffixIcon: Icon(Icons.edit_calendar),
                                  ),
                                  child: Text(
                                    _selectedDateStr,
                                    style: const TextStyle(fontSize: 15, fontWeight: FontWeight.w700),
                                  ),
                                ),
                              ),
                              const SizedBox(height: 8),
                              Text(
                                'Current Status: $_dailyStatusDisplay',
                                style: const TextStyle(
                                  fontSize: 13,
                                  fontWeight: FontWeight.w600,
                                  color: AppTheme.textSecondary,
                                ),
                              ),
                            ],
                          ),
                        ),
                      ),
                      if (_error != null) ...[
                        const SizedBox(height: 10),
                        Card(
                          color: AppTheme.danger.withValues(alpha: 0.08),
                          child: Padding(
                            padding: const EdgeInsets.all(12),
                            child: Text(_error!, style: const TextStyle(color: AppTheme.danger)),
                          ),
                        ),
                      ],
                      if (_loadingDay) ...[
                        const SizedBox(height: 24),
                        const Center(child: CircularProgressIndicator()),
                      ] else ...[
                        if (_isHoliday) ...[
                          const SizedBox(height: 10),
                          Card(
                            color: AppTheme.primary.withValues(alpha: 0.1),
                            child: Padding(
                              padding: const EdgeInsets.all(14),
                              child: Text(
                                'Organization Holiday: ${_holidayTitle ?? 'Holiday'}. '
                                'Holiday dates are excluded from present/absent attendance.',
                                style: const TextStyle(color: AppTheme.primary, fontWeight: FontWeight.w700),
                              ),
                            ),
                          ),
                        ],
                        const SizedBox(height: 12),
                        // Timing Fields Card
                        Card(
                          child: Padding(
                            padding: const EdgeInsets.all(14),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                const Text(
                                  'Attendance Timings (Asia/Kolkata IST)',
                                  style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700),
                                ),
                                const SizedBox(height: 6),
                                ..._timingFields.map((entry) {
                                  final key = entry.key;
                                  final label = entry.value;
                                  final protected = _isProtected(key);
                                  final t = _times[key];
                                  return Column(
                                    children: [
                                      ListTile(
                                        contentPadding: EdgeInsets.zero,
                                        enabled: !protected && !_isHoliday && !isFullAbsent,
                                        title: Text(label, style: const TextStyle(fontWeight: FontWeight.w600)),
                                        subtitle: Text(
                                          _sourceLabel(_sources[key]),
                                          style: TextStyle(
                                            fontSize: 12,
                                            color: protected
                                                ? AppTheme.success
                                                : (_sources[key] == 'MANUAL_OWNER'
                                                    ? AppTheme.primary
                                                    : AppTheme.textSecondary),
                                          ),
                                        ),
                                        trailing: Row(
                                          mainAxisSize: MainAxisSize.min,
                                          children: [
                                            Text(
                                              isFullAbsent ? '-' : _format12h(t),
                                              style: TextStyle(
                                                fontSize: 14,
                                                fontWeight: FontWeight.w700,
                                                color: t != null && !isFullAbsent
                                                    ? AppTheme.textPrimary
                                                    : AppTheme.textSecondary,
                                              ),
                                            ),
                                            if (protected)
                                              const Padding(
                                                padding: EdgeInsets.only(left: 8),
                                                child: Icon(Icons.lock, size: 18, color: AppTheme.success),
                                              )
                                            else if (t != null && !isFullAbsent && !_isHoliday)
                                              IconButton(
                                                tooltip: 'Clear $label',
                                                icon: const Icon(Icons.close, size: 18),
                                                onPressed: () => setState(() {
                                                  _times[key] = null;
                                                  _sources[key] = null;
                                                }),
                                              )
                                            else if (!_isHoliday && !isFullAbsent)
                                              const Padding(
                                                padding: EdgeInsets.only(left: 8),
                                                child: Icon(Icons.access_time, size: 18),
                                              ),
                                          ],
                                        ),
                                        onTap: () => _pickTime(key, label),
                                      ),
                                      if (key != 'work_end') const Divider(height: 4),
                                    ],
                                  );
                                }),
                              ],
                            ),
                          ),
                        ),
                        const SizedBox(height: 12),
                        // Attendance Status Section (immediately below timing fields)
                        Card(
                          child: Padding(
                            padding: const EdgeInsets.all(14),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                const Text(
                                  'Attendance Status',
                                  style: TextStyle(fontSize: 16, fontWeight: FontWeight.w800),
                                ),
                                const SizedBox(height: 4),
                                RadioListTile<String>(
                                  contentPadding: EdgeInsets.zero,
                                  title: const Text('Normal Attendance', style: TextStyle(fontWeight: FontWeight.w600)),
                                  subtitle: const Text('Save entered timings and calculate attendance normally'),
                                  value: 'NORMAL',
                                  groupValue: _selectedAttendanceStatus,
                                  onChanged: _isHoliday
                                      ? null
                                      : (val) => setState(() => _selectedAttendanceStatus = val!),
                                ),
                                RadioListTile<String>(
                                  contentPadding: EdgeInsets.zero,
                                  title: const Text('Full-Day Absent', style: TextStyle(fontWeight: FontWeight.w600)),
                                  subtitle: const Text('Marks employee Full Day Absent (1.0 absent, clears active timings)'),
                                  value: 'FULL_ABSENT',
                                  groupValue: _selectedAttendanceStatus,
                                  onChanged: _isHoliday
                                      ? null
                                      : (val) => setState(() => _selectedAttendanceStatus = val!),
                                ),
                                RadioListTile<String>(
                                  contentPadding: EdgeInsets.zero,
                                  title: const Text('Half-Day Absent', style: TextStyle(fontWeight: FontWeight.w600)),
                                  subtitle: const Text('Counts as 0.5 present and 0.5 absent (supporting timings allowed)'),
                                  value: 'HALF_DAY',
                                  groupValue: _selectedAttendanceStatus,
                                  onChanged: _isHoliday
                                      ? null
                                      : (val) => setState(() => _selectedAttendanceStatus = val!),
                                ),
                              ],
                            ),
                          ),
                        ),
                        const SizedBox(height: 16),
                        ElevatedButton.icon(
                          onPressed: (_saving || _isHoliday) ? null : _save,
                          icon: _saving
                              ? const SizedBox(
                                  width: 18,
                                  height: 18,
                                  child: CircularProgressIndicator(color: Colors.white, strokeWidth: 2),
                                )
                              : const Icon(Icons.save),
                          label: Text(_saving ? 'Saving...' : 'Save Manual Attendance'),
                        ),
                        if (_audits.isNotEmpty) ...[
                          const SizedBox(height: 20),
                          const Text(
                            'Manual Attendance Audit Trail',
                            style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700),
                          ),
                          const SizedBox(height: 8),
                          ..._audits.map(
                            (a) => Card(
                              margin: const EdgeInsets.only(bottom: 8),
                              child: ListTile(
                                leading: const Icon(Icons.history, color: AppTheme.primary),
                                title: Text(
                                  '${a.operationTypeDisplay} (${a.previousStatus} → ${a.newStatus})',
                                  style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 13.5),
                                ),
                                subtitle: Text(
                                  'By ${a.modifiedByName} • ${a.modifiedAtIst} IST',
                                  style: const TextStyle(fontSize: 12),
                                ),
                              ),
                            ),
                          ),
                        ],
                      ],
                    ],
                  ),
                ),
    );
  }
}
