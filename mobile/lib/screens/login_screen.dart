import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../core/theme/app_theme.dart';
import '../providers/auth_provider.dart';

class _LoginEmployeeOption {
  final int id;
  final String name;
  final String categoryDisplay;

  const _LoginEmployeeOption({
    required this.id,
    required this.name,
    required this.categoryDisplay,
  });

  factory _LoginEmployeeOption.fromJson(Map<String, dynamic> json) {
    return _LoginEmployeeOption(
      id: json['id'] as int,
      name: json['name'] as String,
      categoryDisplay: (json['category_display'] ?? '') as String,
    );
  }
}

class LoginScreen extends StatefulWidget {
  const LoginScreen({super.key});

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final _passwordController = TextEditingController();
  final _searchController = TextEditingController();

  List<_LoginEmployeeOption> _employees = [];
  _LoginEmployeeOption? _selectedEmployee;
  bool _loadingEmployees = true;
  bool _obscurePassword = true;
  String? _error;

  @override
  void initState() {
    super.initState();
    _loadEmployees();
  }

  @override
  void dispose() {
    _passwordController.dispose();
    _searchController.dispose();
    super.dispose();
  }

  Future<void> _loadEmployees() async {
    final auth = context.read<AuthProvider>();
    final org = auth.selectedOrganization;
    if (org == null) return;

    // If device is already bound, lock directly to bound employee
    if (auth.isDeviceBound && auth.binding?.employeeId != null) {
      setState(() {
        _selectedEmployee = _LoginEmployeeOption(
          id: auth.binding!.employeeId!,
          name: auth.binding!.employeeName ?? 'Bound Employee',
          categoryDisplay: '',
        );
        _loadingEmployees = false;
      });
      return;
    }

    setState(() {
      _loadingEmployees = true;
      _error = null;
    });

    try {
      final res = await auth.api.get('/organizations/${org.id}/employees/');
      final list = (res['employees'] as List<dynamic>? ?? [])
          .map((e) => _LoginEmployeeOption.fromJson(e as Map<String, dynamic>))
          .toList();
      if (mounted) {
        setState(() {
          _employees = list;
          _loadingEmployees = false;
        });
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

  Future<void> _openEmployeePicker() async {
    final auth = context.read<AuthProvider>();
    if (auth.isDeviceBound) return; // Locked after first login

    String query = '';
    final picked = await showModalBottomSheet<_LoginEmployeeOption>(
      context: context,
      isScrollControlled: true,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(20)),
      ),
      builder: (ctx) {
        return StatefulBuilder(
          builder: (ctx, setModalState) {
            final filtered = _employees
                .where((e) => e.name.toLowerCase().contains(query.toLowerCase()))
                .toList();
            return DraggableScrollableSheet(
              expand: false,
              initialChildSize: 0.65,
              maxChildSize: 0.9,
              builder: (_, scrollCtrl) => Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  children: [
                    const Text(
                      'Select Employee Name',
                      style: TextStyle(fontSize: 17, fontWeight: FontWeight.w700),
                    ),
                    const SizedBox(height: 12),
                    TextField(
                      autofocus: true,
                      decoration: const InputDecoration(
                        hintText: 'Search employee name...',
                        prefixIcon: Icon(Icons.search),
                      ),
                      onChanged: (val) => setModalState(() => query = val),
                    ),
                    const SizedBox(height: 12),
                    Expanded(
                      child: filtered.isEmpty
                          ? const Center(child: Text('No matching employees found.'))
                          : ListView.builder(
                              controller: scrollCtrl,
                              itemCount: filtered.length,
                              itemBuilder: (_, idx) {
                                final item = filtered[idx];
                                return ListTile(
                                  leading: const CircleAvatar(child: Icon(Icons.person)),
                                  title: Text(item.name),
                                  subtitle: item.categoryDisplay.isNotEmpty ? Text(item.categoryDisplay) : null,
                                  onTap: () => Navigator.pop(ctx, item),
                                );
                              },
                            ),
                    ),
                  ],
                ),
              ),
            );
          },
        );
      },
    );

    if (picked != null && mounted) {
      setState(() => _selectedEmployee = picked);
    }
  }

  Future<void> _submitLogin() async {
    if (_selectedEmployee == null) {
      setState(() => _error = 'Please select your Employee Name.');
      return;
    }
    if (_passwordController.text.isEmpty) {
      setState(() => _error = 'Please enter your password.');
      return;
    }

    setState(() => _error = null);
    try {
      await context.read<AuthProvider>().login(
            employeeId: _selectedEmployee!.id,
            password: _passwordController.text,
          );
    } catch (e) {
      if (mounted) {
        setState(() => _error = e.toString());
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final auth = context.watch<AuthProvider>();
    final org = auth.selectedOrganization;

    return Scaffold(
      appBar: AppBar(
        leading: auth.isDeviceBound
            ? null
            : IconButton(
                icon: const Icon(Icons.arrow_back),
                onPressed: auth.backToOrganizationSelection,
              ),
        title: Text(org?.name ?? 'DMS Login'),
      ),
      body: SingleChildScrollView(
        padding: const EdgeInsets.all(20),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            const SizedBox(height: 16),
            Center(
              child: CircleAvatar(
                radius: 36,
                backgroundColor: AppTheme.primary.withValues(alpha: 0.12),
                backgroundImage:
                    (org?.logoUrl != null && org!.logoUrl!.isNotEmpty) ? NetworkImage(org.logoUrl!) : null,
                child: (org?.logoUrl == null || org!.logoUrl!.isEmpty)
                    ? const Icon(Icons.business, size: 36, color: AppTheme.primary)
                    : null,
              ),
            ),
            const SizedBox(height: 12),
            Text(
              org?.name ?? 'DMS',
              textAlign: TextAlign.center,
              style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w700),
            ),
            const SizedBox(height: 24),
            if (auth.reauthNotice != null) ...[
              Container(
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  color: AppTheme.warning.withValues(alpha: 0.12),
                  borderRadius: BorderRadius.circular(10),
                  border: Border.all(color: AppTheme.warning.withValues(alpha: 0.4)),
                ),
                child: Text(auth.reauthNotice!, style: const TextStyle(color: AppTheme.textPrimary, fontSize: 13)),
              ),
              const SizedBox(height: 16),
            ],
            // Field 1: Employee Name (dropdown / locked if bound)
            const Text('Employee Name', style: TextStyle(fontWeight: FontWeight.w600, fontSize: 14)),
            const SizedBox(height: 6),
            InkWell(
              onTap: (_loadingEmployees || auth.isDeviceBound) ? null : _openEmployeePicker,
              child: InputDecorator(
                decoration: InputDecoration(
                  prefixIcon: Icon(auth.isDeviceBound ? Icons.lock : Icons.person_outline),
                  suffixIcon: auth.isDeviceBound
                      ? const Tooltip(
                          message: 'Device bound to this account',
                          child: Icon(Icons.verified_user, color: AppTheme.success),
                        )
                      : const Icon(Icons.arrow_drop_down),
                ),
                child: _loadingEmployees
                    ? const Text('Loading employees...', style: TextStyle(color: AppTheme.textSecondary))
                    : Text(
                        _selectedEmployee?.name ?? 'Tap to select employee',
                        style: TextStyle(
                          color: _selectedEmployee == null ? AppTheme.textSecondary : AppTheme.textPrimary,
                          fontSize: 15,
                        ),
                      ),
              ),
            ),
            const SizedBox(height: 18),
            // Field 2: Password
            const Text('Password', style: TextStyle(fontWeight: FontWeight.w600, fontSize: 14)),
            const SizedBox(height: 6),
            TextField(
              controller: _passwordController,
              obscureText: _obscurePassword,
              onSubmitted: (_) => _submitLogin(),
              decoration: InputDecoration(
                hintText: 'Enter password',
                prefixIcon: const Icon(Icons.lock_outline),
                suffixIcon: IconButton(
                  icon: Icon(_obscurePassword ? Icons.visibility : Icons.visibility_off),
                  onPressed: () => setState(() => _obscurePassword = !_obscurePassword),
                ),
              ),
            ),
            if (_error != null) ...[
              const SizedBox(height: 14),
              Container(
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  color: AppTheme.danger.withValues(alpha: 0.1),
                  borderRadius: BorderRadius.circular(10),
                ),
                child: Text(_error!, style: const TextStyle(color: AppTheme.danger, fontSize: 13)),
              ),
            ],
            const SizedBox(height: 24),
            ElevatedButton(
              onPressed: auth.isBusy ? null : _submitLogin,
              child: auth.isBusy
                  ? const SizedBox(
                      width: 22,
                      height: 22,
                      child: CircularProgressIndicator(color: Colors.white, strokeWidth: 2.5),
                    )
                  : const Text('Login'),
            ),
          ],
        ),
      ),
    );
  }
}
