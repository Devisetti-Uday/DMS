import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../core/theme/app_theme.dart';
import '../../providers/auth_provider.dart';
import '../../widgets/org_app_bar.dart';

/// Read-only personal & organization details screen for Owner Profile.
class MyProfileScreen extends StatelessWidget {
  const MyProfileScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final auth = context.watch<AuthProvider>();
    final user = auth.currentUser!;
    final org = auth.selectedOrganization;

    return Scaffold(
      appBar: const OrgAppBar(subtitle: 'My Profile'),
      body: SingleChildScrollView(
        padding: const EdgeInsets.all(16),
        child: Column(
          children: [
            CircleAvatar(
              radius: 44,
              backgroundColor: AppTheme.primary.withValues(alpha: 0.12),
              child: Text(
                user.name.isNotEmpty ? user.name[0].toUpperCase() : 'U',
                style: const TextStyle(
                  fontSize: 32,
                  fontWeight: FontWeight.bold,
                  color: AppTheme.primary,
                ),
              ),
            ),
            const SizedBox(height: 16),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  children: [
                    _ReadOnlyProfileRow(label: 'Name', value: user.name),
                    const Divider(height: 20),
                    _ReadOnlyProfileRow(label: 'Account Category', value: user.categoryDisplay),
                    const Divider(height: 20),
                    _ReadOnlyProfileRow(label: 'Mobile Number', value: user.mobileNumber),
                    const Divider(height: 20),
                    _ReadOnlyProfileRow(label: 'Organization', value: org?.name ?? '-'),
                    if (org != null && org.code.isNotEmpty) ...[
                      const Divider(height: 20),
                      _ReadOnlyProfileRow(label: 'Organization Code', value: org.code),
                    ],
                  ],
                ),
              ),
            ),
            const SizedBox(height: 14),
            const Text(
              'Profile details are read-only.',
              style: TextStyle(fontSize: 12.5, color: AppTheme.textSecondary),
            ),
          ],
        ),
      ),
    );
  }
}

class _ReadOnlyProfileRow extends StatelessWidget {
  final String label;
  final String value;

  const _ReadOnlyProfileRow({required this.label, required this.value});

  @override
  Widget build(BuildContext context) {
    return Row(
      mainAxisAlignment: MainAxisAlignment.spaceBetween,
      children: [
        Text(
          label,
          style: const TextStyle(color: AppTheme.textSecondary, fontWeight: FontWeight.w500),
        ),
        Flexible(
          child: Text(
            value,
            textAlign: TextAlign.end,
            style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 15),
          ),
        ),
      ],
    );
  }
}
