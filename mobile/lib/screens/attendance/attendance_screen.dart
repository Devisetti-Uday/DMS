import 'package:flutter/material.dart';
import 'package:geolocator/geolocator.dart';
import 'package:provider/provider.dart';

import '../../core/theme/app_theme.dart';
import '../../models/models.dart';
import '../../providers/auth_provider.dart';
import '../../widgets/org_app_bar.dart';
import '../profile/org_qr_screen.dart';
import 'manual_attendance_screen.dart';
import 'qr_scanner_screen.dart';

class AttendanceScreen extends StatefulWidget {
  const AttendanceScreen({super.key});

  @override
  State<AttendanceScreen> createState() => _AttendanceScreenState();
}

class _AttendanceScreenState extends State<AttendanceScreen> {
  bool _loading = true;
  String? _error;

  // Employee / Operator state
  String _todayDate = '';
  bool _isHoliday = false;
  String? _holidayTitle;
  Map<String, String> _timings = const {
    'work_start': '-',
    'lunch_start': '-',
    'lunch_end': '-',
    'work_end': '-',
  };
  String? _dailyStatusDisplay;
  List<EligibleEvent> _eligibleEvents = [];
  List<WorkOutsideRequestModel> _todayWorkOutside = [];

  // Owner Monitoring state
  int _pendingRequestsCount = 0;
  String _monitoringDate = '';
  List<MonitoringEmployeeRow> _monitoringRows = [];

  @override
  void initState() {
    super.initState();
    _loadData();
  }

  Future<void> _loadData() async {
    final user = context.read<AuthProvider>().currentUser;
    if (user == null) return;
    if (user.isOwner) {
      await _loadOwnerMonitoring();
    } else {
      await _loadEmployeeAttendance();
    }
  }

  Future<void> _loadEmployeeAttendance() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final res = await context.read<AuthProvider>().api.get('/attendance/today/');
      final timingsRaw = Map<String, dynamic>.from(res['timings'] as Map? ?? {});
      if (mounted) {
        setState(() {
          _todayDate = (res['date'] ?? '') as String;
          _isHoliday = (res['is_holiday'] ?? false) as bool;
          _holidayTitle = res['holiday_title'] as String?;
          _timings = {
            'work_start': (timingsRaw['work_start'] ?? '-') as String,
            'lunch_start': (timingsRaw['lunch_start'] ?? '-') as String,
            'lunch_end': (timingsRaw['lunch_end'] ?? '-') as String,
            'work_end': (timingsRaw['work_end'] ?? '-') as String,
          };
          _dailyStatusDisplay = res['daily_status_display'] as String?;
          _eligibleEvents = (res['eligible_events'] as List<dynamic>? ?? [])
              .map((e) => EligibleEvent.fromJson(e as Map<String, dynamic>))
              .toList();
          _todayWorkOutside = (res['today_work_outside_requests'] as List<dynamic>? ?? [])
              .map((e) => WorkOutsideRequestModel.fromJson(e as Map<String, dynamic>))
              .toList();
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

  Future<void> _loadOwnerMonitoring({String? date}) async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final query = <String, String>{};
      if (date != null && date.isNotEmpty) query['date'] = date;

      final res = await context.read<AuthProvider>().api.get('/attendance/monitoring/overview/', query: query);
      if (mounted) {
        setState(() {
          _monitoringDate = (res['date'] ?? '') as String;
          _isHoliday = (res['is_holiday'] ?? false) as bool;
          _holidayTitle = res['holiday_title'] as String?;
          _pendingRequestsCount = (res['pending_requests_count'] ?? 0) as int;
          _monitoringRows = (res['employees'] as List<dynamic>? ?? [])
              .map((e) => MonitoringEmployeeRow.fromJson(e as Map<String, dynamic>))
              .toList();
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

  Future<Position?> _getCurrentPositionWithPermission() async {
    final serviceEnabled = await Geolocator.isLocationServiceEnabled();
    if (!serviceEnabled) {
      if (mounted) {
        _showMessage('Location services are disabled. Please turn on GPS to scan QR.');
      }
      return null;
    }

    var permission = await Geolocator.checkPermission();
    if (permission == LocationPermission.denied) {
      permission = await Geolocator.requestPermission();
    }
    if (permission == LocationPermission.denied || permission == LocationPermission.deniedForever) {
      if (mounted) {
        _showMessage('Location permission is required to verify the 100m attendance radius.');
      }
      return null;
    }

    return Geolocator.getCurrentPosition(
      locationSettings: AndroidSettings(
        accuracy: LocationAccuracy.high,
        forceLocationManager: false, // Uses Android Fused Location Provider (FLP)
      ),
    );
  }

  Future<void> _startQrAttendanceFlow() async {
    final api = context.read<AuthProvider>().api;

    try {
      final pos = await _getCurrentPositionWithPermission();
      if (pos == null || !mounted) return;

      final locCheck = await api.post('/attendance/verify-location/', {
        'latitude': pos.latitude,
        'longitude': pos.longitude,
      });

      if (locCheck['within_radius'] != true) {
        if (mounted) {
          _showMessage(
            locCheck['detail']?.toString() ??
                'You are outside the 100-metre organization radius. Please use Work Outside.',
          );
        }
        return;
      }

      if (!mounted) return;
      final scannedToken = await Navigator.push<String>(
        context,
        MaterialPageRoute(builder: (_) => const QrScannerScreen()),
      );
      if (scannedToken == null || !mounted) return;

      final qrVerify = await api.post('/attendance/verify-qr/', {
        'latitude': pos.latitude,
        'longitude': pos.longitude,
        'qr_token': scannedToken,
      });

      final eligible = (qrVerify['eligible_events'] as List<dynamic>? ?? [])
          .map((e) => EligibleEvent.fromJson(e as Map<String, dynamic>))
          .toList();

      if (eligible.isEmpty) {
        if (mounted) _showMessage('All attendance events for today have already been recorded.');
        return;
      }

      if (!mounted) return;
      final selectedEvent = await _pickAttendanceEventDialog('Select Attendance Event', eligible);
      if (selectedEvent == null || !mounted) return;

      final submitRes = await api.post('/attendance/qr-submit/', {
        'latitude': pos.latitude,
        'longitude': pos.longitude,
        'qr_token': scannedToken,
        'event_type': selectedEvent.code,
      });

      if (mounted) {
        _showMessage('${submitRes['detail']} (${submitRes['recorded_time_ist']})');
        _loadEmployeeAttendance();
      }
    } catch (e) {
      if (mounted) _showMessage(e.toString());
    }
  }

  Future<void> _startWorkOutsideFlow() async {
    final api = context.read<AuthProvider>().api;
    try {
      final res = await api.get('/attendance/work-outside/');
      final eligible = (res['eligible_events'] as List<dynamic>? ?? [])
          .map((e) => EligibleEvent.fromJson(e as Map<String, dynamic>))
          .toList();

      if (eligible.isEmpty) {
        if (mounted) _showMessage('No eligible Work Outside attendance events remaining today.');
        return;
      }

      if (!mounted) return;
      final selected = await _pickAttendanceEventDialog('Work Outside Request', eligible);
      if (selected == null || !mounted) return;

      await api.post('/attendance/work-outside/', {'event_type': selected.code});
      if (mounted) {
        _showMessage('Work Outside request sent to Owner for approval.');
        _loadEmployeeAttendance();
      }
    } catch (e) {
      if (mounted) _showMessage(e.toString());
    }
  }

  Future<EligibleEvent?> _pickAttendanceEventDialog(String title, List<EligibleEvent> options) {
    return showDialog<EligibleEvent>(
      context: context,
      builder: (ctx) => SimpleDialog(
        title: Text(title),
        children: options
            .map(
              (ev) => SimpleDialogOption(
                onPressed: () => Navigator.pop(ctx, ev),
                child: Padding(
                  padding: const EdgeInsets.symmetric(vertical: 6),
                  child: Row(
                    children: [
                      const Icon(Icons.access_time, color: AppTheme.primary),
                      const SizedBox(width: 12),
                      Text(ev.label, style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w600)),
                    ],
                  ),
                ),
              ),
            )
            .toList(),
      ),
    );
  }

  Future<void> _openPendingRequestsSheet() async {
    final api = context.read<AuthProvider>().api;
    try {
      final res = await api.get('/attendance/monitoring/requests/', query: {'status': 'PENDING'});
      var requests = (res['requests'] as List<dynamic>? ?? [])
          .map((e) => WorkOutsideRequestModel.fromJson(e as Map<String, dynamic>))
          .toList();

      if (!mounted) return;
      await showModalBottomSheet<void>(
        context: context,
        isScrollControlled: true,
        shape: const RoundedRectangleBorder(borderRadius: BorderRadius.vertical(top: Radius.circular(20))),
        builder: (ctx) => StatefulBuilder(
          builder: (ctx, setModalState) => DraggableScrollableSheet(
            expand: false,
            initialChildSize: 0.72,
            maxChildSize: 0.92,
            builder: (_, scrollCtrl) => Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text('Attendance Requests (Work Outside)', style: TextStyle(fontSize: 17, fontWeight: FontWeight.w700)),
                  const SizedBox(height: 12),
                  Expanded(
                    child: requests.isEmpty
                        ? const Center(child: Text('No pending Work Outside requests.'))
                        : ListView.separated(
                            controller: scrollCtrl,
                            itemCount: requests.length,
                            separatorBuilder: (_, __) => const SizedBox(height: 8),
                            itemBuilder: (_, idx) {
                              final req = requests[idx];
                              return Card(
                                child: Padding(
                                  padding: const EdgeInsets.all(12),
                                  child: Column(
                                    crossAxisAlignment: CrossAxisAlignment.start,
                                    children: [
                                      Text(req.employeeName, style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 15)),
                                      const SizedBox(height: 4),
                                      Text('Event: ${req.eventTypeDisplay}'),
                                      Text(
                                        'Submitted: ${req.requestedDateIst} at ${req.requestedTimeIst} IST',
                                        style: const TextStyle(fontSize: 12.5, color: AppTheme.textSecondary),
                                      ),
                                      const SizedBox(height: 10),
                                      Row(
                                        children: [
                                          Expanded(
                                            child: OutlinedButton(
                                              style: OutlinedButton.styleFrom(foregroundColor: AppTheme.danger),
                                              onPressed: () async {
                                                await api.post('/attendance/monitoring/requests/${req.id}/reject/');
                                                setModalState(() => requests.removeWhere((r) => r.id == req.id));
                                                _loadOwnerMonitoring(date: _monitoringDate);
                                              },
                                              child: const Text('Reject'),
                                            ),
                                          ),
                                          const SizedBox(width: 10),
                                          Expanded(
                                            child: ElevatedButton(
                                              style: ElevatedButton.styleFrom(
                                                backgroundColor: AppTheme.success,
                                                minimumSize: const Size(0, 40),
                                              ),
                                              onPressed: () async {
                                                await api.post('/attendance/monitoring/requests/${req.id}/accept/');
                                                setModalState(() => requests.removeWhere((r) => r.id == req.id));
                                                _loadOwnerMonitoring(date: _monitoringDate);
                                              },
                                              child: const Text('Accept'),
                                            ),
                                          ),
                                        ],
                                      ),
                                    ],
                                  ),
                                ),
                              );
                            },
                          ),
                  ),
                ],
              ),
            ),
          ),
        ),
      );
    } catch (e) {
      if (mounted) _showMessage(e.toString());
    }
  }

  Future<void> _openManualAttendance({int? employeeId}) async {
    await Navigator.push<void>(
      context,
      MaterialPageRoute(
        builder: (_) => ManualAttendanceScreen(
          initialEmployeeId: employeeId,
          initialDate: _monitoringDate.isNotEmpty ? _monitoringDate : null,
        ),
      ),
    );
    if (mounted) {
      _loadOwnerMonitoring(date: _monitoringDate);
    }
  }

  Future<void> _markManualAbsence(MonitoringEmployeeRow row, String statusCode) async {
    final label = statusCode == 'FULL_ABSENT' ? 'Full-Day Absent' : 'Half-Day Absent';
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text('Confirm $label'),
        content: Text(
          statusCode == 'FULL_ABSENT'
              ? 'Mark ${row.employeeName} as Full-Day Absent for $_monitoringDate? '
                  'Any active timings for this date will be cleared and saved in the audit log.'
              : 'Mark ${row.employeeName} as Half-Day Absent (0.5 present / 0.5 absent) for $_monitoringDate?',
        ),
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
    if (confirmed != true || !mounted) return;

    try {
      final res = await context.read<AuthProvider>().api.post('/attendance/monitoring/manual-status/', {
        'employee_id': row.employeeId,
        'date': _monitoringDate,
        'status': statusCode,
      });
      if (mounted) {
        _showMessage(res['detail']?.toString() ?? 'Attendance status updated.');
        _loadOwnerMonitoring(date: _monitoringDate);
      }
    } catch (e) {
      if (mounted) _showMessage(e.toString());
    }
  }

  void _showMessage(String msg) {
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(msg)));
  }

  @override
  Widget build(BuildContext context) {
    final user = context.watch<AuthProvider>().currentUser!;

    if (user.isOwner) {
      return _buildOwnerAttendanceMonitoring();
    }
    return _buildEmployeeAttendance();
  }

  Widget _buildEmployeeAttendance() {
    return Scaffold(
      appBar: const OrgAppBar(subtitle: 'Attendance'),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : _error != null
              ? Center(child: Text(_error!, style: const TextStyle(color: AppTheme.danger)))
              : RefreshIndicator(
                  onRefresh: _loadEmployeeAttendance,
                  child: ListView(
                    padding: const EdgeInsets.all(16),
                    children: [
                      Card(
                        child: Padding(
                          padding: const EdgeInsets.all(16),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Row(
                                children: [
                                  const Icon(Icons.calendar_today, color: AppTheme.primary, size: 20),
                                  const SizedBox(width: 8),
                                  Text(
                                    'Today: $_todayDate (IST)',
                                    style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700),
                                  ),
                                ],
                              ),
                              if (_isHoliday) ...[
                                const SizedBox(height: 10),
                                Container(
                                  padding: const EdgeInsets.all(10),
                                  decoration: BoxDecoration(
                                    color: AppTheme.primary.withValues(alpha: 0.1),
                                    borderRadius: BorderRadius.circular(10),
                                  ),
                                  child: Text(
                                    'Organization Holiday: ${_holidayTitle ?? 'Holiday'}',
                                    style: const TextStyle(color: AppTheme.primary, fontWeight: FontWeight.w700),
                                  ),
                                ),
                              ],
                              if (_dailyStatusDisplay != null) ...[
                                const SizedBox(height: 8),
                                Text(
                                  'Status: $_dailyStatusDisplay',
                                  style: const TextStyle(fontWeight: FontWeight.w600, color: AppTheme.success),
                                ),
                              ],
                              const Divider(height: 22),
                              _TimingRow(label: 'Work Start', value: _timings['work_start'] ?? '-'),
                              _TimingRow(label: 'Lunch Start', value: _timings['lunch_start'] ?? '-'),
                              _TimingRow(label: 'Lunch End', value: _timings['lunch_end'] ?? '-'),
                              _TimingRow(label: 'Work End', value: _timings['work_end'] ?? '-'),
                            ],
                          ),
                        ),
                      ),
                      const SizedBox(height: 18),
                      ElevatedButton.icon(
                        onPressed: _eligibleEvents.isEmpty ? null : _startQrAttendanceFlow,
                        icon: const Icon(Icons.qr_code_scanner),
                        label: const Text('Scan QR Code (Within 100m)'),
                      ),
                      const SizedBox(height: 12),
                      OutlinedButton.icon(
                        style: OutlinedButton.styleFrom(minimumSize: const Size(double.infinity, 48)),
                        onPressed: _eligibleEvents.isEmpty ? null : _startWorkOutsideFlow,
                        icon: const Icon(Icons.work_outline),
                        label: const Text('Work Outside'),
                      ),
                      if (_todayWorkOutside.isNotEmpty) ...[
                        const SizedBox(height: 22),
                        const Text(
                          'Today\'s Work Outside Requests',
                          style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700),
                        ),
                        const SizedBox(height: 8),
                        ..._todayWorkOutside.map(
                          (req) => Card(
                            child: ListTile(
                              title: Text(req.eventTypeDisplay, style: const TextStyle(fontWeight: FontWeight.w600)),
                              subtitle: Text('Requested at ${req.requestedTimeIst} IST'),
                              trailing: Chip(
                                label: Text(req.statusDisplay),
                                backgroundColor: req.status == 'APPROVED'
                                    ? AppTheme.success.withValues(alpha: 0.15)
                                    : req.status == 'REJECTED'
                                        ? AppTheme.danger.withValues(alpha: 0.15)
                                        : AppTheme.warning.withValues(alpha: 0.15),
                              ),
                            ),
                          ),
                        ),
                      ],
                    ],
                  ),
                ),
    );
  }

  Widget _buildOwnerAttendanceMonitoring() {
    return Scaffold(
      appBar: OrgAppBar(
        subtitle: 'Attendance Monitoring',
        actions: [
          IconButton(
            tooltip: 'View Organization QR Code',
            onPressed: () => Navigator.push(
              context,
              MaterialPageRoute(builder: (_) => const OrgQrScreen()),
            ),
            icon: const Icon(Icons.qr_code_2),
          ),
        ],
      ),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : _error != null
              ? Center(child: Text(_error!, style: const TextStyle(color: AppTheme.danger)))
              : RefreshIndicator(
                  onRefresh: () => _loadOwnerMonitoring(date: _monitoringDate),
                  child: ListView(
                    padding: const EdgeInsets.all(14),
                    children: [
                      // Top Attendance Requests option with green dot when pending exists (Original §8)
                      Card(
                        child: ListTile(
                          leading: const Icon(Icons.pending_actions, color: AppTheme.primary),
                          title: Row(
                            children: [
                              const Text('Attendance Requests', style: TextStyle(fontWeight: FontWeight.w700)),
                              if (_pendingRequestsCount > 0) ...[
                                const SizedBox(width: 8),
                                Container(
                                  width: 10,
                                  height: 10,
                                  decoration: const BoxDecoration(color: AppTheme.success, shape: BoxShape.circle),
                                ),
                              ],
                            ],
                          ),
                          subtitle: Text(
                            _pendingRequestsCount > 0
                                ? '$_pendingRequestsCount pending Work Outside request(s)'
                                : 'No pending requests',
                          ),
                          trailing: const Icon(Icons.chevron_right),
                          onTap: _openPendingRequestsSheet,
                        ),
                      ),
                      const SizedBox(height: 8),
                      Card(
                        color: const Color(0xFFEFF6FF),
                        child: ListTile(
                          leading: const Icon(Icons.edit_calendar, color: AppTheme.primary),
                          title: const Text('Manual Attendance Entry', style: TextStyle(fontWeight: FontWeight.w700)),
                          subtitle: const Text('Record or edit current & historical employee timings/status'),
                          trailing: const Icon(Icons.chevron_right),
                          onTap: () => _openManualAttendance(),
                        ),
                      ),
                      const SizedBox(height: 10),
                      Row(
                        children: [
                          Text(
                            'Daily Overview ($_monitoringDate)',
                            style: const TextStyle(fontSize: 15, fontWeight: FontWeight.w700),
                          ),
                          const Spacer(),
                          TextButton.icon(
                            onPressed: () async {
                              final initial = DateTime.tryParse(_monitoringDate) ?? DateTime.now();
                              final picked = await showDatePicker(
                                context: context,
                                initialDate: initial,
                                firstDate: DateTime(2024),
                                lastDate: DateTime.now(),
                              );
                              if (picked != null) {
                                final str =
                                    '${picked.year}-${picked.month.toString().padLeft(2, '0')}-${picked.day.toString().padLeft(2, '0')}';
                                _loadOwnerMonitoring(date: str);
                              }
                            },
                            icon: const Icon(Icons.calendar_month, size: 18),
                            label: const Text('Date'),
                          ),
                        ],
                      ),
                      if (_isHoliday)
                        Container(
                          margin: const EdgeInsets.only(bottom: 10),
                          padding: const EdgeInsets.all(10),
                          decoration: BoxDecoration(
                            color: AppTheme.primary.withValues(alpha: 0.1),
                            borderRadius: BorderRadius.circular(10),
                          ),
                          child: Text(
                            'Organization Holiday: ${_holidayTitle ?? 'Holiday'}',
                            style: const TextStyle(color: AppTheme.primary, fontWeight: FontWeight.w700),
                          ),
                        ),
                      ..._monitoringRows.map(
                        (row) => Card(
                          margin: const EdgeInsets.only(bottom: 8),
                          child: InkWell(
                            borderRadius: BorderRadius.circular(12),
                            onTap: () => _openManualAttendance(employeeId: row.employeeId),
                            child: Padding(
                              padding: const EdgeInsets.all(12),
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Row(
                                    children: [
                                      Expanded(
                                        child: Column(
                                          crossAxisAlignment: CrossAxisAlignment.start,
                                          children: [
                                            Row(
                                              children: [
                                                Flexible(
                                                  child: Text(
                                                    row.employeeName,
                                                    style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 15),
                                                  ),
                                                ),
                                                if (row.hasManualEntries) ...[
                                                  const SizedBox(width: 6),
                                                  Container(
                                                    padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                                                    decoration: BoxDecoration(
                                                      color: AppTheme.primary.withValues(alpha: 0.12),
                                                      borderRadius: BorderRadius.circular(6),
                                                    ),
                                                    child: const Text(
                                                      'Manual',
                                                      style: TextStyle(
                                                        fontSize: 10,
                                                        fontWeight: FontWeight.w700,
                                                        color: AppTheme.primary,
                                                      ),
                                                    ),
                                                  ),
                                                ],
                                              ],
                                            ),
                                            Text(
                                              '${row.categoryDisplay} • ${row.statusLabel}',
                                              style: const TextStyle(fontSize: 12, color: AppTheme.textSecondary),
                                            ),
                                          ],
                                        ),
                                      ),
                                      PopupMenuButton<String>(
                                        onSelected: (val) {
                                          if (val == 'MANUAL_ENTRY') {
                                            _openManualAttendance(employeeId: row.employeeId);
                                          } else {
                                            _markManualAbsence(row, val);
                                          }
                                        },
                                        itemBuilder: (_) => const [
                                          PopupMenuItem(
                                            value: 'MANUAL_ENTRY',
                                            child: Text('Edit / Manual Attendance'),
                                          ),
                                          PopupMenuItem(
                                            value: 'FULL_ABSENT',
                                            child: Text('Mark Full Day Absent'),
                                          ),
                                          PopupMenuItem(
                                            value: 'HALF_DAY',
                                            child: Text('Mark Half Day Absent'),
                                          ),
                                        ],
                                      ),
                                    ],
                                  ),
                                  const Divider(height: 16),
                                  Row(
                                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                                    children: [
                                      _MiniTiming(label: 'Work Start', value: row.workStart),
                                      _MiniTiming(label: 'Lunch Start', value: row.lunchStart),
                                      _MiniTiming(label: 'Lunch End', value: row.lunchEnd),
                                      _MiniTiming(label: 'Work End', value: row.workEnd),
                                    ],
                                  ),
                                ],
                              ),
                            ),
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
    );
  }
}

class _TimingRow extends StatelessWidget {
  final String label;
  final String value;

  const _TimingRow({required this.label, required this.value});

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 6),
      child: Row(
        mainAxisAlignment: MainAxisAlignment.spaceBetween,
        children: [
          Text(label, style: const TextStyle(fontSize: 15, color: AppTheme.textSecondary, fontWeight: FontWeight.w500)),
          Text(value, style: const TextStyle(fontSize: 15, fontWeight: FontWeight.w700)),
        ],
      ),
    );
  }
}

class _MiniTiming extends StatelessWidget {
  final String label;
  final String value;

  const _MiniTiming({required this.label, required this.value});

  @override
  Widget build(BuildContext context) {
    return Column(
      children: [
        Text(label, style: const TextStyle(fontSize: 11, color: AppTheme.textSecondary)),
        const SizedBox(height: 2),
        Text(value, style: const TextStyle(fontSize: 12.5, fontWeight: FontWeight.w700)),
      ],
    );
  }
}
