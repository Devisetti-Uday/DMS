import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import 'organization_email_screen.dart';
import '../../core/theme/app_theme.dart';
import '../../models/models.dart';
import '../../providers/auth_provider.dart';
import '../../widgets/org_app_bar.dart';
import '../employees/employees_screen.dart';
import 'attendance_rules_screen.dart';
import 'my_profile_screen.dart';
import 'org_location_screen.dart';
import 'org_qr_screen.dart';

class ProfileScreen extends StatefulWidget {
  const ProfileScreen({super.key});

  @override
  State<ProfileScreen> createState() => _ProfileScreenState();
}

class _ProfileScreenState extends State<ProfileScreen> {
  MonthlyAttendanceSummary? _monthlySummary;
  bool _loadingProfile = true;

  @override
  void initState() {
    super.initState();
    _loadProfile();
  }

  Future<void> _loadProfile() async {
    setState(() => _loadingProfile = true);

    try {
      final res = await context.read<AuthProvider>().api.get('/auth/profile/');
      final emp = Employee.fromJson(res['employee'] as Map<String, dynamic>);

      if (mounted) {
        context.read<AuthProvider>().updateCurrentUser(emp);

        setState(() {
          if (res['monthly_attendance_summary'] != null) {
            _monthlySummary = MonthlyAttendanceSummary.fromJson(
              res['monthly_attendance_summary'] as Map<String, dynamic>,
            );
          }

          _loadingProfile = false;
        });
      }
    } catch (_) {
      if (mounted) {
        setState(() => _loadingProfile = false);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final auth = context.watch<AuthProvider>();
    final user = auth.currentUser!;

    if (user.isOwner) {
      return _buildOwnerProfile(user, auth.selectedOrganization);
    }

    return _buildStaffProfile(user, auth.selectedOrganization);
  }

  /// Read-only Owner Profile Page with Owner-only Organization & Employee tools:
  /// 1. My Profile (Read-only)
  /// 2. Employee Management
  /// 3. Organization Email
  /// 4. Attendance Rules
  /// 5. View Organization QR Code
  /// 6. Update Organization Location
  Widget _buildOwnerProfile(Employee user, Organization? org) {
    return Scaffold(
      appBar: const OrgAppBar(subtitle: 'Profile'),
      body: RefreshIndicator(
        onRefresh: _loadProfile,
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            Card(
              child: ListTile(
                contentPadding: const EdgeInsets.all(14),
                leading: CircleAvatar(
                  radius: 26,
                  backgroundColor: AppTheme.primary.withValues(alpha: 0.12),
                  child: Text(
                    user.name.isNotEmpty ? user.name[0].toUpperCase() : 'O',
                    style: const TextStyle(
                      fontSize: 20,
                      fontWeight: FontWeight.bold,
                      color: AppTheme.primary,
                    ),
                  ),
                ),
                title: Text(
                  user.name,
                  style: const TextStyle(
                    fontSize: 17,
                    fontWeight: FontWeight.w700,
                  ),
                ),
                subtitle: Text(
                  '${user.categoryDisplay} • ${user.mobileNumber}',
                ),
              ),
            ),

            const SizedBox(height: 16),

            const Text(
              'Account & Team',
              style: TextStyle(
                fontSize: 13,
                fontWeight: FontWeight.w700,
                color: AppTheme.textSecondary,
              ),
            ),

            const SizedBox(height: 8),

            // Option 1: My Profile (Read-Only)
            Card(
              child: ListTile(
                leading: const CircleAvatar(
                  backgroundColor: Color(0xFFEFF6FF),
                  child: Icon(Icons.person, color: AppTheme.primary),
                ),
                title: const Text(
                  'My Profile',
                  style: TextStyle(fontWeight: FontWeight.w700),
                ),
                subtitle: Text(
                  org != null
                      ? '${org.name} • Account & organization details'
                      : 'View account & organization details',
                ),
                trailing: const Icon(Icons.chevron_right),
                onTap: () => Navigator.push(
                  context,
                  MaterialPageRoute(builder: (_) => const MyProfileScreen()),
                ),
              ),
            ),

            const SizedBox(height: 10),

            // Option 2: Employee Management
            Card(
              child: ListTile(
                leading: const CircleAvatar(
                  backgroundColor: Color(0xFFEFF6FF),
                  child: Icon(Icons.groups, color: AppTheme.primary),
                ),
                title: const Text(
                  'Employee Management',
                  style: TextStyle(fontWeight: FontWeight.w700),
                ),
                subtitle: const Text(
                  'Add, edit employees, reset passwords & holidays',
                ),
                trailing: const Icon(Icons.chevron_right),
                onTap: () => Navigator.push(
                  context,
                  MaterialPageRoute(
                    builder: (_) => const EmployeesScreen(standalone: true),
                  ),
                ),
              ),
            ),

            const SizedBox(height: 10),

            // Option 3: Organization Email
            Card(
              child: ListTile(
                leading: const CircleAvatar(
                  backgroundColor: Color(0xFFEFF6FF),
                  child: Icon(Icons.email_outlined, color: AppTheme.primary),
                ),
                title: const Text(
                  'Organization Email',
                  style: TextStyle(fontWeight: FontWeight.w700),
                ),
                subtitle: const Text(
                  'Configure and verify attendance report email',
                ),
                trailing: const Icon(Icons.chevron_right),
                onTap: () => Navigator.push(
                  context,
                  MaterialPageRoute(
                    builder: (_) => const OrganizationEmailScreen(),
                  ),
                ),
              ),
            ),

            const SizedBox(height: 18),

            const Text(
              'Organization & Attendance Settings',
              style: TextStyle(
                fontSize: 13,
                fontWeight: FontWeight.w700,
                color: AppTheme.textSecondary,
              ),
            ),

            const SizedBox(height: 8),

            // Option 4: Attendance Rules (Owner only)
            Card(
              child: ListTile(
                leading: const CircleAvatar(
                  backgroundColor: Color(0xFFEFF6FF),
                  child: Icon(Icons.rule, color: AppTheme.primary),
                ),
                title: const Text(
                  'Attendance Rules',
                  style: TextStyle(fontWeight: FontWeight.w700),
                ),
                subtitle: const Text(
                  'Configure weekday Normal or Double deduction rules',
                ),
                trailing: const Icon(Icons.chevron_right),
                onTap: () => Navigator.push(
                  context,
                  MaterialPageRoute(
                    builder: (_) => const AttendanceRulesScreen(),
                  ),
                ),
              ),
            ),

            const SizedBox(height: 10),

            // Option 5: View Organization QR Code (Owner only)
            Card(
              child: ListTile(
                leading: const CircleAvatar(
                  backgroundColor: Color(0xFFEFF6FF),
                  child: Icon(Icons.qr_code_2, color: AppTheme.primary),
                ),
                title: const Text(
                  'View Organization QR Code',
                  style: TextStyle(fontWeight: FontWeight.w700),
                ),
                subtitle: const Text(
                  'Display, enlarge & save your attendance QR code',
                ),
                trailing: const Icon(Icons.chevron_right),
                onTap: () => Navigator.push(
                  context,
                  MaterialPageRoute(builder: (_) => const OrgQrScreen()),
                ),
              ),
            ),

            const SizedBox(height: 10),

            // Option 6: Update Organization Location
            Card(
              child: ListTile(
                leading: const CircleAvatar(
                  backgroundColor: Color(0xFFEFF6FF),
                  child: Icon(Icons.my_location, color: AppTheme.primary),
                ),
                title: const Text(
                  'Update Organization Location',
                  style: TextStyle(fontWeight: FontWeight.w700),
                ),
                subtitle: const Text(
                  'Set GPS reference for 100m attendance validation',
                ),
                trailing: const Icon(Icons.chevron_right),
                onTap: () => Navigator.push(
                  context,
                  MaterialPageRoute(builder: (_) => const OrgLocationScreen()),
                ),
              ),
            ),

            const SizedBox(height: 24),

            OutlinedButton.icon(
              style: OutlinedButton.styleFrom(
                minimumSize: const Size(double.infinity, 48),
                foregroundColor: AppTheme.danger,
              ),
              onPressed: () => context.read<AuthProvider>().logout(),
              icon: const Icon(Icons.logout),
              label: const Text('Logout'),
            ),
          ],
        ),
      ),
    );
  }

  /// Read-only Employee & Computer Operator Profile Page
  /// + monthly attendance summary.
  Widget _buildStaffProfile(Employee user, Organization? org) {
    return Scaffold(
      appBar: const OrgAppBar(subtitle: 'Profile'),
      body: RefreshIndicator(
        onRefresh: _loadProfile,
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            Center(
              child: CircleAvatar(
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
            ),

            const SizedBox(height: 16),

            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  children: [
                    _ReadOnlyInfoRow(label: 'Name', value: user.name),
                    const Divider(height: 18),
                    _ReadOnlyInfoRow(
                      label: 'Category',
                      value: user.categoryDisplay,
                    ),
                    const Divider(height: 18),
                    _ReadOnlyInfoRow(
                      label: 'Mobile Number',
                      value: user.mobileNumber,
                    ),
                    if (org != null) ...[
                      const Divider(height: 18),
                      _ReadOnlyInfoRow(label: 'Organization', value: org.name),
                    ],
                  ],
                ),
              ),
            ),

            const SizedBox(height: 16),

            // Current Month Attendance Summary
            const Text(
              'Current Month Attendance Summary',
              style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700),
            ),

            const SizedBox(height: 8),

            if (_loadingProfile && _monthlySummary == null)
              const Center(
                child: Padding(
                  padding: EdgeInsets.all(16),
                  child: CircularProgressIndicator(),
                ),
              )
            else if (_monthlySummary != null)
              Row(
                children: [
                  Expanded(
                    child: Card(
                      color: const Color(0xFFECFDF5),
                      child: Padding(
                        padding: const EdgeInsets.all(16),
                        child: Column(
                          children: [
                            const Text(
                              'Total Present Days',
                              style: TextStyle(
                                fontSize: 13,
                                color: AppTheme.textSecondary,
                              ),
                            ),
                            const SizedBox(height: 6),
                            Text(
                              '${_monthlySummary!.totalPresentDays}',
                              style: const TextStyle(
                                fontSize: 24,
                                fontWeight: FontWeight.w800,
                                color: AppTheme.success,
                              ),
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
                            const Text(
                              'Total Absent Days',
                              style: TextStyle(
                                fontSize: 13,
                                color: AppTheme.textSecondary,
                              ),
                            ),
                            const SizedBox(height: 6),
                            Text(
                              '${_monthlySummary!.totalAbsentDays}',
                              style: const TextStyle(
                                fontSize: 24,
                                fontWeight: FontWeight.w800,
                                color: AppTheme.danger,
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
                  ),
                ],
              ),

            const SizedBox(height: 24),

            OutlinedButton.icon(
              style: OutlinedButton.styleFrom(
                minimumSize: const Size(double.infinity, 48),
                foregroundColor: AppTheme.danger,
              ),
              onPressed: () => context.read<AuthProvider>().logout(),
              icon: const Icon(Icons.logout),
              label: const Text('Logout'),
            ),
          ],
        ),
      ),
    );
  }
}

class _ReadOnlyInfoRow extends StatelessWidget {
  final String label;
  final String value;

  const _ReadOnlyInfoRow({required this.label, required this.value});

  @override
  Widget build(BuildContext context) {
    return Row(
      mainAxisAlignment: MainAxisAlignment.spaceBetween,
      children: [
        Text(
          label,
          style: const TextStyle(
            color: AppTheme.textSecondary,
            fontWeight: FontWeight.w500,
          ),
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
