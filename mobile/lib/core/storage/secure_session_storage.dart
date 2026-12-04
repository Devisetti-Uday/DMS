import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:uuid/uuid.dart';

class BoundInstallationData {
  final String installationUuid;
  final int? organizationId;
  final String? organizationName;
  final String? organizationLogoUrl;
  final int? employeeId;
  final String? employeeName;
  final String? authToken;

  const BoundInstallationData({
    required this.installationUuid,
    this.organizationId,
    this.organizationName,
    this.organizationLogoUrl,
    this.employeeId,
    this.employeeName,
    this.authToken,
  });

  bool get isDeviceBound => organizationId != null && employeeId != null;
  bool get hasToken => authToken != null && authToken!.isNotEmpty;
}

/// Encrypted secure storage for device binding and auth token.
/// Survives Android cache clearing; wiped on Clear App Data or uninstall.
class SecureSessionStorage {
  static const _storage = FlutterSecureStorage(
    aOptions: AndroidOptions(encryptedSharedPreferences: true),
  );

  static const _kInstallUuid = 'dms_installation_uuid';
  static const _kOrgId = 'dms_bound_org_id';
  static const _kOrgName = 'dms_bound_org_name';
  static const _kOrgLogo = 'dms_bound_org_logo';
  static const _kEmpId = 'dms_bound_emp_id';
  static const _kEmpName = 'dms_bound_emp_name';
  static const _kAuthToken = 'dms_auth_token';

  Future<String> getOrCreateInstallationUuid() async {
    String? existing = await _storage.read(key: _kInstallUuid);
    if (existing != null && existing.isNotEmpty) {
      return existing;
    }
    final created = const Uuid().v4();
    await _storage.write(key: _kInstallUuid, value: created);
    return created;
  }

  Future<BoundInstallationData> load() async {
    final installUuid = await getOrCreateInstallationUuid();
    final orgIdStr = await _storage.read(key: _kOrgId);
    final empIdStr = await _storage.read(key: _kEmpId);

    return BoundInstallationData(
      installationUuid: installUuid,
      organizationId: orgIdStr != null ? int.tryParse(orgIdStr) : null,
      organizationName: await _storage.read(key: _kOrgName),
      organizationLogoUrl: await _storage.read(key: _kOrgLogo),
      employeeId: empIdStr != null ? int.tryParse(empIdStr) : null,
      employeeName: await _storage.read(key: _kEmpName),
      authToken: await _storage.read(key: _kAuthToken),
    );
  }

  Future<void> saveBindingAndToken({
    required int organizationId,
    required String organizationName,
    String? organizationLogoUrl,
    required int employeeId,
    required String employeeName,
    required String token,
  }) async {
    await _storage.write(key: _kOrgId, value: organizationId.toString());
    await _storage.write(key: _kOrgName, value: organizationName);
    if (organizationLogoUrl != null) {
      await _storage.write(key: _kOrgLogo, value: organizationLogoUrl);
    } else {
      await _storage.delete(key: _kOrgLogo);
    }
    await _storage.write(key: _kEmpId, value: employeeId.toString());
    await _storage.write(key: _kEmpName, value: employeeName);
    await _storage.write(key: _kAuthToken, value: token);
  }

  Future<void> clearTokenOnly() async {
    await _storage.delete(key: _kAuthToken);
  }
}
