import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import 'core/theme/app_theme.dart';
import 'providers/auth_provider.dart';
import 'screens/login_screen.dart';
import 'screens/main_shell_screen.dart';
import 'screens/org_selection_screen.dart';
import 'screens/splash_screen.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(
    ChangeNotifierProvider(
      create: (_) => AuthProvider()..initializeApp(),
      child: const DmsApp(),
    ),
  );
}

class DmsApp extends StatelessWidget {
  const DmsApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'DMS - Distributor Management System',
      debugShowCheckedModeBanner: false,
      theme: AppTheme.lightTheme,
      home: Consumer<AuthProvider>(
        builder: (context, auth, _) {
          switch (auth.stage) {
            case AppLaunchStage.splash:
              return const SplashScreen();
            case AppLaunchStage.selectOrganization:
              return const OrgSelectionScreen();
            case AppLaunchStage.login:
              return const LoginScreen();
            case AppLaunchStage.authenticated:
              return const MainShellScreen();
          }
        },
      ),
    );
  }
}
