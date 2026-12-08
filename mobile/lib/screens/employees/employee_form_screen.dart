import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../core/config/app_config.dart';
import '../../core/theme/app_theme.dart';
import '../../models/models.dart';
import '../../providers/auth_provider.dart';
import '../../widgets/org_app_bar.dart';

class EmployeeFormScreen extends StatefulWidget {
  final Employee? existingEmployee;

  const EmployeeFormScreen({super.key, this.existingEmployee});

  @override
  State<EmployeeFormScreen> createState() => _EmployeeFormScreenState();
}

class _EmployeeFormScreenState extends State<EmployeeFormScreen> {
  final _formKey = GlobalKey<FormState>();
  late final TextEditingController _nameCtrl;
  late final TextEditingController _mobileCtrl;
  final _passwordCtrl = TextEditingController();
  final _confirmCtrl = TextEditingController();
  late String _category;
  bool _saving = false;

  bool get _isEdit => widget.existingEmployee != null;

  @override
  void initState() {
    super.initState();
    _nameCtrl = TextEditingController(text: widget.existingEmployee?.name ?? '');
    _mobileCtrl = TextEditingController(text: widget.existingEmployee?.mobileNumber ?? '');
    _category = widget.existingEmployee?.category ?? 'EMPLOYEE';
  }

  @override
  void dispose() {
    _nameCtrl.dispose();
    _mobileCtrl.dispose();
    _passwordCtrl.dispose();
    _confirmCtrl.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (!_formKey.currentState!.validate()) return;
    setState(() => _saving = true);
    final api = context.read<AuthProvider>().api;

    try {
      if (_isEdit) {
        await api.patch('/employees/${widget.existingEmployee!.id}/', {
          'name': _nameCtrl.text.trim(),
          'mobile_number': _mobileCtrl.text.trim(),
          'category': _category,
        });
      } else {
        await api.post('/employees/', {
          'name': _nameCtrl.text.trim(),
          'mobile_number': _mobileCtrl.text.trim(),
          'category': _category,
          'password': _passwordCtrl.text,
          'confirm_password': _confirmCtrl.text,
        });
      }

      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text(_isEdit ? 'Employee updated.' : 'Employee created successfully.')),
        );
        Navigator.pop(context, true);
      }
    } catch (e) {
      if (mounted) {
        setState(() => _saving = false);
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.toString())));
      }
    }
  }

  Future<void> _openPasswordResetDialog() async {
    final formKey = GlobalKey<FormState>();
    final pass1 = TextEditingController();
    final pass2 = TextEditingController();

    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text('Reset Password • ${widget.existingEmployee!.name}'),
        content: Form(
          key: formKey,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              TextFormField(
                controller: pass1,
                obscureText: true,
                decoration: const InputDecoration(labelText: 'New Password'),
                validator: (v) => (v == null || v.length < 6) ? 'Minimum 6 characters' : null,
              ),
              const SizedBox(height: 12),
              TextFormField(
                controller: pass2,
                obscureText: true,
                decoration: const InputDecoration(labelText: 'Re-enter New Password'),
                validator: (v) => (v != pass1.text) ? 'Passwords do not match' : null,
              ),
            ],
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancel')),
          ElevatedButton(
            style: ElevatedButton.styleFrom(minimumSize: const Size(120, 40)),
            onPressed: () {
              if (formKey.currentState!.validate()) {
                Navigator.pop(ctx, true);
              }
            },
            child: const Text('Reset'),
          ),
        ],
      ),
    );

    if (ok != true || !mounted) return;
    try {
      await context.read<AuthProvider>().api.post(
        '/employees/${widget.existingEmployee!.id}/reset-password/',
        {'password': pass1.text, 'confirm_password': pass2.text},
      );
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Password reset successfully.')));
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.toString())));
      }
    }
  }

  Future<void> _confirmAndResetDevice() async {
    final emp = widget.existingEmployee!;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text('Reset Device Binding • ${emp.name}'),
        content: const Text(
          'This will immediately log out any active session and release the previous device binding. '
          'Use this if the employee reinstalled the app, cleared app data, or switched phones.',
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancel')),
          ElevatedButton(
            style: ElevatedButton.styleFrom(
              backgroundColor: AppTheme.danger,
              minimumSize: const Size(120, 40),
            ),
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('Reset Device'),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;

    setState(() => _saving = true);
    try {
      final res = await context.read<AuthProvider>().api.post('/employees/${emp.id}/reset-device/');
      if (mounted) {
        setState(() => _saving = false);
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text(res['detail']?.toString() ?? 'Device binding reset successfully.')),
        );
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
    return Scaffold(
      appBar: OrgAppBar(subtitle: _isEdit ? 'Edit Employee' : 'Add Employee'),
      body: SingleChildScrollView(
        padding: const EdgeInsets.all(16),
        child: Form(
          key: _formKey,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              TextFormField(
                controller: _nameCtrl,
                decoration: const InputDecoration(labelText: 'Name *'),
                validator: (v) => (v == null || v.trim().length < 2) ? 'Enter employee name' : null,
              ),
              const SizedBox(height: 14),
              TextFormField(
                controller: _mobileCtrl,
                keyboardType: TextInputType.phone,
                decoration: const InputDecoration(labelText: 'Mobile Number *'),
                validator: (v) => (v == null || v.trim().length < 10) ? 'Enter valid mobile number' : null,
              ),
              const SizedBox(height: 14),
              DropdownButtonFormField<String>(
                value: _category,
                decoration: const InputDecoration(labelText: 'Category *'),
                items: AppConfig.fixedCategories
                    .map((c) => DropdownMenuItem(value: c, child: Text(AppConfig.categoryLabel(c))))
                    .toList(),
                onChanged: (v) {
                  if (v != null) setState(() => _category = v);
                },
              ),
              if (!_isEdit) ...[
                const SizedBox(height: 14),
                TextFormField(
                  controller: _passwordCtrl,
                  obscureText: true,
                  decoration: const InputDecoration(labelText: 'Password *'),
                  validator: (v) => (v == null || v.length < 6) ? 'Minimum 6 characters' : null,
                ),
                const SizedBox(height: 14),
                TextFormField(
                  controller: _confirmCtrl,
                  obscureText: true,
                  decoration: const InputDecoration(labelText: 'Re-enter Password *'),
                  validator: (v) => (v != _passwordCtrl.text) ? 'Passwords do not match' : null,
                ),
              ],
              const SizedBox(height: 24),
              ElevatedButton(
                onPressed: _saving ? null : _submit,
                child: Text(_saving ? 'Saving...' : (_isEdit ? 'Save Changes' : 'Create Employee')),
              ),
              if (_isEdit) ...[
                const SizedBox(height: 12),
                OutlinedButton.icon(
                  style: OutlinedButton.styleFrom(
                    minimumSize: const Size(double.infinity, 48),
                    foregroundColor: AppTheme.warning,
                  ),
                  onPressed: _openPasswordResetDialog,
                  icon: const Icon(Icons.lock_reset),
                  label: const Text('Reset Password'),
                ),
                if (context.read<AuthProvider>().currentUser?.id != widget.existingEmployee!.id) ...[
                  const SizedBox(height: 12),
                  OutlinedButton.icon(
                    style: OutlinedButton.styleFrom(
                      minimumSize: const Size(double.infinity, 48),
                      foregroundColor: AppTheme.danger,
                    ),
                    onPressed: _saving ? null : _confirmAndResetDevice,
                    icon: const Icon(Icons.phonelink_erase),
                    label: const Text('Reset Device Binding'),
                  ),
                ],
              ],
            ],
          ),
        ),
      ),
    );
  }
}
