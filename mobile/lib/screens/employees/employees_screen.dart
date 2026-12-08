import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../core/theme/app_theme.dart';
import '../../models/models.dart';
import '../../providers/auth_provider.dart';
import '../../widgets/org_app_bar.dart';
import 'employee_form_screen.dart';
import 'employee_report_screen.dart';
import 'holiday_management_screen.dart';

class EmployeesScreen extends StatefulWidget {
  final bool standalone;

  const EmployeesScreen({super.key, this.standalone = false});

  @override
  State<EmployeesScreen> createState() => _EmployeesScreenState();
}

class _EmployeesScreenState extends State<EmployeesScreen> {
  List<Employee> _employees = [];
  bool _loading = true;
  String? _error;

  @override
  void initState() {
    super.initState();
    _loadEmployees();
  }

  Future<void> _loadEmployees() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final res = await context.read<AuthProvider>().api.get('/employees/');
      final list = (res['employees'] as List<dynamic>? ?? [])
          .map((e) => Employee.fromJson(e as Map<String, dynamic>))
          .toList();
      if (mounted) {
        setState(() {
          _employees = list;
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
    return Scaffold(
      appBar: const OrgAppBar(subtitle: 'Employees & Holidays'),
      floatingActionButton: FloatingActionButton.extended(
        onPressed: () async {
          final created = await Navigator.push<bool>(
            context,
            MaterialPageRoute(builder: (_) => const EmployeeFormScreen()),
          );
          if (created == true) _loadEmployees();
        },
        backgroundColor: AppTheme.primary,
        foregroundColor: Colors.white,
        icon: const Icon(Icons.person_add),
        label: const Text('Add Employee'),
      ),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : _error != null
              ? Center(child: Text(_error!, style: const TextStyle(color: AppTheme.danger)))
              : RefreshIndicator(
                  onRefresh: _loadEmployees,
                  child: ListView(
                    padding: const EdgeInsets.fromLTRB(14, 14, 14, 90),
                    children: [
                      // Holiday Management inside Employee Management (A1 §4)
                      Card(
                        color: const Color(0xFFEFF6FF),
                        child: ListTile(
                          leading: const CircleAvatar(
                            backgroundColor: AppTheme.primary,
                            child: Icon(Icons.event, color: Colors.white),
                          ),
                          title: const Text('Holiday Management', style: TextStyle(fontWeight: FontWeight.w700)),
                          subtitle: const Text('Mark or remove organization-wide holidays'),
                          trailing: const Icon(Icons.chevron_right),
                          onTap: () => Navigator.push(
                            context,
                            MaterialPageRoute(builder: (_) => const HolidayManagementScreen()),
                          ),
                        ),
                      ),
                      const SizedBox(height: 14),
                      Text(
                        'All Employees (${_employees.length})',
                        style: const TextStyle(fontSize: 15, fontWeight: FontWeight.w700),
                      ),
                      const SizedBox(height: 8),
                      ..._employees.map(
                        (emp) => Card(
                          margin: const EdgeInsets.only(bottom: 8),
                          child: ListTile(
                            leading: CircleAvatar(
                              backgroundColor: AppTheme.primary.withValues(alpha: 0.12),
                              child: Text(
                                emp.name.isNotEmpty ? emp.name[0].toUpperCase() : 'E',
                                style: const TextStyle(fontWeight: FontWeight.bold, color: AppTheme.primary),
                              ),
                            ),
                            title: Text(emp.name, style: const TextStyle(fontWeight: FontWeight.w700)),
                            subtitle: Text(
                              emp.isOwner
                                  ? '${emp.mobileNumber} • ${emp.categoryDisplay} (Excluded from attendance)'
                                  : '${emp.mobileNumber} • ${emp.categoryDisplay}',
                            ),
                            trailing: IconButton(
                              tooltip: 'Edit Employee',
                              icon: const Icon(Icons.edit_outlined),
                              onPressed: () async {
                                final updated = await Navigator.push<bool>(
                                  context,
                                  MaterialPageRoute(builder: (_) => EmployeeFormScreen(existingEmployee: emp)),
                                );
                                if (updated == true) _loadEmployees();
                              },
                            ),
                            onTap: () async {
                              if (emp.isOwner) {
                                final updated = await Navigator.push<bool>(
                                  context,
                                  MaterialPageRoute(builder: (_) => EmployeeFormScreen(existingEmployee: emp)),
                                );
                                if (updated == true) _loadEmployees();
                                return;
                              }
                              Navigator.push(
                                context,
                                MaterialPageRoute(builder: (_) => EmployeeReportScreen(employee: emp)),
                              );
                            },
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
    );
  }
}
