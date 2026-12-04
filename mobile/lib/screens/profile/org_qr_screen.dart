import 'dart:convert';
import 'dart:typed_data';
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../core/storage/qr_file_saver.dart';
import '../../core/theme/app_theme.dart';
import '../../providers/auth_provider.dart';
import '../../widgets/org_app_bar.dart';

/// Owner-only screen to view, enlarge, and save the persistent Organization Attendance QR Code.
class OrgQrScreen extends StatefulWidget {
  const OrgQrScreen({super.key});

  @override
  State<OrgQrScreen> createState() => _OrgQrScreenState();
}

class _OrgQrScreenState extends State<OrgQrScreen> {
  bool _loading = true;
  bool _saving = false;
  bool _regenerating = false;
  String? _error;
  Map<String, dynamic>? _qrData;
  Uint8List? _qrBytes;

  @override
  void initState() {
    super.initState();
    _loadQr();
  }

  Future<void> _loadQr() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final res = await context.read<AuthProvider>().api.get('/organizations/current/qr/');
      final base64Str = res['qr_image_base64'] as String;
      if (mounted) {
        setState(() {
          _qrData = Map<String, dynamic>.from(res['qr'] as Map);
          _qrBytes = base64Decode(base64Str);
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

  void _openEnlargedQr() {
    if (_qrBytes == null) return;
    final orgName = context.read<AuthProvider>().selectedOrganization?.name ?? 'Organization';
    showDialog<void>(
      context: context,
      builder: (ctx) => Dialog.fullscreen(
        backgroundColor: Colors.white,
        child: Scaffold(
          backgroundColor: Colors.white,
          appBar: AppBar(
            backgroundColor: Colors.white,
            title: Text('$orgName • QR Code'),
            leading: IconButton(
              icon: const Icon(Icons.close),
              onPressed: () => Navigator.pop(ctx),
            ),
          ),
          body: Center(
            child: Padding(
              padding: const EdgeInsets.all(24),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  InteractiveViewer(
                    minScale: 0.8,
                    maxScale: 4.0,
                    child: Container(
                      padding: const EdgeInsets.all(16),
                      decoration: BoxDecoration(
                        color: Colors.white,
                        borderRadius: BorderRadius.circular(16),
                        border: Border.all(color: AppTheme.border),
                      ),
                      child: Image.memory(_qrBytes!, width: 300, height: 300, fit: BoxFit.contain),
                    ),
                  ),
                  const SizedBox(height: 16),
                  Text(
                    'Version ${_qrData?['version'] ?? 1}',
                    style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700),
                  ),
                  const SizedBox(height: 6),
                  const Text(
                    'Pinch to zoom. Employees scan this QR within 100m of the organization location.',
                    textAlign: TextAlign.center,
                    style: TextStyle(color: AppTheme.textSecondary),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }

  Future<void> _saveQrImage() async {
    if (_qrBytes == null || _saving) return;
    setState(() => _saving = true);
    try {
      final org = context.read<AuthProvider>().selectedOrganization;
      final rawSlug = (org?.code.isNotEmpty == true ? org!.code : org?.name ?? 'org')
          .toLowerCase()
          .replaceAll(RegExp(r'[^a-z0-9]+'), '_');
      final version = _qrData?['version'] ?? 1;
      final fileName = 'dms_${rawSlug}_qr_v$version.png';

      final savedPath = await QrFileSaver.savePngToDownloads(
        bytes: _qrBytes!,
        fileName: fileName,
      );
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Organization QR saved to $savedPath')),
        );
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Could not save QR code: $e')),
        );
      }
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  Future<void> _confirmAndRegenerateQr() async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Regenerate Organization QR?'),
        content: const Text(
          'Regenerating will immediately invalidate the previous QR code. '
          'Only regenerate if the existing printed QR code was compromised.',
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancel')),
          ElevatedButton(
            style: ElevatedButton.styleFrom(
              backgroundColor: AppTheme.danger,
              minimumSize: const Size(120, 40),
            ),
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('Regenerate'),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;

    setState(() => _regenerating = true);
    try {
      final regen = await context.read<AuthProvider>().api.post('/organizations/current/qr/regenerate/');
      final base64Str = regen['qr_image_base64'] as String;
      if (mounted) {
        setState(() {
          _qrData = Map<String, dynamic>.from(regen['qr'] as Map);
          _qrBytes = base64Decode(base64Str);
          _regenerating = false;
        });
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Organization QR code regenerated.')),
        );
      }
    } catch (e) {
      if (mounted) {
        setState(() => _regenerating = false);
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.toString())));
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final user = context.watch<AuthProvider>().currentUser;
    final org = context.watch<AuthProvider>().selectedOrganization;

    if (user == null || !user.isOwner) {
      return const Scaffold(
        appBar: OrgAppBar(subtitle: 'Organization QR Code'),
        body: Center(
          child: Text('Only the Organization Owner can access this QR code.'),
        ),
      );
    }

    return Scaffold(
      appBar: const OrgAppBar(subtitle: 'Organization QR Code'),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : _error != null
              ? Center(
                  child: Padding(
                    padding: const EdgeInsets.all(20),
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Text(_error!, textAlign: TextAlign.center, style: const TextStyle(color: AppTheme.danger)),
                        const SizedBox(height: 12),
                        OutlinedButton.icon(
                          onPressed: _loadQr,
                          icon: const Icon(Icons.refresh),
                          label: const Text('Retry'),
                        ),
                      ],
                    ),
                  ),
                )
              : SingleChildScrollView(
                  padding: const EdgeInsets.all(16),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Card(
                        child: Padding(
                          padding: const EdgeInsets.all(20),
                          child: Column(
                            children: [
                              Text(
                                org?.name ?? 'Organization',
                                textAlign: TextAlign.center,
                                style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700),
                              ),
                              const SizedBox(height: 4),
                              Text(
                                'Attendance QR • Version ${_qrData?['version'] ?? 1}',
                                style: const TextStyle(color: AppTheme.textSecondary, fontWeight: FontWeight.w500),
                              ),
                              const SizedBox(height: 18),
                              if (_qrBytes != null)
                                GestureDetector(
                                  onTap: _openEnlargedQr,
                                  child: Container(
                                    padding: const EdgeInsets.all(14),
                                    decoration: BoxDecoration(
                                      color: Colors.white,
                                      borderRadius: BorderRadius.circular(14),
                                      border: Border.all(color: AppTheme.border),
                                    ),
                                    child: Image.memory(_qrBytes!, width: 230, height: 230),
                                  ),
                                ),
                              const SizedBox(height: 12),
                              const Text(
                                'Tap the QR code or select Enlarge for easier scanning. '
                                'Employees scan this QR within 100m of the registered organization location.',
                                textAlign: TextAlign.center,
                                style: TextStyle(fontSize: 12.5, color: AppTheme.textSecondary),
                              ),
                            ],
                          ),
                        ),
                      ),
                      const SizedBox(height: 16),
                      ElevatedButton.icon(
                        onPressed: _qrBytes == null ? null : _openEnlargedQr,
                        icon: const Icon(Icons.zoom_out_map),
                        label: const Text('Enlarge QR Code'),
                      ),
                      const SizedBox(height: 10),
                      OutlinedButton.icon(
                        style: OutlinedButton.styleFrom(minimumSize: const Size(double.infinity, 48)),
                        onPressed: (_qrBytes == null || _saving) ? null : _saveQrImage,
                        icon: _saving
                            ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                            : const Icon(Icons.download),
                        label: Text(_saving ? 'Saving...' : 'Download / Save QR Code'),
                      ),
                      const SizedBox(height: 20),
                      TextButton.icon(
                        style: TextButton.styleFrom(foregroundColor: AppTheme.danger),
                        onPressed: _regenerating ? null : _confirmAndRegenerateQr,
                        icon: const Icon(Icons.refresh),
                        label: Text(_regenerating ? 'Regenerating...' : 'Regenerate QR Code'),
                      ),
                    ],
                  ),
                ),
    );
  }
}
