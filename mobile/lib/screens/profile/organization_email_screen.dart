import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:provider/provider.dart';

import '../../core/theme/app_theme.dart';
import '../../providers/auth_provider.dart';
import '../../widgets/org_app_bar.dart';

class OrganizationEmailScreen extends StatefulWidget {
  const OrganizationEmailScreen({super.key});

  @override
  State<OrganizationEmailScreen> createState() =>
      _OrganizationEmailScreenState();
}

class _OrganizationEmailScreenState extends State<OrganizationEmailScreen> {
  final _formKey = GlobalKey<FormState>();
  final _emailController = TextEditingController();
  final _otpController = TextEditingController();

  bool _loading = true;
  bool _saving = false;
  bool _requestingOtp = false;
  bool _verifying = false;
  bool _sendingTest = false;

  bool _isVerified = false;
  bool _hasPendingVerification = false;
  bool _otpRequested = false;

  String _savedEmail = '';
  String? _verifiedAt;

  bool get _busy => _saving || _requestingOtp || _verifying || _sendingTest;

  bool get _emailMatchesSaved =>
      _emailController.text.trim().toLowerCase() == _savedEmail;

  @override
  void initState() {
    super.initState();
    _loadEmailConfig();
  }

  @override
  void dispose() {
    _emailController.dispose();
    _otpController.dispose();
    super.dispose();
  }

  Future<void> _loadEmailConfig() async {
    setState(() => _loading = true);

    try {
      final response = await context
          .read<AuthProvider>()
          .api
          .get('/organizations/current/email/');

      if (!mounted) return;

      _applyEmailConfig(response['email_config']);

      setState(() => _loading = false);
    } catch (e) {
      if (!mounted) return;

      setState(() => _loading = false);
      _showMessage(e.toString(), isError: true);
    }
  }

  void _applyEmailConfig(dynamic rawConfig) {
    if (rawConfig is! Map<String, dynamic>) return;

    _emailController.text = rawConfig['email']?.toString() ?? '';
    _savedEmail = _emailController.text.trim().toLowerCase();

    _isVerified = rawConfig['is_verified'] == true;
    _hasPendingVerification = rawConfig['has_pending_verification'] == true;
    _verifiedAt = rawConfig['verified_at']?.toString();

    _otpRequested = false;
    _otpController.clear();
  }

  void _showMessage(String message, {bool isError = false}) {
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(
        SnackBar(
          content: Text(message),
          backgroundColor: isError ? AppTheme.danger : null,
        ),
      );
  }

  Future<void> _saveEmail() async {
    if (!_formKey.currentState!.validate()) return;

    final email = _emailController.text.trim().toLowerCase();

    setState(() => _saving = true);

    try {
      final response = await context
          .read<AuthProvider>()
          .api
          .put('/organizations/current/email/', {'email': email});

      if (!mounted) return;

      _applyEmailConfig(response['email_config']);

      setState(() {
        _saving = false;
        _otpRequested = false;
      });

      _showMessage(
        response['detail']?.toString() ?? 'Email configuration saved.',
      );
    } catch (e) {
      if (!mounted) return;

      setState(() => _saving = false);
      _showMessage(e.toString(), isError: true);
    }
  }

  Future<void> _requestOtp() async {
    if (!_emailMatchesSaved || _savedEmail.isEmpty) {
      _showMessage(
        'Save the email address before requesting verification.',
        isError: true,
      );
      return;
    }

    setState(() => _requestingOtp = true);

    try {
      final response = await context
          .read<AuthProvider>()
          .api
          .post('/organizations/current/email/request-verification/');

      if (!mounted) return;

      if (response['email_config'] != null) {
        _applyEmailConfig(response['email_config']);
      }

      setState(() {
        _requestingOtp = false;
        _otpRequested = true;
      });

      _showMessage(
        response['detail']?.toString() ??
            'Verification code sent. Check your inbox.',
      );
    } catch (e) {
      if (!mounted) return;

      setState(() => _requestingOtp = false);
      _showMessage(e.toString(), isError: true);
    }
  }

  Future<void> _verifyOtp() async {
    if (!_emailMatchesSaved || _savedEmail.isEmpty) {
      _showMessage(
        'Save the email address before verifying it.',
        isError: true,
      );
      return;
    }

    final otp = _otpController.text.trim();

    if (!RegExp(r'^\d{6}$').hasMatch(otp)) {
      _showMessage(
        'Enter the complete 6-digit verification code.',
        isError: true,
      );
      return;
    }

    setState(() => _verifying = true);

    try {
      final response = await context
          .read<AuthProvider>()
          .api
          .post('/organizations/current/email/verify/', {'otp': otp});

      if (!mounted) return;

      _applyEmailConfig(response['email_config']);

      setState(() {
        _verifying = false;
        _otpRequested = false;
      });

      _showMessage(
        response['detail']?.toString() ?? 'Email verified successfully.',
      );
    } catch (e) {
      if (!mounted) return;

      setState(() => _verifying = false);
      _showMessage(e.toString(), isError: true);
    }
  }

  Future<void> _sendTestEmail() async {
    if (!_emailMatchesSaved || !_isVerified) {
      _showMessage(
        'Save and verify the email address before sending a test email.',
        isError: true,
      );
      return;
    }

    setState(() => _sendingTest = true);

    try {
      final response = await context
          .read<AuthProvider>()
          .api
          .post('/organizations/current/email/test/');

      if (!mounted) return;

      setState(() => _sendingTest = false);

      _showMessage(
        response['detail']?.toString() ?? 'Test email sent successfully.',
      );
    } catch (e) {
      if (!mounted) return;

      setState(() => _sendingTest = false);
      _showMessage(e.toString(), isError: true);
    }
  }

  String? _validateEmail(String? value) {
    final email = value?.trim() ?? '';

    if (email.isEmpty) {
      return 'Please enter an email address.';
    }

    final valid = RegExp(
      r'^[^@\s]+@[^@\s]+\.[^@\s]+$',
    ).hasMatch(email);

    if (!valid) {
      return 'Enter a valid email address.';
    }

    return null;
  }

  @override
  Widget build(BuildContext context) {
    final user = context.watch<AuthProvider>().currentUser;

    if (user == null || !user.isOwner) {
      return Scaffold(
        appBar: const OrgAppBar(subtitle: 'Organization Email'),
        body: const Center(
          child: Text('Only the organization Owner can manage this email.'),
        ),
      );
    }

    final emailMatchesSaved = _emailMatchesSaved;

    return Scaffold(
      appBar: const OrgAppBar(subtitle: 'Organization Email'),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : RefreshIndicator(
              onRefresh: _loadEmailConfig,
              child: ListView(
                padding: const EdgeInsets.all(16),
                children: [
                  Card(
                    child: Padding(
                      padding: const EdgeInsets.all(16),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          const Row(
                            children: [
                              Icon(
                                Icons.mark_email_read,
                                color: AppTheme.primary,
                              ),
                              SizedBox(width: 10),
                              Expanded(
                                child: Text(
                                  'Attendance Report Email',
                                  style: TextStyle(
                                    fontSize: 17,
                                    fontWeight: FontWeight.w700,
                                  ),
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: 10),
                          const Text(
                            'Configure the organization email address that '
                            'will receive monthly attendance Excel reports.',
                            style: TextStyle(
                              color: AppTheme.textSecondary,
                            ),
                          ),
                          const SizedBox(height: 16),
                          _buildStatus(),
                        ],
                      ),
                    ),
                  ),
                  const SizedBox(height: 16),
                  Card(
                    child: Padding(
                      padding: const EdgeInsets.all(16),
                      child: Form(
                        key: _formKey,
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            const Text(
                              'Email Address',
                              style: TextStyle(
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                            const SizedBox(height: 8),
                            TextFormField(
                              controller: _emailController,
                              enabled: !_busy,
                              keyboardType: TextInputType.emailAddress,
                              textInputAction: TextInputAction.done,
                              autofillHints: const [AutofillHints.email],
                              decoration: const InputDecoration(
                                hintText: 'organization@example.com',
                                prefixIcon: Icon(Icons.email_outlined),
                                border: OutlineInputBorder(),
                              ),
                              validator: _validateEmail,
                              onChanged: (_) {
                                setState(() {
                                  if (!_emailMatchesSaved ||
                                      _isVerified ||
                                      _otpRequested) {
                                    _otpRequested = false;
                                    _otpController.clear();
                                  }
                                });
                              },
                            ),
                            const SizedBox(height: 14),
                            ElevatedButton.icon(
                              onPressed: _busy ? null : _saveEmail,
                              icon: _saving
                                  ? _smallLoader()
                                  : const Icon(Icons.save_outlined),
                              label: Text(
                                _saving ? 'Saving...' : 'Save Email Address',
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
                  ),
                  const SizedBox(height: 16),
                  if (!emailMatchesSaved)
                    const Card(
                      child: Padding(
                        padding: EdgeInsets.all(16),
                        child: Text(
                          'Save the changed email address before requesting '
                          'verification or sending a test email.',
                          style: TextStyle(
                            color: AppTheme.textSecondary,
                          ),
                        ),
                      ),
                    ),
                  if (emailMatchesSaved &&
                      !_isVerified &&
                      _hasPendingVerification) ...[
                    Card(
                      child: Padding(
                        padding: const EdgeInsets.all(16),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            const Text(
                              'Verify Email Address',
                              style: TextStyle(
                                fontSize: 16,
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                            const SizedBox(height: 8),
                            const Text(
                              'Request a 6-digit verification code. '
                              'The code expires after 15 minutes.',
                              style: TextStyle(
                                color: AppTheme.textSecondary,
                              ),
                            ),
                            const SizedBox(height: 14),
                            OutlinedButton.icon(
                              onPressed: _busy ? null : _requestOtp,
                              icon: _requestingOtp
                                  ? _smallLoader()
                                  : const Icon(Icons.send_outlined),
                              label: Text(
                                _requestingOtp
                                    ? 'Sending Code...'
                                    : 'Send Verification Code',
                              ),
                            ),
                            if (_otpRequested) ...[
                              const SizedBox(height: 18),
                              TextField(
                                controller: _otpController,
                                enabled: !_busy,
                                keyboardType: TextInputType.number,
                                textAlign: TextAlign.center,
                                maxLength: 6,
                                inputFormatters: [
                                  FilteringTextInputFormatter.digitsOnly,
                                  LengthLimitingTextInputFormatter(6),
                                ],
                                decoration: const InputDecoration(
                                  labelText: '6-digit verification code',
                                  hintText: '000000',
                                  counterText: '',
                                  border: OutlineInputBorder(),
                                ),
                              ),
                              const SizedBox(height: 10),
                              ElevatedButton.icon(
                                onPressed: _busy ? null : _verifyOtp,
                                icon: _verifying
                                    ? _smallLoader()
                                    : const Icon(Icons.verified_outlined),
                                label: Text(
                                  _verifying ? 'Verifying...' : 'Verify Email',
                                ),
                              ),
                              const SizedBox(height: 8),
                              TextButton(
                                onPressed: _busy ? null : _requestOtp,
                                child: const Text('Resend verification code'),
                              ),
                            ],
                          ],
                        ),
                      ),
                    ),
                    const SizedBox(height: 16),
                  ],
                  if (emailMatchesSaved && _isVerified)
                    Card(
                      child: Padding(
                        padding: const EdgeInsets.all(16),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            const Row(
                              children: [
                                Icon(
                                  Icons.check_circle,
                                  color: AppTheme.success,
                                ),
                                SizedBox(width: 8),
                                Expanded(
                                  child: Text(
                                    'Email is verified',
                                    style: TextStyle(
                                      fontWeight: FontWeight.w700,
                                      color: AppTheme.success,
                                    ),
                                  ),
                                ),
                              ],
                            ),
                            if (_verifiedAt != null) ...[
                              const SizedBox(height: 8),
                              Text(
                                'Verified at: $_verifiedAt',
                                style: const TextStyle(
                                  fontSize: 12,
                                  color: AppTheme.textSecondary,
                                ),
                              ),
                            ],
                            const SizedBox(height: 14),
                            ElevatedButton.icon(
                              onPressed: _busy ? null : _sendTestEmail,
                              icon: _sendingTest
                                  ? _smallLoader()
                                  : const Icon(Icons.mark_email_read),
                              label: Text(
                                _sendingTest
                                    ? 'Sending Test Email...'
                                    : 'Send Test Email',
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
                  if (emailMatchesSaved &&
                      !_isVerified &&
                      !_hasPendingVerification)
                    const Card(
                      child: Padding(
                        padding: EdgeInsets.all(16),
                        child: Text(
                          'Save an email address to begin verification.',
                          style: TextStyle(
                            color: AppTheme.textSecondary,
                          ),
                        ),
                      ),
                    ),
                  const SizedBox(height: 12),
                  const Text(
                    'Security: Only the organization Owner can access '
                    'these settings. Test emails are available only after '
                    'successful verification.',
                    style: TextStyle(
                      fontSize: 12,
                      color: AppTheme.textSecondary,
                    ),
                    textAlign: TextAlign.center,
                  ),
                ],
              ),
            ),
    );
  }

  Widget _buildStatus() {
    if (!_emailMatchesSaved) {
      return const _EmailStatus(
        text: 'Unsaved email changes',
        color: AppTheme.warning,
        icon: Icons.edit_outlined,
      );
    }

    if (_isVerified) {
      return const _EmailStatus(
        text: 'Verified',
        color: AppTheme.success,
        icon: Icons.verified,
      );
    }

    if (_hasPendingVerification) {
      return const _EmailStatus(
        text: 'Verification required',
        color: AppTheme.warning,
        icon: Icons.pending_outlined,
      );
    }

    return const _EmailStatus(
      text: 'Email not configured',
      color: AppTheme.textSecondary,
      icon: Icons.info_outline,
    );
  }

  Widget _smallLoader() {
    return const SizedBox(
      width: 18,
      height: 18,
      child: CircularProgressIndicator(
        strokeWidth: 2,
        color: Colors.white,
      ),
    );
  }
}

class _EmailStatus extends StatelessWidget {
  final String text;
  final Color color;
  final IconData icon;

  const _EmailStatus({
    required this.text,
    required this.color,
    required this.icon,
  });

  @override
  Widget build(BuildContext context) {
    return Row(
      children: [
        Icon(icon, color: color, size: 19),
        const SizedBox(width: 8),
        Text(
          text,
          style: TextStyle(
            color: color,
            fontWeight: FontWeight.w700,
          ),
        ),
      ],
    );
  }
}
