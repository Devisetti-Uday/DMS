import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../core/theme/app_theme.dart';
import '../models/models.dart';
import '../providers/auth_provider.dart';

class OrgSelectionScreen extends StatefulWidget {
  const OrgSelectionScreen({super.key});

  @override
  State<OrgSelectionScreen> createState() => _OrgSelectionScreenState();
}

class _OrgSelectionScreenState extends State<OrgSelectionScreen> {
  List<Organization> _organizations = [];
  bool _loading = true;
  String? _error;

  @override
  void initState() {
    super.initState();
    _loadOrganizations();
  }

  Future<void> _loadOrganizations() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final api = context.read<AuthProvider>().api;
      final res = await api.get('/organizations/');
      final list = (res['organizations'] as List<dynamic>? ?? [])
          .map((e) => Organization.fromJson(e as Map<String, dynamic>))
          .toList();
      if (mounted) {
        setState(() {
          _organizations = list;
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
      appBar: AppBar(title: const Text('Select Organization')),
      body: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text(
              'Choose your distributor organization to continue',
              style: TextStyle(fontSize: 15, color: AppTheme.textSecondary),
            ),
            const SizedBox(height: 16),
            Expanded(
              child: _loading
                  ? const Center(child: CircularProgressIndicator())
                  : _error != null
                      ? Center(
                          child: Column(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              Text(_error!, textAlign: TextAlign.center, style: const TextStyle(color: AppTheme.danger)),
                              const SizedBox(height: 12),
                              OutlinedButton.icon(
                                onPressed: _loadOrganizations,
                                icon: const Icon(Icons.refresh),
                                label: const Text('Retry'),
                              ),
                            ],
                          ),
                        )
                      : _organizations.isEmpty
                          ? const Center(child: Text('No active organizations available.'))
                          : RefreshIndicator(
                              onRefresh: _loadOrganizations,
                              child: ListView.separated(
                                itemCount: _organizations.length,
                                separatorBuilder: (_, __) => const SizedBox(height: 10),
                                itemBuilder: (context, idx) {
                                  final org = _organizations[idx];
                                  return Card(
                                    child: ListTile(
                                      contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
                                      leading: CircleAvatar(
                                        radius: 24,
                                        backgroundColor: AppTheme.primary.withValues(alpha: 0.1),
                                        backgroundImage:
                                            (org.logoUrl != null && org.logoUrl!.isNotEmpty) ? NetworkImage(org.logoUrl!) : null,
                                        child: (org.logoUrl == null || org.logoUrl!.isEmpty)
                                            ? Text(
                                                org.name[0].toUpperCase(),
                                                style: const TextStyle(
                                                  color: AppTheme.primary,
                                                  fontWeight: FontWeight.bold,
                                                  fontSize: 18,
                                                ),
                                              )
                                            : null,
                                      ),
                                      title: Text(org.name, style: const TextStyle(fontWeight: FontWeight.w600, fontSize: 16)),
                                      trailing: const Icon(Icons.chevron_right),
                                      onTap: () => context.read<AuthProvider>().selectOrganization(org),
                                    ),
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
