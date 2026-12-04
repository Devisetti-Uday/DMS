import 'package:flutter/material.dart';
import 'package:geolocator/geolocator.dart';
import 'package:provider/provider.dart';

import '../../core/theme/app_theme.dart';
import '../../providers/auth_provider.dart';
import '../../widgets/org_app_bar.dart';

/// Owner Profile Option 4: Update Organization Location (100m attendance radius reference).
class OrgLocationScreen extends StatefulWidget {
  const OrgLocationScreen({super.key});

  @override
  State<OrgLocationScreen> createState() => _OrgLocationScreenState();
}

class _OrgLocationScreenState extends State<OrgLocationScreen> {
  Map<String, dynamic>? _currentLocation;
  bool _loading = true;
  bool _updating = false;

  @override
  void initState() {
    super.initState();
    _loadCurrentLocation();
  }

  Future<void> _loadCurrentLocation() async {
    setState(() => _loading = true);
    try {
      final res = await context.read<AuthProvider>().api.get('/organizations/current/location/');
      if (mounted) {
        setState(() {
          _currentLocation = res['location'] as Map<String, dynamic>?;
          _loading = false;
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() => _loading = false);
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.toString())));
      }
    }
  }

  Future<void> _fetchAndUpdateLocation() async {
    setState(() => _updating = true);
    try {
      final enabled = await Geolocator.isLocationServiceEnabled();
      if (!enabled) {
        throw Exception('Please turn on GPS / Location services.');
      }

      var permission = await Geolocator.checkPermission();
      if (permission == LocationPermission.denied) {
        permission = await Geolocator.requestPermission();
      }
      if (permission == LocationPermission.denied || permission == LocationPermission.deniedForever) {
        throw Exception('Location permission is required to update organization location.');
      }

      final pos = await Geolocator.getCurrentPosition(
        locationSettings: AndroidSettings(
          accuracy: LocationAccuracy.high,
          forceLocationManager: false, // Android Fused Location Provider (FLP)
        ),
      );

      if (!mounted) return;
      final confirmed = await showDialog<bool>(
        context: context,
        builder: (ctx) => AlertDialog(
          title: const Text('Confirm Organization Location'),
          content: Text(
            'Fetched Current Location:\n'
            'Latitude: ${pos.latitude.toStringAsFixed(6)}\n'
            'Longitude: ${pos.longitude.toStringAsFixed(6)}\n\n'
            'Do you want to set this as your organization\'s 100-metre attendance reference location?',
          ),
          actions: [
            TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancel')),
            ElevatedButton(
              style: ElevatedButton.styleFrom(minimumSize: const Size(110, 40)),
              onPressed: () => Navigator.pop(ctx, true),
              child: const Text('Confirm'),
            ),
          ],
        ),
      );

      if (confirmed != true || !mounted) {
        setState(() => _updating = false);
        return;
      }

      final res = await context.read<AuthProvider>().api.put('/organizations/current/location/', {
        'latitude': double.parse(pos.latitude.toStringAsFixed(6)),
        'longitude': double.parse(pos.longitude.toStringAsFixed(6)),
      });

      if (mounted) {
        setState(() {
          _currentLocation = res['location'] as Map<String, dynamic>?;
          _updating = false;
        });
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Organization location updated successfully!')),
        );
      }
    } catch (e) {
      if (mounted) {
        setState(() => _updating = false);
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.toString())));
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: const OrgAppBar(subtitle: 'Update Organization Location'),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Card(
                    child: Padding(
                      padding: const EdgeInsets.all(16),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          const Text(
                            'Current Registered Location',
                            style: TextStyle(fontSize: 16, fontWeight: FontWeight.w700),
                          ),
                          const SizedBox(height: 10),
                          if (_currentLocation == null)
                            const Text(
                              'No organization location has been saved yet.',
                              style: TextStyle(color: AppTheme.warning),
                            )
                          else ...[
                            Text('Latitude: ${_currentLocation!['latitude']}'),
                            Text('Longitude: ${_currentLocation!['longitude']}'),
                            Text('Verification Radius: ${_currentLocation!['radius_meters']} metres'),
                          ],
                        ],
                      ),
                    ),
                  ),
                  const SizedBox(height: 20),
                  ElevatedButton.icon(
                    onPressed: _updating ? null : _fetchAndUpdateLocation,
                    icon: _updating
                        ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(color: Colors.white, strokeWidth: 2))
                        : const Icon(Icons.my_location),
                    label: Text(_updating ? 'Fetching Location...' : 'Fetch Current Location & Update'),
                  ),
                ],
              ),
            ),
    );
  }
}
