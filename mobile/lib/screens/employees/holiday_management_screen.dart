import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../core/theme/app_theme.dart';
import '../../models/models.dart';
import '../../providers/auth_provider.dart';
import '../../widgets/org_app_bar.dart';

class HolidayManagementScreen extends StatefulWidget {
  const HolidayManagementScreen({super.key});

  @override
  State<HolidayManagementScreen> createState() => _HolidayManagementScreenState();
}

class _HolidayManagementScreenState extends State<HolidayManagementScreen> {
  List<OrganizationHolidayModel> _holidays = [];
  bool _loading = true;

  @override
  void initState() {
    super.initState();
    _loadHolidays();
  }

  Future<void> _loadHolidays() async {
    setState(() => _loading = true);
    try {
      final res = await context.read<AuthProvider>().api.get('/attendance/holidays/');
      final list = (res['holidays'] as List<dynamic>? ?? [])
          .map((e) => OrganizationHolidayModel.fromJson(e as Map<String, dynamic>))
          .toList();
      if (mounted) {
        setState(() {
          _holidays = list;
          _loading = false;
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() => _loading = false);
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.toString())));
      }
    }
  }

  Future<void> _addHolidayFromCalendar() async {
    final picked = await showDatePicker(
      context: context,
      initialDate: DateTime.now(),
      firstDate: DateTime(2024),
      lastDate: DateTime(2035),
    );
    if (picked == null || !mounted) return;

    final dateStr =
        '${picked.year}-${picked.month.toString().padLeft(2, '0')}-${picked.day.toString().padLeft(2, '0')}';
    final titleCtrl = TextEditingController(text: 'Organization Holiday');

    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text('Mark Holiday ($dateStr)'),
        content: TextField(
          controller: titleCtrl,
          decoration: const InputDecoration(labelText: 'Holiday Title / Occasion'),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancel')),
          ElevatedButton(
            style: ElevatedButton.styleFrom(minimumSize: const Size(110, 40)),
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('Mark Holiday'),
          ),
        ],
      ),
    );

    if (confirmed != true || !mounted) return;
    try {
      await context.read<AuthProvider>().api.post('/attendance/holidays/', {
        'holiday_date': dateStr,
        'title': titleCtrl.text.trim(),
      });
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Holiday marked for $dateStr.')));
        _loadHolidays();
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.toString())));
      }
    }
  }

  Future<void> _removeHoliday(OrganizationHolidayModel holiday) async {
    try {
      await context.read<AuthProvider>().api.delete('/attendance/holidays/${holiday.id}/');
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Holiday removed.')));
        _loadHolidays();
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.toString())));
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: const OrgAppBar(subtitle: 'Holiday Management'),
      floatingActionButton: FloatingActionButton.extended(
        onPressed: _addHolidayFromCalendar,
        backgroundColor: AppTheme.primary,
        foregroundColor: Colors.white,
        icon: const Icon(Icons.event_available),
        label: const Text('Add Holiday'),
      ),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : _holidays.isEmpty
              ? const Center(
                  child: Text(
                    'No organization holidays marked yet.\nTap "Add Holiday" to select a date.',
                    textAlign: TextAlign.center,
                    style: TextStyle(color: AppTheme.textSecondary),
                  ),
                )
              : RefreshIndicator(
                  onRefresh: _loadHolidays,
                  child: ListView.separated(
                    padding: const EdgeInsets.fromLTRB(16, 16, 16, 84),
                    itemCount: _holidays.length,
                    separatorBuilder: (_, __) => const SizedBox(height: 8),
                    itemBuilder: (_, idx) {
                      final h = _holidays[idx];
                      return Card(
                        child: ListTile(
                          leading: const CircleAvatar(
                            backgroundColor: Color(0xFFEFF6FF),
                            child: Icon(Icons.celebration, color: AppTheme.primary),
                          ),
                          title: Text(h.title, style: const TextStyle(fontWeight: FontWeight.w700)),
                          subtitle: Text('Date: ${h.holidayDate}'),
                          trailing: IconButton(
                            icon: const Icon(Icons.delete_outline, color: AppTheme.danger),
                            onPressed: () => _removeHoliday(h),
                          ),
                        ),
                      );
                    },
                  ),
                ),
    );
  }
}
