import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../providers/auth_provider.dart';
import 'attendance/attendance_screen.dart';
import 'employees/employees_screen.dart';
import 'profile/profile_screen.dart';

class MainShellScreen extends StatefulWidget {
  const MainShellScreen({super.key});

  @override
  State<MainShellScreen> createState() => _MainShellScreenState();
}

class _MainShellScreenState extends State<MainShellScreen> {
  int _selectedIndex = 0;

  @override
  Widget build(BuildContext context) {
    final user = context.watch<AuthProvider>().currentUser;
    if (user == null) {
      return const Scaffold(body: Center(child: CircularProgressIndicator()));
    }

    // Bottom navigation for Attendance & Employee/Organization Management:
    // Owner: Attendance -> Employees -> Profile
    // Employee & Computer Operator: Attendance -> Profile
    final bool isOwner = user.isOwner;

    final List<Widget> pages = isOwner
        ? const [
            AttendanceScreen(),
            EmployeesScreen(),
            ProfileScreen(),
          ]
        : const [
            AttendanceScreen(),
            ProfileScreen(),
          ];

    final List<BottomNavigationBarItem> navItems = isOwner
        ? const [
            BottomNavigationBarItem(icon: Icon(Icons.fingerprint), label: 'Attendance'),
            BottomNavigationBarItem(icon: Icon(Icons.groups), label: 'Employees'),
            BottomNavigationBarItem(icon: Icon(Icons.person), label: 'Profile'),
          ]
        : const [
            BottomNavigationBarItem(icon: Icon(Icons.fingerprint), label: 'Attendance'),
            BottomNavigationBarItem(icon: Icon(Icons.person), label: 'Profile'),
          ];

    final safeIndex = _selectedIndex >= pages.length ? 0 : _selectedIndex;

    return Scaffold(
      body: IndexedStack(index: safeIndex, children: pages),
      bottomNavigationBar: BottomNavigationBar(
        currentIndex: safeIndex,
        type: BottomNavigationBarType.fixed,
        onTap: (idx) => setState(() => _selectedIndex = idx),
        items: navItems,
      ),
    );
  }
}
