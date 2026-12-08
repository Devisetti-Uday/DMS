import 'package:flutter/foundation.dart';

import '../core/lifecycle/android_lifecycle_bridge.dart';
import '../core/network/api_client.dart';
import '../core/storage/secure_session_storage.dart';
import '../models/models.dart';

enum AppLaunchStage {
  splash,
  selectOrganization,
  login,
  authenticated,
}

class AuthProvider extends ChangeNotifier {
  final SecureSessionStorage _storage = SecureSessionStorage();
  late final ApiClient api;

  AppLaunchStage _stage = AppLaunchStage.splash;
  BoundInstallationData? _binding;
  Organization? _selectedOrganization;
  Employee? _currentUser;
  String? _reauthNotice;
  bool _isBusy = false;

  AuthProvider({ApiClient? apiClient}) {
    api = apiClient ?? ApiClient(onUnauthorized: _handleSessionInvalidated);
  }

  AppLaunchStage get stage => _stage;
  BoundInstallationData? get binding => _binding;
  Organization? get selectedOrganization => _selectedOrganization;
  Employee? get currentUser => _currentUser;
  String? get reauthNotice => _reauthNotice;
  bool get isBusy => _isBusy;
  bool get isDeviceBound => _binding?.isDeviceBound ?? false;

  Future<void> initializeApp() async {
    await Future.delayed(const Duration(milliseconds: 1600));
    final data = await _storage.load();
    _binding = data;
    api.setCredentials(token: data.authToken, installationUuid: data.installationUuid);

    final wasSwipedFromRecents = await AndroidLifecycleBridge.consumeRequiresReauth();

    if (data.isDeviceBound) {
      _selectedOrganization = Organization(
        id: data.organizationId!,
        name: data.organizationName ?? 'Organization',
        code: '',
        logoUrl: data.organizationLogoUrl,
      );

      if (wasSwipedFromRecents) {
        await _storage.clearTokenOnly();
        api.setCredentials(token: null, installationUuid: data.installationUuid);
        await AndroidLifecycleBridge.setSessionActive(false);
        _reauthNotice = 'App was closed from Recent Apps. Please enter your password to continue.';
        _stage = AppLaunchStage.login;
        notifyListeners();
        return;
      }

      if (data.hasToken) {
        try {
          final res = await api.get('/auth/session/');
          _currentUser = Employee.fromJson(res['employee'] as Map<String, dynamic>);
          _selectedOrganization = Organization.fromJson(res['organization'] as Map<String, dynamic>);
          await AndroidLifecycleBridge.setSessionActive(true);
          _stage = AppLaunchStage.authenticated;
          notifyListeners();
          return;
        } catch (_) {
          // Token expired/invalidated -> require password on bound device
          await _storage.clearTokenOnly();
          api.setCredentials(token: null, installationUuid: data.installationUuid);
        }
      }

      _stage = AppLaunchStage.login;
      notifyListeners();
      return;
    }

    _stage = AppLaunchStage.selectOrganization;
    notifyListeners();
  }

  void selectOrganization(Organization org) {
    _selectedOrganization = org;
    _stage = AppLaunchStage.login;
    notifyListeners();
  }

  void backToOrganizationSelection() {
    if (isDeviceBound) return; // Locked once device is bound
    _selectedOrganization = null;
    _stage = AppLaunchStage.selectOrganization;
    notifyListeners();
  }

  Future<void> login({
    required int employeeId,
    required String password,
  }) async {
    if (_selectedOrganization == null || _binding == null) {
      throw Exception('Organization not selected.');
    }
    _isBusy = true;
    _reauthNotice = null;
    notifyListeners();

    try {
      final res = await api.post('/auth/login/', {
        'organization_id': _selectedOrganization!.id,
        'employee_id': employeeId,
        'password': password,
        'installation_uuid': _binding!.installationUuid,
        'device_name': 'Android Device',
      });

      final token = res['token'] as String;
      final emp = Employee.fromJson(res['employee'] as Map<String, dynamic>);
      final org = Organization.fromJson(res['organization'] as Map<String, dynamic>);

      await _storage.saveBindingAndToken(
        organizationId: org.id,
        organizationName: org.name,
        organizationLogoUrl: org.logoUrl,
        employeeId: emp.id,
        employeeName: emp.name,
        token: token,
      );

      _binding = await _storage.load();
      _selectedOrganization = org;
      _currentUser = emp;
      api.setCredentials(token: token, installationUuid: _binding!.installationUuid);
      await AndroidLifecycleBridge.setSessionActive(true);
      _stage = AppLaunchStage.authenticated;
    } finally {
      _isBusy = false;
      notifyListeners();
    }
  }

  void updateCurrentUser(Employee updated) {
    _currentUser = updated;
    notifyListeners();
  }

  Future<void> logout() async {
    try {
      await api.post('/auth/logout/');
    } catch (_) {}
    await _storage.clearTokenOnly();
    api.setCredentials(token: null, installationUuid: _binding?.installationUuid);
    await AndroidLifecycleBridge.setSessionActive(false);
    _currentUser = null;
    _stage = AppLaunchStage.login;
    notifyListeners();
  }

  void _handleSessionInvalidated() {
    _storage.clearTokenOnly();
    api.setCredentials(token: null, installationUuid: _binding?.installationUuid);
    AndroidLifecycleBridge.setSessionActive(false);
    _currentUser = null;
    _reauthNotice = 'Your session ended. Please sign in again.';
    _stage = AppLaunchStage.login;
    notifyListeners();
  }
}
