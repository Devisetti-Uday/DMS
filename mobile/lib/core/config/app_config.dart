/// Central environment configuration for DMS mobile app.
class AppConfig {
  /// Override at build time using:
  /// flutter build apk --release --dart-define=DMS_API_BASE_URL=https://your-dms-api.onrender.com/api/v1
  static const String apiBaseUrl = String.fromEnvironment(
    'DMS_API_BASE_URL',
    defaultValue: 'http://10.0.2.2:8000/api/v1',
  );

  static const List<String> fixedCategories = [
    'OWNER',
    'COMPUTER_OPERATOR',
    'EMPLOYEE',
  ];

  static String categoryLabel(String code) {
    switch (code) {
      case 'OWNER':
        return 'Owner';
      case 'COMPUTER_OPERATOR':
        return 'Computer Operator';
      case 'EMPLOYEE':
        return 'Employee';
      default:
        return code;
    }
  }
}
